"""
Centralized runtime data paths kept OUTSIDE the watched `backend/` source tree
so `uvicorn --reload` never restarts when uploads, generated DOCX/ZIP files,
OCR extraction caches, verification caches, catalogues, or logs are written.

Legacy directories inside `backend/storage/` and `backend/uploads/` are still
checked as read-only fallbacks so previously generated courses and reference
materials continue to work without manual migration.
"""

from __future__ import annotations

import os
from pathlib import Path

# backend/app/core/paths.py -> parents[2] == backend/, parents[3] == CourseCraft/
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent

DATA_ROOT = Path(
    os.getenv("COURSECRAFT_DATA_DIR", str(PROJECT_ROOT / "runtime_data"))
).resolve()

UPLOADS_DIR = DATA_ROOT / "uploads"
EXPORTS_DIR = DATA_ROOT / "exports"
EXTRACTION_CACHE_DIR = Path(
    os.getenv("EXTRACTION_CACHE_DIR", str(DATA_ROOT / "extraction_cache"))
).resolve()
VERIFICATION_CACHE_DIR = DATA_ROOT / "verification_cache"
SEARCH_CACHE_DIR = DATA_ROOT / "search_cache"
OCR_CACHE_DIR = DATA_ROOT / "ocr_cache"
REFERENCE_MATERIALS_DIR = DATA_ROOT / "reference_materials"
PROGRAM_CATALOGUES_DIR = DATA_ROOT / "program_catalogues"
STRUCTURE_CACHE_DIR = DATA_ROOT / "structure_cache"
JOB_STATE_DIR = DATA_ROOT / "job_state"
LOGS_DIR = DATA_ROOT / "logs"

# Read-only legacy fallbacks (files written before the runtime_data split)
LEGACY_STORAGE_DIR = BACKEND_DIR / "storage"
LEGACY_UPLOADS_DIR = BACKEND_DIR / "uploads"
LEGACY_CATALOGUES_DIR = LEGACY_STORAGE_DIR / "program_catalogues"


def ensure_runtime_dirs() -> None:
    for d in (
        UPLOADS_DIR,
        EXPORTS_DIR,
        EXTRACTION_CACHE_DIR,
        VERIFICATION_CACHE_DIR,
        SEARCH_CACHE_DIR,
        OCR_CACHE_DIR,
        REFERENCE_MATERIALS_DIR,
        PROGRAM_CATALOGUES_DIR,
        STRUCTURE_CACHE_DIR,
        JOB_STATE_DIR,
        LOGS_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)


ensure_runtime_dirs()
