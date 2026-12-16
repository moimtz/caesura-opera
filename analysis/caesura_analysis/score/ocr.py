"""Tesseract OCR with word boxes (TSV), cached. The tesseract program is found on the PATH, in CAESURA_TESSERACT,
or in its usual Windows folder."""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from caesura_analysis.score.pages import cache_dir, file_key, render

_NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def tesseract() -> str:
    for candidate in (os.environ.get("CAESURA_TESSERACT"), shutil.which("tesseract"),
                      r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        if candidate and Path(candidate).exists():
            return candidate
    raise RuntimeError("Tesseract OCR not found: install it or set CAESURA_TESSERACT")


@dataclass
class Word:
    text: str
    conf: float
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def cx(self) -> float:
        return self.left + self.width / 2

    @property
    def cy(self) -> float:
        return self.top + self.height / 2


def words(pdf: str, page: int, langs: str = "ita+deu", dpi: int = 300, psm: int = 3) -> list[Word]:
    """The words of a page with their boxes (pixels at `dpi`)."""
    out = cache_dir() / file_key(pdf) / f"p{page:04d}-{dpi}-{langs}-{psm}.json"
    if out.exists():
        return [Word(**w) for w in json.loads(out.read_text(encoding="utf-8"))]
    image = render(pdf, page, dpi)
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}  # one thread each: pages are read in parallel instead
    result = subprocess.run([tesseract(), str(image), "stdout", "-l", langs, "--psm", str(psm), "tsv"],
                            capture_output=True, check=True, env=env, **_NO_WINDOW)
    found = []
    for row in csv.DictReader(io.StringIO(result.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") == "5" and text:
            found.append(Word(text, float(row["conf"]), int(row["left"]), int(row["top"]), int(row["width"]),
                              int(row["height"])))
    out.write_text(json.dumps([asdict(w) for w in found], ensure_ascii=False), encoding="utf-8")
    return found


def words_many(pdf: str, pages: list[int], langs: str = "ita+deu", dpi: int = 300, psm: int = 3,
               workers: int | None = None, progress=None) -> dict[int, list[Word]]:
    """The words of many pages, read in parallel (several tesseract processes)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    out: dict[int, list[Word]] = {}
    with ThreadPoolExecutor(workers) as pool:
        jobs = {pool.submit(words, pdf, p, langs, dpi, psm): p for p in pages}
        for k, job in enumerate(as_completed(jobs), 1):
            out[jobs[job]] = job.result()
            if progress:
                progress(k, len(jobs))
    return out
