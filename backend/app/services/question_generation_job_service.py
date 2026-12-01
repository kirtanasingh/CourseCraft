"""
Question Generation Background Job Service.

Manages asynchronous background question generation jobs:
- Enqueues jobs immediately (<100ms HTTP return) and loads reference chunks +
  course context inside the worker thread so the HTTP request never blocks.
- Worker thread runs Planner -> Retriever -> Generator -> Verifier pipeline.
- Updates live per-question progress ("Question 4 of 10: ..."), percentage,
  and partial questions list.
- Persists job snapshots to runtime_data/job_state/ so job status survives
  process reloads cleanly.
"""

import json
import logging
import os
import threading
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.core.paths import JOB_STATE_DIR
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.question_paper import QuestionPaper, QuestionPaperWorkflowDraft, ReferenceMaterial
from app.services.analytics_service import log_activity_event
from app.services.assembly_service import build_context_from_db

logger = logging.getLogger(__name__)


@dataclass
class GenerationJobInfo:
    job_id: str
    course_id: str
    user_id: str
    session_id: str
    exam_type: str
    status: str  # "queued", "generating", "complete", "failed"
    progress: int  # 0 to 100
    current_message: str
    completed_questions: int = 0
    total_questions: int = 0
    current_step_label: str = ""
    paper_id: Optional[str] = None
    questions: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_GEN_JOBS: Dict[str, GenerationJobInfo] = {}
_GEN_JOBS_LOCK = threading.Lock()


def _job_file_path(job_id: str) -> Path:
    safe_id = "".join(c for c in job_id if c.isalnum() or c in ("-", "_"))
    return JOB_STATE_DIR / f"qp_gen_{safe_id}.json"


def _persist_job(job: GenerationJobInfo) -> None:
    try:
        JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
        target = _job_file_path(job.job_id)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(job.to_dict(), default=str), encoding="utf-8")
        os.replace(tmp, target)
    except Exception as exc:
        logger.debug("Could not persist generation job %s to disk: %s", job.job_id, exc)


def get_generation_job(job_id: str) -> Optional[GenerationJobInfo]:
    with _GEN_JOBS_LOCK:
        job = _GEN_JOBS.get(job_id)
        if job is not None:
            return job
    # Disk fallback if server restarted while/after job ran
    path = _job_file_path(job_id)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            job = GenerationJobInfo(**data)
            # If the process restarted mid-run and the worker thread is gone, surface cleanly
            if job.status in ("queued", "generating"):
                job.status = "failed"
                job.error = "The backend restarted while generating questions. Please click Generate Questions to retry."
                job.current_message = job.error
            return job
        except Exception as exc:
            logger.debug("Could not load persisted job %s: %s", job_id, exc)
    return None


def start_question_generation_job(
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: str,
    exam_type: str,
    course_name: str,
    structure_settings: Dict[str, Any],
    all_chunks: Optional[List[Dict[str, Any]]] = None,
    course_context: Optional[Dict[str, Any]] = None,
) -> GenerationJobInfo:
    """Enqueues an asynchronous background job to generate and verify question paper questions.
    If `all_chunks` or `course_context` are omitted, they are loaded inside the worker thread
    so the HTTP endpoint returns immediately."""
    job_id = str(uuid.uuid4())
    total_subq = sum(len(q.get("sub_questions") or []) for q in (structure_settings.get("questions_config") or []))

    job = GenerationJobInfo(
        job_id=job_id,
        course_id=str(course_id),
        user_id=str(user_id),
        session_id=session_id,
        exam_type=exam_type,
        status="queued",
        progress=2,
        completed_questions=0,
        total_questions=total_subq,
        current_step_label=f"Preparing {total_subq} questions..." if total_subq else "Queued for generation...",
        current_message="Queued for question generation...",
    )

    with _GEN_JOBS_LOCK:
        _GEN_JOBS[job_id] = job
    _persist_job(job)

    thread = threading.Thread(
        target=_run_generation_worker,
        args=(
            job_id,
            course_id,
            user_id,
            session_id,
            exam_type,
            course_name,
            structure_settings,
            all_chunks,
            course_context,
        ),
        daemon=True,
        name=f"qp-gen-{job_id[:8]}",
    )
    thread.start()

    return job


def _run_generation_worker(
    job_id: str,
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: str,
    exam_type: str,
    course_name: str,
    structure_settings: Dict[str, Any],
    all_chunks: Optional[List[Dict[str, Any]]],
    course_context: Optional[Dict[str, Any]],
):
    """Worker executing context load, planner, retrieval, generator, and verifier per sub-question."""
    from app.services.question_paper_service import (
        plan_paper_slots,
        generate_and_verify_slot,
    )

    with _GEN_JOBS_LOCK:
        job = _GEN_JOBS.get(job_id)
        if not job:
            return
        job.status = "generating"
        job.progress = 5
        job.current_step_label = "Loading course context and reference materials..."
        job.current_message = "Loading course context and reference materials..."
    _persist_job(job)

    try:
        # Load chunks & course context inside the background worker so POST /generate-job never blocks
        if all_chunks is None or course_context is None:
            prep_db: Session = SessionLocal()
            try:
                if all_chunks is None:
                    from app.api.routes.question_paper import (
                        get_scoped_reference_materials,
                        extract_chunks_from_materials,
                    )
                    mats = get_scoped_reference_materials(prep_db, course_id, user_id, session_id)
                    all_chunks = extract_chunks_from_materials(mats)
                if course_context is None:
                    course = prep_db.get(Course, course_id)
                    sections = (
                        prep_db.query(AAPSection)
                        .filter(AAPSection.course_id == course_id)
                        .all()
                    )
                    course_context = (
                        build_context_from_db(course, sections, allow_external_network=False)
                        if course
                        else {}
                    )
            finally:
                prep_db.close()

        with _GEN_JOBS_LOCK:
            job.progress = 8
            job.current_step_label = "Planning question slots and topic coverage..."
            job.current_message = "Planning distinct subtopic assignments and diversity distribution..."
        _persist_job(job)

        questions_config = structure_settings.get("questions_config", [])
        planned_slots = plan_paper_slots(course_name, questions_config, course_context)

        total_slots = len(planned_slots)
        with _GEN_JOBS_LOCK:
            job.total_questions = total_slots
        _persist_job(job)

        generated_questions: List[Dict[str, Any]] = []
        generated_texts: List[str] = []

        for idx, slot in enumerate(planned_slots):
            q_num = slot.get("question_number", 1)
            sub_letter = slot.get("sub_letter", "A")
            topic = slot.get("subtopic", f"Module {slot.get('module_no', 1)}")

            pct = 10 + int((idx / max(1, total_slots)) * 82)
            step_label = f"Question {idx + 1} of {total_slots}: Q{q_num}({sub_letter}) — {topic}"
            with _GEN_JOBS_LOCK:
                job.progress = pct
                job.completed_questions = idx
                job.current_step_label = step_label
                job.current_message = f"Generating {step_label}..."
            _persist_job(job)

            question_data = generate_and_verify_slot(
                course_name=course_name,
                slot=slot,
                all_chunks=all_chunks or [],
                session_id=session_id,
                existing_questions_text=generated_texts,
                course_context=course_context,
            )

            generated_questions.append(question_data)
            if question_data.get("question_text"):
                generated_texts.append(question_data["question_text"])

            with _GEN_JOBS_LOCK:
                job.completed_questions = idx + 1
                job.progress = 10 + int(((idx + 1) / max(1, total_slots)) * 84)
                job.questions = list(generated_questions)
            _persist_job(job)

        with _GEN_JOBS_LOCK:
            job.progress = 96
            job.current_step_label = "Saving generated question paper..."
            job.current_message = "Saving generated question paper to database..."
        _persist_job(job)

        # Persist generated questions to database
        db: Session = SessionLocal()
        saved_paper_id: Optional[str] = None
        try:
            materials = db.query(ReferenceMaterial).filter(
                ReferenceMaterial.course_id == course_id,
                ReferenceMaterial.session_id == session_id,
            ).all()
            source_file_names = list(set([m.filename for m in materials if m.filename]))
            if not source_file_names:
                source_file_names = list(set([c.get("filename") for c in (all_chunks or []) if c.get("filename")]))

            paper_details = structure_settings.get("paper_details") or {}
            exam_date = paper_details.get("exam_date", "05/10/2026")
            duration = paper_details.get("duration", "45 min")
            total_marks = paper_details.get("total_marks", 20)
            paper_title = f"{course_name} - {exam_type} - {exam_date}"

            has_flagged = any(
                q.get("needs_faculty_edit")
                or q.get("status") == "flagged"
                or "[Needs Faculty" in str(q.get("question_text", ""))
                or "INSUFFICIENT" in str(q.get("question_text", "")).upper()
                for q in generated_questions
            )
            calc_status = "Needs edits" if has_flagged else "Draft"

            paper = (
                db.query(QuestionPaper)
                .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
                .order_by(QuestionPaper.created_at.desc())
                .first()
            )
            if not paper or paper.status == "Exported":
                next_version = (paper.version + 1) if paper and paper.status == "Exported" else 1
                paper = QuestionPaper(
                    user_id=user_id,
                    course_id=course_id,
                    title=f"{paper_title} (v{next_version})" if next_version > 1 else paper_title,
                    exam_type=exam_type,
                    exam_date=exam_date,
                    duration=duration,
                    total_marks=total_marks,
                    version=next_version,
                    structure_settings=structure_settings,
                    questions=generated_questions,
                    source_files=source_file_names,
                    status=calc_status,
                )
                db.add(paper)
            else:
                paper.user_id = user_id
                paper.title = paper_title
                paper.exam_date = exam_date
                paper.duration = duration
                paper.total_marks = total_marks
                paper.structure_settings = structure_settings
                paper.questions = generated_questions
                paper.source_files = source_file_names
                paper.status = calc_status
            db.commit()
            db.refresh(paper)
            saved_paper_id = str(paper.id)

            draft = (
                db.query(QuestionPaperWorkflowDraft)
                .filter(
                    QuestionPaperWorkflowDraft.course_id == course_id,
                    QuestionPaperWorkflowDraft.user_id == user_id,
                )
                .first()
            )
            if draft:
                draft.current_stage = "questions"
                b_cfg = dict(draft.blueprint_config or {})
                b_cfg["questions_config"] = questions_config
                b_cfg["generated_questions"] = generated_questions
                draft.blueprint_config = b_cfg

            db.commit()

            log_activity_event(
                db=db,
                user_id=user_id,
                event_type="question_paper_created",
                course_id=course_id,
                metadata={
                    "description": f"Generated {exam_type} question paper with {len(generated_questions)} questions",
                    "exam_type": exam_type,
                    "questions_count": len(generated_questions),
                },
            )
        finally:
            db.close()

        with _GEN_JOBS_LOCK:
            job.status = "complete"
            job.progress = 100
            job.completed_questions = len(generated_questions)
            job.total_questions = len(generated_questions)
            job.paper_id = saved_paper_id
            job.current_step_label = f"Completed {len(generated_questions)} of {len(generated_questions)} questions"
            job.current_message = f"Successfully generated and verified {len(generated_questions)} questions."
            job.completed_at = datetime.now(timezone.utc).isoformat()
            job.questions = generated_questions
        _persist_job(job)

    except Exception as e:
        logger.exception(f"Background generation job {job_id} failed: {e}")
        with _GEN_JOBS_LOCK:
            job.status = "failed"
            job.error = str(e)
            job.current_step_label = "Generation failed"
            job.current_message = f"Generation failed: {str(e)}"
            job.completed_at = datetime.now(timezone.utc).isoformat()
        _persist_job(job)
