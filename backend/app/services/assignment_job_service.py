"""
Background job orchestrator + stuck-job watchdog for Assignment Generator Phase 2.

Mirrors CourseCraft's Celery/thread fallback & atomic JOB_STATE_DIR snapshot pattern:
- Dispatches via Celery when a live worker responds to `celery_app.control.ping()`,
  otherwise executes in a daemon threading.Thread (including in test/dev environments).
- Persists JSON progress snapshots under `JOB_STATE_DIR/assign_<job_id>.json`.
- Provides real progress states:
    analysing_syllabus -> designing -> allocating -> validating -> allocation_ready
- Recovers stalled jobs cleanly on poll when interrupted by restart or timeout.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.paths import JOB_STATE_DIR
from app.models.assignment import AssignmentBatch, AssignmentItem
from app.models.course import Course
from app.services.assignment_allocation_service import run_batch_allocation
from app.services.assignment_allocator import CapacityExceededError, classify_assignment_error
from app.services.assignment_design_service import (
    DesignGenerationError,
    _sanitize_error_message,
    persist_validated_design_to_batch,
    run_design_step_for_batch,
)
from app.services.assignment_grounding_service import extract_course_grounding

logger = logging.getLogger(__name__)

STALE_JOB_SECONDS = 180.0


@dataclass
class AssignmentJobInfo:
    job_id: str
    batch_id: str
    user_id: str
    mode: str  # design | allocate | full_phase2
    status: str  # queued | running | complete | failed
    step: str  # queued | analysing_syllabus | designing | allocating | validating | complete | failed
    progress: int
    current_message: str
    batch_status: str = "created"
    error: Optional[str] = None
    error_code: Optional[str] = None
    user_message: Optional[str] = None
    technical_detail: Optional[str] = None
    counters: Optional[Dict[str, int]] = None
    pid: int = field(default_factory=os.getpid)
    dispatched_via_celery: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_JOBS_LOCK = threading.Lock()
_ACTIVE_JOBS: Dict[str, AssignmentJobInfo] = {}
_RUNNING_THREADS: set[str] = set()


def _job_file_path(job_id: str) -> Path:
    safe_id = "".join(c for c in job_id if c.isalnum() or c in ("-", "_"))
    return JOB_STATE_DIR / f"assign_{safe_id}.json"


def _persist_job(job: AssignmentJobInfo) -> None:
    try:
        JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
        job.updated_at = datetime.now(timezone.utc).isoformat()
        target = _job_file_path(job.job_id)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(job.to_dict(), default=str), encoding="utf-8")
        os.replace(tmp, target)
    except Exception as exc:
        logger.debug("Could not persist assignment job %s: %s", job.job_id, exc)


def _has_live_celery_worker() -> bool:
    if os.getenv("COURSECRAFT_TESTING") == "1":
        return False
    try:
        from app.core.celery_app import celery_app

        replies = celery_app.control.ping(timeout=0.5)
        return bool(replies)
    except Exception:
        return False


def _update_job(
    job_id: str,
    *,
    status: Optional[str] = None,
    step: Optional[str] = None,
    progress: Optional[int] = None,
    current_message: Optional[str] = None,
    batch_status: Optional[str] = None,
    error: Optional[str] = None,
    error_code: Optional[str] = None,
    user_message: Optional[str] = None,
    technical_detail: Optional[str] = None,
    counters: Optional[Dict[str, int]] = None,
    completed: bool = False,
) -> Optional[AssignmentJobInfo]:
    with _JOBS_LOCK:
        job = _ACTIVE_JOBS.get(job_id)
        if job is None:
            return None
        if status is not None:
            job.status = status
        if step is not None:
            job.step = step
        if progress is not None:
            job.progress = progress
        if current_message is not None:
            job.current_message = current_message
        if batch_status is not None:
            job.batch_status = batch_status
        if error is not None:
            job.error = error
        if error_code is not None:
            job.error_code = error_code
        if user_message is not None:
            job.user_message = user_message
        if technical_detail is not None:
            job.technical_detail = technical_detail
        if counters is not None:
            job.counters = counters
        if completed:
            job.completed_at = datetime.now(timezone.utc).isoformat()
    _persist_job(job)
    return job


def execute_assignment_job_sync(
    batch_id: str,
    *,
    mode: str,
    job_id: Optional[str] = None,
    llm_call_fn: Optional[Callable[..., Any]] = None,
    dispatched_via_celery: bool = False,
    division_index: Optional[int] = None,
) -> AssignmentJobInfo:
    """
    Execute a Phase 2 assignment job (`design`, `allocate`, or `full_phase2`) synchronously
    using its own DB session and writing real step progress updates cleanly.
    """
    jid = job_id or str(uuid.uuid4())
    db = SessionLocal()
    try:
        batch = db.get(AssignmentBatch, uuid.UUID(str(batch_id)))
        if not batch:
            raise ValueError(f"AssignmentBatch {batch_id} not found.")
        course = db.get(Course, batch.course_id)
        if not course:
            raise ValueError(f"Course {batch.course_id} not found.")

        with _JOBS_LOCK:
            if jid not in _ACTIVE_JOBS:
                _ACTIVE_JOBS[jid] = AssignmentJobInfo(
                    job_id=jid,
                    batch_id=str(batch.id),
                    user_id=str(batch.user_id),
                    mode=mode,
                    status="running",
                    step="analysing_syllabus",
                    progress=5,
                    current_message="Starting Phase 2 pipeline...",
                    batch_status=batch.status,
                    dispatched_via_celery=dispatched_via_celery,
                )
            _RUNNING_THREADS.add(jid)

        batch.job_id = jid
        failed_design_phase = False
        current_stage = mode

        if mode in ("design", "full_phase2", "full_phase3", "full_phase4"):
            current_stage = "design"
            failed_design_phase = True
            batch.status = "designing"
            batch.error = None
            batch.error_code = None
            batch.user_message = None
            batch.technical_detail = None
            db.commit()
            _update_job(
                jid,
                status="running",
                step="designing",
                progress=8 if mode == "full_phase4" else (10 if mode == "full_phase3" else 15),
                current_message="Planning the assignment from your course syllabus...",
                batch_status="designing",
            )

            extra = dict(batch.extra_options or {})
            grounding = extract_course_grounding(
                db,
                course,
                module_scope=batch.module_scope,
                selected_modules=extra.get("selected_modules"),
                selected_topics=extra.get("selected_topics"),
            )

            _update_job(
                jid,
                status="running",
                step="designing",
                progress=18 if mode == "full_phase4" else (25 if mode == "full_phase3" else 42),
                current_message="Planning the assignment requirements, marking rubric & module focus...",
                batch_status="designing",
            )
            design = run_design_step_for_batch(
                grounding,
                batch_title=batch.title,
                batch_type=batch.assignment_type,
                batch_module_scope=batch.module_scope or "Let CourseCraft choose",
                batch_co_target=batch.co_target,
                batch_total_marks=batch.total_marks,
                batch_duration=batch.duration or "1 week from date of issue",
                batch_mode=batch.mode or "Individual",
                extra_options=extra,
                llm_call_fn=llm_call_fn,
            )
            persist_validated_design_to_batch(db, batch, design, invalidate_allocations=True)
            failed_design_phase = False

        if mode in ("allocate", "full_phase2", "full_phase3", "full_phase4", "allocate_to_export"):
            current_stage = "allocate"
            batch.status = "allocating"
            batch.error = None
            batch.error_code = None
            batch.user_message = None
            batch.technical_detail = None
            db.commit()
            _update_job(
                jid,
                status="running",
                step="allocating",
                progress=28 if mode in ("full_phase4", "allocate_to_export") else (45 if mode == "full_phase3" else 72),
                current_message=f"Giving each student a different version ({batch.total_students} students)...",
                batch_status="allocating",
            )
            run_batch_allocation(db, batch, llm_call_fn=llm_call_fn)
            db.refresh(batch)

            # Background auto-retry ONCE with a fresh seed set before reporting allocation failure
            if batch.status == "allocation_failed" and batch.error_code != "NOT_ENOUGH_COMBINATIONS":
                _update_job(
                    jid,
                    status="running",
                    step="allocating",
                    progress=32 if mode in ("full_phase4", "allocate_to_export") else 78,
                    current_message="We couldn't balance the difficulty evenly across students. We're trying again.",
                    batch_status="allocating",
                )
                batch.allocator_seed = secrets.randbelow(2_147_483_646) + 1
                batch.error = None
                batch.error_code = None
                batch.user_message = None
                batch.technical_detail = None
                db.commit()
                run_batch_allocation(db, batch, llm_call_fn=llm_call_fn)
                db.refresh(batch)

            _update_job(
                jid,
                status="running",
                step="validating",
                progress=38 if mode in ("full_phase4", "allocate_to_export") else (55 if mode == "full_phase3" else 92),
                current_message="Checking fairness & unique student combinations...",
                batch_status=batch.status,
            )

        db.refresh(batch)
        if batch.status == "allocation_failed":
            err_code, user_msg, tech_detail = classify_assignment_error(
                batch.technical_detail or batch.error or "Fairness or uniqueness validation failed.",
                batch_status="allocation_failed",
                stage="allocate",
            )
            batch.error_code = err_code
            batch.user_message = user_msg
            batch.technical_detail = tech_detail
            batch.error = tech_detail
            db.commit()
            logger.error(
                "[ASSIGNMENT_JOB_FAILED] batch_id=%s job_id=%s stage=allocate error_code=%s reason=%s",
                batch_id,
                jid,
                err_code,
                tech_detail,
            )
            info = _update_job(
                jid,
                status="failed",
                step="failed",
                progress=100,
                current_message=user_msg,
                batch_status=batch.status,
                error=tech_detail,
                error_code=err_code,
                user_message=user_msg,
                technical_detail=tech_detail,
                completed=True,
            )
            assert info is not None
            return info

        if mode in ("content", "regenerate_failed", "full_phase3", "full_phase4", "allocate_to_export"):
            current_stage = "content"
            from app.services.assignment_content_service import (
                regenerate_failed_batch_items,
                run_batch_content_generation,
            )

            batch.status = "writing_assignments"
            batch.error = None
            db.commit()
            base_pct = 42 if mode in ("full_phase4", "allocate_to_export") else (60 if mode == "full_phase3" else 15)
            span_pct = 43 if mode in ("full_phase4", "allocate_to_export") else (35 if mode == "full_phase3" else 80)

            def _content_progress_cb(cnt: Dict[str, int], msg_txt: str) -> None:
                done_n = int(cnt.get("ready", 0)) + int(cnt.get("failed", 0))
                tot_n = max(1, int(cnt.get("total", 1)))
                pct = min(86 if mode in ("full_phase4", "allocate_to_export") else 96, base_pct + int(span_pct * done_n / tot_n))
                step_tag = "checking_quality" if ("repair" in msg_txt.lower() or "remediat" in msg_txt.lower() or "validat" in msg_txt.lower()) else "writing_assignments"
                _update_job(
                    jid,
                    status="running",
                    step=step_tag,
                    progress=pct,
                    current_message=msg_txt,
                    batch_status="writing_assignments",
                    counters=cnt,
                )

            _update_job(
                jid,
                status="running",
                step="writing_assignments",
                progress=base_pct,
                current_message=f"Writing the assignments (0/{batch.total_students})...",
                batch_status="writing_assignments",
            )
            if mode == "regenerate_failed":
                regenerate_failed_batch_items(
                    db,
                    batch,
                    llm_call_fn=llm_call_fn,
                    progress_cb=_content_progress_cb,
                )
            else:
                run_batch_content_generation(
                    db,
                    batch,
                    llm_call_fn=llm_call_fn,
                    progress_cb=_content_progress_cb,
                )

        db.refresh(batch)
        if mode in ("full_phase4", "allocate_to_export") and batch.status in ("assignments_ready", "assignments_partial"):
            current_stage = "export"
            from app.services.assignment_export_service import build_batch_export_bundle

            _update_job(
                jid,
                status="running",
                step="checking_quality",
                progress=88,
                current_message="Checking quality & coherence across all student assignments...",
                batch_status=batch.status,
                counters=batch.content_progress,
            )
            _update_job(
                jid,
                status="running",
                step="preparing_downloads",
                progress=92,
                current_message="Preparing Assignment Sheet, student ZIP & Excel downloads...",
                batch_status=batch.status,
                counters=batch.content_progress,
            )
            build_batch_export_bundle(
                db,
                batch=batch,
                partial=(batch.status == "assignments_partial"),
                progress_cb=lambda p, m: _update_job(
                    jid,
                    status="running",
                    step="preparing_downloads",
                    progress=min(99, 92 + int(p * 0.07)),
                    current_message="Preparing downloads...",
                    batch_status=batch.status,
                    counters=batch.content_progress,
                ),
            )
            db.refresh(batch)

        if mode in ("export", "export_partial", "division_pdf_zip", "sheet"):
            from app.services.assignment_export_service import (
                build_batch_export_bundle,
                build_division_pdf_zip,
            )
            from app.services.assignment_sheet_service import get_or_build_assignment_sheet

            _update_job(
                jid,
                status="running",
                step="preparing_downloads",
                progress=10,
                current_message=(
                    f"Rendering Division {division_index} PDFs..."
                    if mode == "division_pdf_zip"
                    else (
                        "Building cohort Assignment Sheet & checking student rows..."
                        if mode == "sheet"
                        else "Preparing Assignment Sheet, student ZIP & Excel downloads..."
                    )
                ),
                batch_status=batch.status,
            )

            def _export_progress_cb(pct: int, msg_txt: str) -> None:
                _update_job(
                    jid,
                    status="running",
                    step="preparing_downloads",
                    progress=pct,
                    current_message=msg_txt,
                    batch_status=batch.status,
                )

            if mode == "sheet":
                sh_res = get_or_build_assignment_sheet(
                    db,
                    batch=batch,
                    progress_cb=_export_progress_cb,
                )
                final_msg = f"Assignment Sheet ready ({sh_res['sheet_validation']['bank_row_count']} students)."
            elif mode == "division_pdf_zip":
                div_pdf_res = build_division_pdf_zip(
                    db,
                    batch=batch,
                    division_index=int(division_index or 1),
                    partial=False,
                    progress_cb=_export_progress_cb,
                )
                final_msg = f"Division {div_pdf_res['division_index']} PDF ZIP ready ({div_pdf_res['pdf_count']} PDFs)."
            else:
                exp_meta = build_batch_export_bundle(
                    db,
                    batch=batch,
                    partial=(mode == "export_partial"),
                    progress_cb=_export_progress_cb,
                )
                final_msg = (
                    f"Downloads ready ({exp_meta['included_count']}/{batch.total_students} assignments)."
                )
            info = _update_job(
                jid,
                status="complete",
                step="complete",
                progress=100,
                current_message=final_msg,
                batch_status=batch.status,
                error=None,
                counters=batch.content_progress,
                completed=True,
            )
            assert info is not None
            return info

        db.refresh(batch)
        if batch.status in ("allocation_failed", "content_failed"):
            err_code, user_msg, tech_detail = classify_assignment_error(
                batch.technical_detail or batch.error or "Generation failed.",
                batch_status=batch.status,
                stage=current_stage,
            )
            batch.error_code = err_code
            batch.user_message = user_msg
            batch.technical_detail = tech_detail
            db.commit()
            logger.error(
                "[ASSIGNMENT_JOB_FAILED] batch_id=%s job_id=%s stage=%s error_code=%s reason=%s",
                batch_id,
                jid,
                current_stage,
                err_code,
                tech_detail,
            )
            info = _update_job(
                jid,
                status="failed",
                step="failed",
                progress=100,
                current_message=user_msg,
                batch_status=batch.status,
                error=tech_detail,
                error_code=err_code,
                user_message=user_msg,
                technical_detail=tech_detail,
                counters=batch.content_progress,
                completed=True,
            )
        elif batch.status == "assignments_partial":
            info = _update_job(
                jid,
                status="complete",
                step="complete",
                progress=100,
                current_message=batch.error or "Partial assignments generated.",
                batch_status=batch.status,
                error=batch.error,
                counters=batch.content_progress,
                completed=True,
            )
        else:
            if batch.status == "assignments_ready":
                final_msg = "Assignments ready (documents will be rendered in Phase 4)."
            elif batch.status == "allocation_ready":
                final_msg = "Allocation ready (assignments ready to write in Phase 3)."
            else:
                final_msg = "Assignment design ready for allocation."
            info = _update_job(
                jid,
                status="complete",
                step="complete",
                progress=100,
                current_message=final_msg,
                batch_status=batch.status,
                error=None,
                counters=batch.content_progress,
                completed=True,
            )
        assert info is not None
        return info

    except (DesignGenerationError, CapacityExceededError, Exception) as exc:
        err_msg = _sanitize_error_message(exc)
        db.rollback()
        final_bstatus = (
            "design_failed"
            if mode == "design"
            else ("content_failed" if mode in ("content", "regenerate_failed") else "allocation_failed")
        )
        failed_stage = current_stage if "current_stage" in locals() else mode
        try:
            batch_row = db.get(AssignmentBatch, uuid.UUID(str(batch_id)))
            if batch_row:
                if mode == "design" or batch_row.status == "designing" or isinstance(exc, DesignGenerationError):
                    batch_row.status = "design_failed"
                    failed_stage = "design"
                elif mode in ("content", "regenerate_failed") or batch_row.status == "writing_assignments":
                    ready_cnt = int((batch_row.content_progress or {}).get("ready") or 0)
                    att_cnt = int((batch_row.content_progress or {}).get("needs_attention") or 0)
                    batch_row.status = "assignments_partial" if (ready_cnt > 0 or att_cnt > 0) else "content_failed"
                    failed_stage = "content"
                else:
                    batch_row.status = "allocation_failed"
                    failed_stage = "allocate"
                err_code, user_msg, tech_detail = classify_assignment_error(
                    err_msg, batch_status=batch_row.status, stage=failed_stage
                )
                batch_row.error = tech_detail
                batch_row.error_code = err_code
                batch_row.user_message = user_msg
                batch_row.technical_detail = tech_detail
                db.commit()
                final_bstatus = batch_row.status
            else:
                err_code, user_msg, tech_detail = classify_assignment_error(
                    err_msg, batch_status=final_bstatus, stage=failed_stage
                )
        except Exception:
            err_code, user_msg, tech_detail = classify_assignment_error(
                err_msg, batch_status=final_bstatus, stage=failed_stage
            )

        logger.error(
            "[ASSIGNMENT_JOB_FAILED] batch_id=%s job_id=%s stage=%s error_code=%s reason=%s",
            batch_id,
            jid,
            failed_stage,
            err_code,
            tech_detail,
        )

        info = _update_job(
            jid,
            status="failed",
            step="failed",
            progress=100,
            current_message=user_msg,
            batch_status=final_bstatus,
            error=tech_detail,
            error_code=err_code,
            user_message=user_msg,
            technical_detail=tech_detail,
            completed=True,
        )
        if info is None:
            info = AssignmentJobInfo(
                job_id=jid,
                batch_id=str(batch_id),
                user_id="",
                mode=mode,
                status="failed",
                step="failed",
                progress=100,
                current_message=user_msg,
                batch_status=final_bstatus,
                error=tech_detail,
                error_code=err_code,
                user_message=user_msg,
                technical_detail=tech_detail,
                completed_at=datetime.now(timezone.utc).isoformat(),
            )
            _persist_job(info)
        return info
    finally:
        with _JOBS_LOCK:
            _RUNNING_THREADS.discard(jid)
        db.close()


def enqueue_assignment_job(
    db: Session,
    batch: AssignmentBatch,
    *,
    mode: str,
    division_index: Optional[int] = None,
) -> AssignmentJobInfo:
    """Enqueue an async Phase 2/3/4 job (Celery when available, else daemon thread)."""
    job_id = str(uuid.uuid4())
    is_export_mode = mode in ("export", "export_partial", "division_pdf_zip", "sheet")
    initial_status = (
        batch.status
        if is_export_mode
        else (
            "designing"
            if mode in ("design", "full_phase2", "full_phase3", "full_phase4")
            else ("writing_assignments" if mode in ("content", "regenerate_failed") else "allocating")
        )
    )
    initial_step = (
        "preparing_downloads"
        if is_export_mode
        else (
            "designing"
            if mode in ("design", "full_phase2", "full_phase3", "full_phase4")
            else ("writing_assignments" if mode in ("content", "regenerate_failed") else "allocating")
        )
    )
    if not is_export_mode:
        batch.status = initial_status
        batch.error = None
        batch.error_code = None
        batch.user_message = None
        batch.technical_detail = None
    batch.job_id = job_id
    db.commit()
    db.refresh(batch)

    use_celery = _has_live_celery_worker()
    job = AssignmentJobInfo(
        job_id=job_id,
        batch_id=str(batch.id),
        user_id=str(batch.user_id),
        mode=mode,
        status="queued",
        step=initial_step,
        progress=5,
        current_message=(
            "Preparing assignment plan..."
            if mode in ("full_phase4", "design", "full", "full_phase3")
            else "Starting assignment update..."
        ),
        batch_status=initial_status,
        counters=batch.content_progress,
        dispatched_via_celery=use_celery,
    )
    if use_celery:
        _persist_job(job)
        try:
            from app.tasks.assignment_tasks import run_assignment_phase2_task

            run_assignment_phase2_task.delay(str(batch.id), mode, job_id, division_index)
            return job
        except Exception as exc:
            logger.warning("Celery enqueue failed for assignment job %s; falling back to thread: %s", job_id, exc)
            job.dispatched_via_celery = False

    with _JOBS_LOCK:
        _ACTIVE_JOBS[job_id] = job
        _RUNNING_THREADS.add(job_id)
    _persist_job(job)

    t = threading.Thread(
        target=execute_assignment_job_sync,
        kwargs={"batch_id": str(batch.id), "mode": mode, "job_id": job_id, "division_index": division_index},
        daemon=True,
        name=f"assign-p2-{job_id[:8]}",
    )
    t.start()
    return job


def get_assignment_job_status(db: Session, batch: AssignmentBatch) -> AssignmentJobInfo:
    """
    Return the latest Phase 2 job progress snapshot for `batch` and apply stuck-job watchdog
    recovery if the backend restarted or stalled mid-run.
    """
    jid = batch.job_id
    if jid:
        with _JOBS_LOCK:
            in_mem = _ACTIVE_JOBS.get(jid)
            is_thread_alive = jid in _RUNNING_THREADS
        if in_mem is not None and is_thread_alive:
            return in_mem

        path = _job_file_path(jid)
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                disk_job = AssignmentJobInfo(**data)
                if disk_job.status in ("queued", "running"):
                    try:
                        upd = datetime.fromisoformat(disk_job.updated_at.replace("Z", "+00:00"))
                        age = (datetime.now(timezone.utc) - upd).total_seconds()
                    except Exception:
                        age = STALE_JOB_SECONDS + 1
                    stalled_pid = (not disk_job.dispatched_via_celery) and (disk_job.pid != os.getpid())
                    if stalled_pid or age > STALE_JOB_SECONDS:
                        return _mark_job_stalled(db, batch, disk_job)
                return disk_job
            except Exception as exc:
                logger.debug("Could not read assignment job snapshot %s: %s", jid, exc)

    # Fallback synthesized directly from Batch DB state
    derived_status = "complete"
    derived_step = "complete"
    derived_pct = 100
    msg = batch.error or "Ready."
    if batch.status == "created":
        derived_status, derived_step, derived_pct, msg = "queued", "queued", 0, "Batch created. Ready to generate personalisation."
    elif batch.status in ("designing", "allocating", "writing_assignments"):
        # Stalled state with no active worker or snapshot -> recover cleanly
        return _mark_batch_stalled_without_snapshot(db, batch)
    elif batch.status in ("design_failed", "allocation_failed", "content_failed"):
        derived_status, derived_step, derived_pct = "failed", "failed", 100
        err_code, user_msg, tech_detail = classify_assignment_error(
            batch.technical_detail or batch.error or "Job failed.",
            batch_status=batch.status,
        )
        msg = batch.user_message or user_msg
    elif batch.status == "assignments_partial":
        derived_status, derived_step, derived_pct = "complete", "complete", 100
        err_code, user_msg, tech_detail = None, None, None
    elif batch.status == "assignments_ready":
        derived_status, derived_step, derived_pct, msg = "complete", "complete", 100, "Assignments ready (documents will be rendered in Phase 4)."
        err_code, user_msg, tech_detail = None, None, None
    elif batch.status == "designed":
        derived_status, derived_step, derived_pct, msg = "complete", "designed", 60, "Design validated. Ready for allocation."
        err_code, user_msg, tech_detail = None, None, None
    elif batch.status == "allocation_ready":
        derived_status, derived_step, derived_pct, msg = "complete", "complete", 100, "Allocation ready (assignments ready to write in Phase 3)."
        err_code, user_msg, tech_detail = None, None, None
    else:
        err_code, user_msg, tech_detail = None, None, None

    return AssignmentJobInfo(
        job_id=jid or str(batch.id),
        batch_id=str(batch.id),
        user_id=str(batch.user_id),
        mode="full_phase2",
        status=derived_status,
        step=derived_step,
        progress=derived_pct,
        current_message=msg,
        batch_status=batch.status,
        error=batch.error,
        error_code=batch.error_code or err_code,
        user_message=batch.user_message or user_msg,
        technical_detail=batch.technical_detail or tech_detail,
        counters=batch.content_progress,
    )


def _mark_job_stalled(db: Session, batch: AssignmentBatch, job: AssignmentJobInfo) -> AssignmentJobInfo:
    stall_msg = "Background job stalled or backend restarted during processing. Please retry."
    if batch.status in ("designing", "allocating", "writing_assignments"):
        if batch.status == "designing":
            batch.status = "design_failed"
        elif batch.status == "allocating":
            batch.status = "allocation_failed"
        else:
            ready_cnt = int((batch.content_progress or {}).get("ready") or 0)
            att_cnt = int((batch.content_progress or {}).get("needs_attention") or 0)
            batch.status = "assignments_partial" if (ready_cnt > 0 or att_cnt > 0) else "content_failed"
            stall_msg = "Content generation paused/stalled on restart. Finished students are preserved — click Regenerate failed to resume."
        err_code, user_msg, tech_detail = classify_assignment_error(stall_msg, batch_status=batch.status, stage="watchdog")
        batch.error = stall_msg
        batch.error_code = err_code
        batch.user_message = user_msg
        batch.technical_detail = tech_detail
        db.commit()
        db.refresh(batch)
    else:
        err_code, user_msg, tech_detail = classify_assignment_error(stall_msg, batch_status=batch.status, stage="watchdog")

    logger.warning(
        "[ASSIGNMENT_JOB_FAILED] batch_id=%s job_id=%s stage=watchdog error_code=%s reason=%s",
        batch.id,
        job.job_id,
        err_code,
        tech_detail,
    )
    job.status = "failed"
    job.step = "failed"
    job.progress = 100
    job.batch_status = batch.status
    job.error = stall_msg
    job.error_code = err_code
    job.user_message = user_msg
    job.technical_detail = tech_detail
    job.current_message = user_msg
    job.counters = batch.content_progress
    job.completed_at = datetime.now(timezone.utc).isoformat()
    _persist_job(job)
    return job


def _mark_batch_stalled_without_snapshot(db: Session, batch: AssignmentBatch) -> AssignmentJobInfo:
    stall_msg = "Generation job stalled without an active worker. Please retry."
    if batch.status == "designing":
        batch.status = "design_failed"
    elif batch.status == "allocating":
        batch.status = "allocation_failed"
    else:
        ready_cnt = int((batch.content_progress or {}).get("ready") or 0)
        att_cnt = int((batch.content_progress or {}).get("needs_attention") or 0)
        batch.status = "assignments_partial" if (ready_cnt > 0 or att_cnt > 0) else "content_failed"
        stall_msg = "Content generation paused/stalled without active worker. Click Regenerate failed to resume remaining items."
    err_code, user_msg, tech_detail = classify_assignment_error(stall_msg, batch_status=batch.status, stage="watchdog")
    batch.error = stall_msg
    batch.error_code = err_code
    batch.user_message = user_msg
    batch.technical_detail = tech_detail
    db.commit()
    db.refresh(batch)
    logger.warning(
        "[ASSIGNMENT_JOB_FAILED] batch_id=%s job_id=%s stage=watchdog error_code=%s reason=%s",
        batch.id,
        batch.job_id or str(batch.id),
        err_code,
        tech_detail,
    )
    return AssignmentJobInfo(
        job_id=batch.job_id or str(batch.id),
        batch_id=str(batch.id),
        user_id=str(batch.user_id),
        mode="full_phase2",
        status="failed",
        step="failed",
        progress=100,
        current_message=user_msg,
        batch_status=batch.status,
        error=stall_msg,
        error_code=err_code,
        user_message=user_msg,
        technical_detail=tech_detail,
        counters=batch.content_progress,
        completed_at=datetime.now(timezone.utc).isoformat(),
    )
