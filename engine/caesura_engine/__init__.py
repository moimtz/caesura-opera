"""caesura-opera engine: the light part (work project, naming, LRC, export, local API).

Everything heavy (OCR, OMR, alignment, separation, transcription) lives in the separate `analysis` service.
The two parts meet only through `shared/contracts/` and `shared/data/`.
"""

from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"

#: Repository root (engine/caesura_engine/__init__.py -> two folders up).
REPO_ROOT = Path(__file__).resolve().parents[2]

#: Contracts and data shared by every part.
SHARED_DIR = REPO_ROOT / "shared"
CONTRACTS_DIR = SHARED_DIR / "contracts"
DATA_DIR = SHARED_DIR / "data"
