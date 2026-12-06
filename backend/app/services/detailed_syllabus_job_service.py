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
from app.services.detailed_syllabus_agents import (
    DetailedSyllabusCancelledError,
    run_detailed_syllabus_agents,
    verify_resources,
)

logger = logging.getLogger(__name__)


@dataclass
class DetailedSyllabusJobInfo:
    job_id: str
    user_id: str
    course_id: Optional[str]
    course_code: str
    course_title: str
    status: str  # queued | generating | complete | failed | cancelled
    progress: int  # 0..100
    current_message: str
    syllabus_id: Optional[str] = None
    version: Optional[int] = None
    error: Optional[str] = None
    sections_ready: List[str] = field(default_factory=list)
    partial_content: Dict[str, Any] = field(default_factory=dict)
    stage_timings: Dict[str, float] = field(default_factory=dict)
    verification_pending: bool = False
    cancelled: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_DS_JOBS: Dict[str, DetailedSyllabusJobInfo] = {}
_DS_CANCEL_FLAGS: Dict[str, threading.Event] = {}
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


def cancel_detailed_syllabus_job(job_id: str) -> Optional[DetailedSyllabusJobInfo]:
    """Signals cancellation to an active Detailed Syllabus generation job cleanly."""
    with _DS_JOBS_LOCK:
        evt = _DS_CANCEL_FLAGS.get(job_id)
        if evt:
            evt.set()
        job = _DS_JOBS.get(job_id)
        if job and job.status in ("queued", "generating"):
            job.status = "cancelled"
            job.cancelled = True
            job.current_message = "Generation cancelled by user."
            job.completed_at = datetime.now(timezone.utc).isoformat()
            _persist_job(job)
        return job


def _backfill_pending_resources(
    *,
    record_id: uuid.UUID,
    pending: Dict[str, Any],
    course_name: str,
    modules: List[Dict[str, Any]],
) -> None:
    """Completes remaining book/URL verifications in background after a 25s cap and updates DB record."""
    try:
        rem = verify_resources(
            pending.get("textbooks") or [],
            pending.get("reference_books") or [],
            pending.get("online_references") or [],
            course_name=course_name,
            modules=modules,
            allow_network=True,
            allow_llm=False,
            budget_seconds=45.0,
        )
        db = SessionLocal()
        try:
            rec = db.get(DetailedSyllabus, record_id)
            if rec and isinstance(rec.content, dict):
                updated = dict(rec.content)
                seen_tb = {str(b.get("title") or "").lower() for b in (updated.get("textbooks") or []) if isinstance(b, dict)}
                for b in rem.get("textbooks") or []:
                    if isinstance(b, dict) and str(b.get("title") or "").lower() not in seen_tb:
                        updated.setdefault("textbooks", []).append(b)
                seen_rb = {str(b.get("title") or "").lower() for b in (updated.get("reference_books") or []) if isinstance(b, dict)}
                for b in rem.get("reference_books") or []:
                    if isinstance(b, dict) and str(b.get("title") or "").lower() not in seen_rb:
                        updated.setdefault("reference_books", []).append(b)
                seen_u = {str(o.get("url") or "").lower() for o in (updated.get("online_references") or []) if isinstance(o, dict)}
                for o in rem.get("online_references") or []:
                    if isinstance(o, dict) and str(o.get("url") or "").lower() not in seen_u:
                        updated.setdefault("online_references", []).append(o)
                updated["verification_pending"] = False
                rec.content = updated
                db.commit()
        finally:
            db.close()
    except Exception as exc:
        logger.debug("Background resource backfill failed for %s: %s", record_id, exc)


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
    cancel_evt = threading.Event()
    with _DS_JOBS_LOCK:
        _DS_JOBS[job_id] = job
        _DS_CANCEL_FLAGS[job_id] = cancel_evt
    _persist_job(job)

    def _update(pct: int, msg: str) -> None:
        with _DS_JOBS_LOCK:
            if job.cancelled or cancel_evt.is_set():
                return
            job.status = "generating"
            job.progress = pct
            job.current_message = msg
        _persist_job(job)

    def _on_section(sec_key: str, sec_val: Any) -> None:
        with _DS_JOBS_LOCK:
            if sec_key not in job.sections_ready:
                job.sections_ready.append(sec_key)
            if isinstance(sec_val, (str, list, dict)):
                job.partial_content[sec_key] = sec_val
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
                section_cb=_on_section,
                cancel_check=cancel_evt.is_set,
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
                job.stage_timings = dict(content.get("stage_timings") or {})
                job.verification_pending = bool(content.get("verification_pending"))
                job.completed_at = datetime.now(timezone.utc).isoformat()
            _persist_job(job)

            if content.get("verification_pending") and content.get("pending_candidates"):
                threading.Thread(
                    target=_backfill_pending_resources,
                    kwargs={
                        "record_id": record.id,
                        "pending": content["pending_candidates"],
                        "course_name": c_title,
                        "modules": list(content.get("modules") or []),
                    },
                    daemon=True,
                ).start()
        except DetailedSyllabusCancelledError:
            db.rollback()
            with _DS_JOBS_LOCK:
                job.status = "cancelled"
                job.cancelled = True
                job.current_message = "Generation cancelled by user."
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
            with _DS_JOBS_LOCK:
                _DS_CANCEL_FLAGS.pop(job_id, None)
            db.close()

    t = threading.Thread(target=_worker, daemon=True, name=f"ds-gen-{job_id[:8]}")
    t.start()
    return job
