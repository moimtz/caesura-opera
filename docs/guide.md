# Guide

Install from scratch and use, step by step. (v0.1.0: only the skeleton runs; this guide grows with each phase.)

## What you need

- Windows 11 and Git Bash.
- Python 3.12 or newer for the engine, and a Python that PyTorch supports (3.12 or 3.13) for the analysis.
- ffmpeg and ffprobe on the `PATH` (from phase 4, for export).
- Flutter (stable) to build the app.

## Install

```bash
git clone <repository URL> caesura-opera
cd caesura-opera

cd engine && python -m venv .venv && source .venv/Scripts/activate && pip install -e ".[dev]" && deactivate
cd ../analysis && py -3.12 -m venv .venv && source .venv/Scripts/activate && pip install -r requirements.txt && deactivate
cd ../app && flutter pub get
```

## Use

```bash
cd app && flutter run -d windows
```

The app opens on the genre selector. Only **Opera** is active for now; it opens the opera screen with its three
panes (tree of divisions / audio and lyrics / score text).
