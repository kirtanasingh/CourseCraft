"""
Asynchronous Question Paper + Audit ZIP Export Job Service.

Builds both DOCX documents and the ZIP archive purely in memory (BytesIO),
with short ASCII-safe filenames (<= 60 chars) so Windows MAX_PATH and nested
temp folder errors can never occur.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.database import SessionLocal
from app.core.paths import JOB_STATE_DIR
from app.models.course import Course
from app.models.question_paper import QuestionPaper
from app.services.export_service import build_paper_and_audit_zip_bytes
from app.services.paper_audit_builder import (
    build_live_audit_for_paper,
    build_paper_payload_from_db,
    get_studio_bundle_filenames,
)

logger = logging.getLogger(__name__)


@dataclass
class PaperBundleJobInfo:
    job_id: str
    paper_id: str
    course_id: str
    user_id: str
    status: str  # "queued", "building", "complete", "failed"
    progress: int
    message: str
    zip_filename: str = ""
    paper_filename: str = ""
    audit_filename: str = ""
    findings_count: int = 0
    audit_findings: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_BUNDLE_JOBS: Dict[str, PaperBundleJobInfo] = {}
_BUNDLE_ZIP_BYTES: Dict[str, bytes] = {}
_BUNDLE_JOBS_LOCK = threading.Lock()


def _job_file_path(job_id: str) -> Path:
    safe_id = "".join(c for c in job_id if c.isalnum() or c in ("-", "_"))
    return JOB_STATE_DIR / f"qp_bundle_{safe_id}.json"


def _persist_job(job: PaperBundleJobInfo) -> None:
    try:
        JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
        target = _job_file_path(job.job_id)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(job.to_dict(), default=str), encoding="utf-8")
        os.replace(tmp, target)
    except Exception as exc:
        logger.debug("Could not persist paper bundle job %s to disk: %s", job.job_id, exc)


def get_paper_bundle_job(job_id: str) -> Optional[PaperBundleJobInfo]:
    with _BUNDLE_JOBS_LOCK:
        job = _BUNDLE_JOBS.get(job_id)
        if job is not None:
            return job
    path = _job_file_path(job_id)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data.pop("zip_path", None)
            job = PaperBundleJobInfo(**data)
            with _BUNDLE_JOBS_LOCK:
                _BUNDLE_JOBS[job_id] = job
            return job
        except Exception:
            return None
    return None


def get_paper_bundle_zip_bytes(job_id: str) -> Optional[bytes]:
    with _BUNDLE_JOBS_LOCK:
        return _BUNDLE_ZIP_BYTES.get(job_id)


def _run_bundle_worker(job_id: str) -> None:
    job = get_paper_bundle_job(job_id)
    if not job:
        return

    db = SessionLocal()
    try:
        with _BUNDLE_JOBS_LOCK:
            job.status = "building"
            job.progress = 20
            job.message = "Reading current paper and computing live audit findings..."
            _persist_job(job)

        paper = db.query(QuestionPaper).filter(QuestionPaper.id == uuid.UUID(job.paper_id)).first()
        course = db.query(Course).filter(Course.id == uuid.UUID(job.course_id)).first()
        if not paper or not course:
            raise ValueError("Question paper or course not found.")
        if not (paper.questions or []):
            raise ValueError("Question paper has no saved questions yet.")

        filenames = get_studio_bundle_filenames(course, paper)
        paper_payload = build_paper_payload_from_db(db, course, paper)
        audit_payload = build_live_audit_for_paper(db, paper, course)

        with _BUNDLE_JOBS_LOCK:
            job.progress = 55
            job.message = "Generating Question Paper and live Audit in memory..."
            job.paper_filename = filenames["paper_filename"]
            job.audit_filename = filenames["audit_filename"]
            job.zip_filename = filenames["zip_filename"]
            _persist_job(job)

        zip_bytes = build_paper_and_audit_zip_bytes(
            paper_payload=paper_payload,
            audit_payload=audit_payload,
            paper_filename=filenames["paper_filename"],
            audit_filename=filenames["audit_filename"],
        )

        findings = audit_payload.get("audit_findings") or []
        warnings_count = sum(1 for f in findings if str(f.get("severity") or "").lower() == "warning")

        with _BUNDLE_JOBS_LOCK:
            _BUNDLE_ZIP_BYTES[job_id] = zip_bytes
            job.status = "complete"
            job.progress = 100
            job.audit_findings = findings
            job.findings_count = warnings_count
            job.completed_at = datetime.now(timezone.utc).isoformat()
            job.message = f"Ready: {filenames['paper_filename']} + {filenames['audit_filename']}"
            _persist_job(job)

    except Exception as exc:
        logger.exception("Paper+Audit bundle job %s failed", job_id)
        with _BUNDLE_JOBS_LOCK:
            job.status = "failed"
            job.error = str(exc)
            job.message = f"Bundle export failed: {exc}"
            job.completed_at = datetime.now(timezone.utc).isoformat()
            _persist_job(job)
    finally:
        db.close()


def start_paper_audit_bundle_job(
    paper_id: str,
    course_id: str,
    user_id: str,
) -> PaperBundleJobInfo:
    job_id = uuid.uuid4().hex[:16]
    job = PaperBundleJobInfo(
        job_id=job_id,
        paper_id=paper_id,
        course_id=course_id,
        user_id=user_id,
        status="queued",
        progress=5,
        message="Queued Paper + Audit bundle generation...",
    )
    with _BUNDLE_JOBS_LOCK:
        _BUNDLE_JOBS[job_id] = job
        _persist_job(job)

    thread = threading.Thread(
        target=_run_bundle_worker,
        args=(job_id,),
        daemon=True,
        name=f"qp-bundle-{job_id}",
    )
    thread.start()
    return job
