"""Stable filesystem locations for the backend.

All paths are rooted from this module rather than the process working
directory, so the API and command-line scripts behave the same from the
repository root, an IDE, or a deployment process.
"""

from __future__ import annotations

import os
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parent
DATA_ROOT = Path(os.environ.get("SPILL_DATA_ROOT", BACKEND_ROOT / "data")).expanduser().resolve()
SCENE_ROOT = DATA_ROOT / "scenes"
METOCEAN_ROOT = DATA_ROOT / "metocean"
INCIDENT_ROOT = Path(os.environ.get("INCIDENT_STORAGE_ROOT", DATA_ROOT / "incidents")).expanduser().resolve()
