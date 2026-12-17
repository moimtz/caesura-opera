# analysis/

The heavy part: score structure and text (OCR, also bilingual scores), optical music recognition, chroma
alignment with the recording, voice separation and transcription for the lyrics, boundary snapping and optional
translation. It runs as its own process, with its own `.venv`, and is called by the engine through
`shared/contracts/analysis_tasks.md`.

```
analysis/
├── caesura_analysis/
│   ├── audio.py         ffprobe and chunked decoding through ffmpeg (no window)
│   ├── evaluation/      references (operas cut by hand), metrics of the cuts, structure vs reference
│   ├── score/           reading a scanned full score: pages (staves), OCR (Tesseract), table of contents, cast,
│   │                    title → score_structure
│   ├── service/         HTTP + one job at a time + CPU/GPU choice
│   └── tasks/           the task registry; one sub-package per task:
│                        score_structure, score_text, omr, chroma_align, lyrics_align, boundary_snap, translate
└── tests/               pytest
```

Each task is registered by name with a `run(inputs) -> outputs` function, so a model (for example the
transcriber or the translator) can be swapped without touching the engine or the app.

## Setup and tests (PowerShell)

It needs a Python that PyTorch supports (3.12). Without installing a second Python on the PC, [uv](https://docs.astral.sh/uv/)
keeps a private one for this environment only (`winget install astral-sh.uv`, once):

```powershell
cd analysis
uv venv --python 3.12 --seed .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

## Reading a score

Tesseract OCR is needed (with the Italian and German languages); it is found on the PATH, in `CAESURA_TESSERACT`
or in `C:\\Program Files\\Tesseract-OCR`.

```powershell
.\.venv\Scripts\python.exe -m caesura_analysis structure ..\tests\don_giovanni.pdf
.\.venv\Scripts\python.exe -m caesura_analysis structure ..\tests\don_giovanni.pdf --reference ..\data\reference\don_giovanni.json
```

```powershell
# how the app reads some pages, what its rules correct in the whole score, and where a section may begin and why (an HTML page)
.\.venv\Scripts\python.exe -m caesura_analysis map ..\tests\don_giovanni.pdf --whole --pages 23-26,52
```

## Measuring against operas cut by hand

```powershell
# a reference: the tracks of a work, in track order, and the true cuts between them (data/ is not in git)
.\.venv\Scripts\python.exe -m caesura_analysis reference "<library>\MOZART, Wolfgang Amadeus\Operas\Don Giovanni"
# how far a list of proposed cuts (seconds, JSON) is from it
.\.venv\Scripts\python.exe -m caesura_analysis evaluate ..\data\reference\don_giovanni.json cuts.json
```

The metrics: for every true cut, the distance to the nearest proposed cut (median, 95th percentile, share within
1 s and 3 s); and precision, recall and F at 0.5 s and 3 s (one proposed cut matches one true cut at most).

Each task adds its packages to `requirements.txt` in the phase that brings it.
