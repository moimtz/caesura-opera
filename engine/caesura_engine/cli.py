"""Command line of the engine: `python -m caesura_engine <command>`.

Commands are added phase by phase (naming, lrc, export, serve). For now: `version` and `genres`.
"""

from __future__ import annotations

import argparse
import sys

from caesura_engine import __version__
from caesura_engine.genres import load_genres


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caesura_engine", description="caesura-opera engine")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("version", help="print the engine version")
    sub.add_parser("genres", help="list the genres and whether each one is active")
    args = parser.parse_args(argv)

    if args.command == "version":
        print(__version__)
    elif args.command == "genres":
        for g in load_genres():
            print(f"{g.id:<10} {'active' if g.active else 'planned'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
