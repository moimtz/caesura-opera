"""The engine's local HTTP API (shared/contracts/api.md), used by the app. Listens only on 127.0.0.1."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from caesura_engine import __version__
from caesura_engine.api.jobs import Jobs
from caesura_engine.audio import ToolMissing, tool, total_duration
from caesura_engine.export import ExportError, make_plan, run, suggested_tags
from caesura_engine.export.writer import _lrc_text
from caesura_engine.naming import name_sections, scan_library, to_authority
from caesura_engine.naming.people import proposal
from caesura_engine.project import (
    EditError, InvalidProject, RevisionConflict, acts_from_labels, apply, create, load, read_labels, save,
)
from caesura_engine.views import ZOOMS, overview, tile

DEFAULT_PORT = 8780


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"error": code, "message": message})


def create_app() -> FastAPI:
    app = FastAPI(title="caesura-opera engine", version=__version__)
    projects: dict[str, Path] = {}
    jobs = Jobs()
    people_cache: dict[str, list[str]] = {}

    @app.exception_handler(HTTPException)
    async def http_error(_, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"error": "error", "message": str(exc.detail)}
        return JSONResponse(detail, status_code=exc.status_code)

    def register(folder: Path) -> str:
        pid = hashlib.sha1(str(folder.resolve()).lower().encode()).hexdigest()[:12]
        projects[pid] = folder.resolve()
        return pid

    def folder_of(pid: str) -> Path:
        if pid not in projects:
            raise _error(404, "unknown_project", "open the project first")
        return projects[pid]

    def read(pid: str) -> dict[str, Any]:
        try:
            return load(folder_of(pid))
        except InvalidProject as e:
            raise _error(400, "invalid_project", str(e)) from e

    def write(pid: str, project: dict[str, Any], revision: int | None) -> dict[str, Any]:
        try:
            return save(folder_of(pid), project, expected_revision=revision)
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
        return {"version": __version__, "ffmpeg": ffmpeg, "analysis": {"reachable": False, "tasks": []}}

    # ------------------------------------------------------------------ projects
    @app.post("/projects", status_code=201)
    def new_project(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        folder = Path(body["folder"])
        try:
            p = create(folder, [Path(a) for a in body["audio"]], genre=body.get("genre", "opera"),
                       language=body.get("language", "it"),
                       score=Path(body["score"]) if body.get("score") else None,
                       cover=Path(body["cover"]) if body.get("cover") else None,
                       title=body.get("title"), composer=body.get("composer"))
        except FileExistsError as e:
            raise _error(400, "project_exists", str(e)) from e
        except (FileNotFoundError, OSError) as e:
            raise _error(400, "bad_input", str(e)) from e
        return {"id": register(folder), "project": p}

    @app.post("/projects/open")
    def open_project(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        folder = Path(body["folder"])
        if not (folder / "project.json").exists():
            raise _error(404, "no_project", f"no project.json in {folder}")
        pid = register(folder)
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
        try:
            changed = apply(project, body)
        except (EditError, KeyError) as e:
            raise _error(400, "bad_edit", str(e)) from e
        return write(pid, changed, project["revision"])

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
        return overview(project["inputs"]["audio"], folder_of(pid) / "cache")

    @app.get("/projects/{pid}/audio/tiles/{layer}/{zoom}/{index}.png")
    def audio_tile(pid: str, layer: str, zoom: int, index: int) -> Response:
        project = read(pid)
        if zoom not in ZOOMS:
            raise _error(400, "bad_zoom", f"zoom must be one of {ZOOMS}")
        try:
            data = tile(project["inputs"]["audio"], folder_of(pid) / "cache", layer, zoom, index)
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
        authority: list[str] = []
        if library:
            if library not in people_cache:
                people_cache[library] = scan_library(Path(library))
            authority = people_cache[library]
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
        job = jobs.start("export", lambda j: run(project, plan, decisions, progress=j.report))
        return JSONResponse({"job": job.id}, status_code=202)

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


def serve(port: int = DEFAULT_PORT, parent: int | None = None) -> None:
    import uvicorn

    if parent:
        _watch_parent(parent)
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")
