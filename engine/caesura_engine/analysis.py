"""Automatic cuts: the analysis runs as a program of its own (its Python is another one, with heavy libraries), tells
its progress line by line, and leaves a JSON with the sections, which become the project's."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
from collections import deque
from pathlib import Path
from typing import Any

from caesura_engine.api.jobs import Cancelled, Job
from caesura_engine.audio import _NO_WINDOW, sha256
from caesura_engine.project.edit import flatten
from caesura_engine.project.store import plain, value


# it takes all the processors for minutes: what the user does meanwhile goes first
_IN_THE_BACKGROUND = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt" else {}


class AnalysisError(RuntimeError):
    pass


def folder() -> Path:
    """The analysis folder: CAESURA_ANALYSIS_DIR, else the one beside the engine."""
    return Path(os.environ.get("CAESURA_ANALYSIS_DIR") or Path(__file__).resolve().parents[2] / "analysis")


def python() -> Path | None:
    for candidate in (folder() / ".venv" / "Scripts" / "python.exe", folder() / ".venv" / "bin" / "python"):
        if candidate.exists():
            return candidate
    return None


def _program(*arguments: str) -> list[str]:
    found = python()
    if found is None:
        raise AnalysisError(f"the analysis is not installed: there is no .venv in {folder()}")
    return [str(found), "-m", "caesura_analysis", *arguments]


def command(source: Path, target: Path) -> list[str]:
    return _program("auto", "--input", str(source), "--output", str(target))


def pages_command(pdf: str, pages: list[int]) -> list[str]:
    return _program("pages", pdf, "--pages", ",".join(map(str, pages)))


AHEAD = 3  # pages drawn after the one that is asked for, so that turning the page is immediate


class ScorePages:
    """The pictures of the pages of a score, drawn by the analysis and kept by it; here, where each one is."""

    def __init__(self) -> None:
        self._known: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()  # one program at a time: the next request finds the pages ready

    def _ask(self, score: dict[str, Any], pages: list[int]) -> dict[str, Any]:
        done = subprocess.run(pages_command(score["path"], pages), cwd=folder(), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", **_NO_WINDOW)
        if done.returncode != 0:
            raise AnalysisError("the score cannot be read: " + (done.stderr.strip().splitlines() or ["?"])[-1])
        said = json.loads(done.stdout.strip().splitlines()[-1])
        known = self._known.setdefault(score["sha256"], {"count": said["count"], "files": {}})
        known["files"].update({int(p): Path(f) for p, f in said["files"].items()})
        return known

    def count(self, score: dict[str, Any]) -> int:
        with self._lock:
            return (self._known.get(score["sha256"]) or self._ask(score, []))["count"]

    def file(self, score: dict[str, Any], page: int) -> Path | None:
        with self._lock:
            known = self._known.get(score["sha256"], {"files": {}})
            found = known["files"].get(page)
            if found is None or not found.exists():
                found = self._ask(score, [p for p in range(max(1, page - 1), page + AHEAD + 1)])["files"].get(page)
            return found


def _stop(process: subprocess.Popen) -> None:
    """Ends the analysis and the processes it opened."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, **_NO_WINDOW)
    else:
        process.kill()


def analyse(project: dict[str, Any], job: Job, follow: bool = False, works: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The sections of a project's audio (and score), as the analysis gives them. With `follow`, only which bar sounds
    at each moment. `works`: what a catalogue knows of the opera (catalogue.py), if anything."""
    with tempfile.TemporaryDirectory(prefix="caesura-") as place:
        source, target = Path(place) / "in.json", Path(place) / "out.json"
        score = project["inputs"].get("score")
        source.write_text(json.dumps({
            "files": [{"path": a["path"], "duration": a["duration"]} for a in project["inputs"]["audio"]],
            "score": {"path": score["path"]} if score and score.get("format") == "pdf" else None,
            "language": project["work"]["language"], "follow": follow, "catalogue": works or []}, ensure_ascii=False), encoding="utf-8")
        process = subprocess.Popen(command(source, target), cwd=folder(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding="utf-8", errors="replace", **_IN_THE_BACKGROUND)
        over = threading.Event()

        def watch() -> None:
            while not over.wait(0.3):
                if job.cancel.is_set():
                    _stop(process)
                    return

        threading.Thread(target=watch, daemon=True).start()
        problem, last = None, deque(maxlen=12)
        try:
            for line in process.stdout:
                try:
                    said = json.loads(line)
                    if not isinstance(said, dict):
                        raise ValueError
                except ValueError:
                    last.append(line.rstrip())
                    continue
                problem = said.get("error", problem)
                if "progress" in said:
                    job.progress, job.message = float(said["progress"]), str(said.get("message", ""))
            process.wait()
        finally:
            over.set()
        if job.cancel.is_set():
            raise Cancelled()
        if problem or process.returncode != 0 or not target.exists():
            raise AnalysisError(problem or "the analysis failed: " + " | ".join(x for x in last if x.strip())[-600:])
        return json.loads(target.read_text(encoding="utf-8"))


def _cast_id(name: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "character"
    cid, k = base, 2
    while cid in used:
        cid, k = f"{base}_{k}", k + 1
    used.add(cid)
    return cid


def has_manual_cuts(project: dict[str, Any]) -> bool:
    """Whether the user has cut or named something by hand."""
    parts = flatten(project)
    return len(parts) > 1 and any(
        isinstance(f.section.get(k), dict) and f.section[k].get("source") == "manual" and plain(f.section[k]) not in (None, "")
        for f in parts for k in ("start", "title", "incipit"))


def score_map(project: dict[str, Any], result: dict[str, Any], before: dict[str, Any] | None) -> dict[str, Any] | None:
    """What the project keeps of the following: the bars, the score they are of, and the corrections made by hand."""
    score = project["inputs"].get("score")
    if not score or not result.get("bars"):
        return None
    edits = before.get("edits", []) if before and before["score"] == score["sha256"] else []
    return {"score": score["sha256"], "bars": result["bars"], "edits": edits}


def put_result(project: dict[str, Any], result: dict[str, Any]) -> None:
    """The analysis' sections in the project, each value with its source and how sure it is."""
    by_score = bool(result.get("used_score"))
    cut_source = "chroma_align" if by_score else "boundary_snap"
    known = {c["name"].lower(): c["id"] for c in project["cast"]}
    used = {c["id"] for c in project["cast"]}

    def cast_id(name: str) -> str:
        if name.lower() not in known:
            known[name.lower()] = _cast_id(name, used)
            project["cast"].append({"id": known[name.lower()], "name": name, "lrc_label": name.upper()})
        return known[name.lower()]

    for name in result.get("cast", []):
        cast_id(name)
    acts, count = [], 0
    for a in result["acts"]:
        act: dict[str, Any] = {"id": f"a{a['index']}", "index": a["index"], "numbers": []}
        for n in a["numbers"]:
            number: dict[str, Any] = {"id": f"a{a['index']}-n{len(act['numbers']) + 1}",
                                      "label": value(n["label"], "score_structure" if n["label"] else "default",
                                                     0.9 if n["label"] else None), "sections": []}
            if n.get("heading"):
                number["heading"] = value(n["heading"], "score_structure", 0.8)
            for s in n["sections"]:
                count += 1
                sure = float(s["confidence"])
                section: dict[str, Any] = {
                    "id": f"s{count}", "kind": value(s["kind"], "score_structure" if by_score else "default", 0.7 if by_score else None),
                    "incipit": value(s["incipit"], "score_ocr" if s["incipit"] else "default", 0.6 if s["incipit"] else None),
                    "start": value(s["start"], cut_source, sure), "end": value(s["end"], cut_source, sure),
                    "title": value(None, "default")}
                if s.get("why"):
                    section["start"]["why"] = [{"rule": w["rule"], "share": w["share"]} for w in s["why"]]
                if s.get("tempo_marking"):
                    section["tempo_marking"] = value(s["tempo_marking"], "score_ocr", 0.6)
                if s.get("singers"):
                    section["characters"] = value([cast_id(x) for x in s["singers"]], "score_ocr", 0.6)
                if s.get("page"):
                    section["score_ref"] = {"page": s["page"], "system": s["system"]}
                number["sections"].append(section)
            act["numbers"].append(number)
        acts.append(act)
    project["acts"] = acts


def set_score(project: dict[str, Any], path: Path | None) -> None:
    """The full score of the work (a PDF), or none."""
    if path is None:
        project["inputs"].pop("score", None)
        return
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise AnalysisError(f"not a PDF score: {path}")
    project["inputs"]["score"] = {"path": str(path.resolve()).replace("\\", "/"), "sha256": sha256(path), "format": "pdf",
                                  "kind": "full_score"}
