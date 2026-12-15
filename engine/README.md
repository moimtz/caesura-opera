# engine/

The light part: the work project, naming, the LRC writer, export and (from phase 4) the local API the app
calls. It needs no heavy packages and runs on any Python 3.12+.

```
engine/
├── caesura_engine/
│   ├── __init__.py      version and the paths to shared/contracts and shared/data
│   ├── cli.py           python -m caesura_engine <command>   (version, genres)
│   ├── project/         the work project (project.json), with source and confidence of every value
│   ├── naming/          section + conventions → file name and suggested ID3 tags
│   ├── lyrics/          lrc.py: phrases → blocks → LRC text (shared/contracts/lrc.md)
│   ├── export/          cut with ffmpeg, write tags, build the folder tree
│   └── genres/          the genre list (shared/data/genres.json); one module per genre
└── tests/               pytest: skeleton, contracts (schema + cases), LRC
```

## Setup and tests (Git Bash)

```bash
cd engine
python -m venv .venv
source .venv/Scripts/activate
pip install -e ".[dev]"
python -m pytest -q
python -m caesura_engine genres
```

A `.venv` is never copied or moved (it keeps absolute paths): create it again from `pyproject.toml`.
