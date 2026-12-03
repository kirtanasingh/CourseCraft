"""
Detailed Syllabus Studio Background Job Service (mirrors question_generation_job_service.py).

- Enqueues generation immediately (<100ms HTTP return) so long work never blocks a single HTTP call.
- Worker thread runs the Detailed Syllabus agents, verifies books/links, persists a versioned
  `DetailedSyllabus` draft record tied to the course, and saves progress snapshots under
  `runtime_data/job_state/ds_gen_<job_id>.json`.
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
from app.models.detailed_syllabus import DetailedSyllabus
from app.services.analytics_service import log_activity_event
from app.services.detailed_syllabus_agents import run_detailed_syllabus_agents

logger = logging.getLogger(__name__)


@dataclass
class DetailedSyllabusJobInfo:
    job_id: str
    user_id: str
    course_id: Optional[str]
    course_code: str
    course_title: str
    status: str  # queued | generating | complete | failed
    progress: int  # 0..100
    current_message: str
    syllabus_id: Optional[str] = None
    version: Optional[int] = None
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_DS_JOBS: Dict[str, DetailedSyllabusJobInfo] = {}
_DS_JOBS_LOCK = threading.Lock()


def _job_file_path(job_id: str) -> Path:
    safe_id = "".join(c for c in job_id if c.isalnum() or c in ("-", "_"))
    return JOB_STATE_DIR / f"ds_gen_{safe_id}.json"


def _persist_job(job: DetailedSyllabusJobInfo) -> None:
    try:
        JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
        target = _job_file_path(job.job_id)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(job.to_dict(), default=str), encoding="utf-8")
        os.replace(tmp, target)
    except Exception as exc:
        logger.debug("Could not persist Detailed Syllabus job %s: %s", job.job_id, exc)


def get_detailed_syllabus_job(job_id: str) -> Optional[DetailedSyllabusJobInfo]:
    with _DS_JOBS_LOCK:
        job = _DS_JOBS.get(job_id)
        if job is not None:
            return job
    path = _job_file_path(job_id)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            job = DetailedSyllabusJobInfo(**data)
            if job.status in ("queued", "generating"):
                job.status = "failed"
                job.error = "Backend restarted during generation. Please retry."
                job.current_message = job.error
            return job
        except Exception as exc:
            logger.debug("Could not read Detailed Syllabus job %s: %s", job_id, exc)
    return None


def start_detailed_syllabus_job(
    *,
    user_id: uuid.UUID,
    course_id: Optional[uuid.UUID],
    confirmed_structure_facts: Dict[str, Any],
    modules: List[Dict[str, Any]],
    program: Optional[str] = None,
    prerequisites_input: str = "",
    prerequisite_for_input: str = "",
    ksa_mapping: str = "",
    textbooks: Optional[List[str]] = None,
    reference_books: Optional[List[str]] = None,
    online_references: Optional[List[Dict[str, str]]] = None,
    practicals: Optional[List[Dict[str, Any]]] = None,
    allow_llm: bool = True,
    allow_network: bool = True,
) -> DetailedSyllabusJobInfo:
    """Enqueue async Detailed Syllabus generation and return job info immediately."""
    job_id = str(uuid.uuid4())
    cf_course = confirmed_structure_facts.get("course") or {}
    c_code = str(cf_course.get("code") or "").strip()
    c_title = str(cf_course.get("title") or "Untitled Course").strip()

    job = DetailedSyllabusJobInfo(
        job_id=job_id,
        user_id=str(user_id),
        course_id=str(course_id) if course_id else None,
        course_code=c_code,
        course_title=c_title,
        status="queued",
        progress=0,
        current_message="Queued for Detailed Syllabus generation...",
    )
    with _DS_JOBS_LOCK:
        _DS_JOBS[job_id] = job
    _persist_job(job)

    def _update(pct: int, msg: str) -> None:
        with _DS_JOBS_LOCK:
            job.status = "generating"
            job.progress = pct
            job.current_message = msg
        _persist_job(job)

    def _worker() -> None:
        db = SessionLocal()
        try:
            _update(5, "Starting Detailed Syllabus Studio agents...")
            content = run_detailed_syllabus_agents(
                confirmed_structure_facts=confirmed_structure_facts,
                modules=modules,
                program=program,
                prerequisites_input=prerequisites_input,
                prerequisite_for_input=prerequisite_for_input,
                ksa_mapping=ksa_mapping,
                textbooks=textbooks,
                reference_books=reference_books,
                online_references=online_references,
                practicals=practicals,
                allow_llm=allow_llm,
                allow_network=allow_network,
                progress_cb=_update,
            )

            # Determine next version for this course (or code)
            q = db.query(DetailedSyllabus).filter(DetailedSyllabus.user_id == user_id)
            if course_id:
                q = q.filter(DetailedSyllabus.course_id == course_id)
            elif c_code:
                q = q.filter(DetailedSyllabus.course_code == c_code)
            latest = q.order_by(DetailedSyllabus.version.desc()).first()
            next_version = (latest.version + 1) if latest else 1

            record = DetailedSyllabus(
                user_id=user_id,
                course_id=course_id,
                parent_version_id=latest.id if latest else None,
                title=f"{c_code} — {c_title}".strip(" —"),
                course_code=c_code or None,
                version=next_version,
                status="Draft",
                source_type="generated",
                content=content,
            )
            db.add(record)

            # Persist confirmed structure facts onto linked Course if provided
            if course_id:
                course_obj = db.get(Course, course_id)
                if course_obj and course_obj.user_id == user_id:
                    snap = dict(course_obj.context_snapshot or {})
                    snap["confirmed_structure_facts"] = confirmed_structure_facts
                    course_obj.context_snapshot = snap

            db.commit()
            db.refresh(record)

            try:
                log_activity_event(
                    db=db,
                    user_id=user_id,
                    event_type="detailed_syllabus_generated",
                    course_id=course_id,
                    metadata={"description": f"Generated Detailed Syllabus v{record.version} for {record.title}"},
                )
            except Exception:
                pass

            with _DS_JOBS_LOCK:
                job.status = "complete"
                job.progress = 100
                job.current_message = f"Detailed Syllabus v{record.version} ready for review."
                job.syllabus_id = str(record.id)
                job.version = record.version
                job.completed_at = datetime.now(timezone.utc).isoformat()
            _persist_job(job)
        except Exception as exc:
            logger.exception("Detailed Syllabus generation job %s failed: %s", job_id, exc)
            db.rollback()
            with _DS_JOBS_LOCK:
                job.status = "failed"
                job.error = f"{type(exc).__name__}: {exc}"
                job.current_message = job.error
                job.completed_at = datetime.now(timezone.utc).isoformat()
            _persist_job(job)
        finally:
            db.close()

    t = threading.Thread(target=_worker, daemon=True, name=f"ds-gen-{job_id[:8]}")
    t.start()
    return job
