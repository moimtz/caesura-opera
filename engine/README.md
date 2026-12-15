# engine/

The light part: the work project, naming, the LRC writer, export and (from phase 4) the local API the app
calls. It needs no heavy packages and runs on any Python 3.12+.

```
engine/
├── caesura_engine/
│   ├── __init__.py      version and the paths to shared/contracts and shared/data
│   ├── cli.py           python -m caesura_engine <command>: new, labels, tags, names, export, person, genres
│   ├── audio.py         ffmpeg/ffprobe, file hashes, the work timeline (a section may cross two files)
│   ├── views.py         energy overview and image tiles (log-frequency spectrogram, waveform), cached
│   ├── api/             the local HTTP API for the app (FastAPI; jobs with progress and cancel)
│   ├── project/         the work project: create, load, save (validated, with revision); Audacity labels;
│   │                    edits of cuts and fields (split, merge, move a cut, numbers, acts, cast)
│   ├── naming/          section + conventions → title, file name, library path, tags, tracks;
│   │                    people in the SURNAME, Name form and the authority list read from the library
│   ├── lyrics/          lrc.py: phrases → blocks → LRC text (shared/contracts/lrc.md)
│   ├── export/          plan (the preview tree) and writer: ffmpeg cut, tags (mutagen), cover, .lrc
│   └── genres/          the genre list (shared/data/genres.json); one module per genre
└── tests/               pytest: skeleton, contracts, LRC, naming, export (synthetic audio made by ffmpeg)
```

## Setup and tests (Git Bash)

```bash
cd engine
python -m venv .venv
source .venv/Scripts/activate
pip install -e ".[dev]"
python -m pytest -q
python -m caesura_engine genres
python -m caesura_engine names ../shared/contracts/project_example.json
python -m caesura_engine person "Herbert von Karajan" --library "<library root>"
```

ffmpeg and ffprobe must be on the `PATH` (or in the folder named by `CAESURA_FFMPEG_DIR`).

A `.venv` is never copied or moved (it keeps absolute paths): create it again from `pyproject.toml`.
