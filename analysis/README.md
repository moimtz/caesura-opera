# analysis/

The heavy part: score structure and text (OCR, also bilingual scores), optical music recognition, chroma
alignment with the recording, voice separation and transcription for the lyrics, boundary snapping and optional
translation. It runs as its own process, with its own `.venv`, and is called by the engine through
`shared/contracts/analysis_tasks.md`.

```
analysis/
├── caesura_analysis/
│   ├── service/         HTTP + one job at a time + CPU/GPU choice
│   └── tasks/           the task registry; one sub-package per task:
│                        score_structure, score_text, omr, chroma_align, lyrics_align, boundary_snap, translate
└── tests/               pytest
```

Each task is registered by name with a `run(inputs) -> outputs` function, so a model (for example the
transcriber or the translator) can be swapped without touching the engine or the app.

## Setup and tests (Git Bash)

It needs a Python that PyTorch supports (3.12 or 3.13):

```bash
cd analysis
py -3.12 -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt
python -m pytest -q
```

Each task adds its packages to `requirements.txt` in the phase that brings it.
