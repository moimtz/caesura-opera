"""caesura-opera analysis service: the heavy part (OCR, OMR, chroma alignment, voice separation, transcription).

It runs as its own process with its own `.venv` (a Python that PyTorch supports) and is called by the engine
through the contract in `shared/contracts/analysis_tasks.md`. Each analysis is a task registered in
`caesura_analysis.tasks`, so a model can be swapped without touching the engine or the app.
"""

from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"

#: Repository root (analysis/caesura_analysis/__init__.py -> two folders up).
REPO_ROOT = Path(__file__).resolve().parents[2]
SHARED_DIR = REPO_ROOT / "shared"
CONTRACTS_DIR = SHARED_DIR / "contracts"
DATA_DIR = SHARED_DIR / "data"
