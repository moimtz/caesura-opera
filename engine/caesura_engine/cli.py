"""Command line of the engine: `python -m caesura_engine <command>`.

The sectioner from the console:
    new      create a work project from its audio files (and score, cover, title, composer)
    labels   take the cuts and titles from an Audacity label file
    names    show the track, title and library path of every section
    export   cut, tag and write the files (with --dry-run: only show what would be written)
    serve    run the local API used by the app
Also: version, genres, person (a person's name in the library form).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from caesura_engine import __version__
from caesura_engine.genres import load_genres


def _project_arg(path: Path) -> Path:
    """A project folder, or its project.json."""
    return path.parent if path.name == "project.json" else path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caesura_engine", description="caesura-opera engine")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("version", help="print the engine version")
    sub.add_parser("genres", help="list the genres and whether each one is active")
    serve = sub.add_parser("serve", help="run the local API for the app (127.0.0.1)")
    serve.add_argument("--port", type=int, default=8780)
    serve.add_argument("--parent", type=int, help="stop when this process (the app) ends")

    new = sub.add_parser("new", help="create a work project (<name>.caesura folder) from its audio files")
    new.add_argument("folder", type=Path)
    new.add_argument("audio", type=Path, nargs="+", help="the work's audio files, in playing order")
    new.add_argument("--score", type=Path)
    new.add_argument("--cover", type=Path)
    new.add_argument("--title")
    new.add_argument("--composer", help="SURNAME, Name (as in the library)")
    new.add_argument("--language", default="it")
    new.add_argument("--genre", default="opera")

    labels = sub.add_parser("labels", help="take the cuts and titles from an Audacity label file")
    labels.add_argument("project", type=Path)
    labels.add_argument("labels", type=Path)

    names = sub.add_parser("names", help="print the track, title and library path of every section")
    names.add_argument("project", type=Path, help="a project folder or a project.json")

    tags = sub.add_parser("tags", help="set the work's tags (album is suggested when left out)")
    tags.add_argument("project", type=Path)
    for key in ("artist", "orchestra", "composer", "album", "title"):
        tags.add_argument(f"--{key}")

    export = sub.add_parser("export", help="cut, tag and write the section files")
    export.add_argument("project", type=Path)
    export.add_argument("destination", type=Path, help="library root")
    export.add_argument("--format", choices=["mp3", "flac"])
    export.add_argument("--bitrate", type=int, choices=[192, 256, 320])
    export.add_argument("--if-exists", choices=["overwrite", "skip"], help="what to do with files that already exist")
    export.add_argument("--no-cover", action="store_true")
    export.add_argument("--dry-run", action="store_true", help="only show what would be written")

    person = sub.add_parser("person", help="print a person's name in the library form (SURNAME, Name)")
    person.add_argument("name")
    person.add_argument("--library", type=Path, help="library root: use its people as the authority list")
    args = parser.parse_args(argv)

    if args.command == "version":
        print(__version__)
    elif args.command == "genres":
        for g in load_genres():
            print(f"{g.id:<10} {'active' if g.active else 'planned'}")
    elif args.command == "serve":
        from caesura_engine.api import serve as run_server

        print(f"caesura-opera engine on http://127.0.0.1:{args.port} (Ctrl+C to stop)", flush=True)
        run_server(args.port, args.parent)
    elif args.command == "new":
        from caesura_engine.project import create

        p = create(args.folder, args.audio, genre=args.genre, language=args.language, score=args.score,
                   cover=args.cover, title=args.title, composer=args.composer)
        total = sum(f["duration"] for f in p["inputs"]["audio"])
        print(f"created {args.folder} ({len(args.audio)} audio files, {total / 60:.1f} min)")
    elif args.command == "labels":
        from caesura_engine.audio import total_duration
        from caesura_engine.project import acts_from_labels, load, read_labels, save

        folder = _project_arg(args.project)
        p = load(folder)
        p["acts"] = acts_from_labels(read_labels(args.labels), total_duration(p["inputs"]["audio"]))
        save(folder, p, expected_revision=p["revision"])
        count = sum(len(n["sections"]) for a in p["acts"] for n in a["numbers"])
        print(f"{count} sections in {len(p['acts'])} acts")
    elif args.command == "names":
        from caesura_engine.naming import name_sections
        from caesura_engine.project import load

        path = args.project
        project = json.loads(path.read_text(encoding="utf-8")) if path.suffix == ".json" else load(path)
        for n in name_sections(project):
            print(f"{n['track']:>3}  {n['title']}\n     {n['path']}")
            for w in n["warnings"]:
                print(f"     ! {w}")
    elif args.command == "tags":
        from caesura_engine.export import suggested_tags
        from caesura_engine.project import load, save, value

        folder = _project_arg(args.project)
        p = load(folder)
        for key in ("artist", "orchestra", "composer", "album"):
            if getattr(args, key):
                p.setdefault("tags", {})[key] = value(getattr(args, key), "manual", 1)
        if args.composer:
            p["work"]["composer"] = value(args.composer, "manual", 1)
        if args.title:
            p["work"]["title"] = value(args.title, "manual", 1)
        p = save(folder, p, expected_revision=p["revision"])
        for key, v in suggested_tags(p).items():
            print(f"{key:<9} {v}")
    elif args.command == "export":
        from caesura_engine.export import make_plan, run
        from caesura_engine.project import load

        folder = _project_arg(args.project)
        p = load(folder)
        overrides = {k: v for k, v in {"format": args.format, "mp3_bitrate": args.bitrate,
                                       "if_exists": args.if_exists}.items() if v}
        if args.no_cover:
            overrides["cover"] = False
        plan = make_plan(p, args.destination, overrides)
        for w in plan.warnings:
            print(f"! {w}")
        for k, v in plan.tags.items():
            print(f"{k:<9} {v}")
        for i in plan.items:
            print(f"{i.track:>3}  [{i.action:<9}] {i.path}")
            for w in i.warnings:
                print(f"     ! {w}")
        if args.dry_run:
            return 0
        if any(i.action == "ask" for i in plan.items):
            print("Some files already exist: run again with --if-exists overwrite or --if-exists skip.")
            return 2
        done = run(p, plan, progress=lambda k, n, t: print(f"  {k}/{n} {t}", flush=True))
        print(f"{len(done)} files written")
    elif args.command == "person":
        from caesura_engine.naming import scan_library, to_authority

        authority = scan_library(args.library) if args.library else []
        print(to_authority(args.name, authority))
    return 0


if __name__ == "__main__":
    sys.exit(main())
