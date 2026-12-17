"""The engine's local HTTP API (shared/contracts/api.md), used by the app. Listens only on 127.0.0.1."""

from __future__ import annotations

import hashlib
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from caesura_engine import __version__, analysis, catalogue
from caesura_engine.api.jobs import Jobs
from caesura_engine.audio import ToolMissing, playable, tool, total_duration
from caesura_engine.export import ExportError, make_plan, run, suggested_tags
from caesura_engine.export.writer import _lrc_text
from caesura_engine.naming import name_sections, to_authority
from caesura_engine.naming.people import complete, scan_index
from caesura_engine.naming.people import proposal
from caesura_engine.project import (
    EditError, InvalidProject, RevisionConflict, acts_from_labels, apply, cache_root, convert, cover_file, create, load,
    project_path, read_cover, read_labels, read_catalogue, read_score_map, save, save_catalogue, save_score_map, set_cover,
)
from caesura_engine.pauses import settle
from caesura_engine.project import bars as score_bars
from caesura_engine.project.store import plain
from caesura_engine.views import ZOOMS, overview, tile

DEFAULT_PORT = 8780

#: Tempo markings offered while typing one (Italian; the most common first).
TEMPO_MARKINGS = (
    "Allegro", "Allegro assai", "Allegro molto", "Allegro vivace", "Allegro moderato", "Allegro con brio",
    "Allegretto", "Andante", "Andante con moto", "Andante maestoso", "Andantino", "Adagio", "Adagio ma non troppo",
    "Larghetto", "Largo", "Lento", "Grave", "Maestoso", "Moderato", "Molto allegro", "Presto", "Prestissimo",
    "Vivace", "Vivacissimo", "Tempo di minuetto", "Minuetto", "Più allegro", "Più mosso", "Meno mosso",
    "Recitativo", "Sostenuto", "Agitato", "Cantabile", "Con moto",
)


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"error": code, "message": message})


def create_app() -> FastAPI:
    app = FastAPI(title="caesura-opera engine", version=__version__)
    projects: dict[str, Path] = {}
    jobs = Jobs()
    score_pages = analysis.ScorePages()
    preparing = threading.Lock()
    people_cache: dict[str, dict[str, list[str]]] = {}

    @app.exception_handler(HTTPException)
    async def http_error(_, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"error": "error", "message": str(exc.detail)}
        return JSONResponse(detail, status_code=exc.status_code)

    def register(path: Path) -> str:
        pid = hashlib.sha1(str(path.resolve()).lower().encode()).hexdigest()[:12]
        projects[pid] = path.resolve()
        return pid

    def path_of(pid: str) -> Path:
        if pid not in projects:
            raise _error(404, "unknown_project", "open the project first")
        return projects[pid]

    def read(pid: str) -> dict[str, Any]:
        try:
            return load(path_of(pid))
        except InvalidProject as e:
            raise _error(400, "invalid_project", str(e)) from e

    def write(pid: str, project: dict[str, Any], revision: int | None, score_map: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return save(path_of(pid), project, expected_revision=revision, score_map=score_map)
        except RevisionConflict as e:
            raise _error(409, "revision_conflict", str(e)) from e
        except InvalidProject as e:
            raise _error(400, "invalid_project", str(e)) from e

    @app.get("/health")
    def health() -> dict[str, Any]:
        try:
            tool("ffmpeg")
            ffmpeg = True
        except ToolMissing:
            ffmpeg = False
        return {"version": __version__, "ffmpeg": ffmpeg, "analysis": {"installed": analysis.python() is not None}}

    def index_of(library: str | None) -> dict[str, list[str]]:
        if not library or not Path(library).is_dir():
            return {"people": [], "orchestras": [], "works": []}
        if library not in people_cache:
            people_cache[library] = scan_index(Path(library))
        return people_cache[library]

    def authority_of(library: str | None) -> list[str]:
        return index_of(library)["people"]

    @app.get("/complete")
    def complete_text(kind: str, q: str = "", library: str | None = None) -> dict[str, Any]:
        """Completions of what the user types, from what the library already spells (people, orchestras, works)
        and fixed lists (tempo markings, genres)."""
        lists = {**index_of(library), "tempos": list(TEMPO_MARKINGS), "genres": ["Classical"]}
        if kind not in lists:
            raise _error(400, "bad_kind", f"kind must be one of {sorted(lists)}")
        found = complete(q, lists[kind])
        if kind == "people" and q.strip() and not found:
            form = to_authority(q, lists["people"])
            found = [form] if form != q.strip() else []
        return {"matches": found}

    @app.post("/shutdown")
    def shutdown() -> dict[str, Any]:
        """Stops the engine (the app calls it when it closes)."""
        threading.Timer(0.2, lambda: os._exit(0)).start()
        return {"stopping": True}

    @app.post("/inspect")
    def inspect(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Tags and cover of audio files, before a project exists (the New project dialog)."""
        from caesura_engine.inspect import inspect_audio

        try:
            return inspect_audio([Path(p) for p in body["audio"]], authority_of(body.get("library")))
        except (OSError, subprocess.CalledProcessError) as e:
            raise _error(400, "bad_input", str(e)) from e

    # ------------------------------------------------------------------ projects
    @app.post("/projects", status_code=201)
    def new_project(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        path = project_path(Path(body["path"]))
        try:
            p = create(path, [Path(a) for a in body["audio"]], genre=body.get("genre", "opera"),
                       language=body.get("language", "it"),
                       score=Path(body["score"]) if body.get("score") else None,
                       cover=Path(body["cover"]) if body.get("cover") else None,
                       title=body.get("title"), composer=body.get("composer"),
                       artist=body.get("artist"), orchestra=body.get("orchestra"))
        except FileExistsError as e:
            raise _error(400, "project_exists", str(e)) from e
        except (FileNotFoundError, OSError) as e:
            raise _error(400, "bad_input", str(e)) from e
        return {"id": register(path), "project": p}

    @app.post("/projects/open")
    def open_project(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        path = Path(body["path"])
        if not path.is_file():
            raise _error(404, "no_project", f"no project file {path}")
        try:
            convert(path)  # a project of the first kind takes its recording and its score inside
        except InvalidProject as e:
            raise _error(400, "invalid_project", str(e)) from e
        pid = register(path)
        return {"id": pid, "project": read(pid)}

    @app.get("/projects/{pid}")
    def get_project(pid: str) -> dict[str, Any]:
        return read(pid)

    @app.put("/projects/{pid}")
    def put_project(pid: str, project: dict[str, Any] = Body(...)) -> dict[str, Any]:
        return write(pid, project, project.get("revision"))

    @app.post("/projects/{pid}/edit")
    def edit(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        project = read(pid)
        if body.get("revision") is not None and body["revision"] != project["revision"]:
            raise _error(409, "revision_conflict", "the project changed: reload it")
        if body.get("snap") and body.get("time") is not None:  # a cut made on the score: to the pause beside it
            body = {**body, "time": settle(project["inputs"]["audio"], float(body["time"]))}
        try:
            changed = apply(project, body)
        except (EditError, KeyError) as e:
            raise _error(400, "bad_edit", str(e)) from e
        return write(pid, changed, project["revision"])

    @app.get("/projects/{pid}/cover")
    def get_cover(pid: str) -> Response:
        found = read_cover(path_of(pid))
        if not found:
            raise _error(404, "no_cover", "the project has no cover")
        name, data = found
        return Response(data, media_type="image/png" if name.endswith(".png") else "image/jpeg")

    @app.post("/projects/{pid}/cover")
    def change_cover(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Stores an image in the project as its cover (or removes the cover with path null)."""
        image = Path(body["path"]) if body.get("path") else None
        if image is not None and not image.exists():
            raise _error(400, "bad_input", f"no such file: {image}")
        return set_cover(path_of(pid), image)

    @app.post("/projects/{pid}/labels")
    def labels(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        project = read(pid)
        try:
            project["acts"] = acts_from_labels(read_labels(Path(body["path"])), total_duration(project["inputs"]["audio"]))
        except (OSError, ValueError, IndexError) as e:
            raise _error(400, "bad_labels", str(e)) from e
        return write(pid, project, project["revision"])

    # ------------------------------------------------------------------ audio views
    @app.get("/projects/{pid}/audio/overview")
    def audio_overview(pid: str) -> dict[str, Any]:
        project = read(pid)
        return overview(project["inputs"]["audio"], cache_root())

    @app.get("/projects/{pid}/audio/playable")
    def audio_playable(pid: str) -> dict[str, Any]:
        """The files to play, in order: a format that the player does not open is converted the first time."""
        with preparing:
            return {"files": [str(playable(Path(f["path"]), f["sha256"], cache_root() / "media")).replace("\\", "/")
                              for f in read(pid)["inputs"]["audio"]]}

    @app.get("/projects/{pid}/audio/tiles/{layer}/{zoom}/{index}.png")
    def audio_tile(pid: str, layer: str, zoom: int, index: int) -> Response:
        project = read(pid)
        if zoom not in ZOOMS:
            raise _error(400, "bad_zoom", f"zoom must be one of {ZOOMS}")
        try:
            data = tile(project["inputs"]["audio"], cache_root(), layer, zoom, index)
        except ValueError as e:
            raise _error(400, "bad_tile", str(e)) from e
        return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=86400"})

    # ------------------------------------------------------------------ naming, tags, lyrics
    @app.get("/projects/{pid}/naming")
    def naming(pid: str) -> list[dict[str, Any]]:
        return name_sections(read(pid))

    @app.get("/projects/{pid}/tags/suggestions")
    def tag_suggestions(pid: str) -> dict[str, str]:
        return suggested_tags(read(pid))

    @app.get("/people")
    def people(q: str = "", library: str | None = None) -> dict[str, Any]:
        authority = authority_of(library)
        words = q.lower().split()
        found = [n for n in authority if all(w in n.lower() for w in words)][:20]
        return {"people": found, "proposal": to_authority(q, authority) if q.strip() else "",
                "form": proposal(q) if q.strip() else ""}

    @app.get("/projects/{pid}/sections/{sid}/lrc", response_class=PlainTextResponse)
    def section_lrc(pid: str, sid: str, languages: str = Query("")) -> str:
        project = read(pid)
        for a in project["acts"]:
            for n in a["numbers"]:
                for s in n["sections"]:
                    if s["id"] == sid:
                        return _lrc_text(project, s, [x for x in languages.split(",") if x])
        raise _error(404, "unknown_section", sid)

    # ------------------------------------------------------------------ export and jobs
    @app.post("/projects/{pid}/export")
    def export(pid: str, body: dict[str, Any] = Body(...)):
        project = read(pid)
        destination = Path(body["destination"])
        plan = make_plan(project, destination, body.get("options") or {})
        if body.get("dry_run", True):
            return plan.to_json()
        decisions = body.get("decisions") or {}
        if any(i.action == "ask" and i.section not in decisions for i in plan.items):
            raise _error(400, "files_exist", "some files already exist: choose overwrite or skip")
        cover = cover_file(path_of(pid))
        job = jobs.start("export", lambda j: run(project, plan, decisions, progress=j.report, cover_image=cover))
        return JSONResponse({"job": job.id}, status_code=202)

    # ------------------------------------------------------------------ the score
    def score_of(project: dict[str, Any]) -> dict[str, Any]:
        score = project["inputs"].get("score")
        if not score or score["format"] != "pdf":
            raise _error(404, "no_score", "the project has no score in PDF")
        if not Path(score["path"]).is_file():
            raise _error(404, "score_missing", f"the score is not there any more: {score['path']}")
        return score

    @app.get("/projects/{pid}/score")
    def get_score(pid: str) -> dict[str, Any]:
        """How many pages the score has and, once it has been followed, the bar that sounds at each moment."""
        score = score_of(read(pid))
        try:
            pages = score_pages.count(score)
        except analysis.AnalysisError as e:
            raise _error(503, "analysis", str(e)) from e
        return {"pages": pages, **score_bars.shown(bars_of(pid, score))}

    def bars_of(pid: str, score: dict[str, Any]) -> dict[str, Any] | None:
        kept = read_score_map(path_of(pid))
        return kept if kept and kept["score"] == score["sha256"] else None

    @app.post("/projects/{pid}/score/bars")
    def correct_bars(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Corrects a bar (project/bars.py)."""
        kept = bars_of(pid, score_of(read(pid)))
        if kept is None:
            raise _error(400, "not_followed", "the recording has not been followed on this score yet")
        try:
            kept = score_bars.corrected(kept, body)
        except (EditError, KeyError, ValueError) as e:
            raise _error(400, "bad_edit", str(e)) from e
        save_score_map(path_of(pid), kept)
        return score_bars.shown(kept)

    @app.post("/projects/{pid}/score")
    def put_score(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Sets the score of the project."""
        project = read(pid)
        try:
            analysis.set_score(project, Path(body["path"]))
        except analysis.AnalysisError as e:
            raise _error(400, "bad_input", str(e)) from e
        return write(pid, project, project["revision"])

    @app.get("/projects/{pid}/score/pages/{page}.png")
    def get_score_page(pid: str, page: int) -> Response:
        try:
            found = score_pages.file(score_of(read(pid)), page)
        except analysis.AnalysisError as e:
            raise _error(503, "analysis", str(e)) from e
        if found is None:
            raise _error(404, "no_page", f"the score has no page {page}")
        return FileResponse(found, media_type="image/png")

    def under_way(*kinds: str) -> list:
        return [j for j in jobs.all() if j.kind in kinds and j.status in ("queued", "running")]

    def not_busy(*kinds: str) -> None:
        if under_way(*kinds):
            raise _error(409, "busy", "there is an analysis under way already")

    def known_of(pid: str, project: dict[str, Any], job) -> list[dict[str, Any]]:
        """What the catalogue says of the opera, asked once and kept in the project; nothing if it cannot be asked now."""
        title, composer = (str(plain(project["work"][k]) or "") for k in ("title", "composer"))
        kept = read_catalogue(path_of(pid))
        if kept is None or (kept["title"], kept["composer"]) != (title, composer):
            job.message = "looking up the opera"
            works = catalogue.look_up(title, composer)
            if works is None:
                return []
            kept = {"title": title, "composer": composer, "works": works}
            save_catalogue(path_of(pid), kept)
        return kept["works"]

    @app.post("/projects/{pid}/follow", status_code=202)
    def follow(pid: str) -> dict[str, Any]:
        """Finds which bar of the score sounds at each moment, without touching the cuts (a job)."""
        project = read(pid)
        score_of(project)
        not_busy("auto", "follow")

        def work(job) -> dict[str, Any]:
            result = analysis.analyse(project, job, follow=True, works=known_of(pid, project, job))
            found = analysis.score_map(project, result, read_score_map(path_of(pid)))
            if found:
                save_score_map(path_of(pid), found)
            return {"bars": len(result.get("bars") or [])}

        return {"job": jobs.start("follow", work).id}

    # ------------------------------------------------------------------ automatic cuts
    @app.post("/projects/{pid}/auto", status_code=202)
    def automatic_cuts(pid: str, body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Cuts and names the work from its audio and its full score (a job). `score`: a PDF to add to the project."""
        project = read(pid)
        not_busy("auto")
        before = under_way("follow")  # the cuts follow the score too: no need to do it twice
        for j in before:
            j.cancel.set()
        if analysis.has_manual_cuts(project) and not body.get("replace"):
            raise _error(400, "has_cuts", "the project has cuts made by hand: they would be replaced")
        if body.get("score"):
            try:
                analysis.set_score(project, Path(body["score"]))
            except analysis.AnalysisError as e:
                raise _error(400, "bad_input", str(e)) from e
            project = write(pid, project, project["revision"])

        def work(job) -> dict[str, Any]:
            while any(j.status in ("queued", "running") for j in before):
                time.sleep(0.1)
            result = analysis.analyse(project, job, works=known_of(pid, project, job))
            current = read(pid)  # its names and tags may have changed meanwhile
            analysis.put_result(current, result)
            saved = write(pid, current, current["revision"], analysis.score_map(project, result, read_score_map(path_of(pid))))
            return {"sections": sum(len(n["sections"]) for a in saved["acts"] for n in a["numbers"]),
                    "used_score": bool(result.get("used_score"))}

        return {"job": jobs.start("auto", work).id}

    @app.get("/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if not job:
            raise _error(404, "unknown_job", job_id)
        return job.to_json()

    @app.delete("/jobs/{job_id}")
    def cancel_job(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if not job:
            raise _error(404, "unknown_job", job_id)
        job.cancel.set()
        return job.to_json()

    @app.exception_handler(ExportError)
    async def export_error(_, exc: ExportError):
        return JSONResponse({"error": "export_failed", "message": str(exc)}, status_code=400)

    return app


def _alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: still running
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _watch_parent(pid: int) -> None:
    """Ends the engine when the app that started it is gone (so no engine is left running)."""

    def loop() -> None:
        while _alive(pid):
            time.sleep(2)
        os._exit(0)

    threading.Thread(target=loop, daemon=True).start()


def serve(port: int = DEFAULT_PORT, parent: int | None = None, log: Path | None = None) -> None:
    """Runs the API. With `log` (or when there is no console, as under pythonw.exe), the output goes to that file."""
    import sys

    import uvicorn

    if log is None and sys.stdout is None:
        log = Path(__file__).resolve().parents[2] / "logs" / "engine.log"
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size > 2_000_000:
            log.replace(log.with_suffix(".old.log"))
        stream = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 (open for the whole run)
        sys.stdout = sys.stderr = stream
        print(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} engine on 127.0.0.1:{port}, parent {parent}", flush=True)
    if parent:
        _watch_parent(parent)
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")
