"""
POST /generate/{course_id}          enqueue the Celery task, returns job_id immediately
GET  /generate/progress/{job_id}    SSE stream of progress until status is complete/failed
"""

import asyncio
import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

_LOCAL_ACTIVE_JOBS: set[str] = set()
_LOCAL_JOBS_LOCK = threading.Lock()


def _has_live_celery_worker() -> bool:
    """Only delegates to external Celery when explicitly enabled via USE_CELERY_WORKER=1
    AND at least one worker replies to a fast ping."""
    if os.getenv("USE_CELERY_WORKER", "").strip().lower() not in ("1", "true", "yes"):
        return False
    try:
        from app.core.celery_app import celery_app
        replies = celery_app.control.ping(timeout=0.8)
        return bool(replies)
    except Exception as exc:
        logger.warning("Celery worker ping failed (%s); falling back to in-process thread", exc)
        return False


def _dispatch_generation_job(job_id: str, course_id: str) -> str:
    """Starts the 17-agent pipeline immediately.

    Delegates to Celery only when USE_CELERY_WORKER=1 and a live worker responds;
    otherwise runs `generate_aap_task` in a dedicated background daemon thread so
    jobs never sit stuck in 'queued' waiting for an unstarted Celery worker.
    """
    if _has_live_celery_worker():
        generate_aap_task.delay(job_id=job_id, course_id=course_id)
        return "celery"

    with _LOCAL_JOBS_LOCK:
        if job_id in _LOCAL_ACTIVE_JOBS:
            return "already_running"
        _LOCAL_ACTIVE_JOBS.add(job_id)

    def _runner() -> None:
        try:
            logger.info("Starting AAP generation job %s for course %s in background thread", job_id, course_id)
            generate_aap_task(job_id=job_id, course_id=course_id)
        except Exception as exc:
            logger.exception("Background AAP generation job %s failed: %s", job_id, exc)
        finally:
            with _LOCAL_JOBS_LOCK:
                _LOCAL_ACTIVE_JOBS.discard(job_id)

    t = threading.Thread(target=_runner, daemon=True, name=f"aap-gen-{job_id[:8]}")
    t.start()
    return "thread"

from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from app.core.paths import EXPORTS_DIR
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db, build_bundle_inputs
from app.services.export_service import (
    generate_aap_docx,
    document_filename,
    describe_generation_error,
    get_missing_data_report,
)

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.course import Course
from app.models.generation_job import GenerationJob
from app.tasks.generation_tasks import generate_aap_task
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/generate", tags=["generate"])

POLL_INTERVAL_SECONDS = 1.5


def _assert_owns_course(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


def _get_owned_job(db: Session, job_id: uuid.UUID, user: User) -> GenerationJob:
    job = db.get(GenerationJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    course = db.get(Course, job.course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Job not found")

    return job


@router.post("/{course_id}")
def start_generation(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)

    # Phase 3 gate: block AAP generation unless Programme Structure facts are confirmed
    # AND an Approved Detailed Syllabus is linked (legacy syllabus/marking-scheme upload path
    # is hidden behind ENABLE_LEGACY_AAP_UPLOAD=1, OFF by default).
    legacy_mode = os.getenv("ENABLE_LEGACY_AAP_UPLOAD", "").strip().lower() in ("1", "true", "yes")
    from app.api.routes.structure import (
        load_saved_structure_facts_for_course,
        persist_structure_facts_for_job,
    )
    from app.models.detailed_syllabus import DetailedSyllabus

    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    saved_facts = load_saved_structure_facts_for_course(db, course)
    approved_ds_id = snap.get("approved_detailed_syllabus_id")
    approved_ds = None
    if approved_ds_id:
        try:
            approved_ds = db.get(DetailedSyllabus, uuid.UUID(str(approved_ds_id)))
        except (ValueError, TypeError):
            approved_ds = None

    # If the Approved Detailed Syllabus itself carries confirmed structure facts, reuse them without re-scanning
    if not saved_facts and approved_ds and isinstance(approved_ds.content, dict):
        embedded_sf = approved_ds.content.get("confirmed_structure_facts")
        if isinstance(embedded_sf, dict) and embedded_sf.get("confirmed"):
            saved_facts = embedded_sf

    if not legacy_mode:
        if not saved_facts or not saved_facts.get("confirmed"):
            raise HTTPException(
                status_code=400,
                detail="AAP generation is blocked: Programme Structure facts must be confirmed first (via ExtractedFactsCard or an Approved Detailed Syllabus).",
            )
        if not approved_ds or approved_ds.status != "Approved":
            raise HTTPException(
                status_code=400,
                detail="AAP generation is blocked: select an Approved Detailed Syllabus version first (approve it in Detailed Syllabus Studio).",
            )

    # A generation is a background job, not a page-bound request. Reuse an
    # already queued/running job so refreshes, back navigation, or double
    # clicks never restart the pipeline at A1 or spend the Groq budget twice.
    active_job = (
        db.query(GenerationJob)
        .filter(
            GenerationJob.course_id == course_id,
            GenerationJob.status.in_(["queued", "running"]),
        )
        .order_by(GenerationJob.created_at.desc())
        .first()
    )
    if active_job:
        # Rescue orphaned 'queued' jobs (e.g. left over when no Celery worker was running)
        if active_job.status == "queued":
            _dispatch_generation_job(str(active_job.id), str(course_id))
        return {"job_id": active_job.id, "status": active_job.status}

    job = GenerationJob(course_id=course_id, status="queued", progress={})
    db.add(job)
    db.commit()
    db.refresh(job)

    # Freeze confirmed Programme Structure facts with this job so later steps never re-scan
    if saved_facts:
        persist_structure_facts_for_job(str(job.id), saved_facts)

    _dispatch_generation_job(str(job.id), str(course_id))

    return {"job_id": job.id, "status": job.status}


@router.get("/progress/{job_id}")
async def generation_progress(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Server-Sent Events stream. Polls the generation_jobs row (cheap — it's
    a single-row PK lookup) and pushes an event whenever status/progress
    changes, closing the stream once the job reaches complete/failed."""

    await run_in_threadpool(_get_owned_job, db, job_id, user)

    def _read_job_snapshot():
        j = db.get(GenerationJob, job_id)
        if not j:
            return None
        db.expire(j)
        j = db.get(GenerationJob, job_id)
        return {
            "status": j.status,
            "current_agent": j.current_agent,
            "progress": j.progress or {},
            "error": j.error,
        }

    async def event_stream():
        last_payload = None
        while True:
            payload = await run_in_threadpool(_read_job_snapshot)
            if payload is None:
                yield f"event: error\ndata: {json.dumps({'error': 'job not found'})}\n\n"
                return

            if payload != last_payload:
                yield f"data: {json.dumps(payload)}\n\n"
                last_payload = payload

            if payload["status"] in ("complete", "failed"):
                return

            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# Measured per-agent average wall times (seconds) used to estimate remaining ETA
_AGENT_AVG_SECONDS: dict[str, float] = {
    "A1_SyllabusParser": 2.3,
    "A2_MarkingSchemeParser": 1.2,
    "A3_CourseObjective": 0.5,
    "A4_COGenerator": 0.9,
    "A5_COPOMapper": 0.7,
    "A6_LessonPlanner": 1.2,
    "A7_AssignmentGenerator": 1.2,
    "A8_AssessmentPlanner": 0.6,
    "A9_LabActivity": 0.8,
    "A10_RubricBuilder": 2.1,
    "A11_ResearchPaper": 4.2,
    "A12_IndustryMapper": 4.2,
    "A13_MOOC": 4.5,
    "A14_GuestSpeaker": 4.2,
    "A15_CompetitionFinder": 4.5,
    "A16_NBACompliance": 0.4,
    "A17_DocumentAssembler": 0.5,
}
_EXPECTED_TOTAL_SECONDS = 12.0


@router.get("/status/{job_id}")
def generation_status(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Authenticated JSON status for browser polling with measured-time ETA."""
    job = _get_owned_job(db, job_id, user)
    progress = job.progress or {}
    now = datetime.now(timezone.utc)
    started = job.started_at or job.created_at
    if started and started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    completed = job.completed_at
    if completed and completed.tzinfo is None:
        completed = completed.replace(tzinfo=timezone.utc)

    elapsed_seconds = 0.0
    if started:
        end_ref = completed if (job.status in ("complete", "failed") and completed) else now
        elapsed_seconds = max(0.0, round((end_ref - started).total_seconds(), 1))

    # Auto-rescue any orphaned queued job that has waited >3s without a running worker
    if job.status == "queued" and elapsed_seconds >= 3.0:
        _dispatch_generation_job(str(job.id), str(job.course_id))

    def _is_done_agent(val: object) -> bool:
        s = str(val or "")
        return s == "complete" or s.startswith("skipped")
        return s == "complete" or s.startswith("skipped") or s.startswith("degraded")

    completed_agents = sum(1 for v in progress.values() if _is_done_agent(v))
    degraded_agents = {
        k: (str(v).split(":", 1)[1].strip() if ":" in str(v) else "Search service quota reached - used fallback sources")
        for k, v in progress.items()
        if str(v).startswith("degraded")
    }
    has_degraded = bool(degraded_agents)
    search_quota_exhausted = any("quota" in reason.lower() for reason in degraded_agents.values())
    course = db.get(Course, job.course_id)
    ctx_snap = course.context_snapshot if (course and isinstance(course.context_snapshot, dict)) else {}
    search_status = ctx_snap.get("search_status") if isinstance(ctx_snap.get("search_status"), dict) else {}
    if search_status.get("quota_exhausted"):
        search_quota_exhausted = True
    search_banner = search_status.get("banner") or (
        "Search quota reached: some research sections use free sources" if (has_degraded or search_quota_exhausted) else None
    )
    total_agents = job.total_agents or 17
    if job.status in ("complete", "failed"):
        est_remaining = 0.0
    elif job.status == "queued":
        est_remaining = _EXPECTED_TOTAL_SECONDS
    else:
        # Estimate remaining time from remaining critical-path agents weighted by actual pace
        remaining_weight = sum(
            secs for key, secs in _AGENT_AVG_SECONDS.items() if not _is_done_agent(progress.get(key))
        )
        # Parallelism factor (~2.8x concurrent DAG execution)
        dag_est = remaining_weight / 2.8
        if completed_agents >= 3 and elapsed_seconds > 1.0:
            pace_est = (elapsed_seconds / completed_agents) * max(0, total_agents - completed_agents) * 0.65
            est_remaining = round(max(1.0, (dag_est + pace_est) / 2.0), 1)
        else:
            est_remaining = round(max(1.0, dag_est), 1)

    return {
        "status": job.status,
        "current_agent": job.current_agent,
        "progress": progress,
        "error": job.error,
        "has_degraded": has_degraded,
        "degraded_agents": degraded_agents,
        "search_quota_exhausted": search_quota_exhausted,
        "search_banner": search_banner,
        "search_status": search_status or None,
        "started_at": started.isoformat() if started else None,
        "completed_at": completed.isoformat() if completed else None,
        "elapsed_seconds": elapsed_seconds,
        "estimated_remaining_seconds": est_remaining,
    }


@router.get("/search-status")
def get_research_search_status(
    user: User = Depends(get_current_user),
):
    """Returns non-secret status of Tavily API configuration and quota/fallback state for Settings UI."""
    from app.services.search_service import get_tavily_status

    return get_tavily_status()


@router.post("/{course_id}/retry-research")
def retry_course_layer3_research(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Re-runs ONLY Layer 3 research agents (A11-A15) for a course after quota recovery or fallback inspection."""
    from app.services.orchestrator import RegenerationError, retry_layer3_research

    _assert_owns_course(db, course_id, user)
    try:
        return retry_layer3_research(db, course_id)
    except RegenerationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@router.get("/{course_id}/download")
def download_aap(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    if not sections:
        raise HTTPException(status_code=404, detail="No sections generated for this course yet")

    pending = [s.section_key for s in sections if not (s.approved or s.status == "approved")]
    if pending:
        raise HTTPException(
            status_code=409,
            detail={"message": "All sections must be approved before download", "pending_sections": pending},
        )

    context = build_context_from_db(course, sections)
    path = generate_aap_docx(context)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded AAP document for {course.course_code or 'course'}"},
    )

    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=document_filename(course.course_code or "course", "aap"),
    )


@router.get("/{course_id}/documents/missing-data")
def check_documents_missing_data(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Pre-flight check across all 5 course documents returning missing fields and warnings."""
    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)
    return get_missing_data_report(context)


from app.services.document_job_service import start_document_job, get_document_job
from app.services.docx_validation_service import validate_docx_file


@router.get("/{course_id}/documents/assembly-preview")
def get_assembly_preview(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Returns real course metadata, canonical approved section counts, active job state, and real file sizes on disk."""
    from app.models.question_paper import QuestionPaper
    from app.services.document_job_service import (
        compute_assembly_input_fingerprint,
        compute_canonical_section_counts,
        get_active_job_for_course,
        load_assembly_state,
    )
    from app.services.export_service import (
        DOCUMENT_SPECS,
        _file_size_info,
        _load_previous_summary,
        _safe_code,
    )

    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    counts = compute_canonical_section_counts(sections)

    safe_code = _safe_code({"course_code": course.course_code or "course"})
    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id)
        .order_by(QuestionPaper.updated_at.desc())
        .first()
    )
    qp_exam = None
    qp_ver = None
    if paper:
        p_details = (paper.structure_settings or {}).get("paper_details") or {}
        qp_exam = p_details.get("exam_type")
        qp_ver = paper.version

    prev = _load_previous_summary(safe_code)
    docs = []
    for key, number, _suffix, label in DOCUMENT_SPECS:
        fname = document_filename(safe_code, key, exam_type=qp_exam, version=qp_ver)
        target = EXPORTS_DIR / fname
        sz_b, sz_lbl = _file_size_info(target)
        prev_entry = prev.get(key) or {}
        status = "generated" if (target.exists() and (not prev_entry or prev_entry.get("status") == "generated")) else (prev_entry.get("status") or "pending")
        docs.append({
            "key": key,
            "number": number,
            "label": label,
            "filename": fname,
            "status": status,
            "reason": prev_entry.get("reason") or "",
            "size_bytes": sz_b,
            "size_label": sz_lbl,
        })

    zip_filename = f"{safe_code}_VIT_Course_Documents.zip"
    zip_b, zip_lbl = _file_size_info(EXPORTS_DIR / zip_filename)

    active_job = get_active_job_for_course(str(course.id), doc_type="all")
    saved_state = load_assembly_state(str(course.id))
    current_fp = compute_assembly_input_fingerprint(db, course)
    saved_files = saved_state.get("files") or {}
    saved_files_present = bool(saved_files) and all((EXPORTS_DIR / fn).exists() for fn in saved_files.values()) and (EXPORTS_DIR / zip_filename).exists()
    is_up_to_date = bool(
        saved_state.get("input_fingerprint") == current_fp
        and saved_files_present
        and len(saved_files) >= 4
    )
    all_approved = bool(counts["all_approved"])
    needs_reassembly = bool(all_approved and not is_up_to_date)

    return {
        "course_id": str(course.id),
        "course_code": course.course_code or safe_code,
        "course_name": course.course_name,
        "semester": course.semester,
        "department": course.department,
        "approved_sections_count": counts["approved_sections_count"],
        "total_sections_count": counts["total_sections_count"],
        "aap_approved_count": counts["aap_approved_count"],
        "aap_total_count": counts["aap_total_count"],
        "per_document_counts": counts["per_document_counts"],
        "missing_sections": counts["missing_sections"],
        "all_approved": all_approved,
        "active_job_id": active_job.job_id if active_job else None,
        "active_job": active_job.to_dict() if active_job else None,
        "last_assembled_at": saved_state.get("assembled_at"),
        "needs_reassembly": needs_reassembly,
        "can_auto_start": bool(all_approved and needs_reassembly and not active_job),
        "documents": docs,
        "zip_filename": zip_filename,
        "zip_size_bytes": zip_b or 0,
        "zip_size_label": zip_lbl,
    }


@router.post("/{course_id}/documents/job")
def start_document_generation_job_endpoint(
    course_id: uuid.UUID,
    doc_type: str = "all",
    only: str | None = None,
    force: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Starts asynchronous background generation of course document(s) idempotently."""
    from app.services.export_service import DOCUMENT_SPECS

    _assert_owns_course(db, course_id, user)
    only_keys = None
    if only:
        only_keys = [k.strip() for k in only.split(",") if k.strip()]
        valid = {s[0] for s in DOCUMENT_SPECS}
        bad = [k for k in only_keys if k not in valid]
        if bad:
            raise HTTPException(status_code=400, detail=f"Unknown document type(s): {', '.join(bad)}")
    job = start_document_job(course_id=course_id, user_id=user.id, doc_type=doc_type, only=only_keys, force=force)
    return job.to_dict()


@router.get("/{course_id}/documents/job/{job_id}")
def get_document_generation_job_endpoint(
    course_id: uuid.UUID,
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Polls live status and progress of a background document generation job."""
    _assert_owns_course(db, course_id, user)
    job = get_document_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Document job not found")
    return job.to_dict()


@router.post("/{course_id}/documents/bundle")
def generate_all_course_documents_endpoint(
    course_id: uuid.UUID,
    only: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Synchronous generation of the 5 course documents and the unified ZIP.

    Returns the generation summary (one entry per document with Generated/Failed and the real
    reason). `only` is a comma separated list of document keys to retry (e.g. only=aap,audit).
    """
    from app.services.export_service import generate_course_documents_bundle, DOCUMENT_SPECS

    course = _assert_owns_course(db, course_id, user)
    only_keys = None
    if only:
        only_keys = [k.strip() for k in only.split(",") if k.strip()]
        valid = {s[0] for s in DOCUMENT_SPECS}
        bad = [k for k in only_keys if k not in valid]
        if bad:
            raise HTTPException(status_code=400, detail=f"Unknown document type(s): {', '.join(bad)}")

    try:
        context, paper_dict, audit_dict = build_bundle_inputs(db, course)
        result = generate_course_documents_bundle(context, paper_dict, audit_dict, only=only_keys)
    except Exception as e:
        logger.exception(
            "Bundle generation failed for course %s: %s: %s", course_id, type(e).__name__, str(e) or repr(e)
        )
        raise HTTPException(
            status_code=500,
            detail="The document bundle could not be generated. The problem has been logged on the server; please try again or contact support.",
        )
    return {
        "status": result["status"],
        "message": "Course documents bundle generated" if result["status"] == "success" else "Course documents bundle generated with some documents missing",
        "files": {k: Path(v).name for k, v in result["files"].items()},
        "errors": result.get("errors", {}),
        "documents": result["documents"],
        "summary": result["summary"],
        "zip_filename": Path(result["zip_path"]).name,
    }


@router.get("/{course_id}/documents/download/{doc_type}")
def download_single_document(
    course_id: uuid.UUID,
    doc_type: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Downloads an individual generated document (.docx) by doc_type with pre-validation and safe headers."""
    from app.services.export_service import (
        generate_aap_docx,
        generate_handbook_docx,
        generate_detailed_syllabus_docx,
        generate_audit_docx,
        generate_question_paper_docx,
    )
    from app.models.question_paper import QuestionPaper

    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)
    safe_code = course.course_code or "course"

    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()
    qp_exam = None
    if paper:
        p_details = (paper.structure_settings or {}).get("paper_details") or {}
        qp_exam = p_details.get("exam_type") or paper.exam_type

    filename_map = {
        key: document_filename(
            safe_code,
            key,
            exam_type=qp_exam,
            version=paper.version if paper else None,
        )
        for key in ("aap", "handbook", "detailed_syllabus", "audit", "question_paper")
    }

    if doc_type not in filename_map:
        raise HTTPException(status_code=400, detail=f"Invalid document type: {doc_type}")

    from app.services.document_prefill_service import prefill_document_sections
    from app.services.document_schemas import DOCUMENT_TYPES, DOCUMENT_SECTIONS_MAP
    from app.services.assembly_service import is_paper_approved, get_faculty_name

    if doc_type != "question_paper":
        doc_sections = (
            db.query(AAPSection)
            .filter(AAPSection.course_id == course_id, AAPSection.document_type == doc_type)
            .all()
        )
        if not doc_sections:
            doc_sections = prefill_document_sections(db, course, doc_type)

        canonical_keys = [d["key"] for d in DOCUMENT_SECTIONS_MAP.get(doc_type, [])]
        unapproved = [
            s.section_key for s in doc_sections
            if (s.section_key in canonical_keys or not canonical_keys) and (s.status != "approved" and not bool(s.approved))
        ]
        if unapproved:
            raise HTTPException(
                status_code=422,
                detail=f"Export blocked: Document '{doc_type}' contains unapproved sections: {unapproved}. All sections must be approved before export.",
            )
        approved_content = {s.section_key: s.content for s in doc_sections}
    else:
        doc_sections = []
        approved_content = {}

    filename = filename_map[doc_type]
    file_path = EXPORTS_DIR / filename

    if doc_type == "handbook":
        context["handbook_sections"] = approved_content
    elif doc_type == "detailed_syllabus":
        context["detailed_syllabus_sections"] = approved_content
    elif doc_type == "aap":
        context["aap_sections"] = approved_content

    try:
        if doc_type == "aap":
            path_str = generate_aap_docx(context)
        elif doc_type == "handbook":
            path_str = generate_handbook_docx(context)
        elif doc_type == "detailed_syllabus":
            path_str = generate_detailed_syllabus_docx(context)
        elif doc_type == "audit":
            has_appr = bool(paper and is_paper_approved(paper))
            fac_name = get_faculty_name(course, db)
            audit_dict = dict(paper.audit_data) if (has_appr and paper.audit_data) else {
                "has_approved_paper": has_appr,
                "course": {
                    "course_name": course.course_name,
                    "course_code": course.course_code or "",
                    "semester": str(course.semester) if course.semester is not None else "",
                    "department": course.department or course.program or "",
                    "faculty_name": fac_name if has_appr else "",
                },
                "total_marks": paper.total_marks if has_appr else "",
                "question_rows": paper.questions if has_appr else [],
                "module_weights": [],
                "bloom_weights": {},
                "course_outcomes": context.get("course_outcomes", []) if has_appr else [],
                "paper_setter": fac_name if has_appr else "",
                "cluster_mentor": "",
                "hod_name": "",
            }
            audit_dict["has_approved_paper"] = has_appr
            audit_dict["audit_sections"] = approved_content
            path_str = generate_audit_docx(audit_dict)
        elif doc_type == "question_paper":
            if not paper or not is_paper_approved(paper):
                raise HTTPException(
                    status_code=400,
                    detail="Question paper not created yet. Create and approve one in Question Paper Studio.",
                )
            from app.services.paper_audit_builder import build_paper_payload_from_db

            paper_dict = build_paper_payload_from_db(db, course, paper)
            paper_dict["is_approved"] = True
            paper_dict["question_paper_sections"] = approved_content
            path_str = generate_question_paper_docx(paper_dict)
        file_path = Path(path_str)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "Failed to generate %s for course %s: %s: %s", doc_type, course_id, type(e).__name__, str(e) or repr(e)
        )
        raise HTTPException(status_code=500, detail=describe_generation_error(doc_type, e)["reason"])

    # Final validation check before serving
    valid, val_err = validate_docx_file(file_path)
    if not valid:
        logger.error(f"Cannot serve corrupted file {file_path}: {val_err}")
        raise HTTPException(status_code=422, detail=f"Generated document failed validation: {val_err}")

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded {doc_type.replace('_', ' ')} for {course.course_code or 'course'}"},
    )

    return FileResponse(
        str(file_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{course_id}/documents/download-all")
def download_all_documents_zip(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Downloads all generated documents in a single unified ZIP archive, built from all succeeded files."""
    from app.services.export_service import generate_course_documents_bundle
    from app.services.assembly_service import build_bundle_inputs

    course = _assert_owns_course(db, course_id, user)
    safe_code = course.course_code or "course"

    try:
        context, paper_dict, audit_dict = build_bundle_inputs(db, course)
        result = generate_course_documents_bundle(context, paper_dict, audit_dict)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "Failed to generate ZIP bundle for course %s: %s: %s", course_id, type(e).__name__, str(e) or repr(e)
        )
        raise HTTPException(
            status_code=500,
            detail=f"The document bundle could not be packaged: {str(e)}",
        )
    if not result.get("bundle_ready"):
        reasons = " ".join(result.get("errors", {}).values()) or "No documents could be generated."
        raise HTTPException(status_code=500, detail=f"None of the documents could be generated. {reasons}")

    zip_filename = f"{safe_code}_VIT_Course_Documents.zip"

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded 5-document bundle for {course.course_code or 'course'}"},
    )

    return FileResponse(
        result["zip_path"],
        media_type="application/zip",
        filename=zip_filename,
        headers={"Content-Disposition": f'attachment; filename="{zip_filename}"'},
    )