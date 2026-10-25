"""
Question Generation Background Job Service.

Manages asynchronous background question generation jobs:
- Enqueues jobs, returning job_id immediately.
- Worker thread runs Planner -> Retriever -> Generator -> Verifier pipeline.
- Updates live per-question progress, current message, and partial questions list.
- Enforces strict grounding, source checks, zero dummy questions, and flags ungrounded items.
"""

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.models.question_paper import QuestionPaper, QuestionPaperWorkflowDraft, ReferenceMaterial
from app.services.analytics_service import log_activity_event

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
    questions: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_GEN_JOBS: Dict[str, GenerationJobInfo] = {}
_GEN_JOBS_LOCK = threading.Lock()


def get_generation_job(job_id: str) -> Optional[GenerationJobInfo]:
    with _GEN_JOBS_LOCK:
        return _GEN_JOBS.get(job_id)


def start_question_generation_job(
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: str,
    exam_type: str,
    course_name: str,
    structure_settings: Dict[str, Any],
    all_chunks: List[Dict[str, Any]],
    course_context: Optional[Dict[str, Any]] = None,
) -> GenerationJobInfo:
    """Enqueues an asynchronous background job to generate and verify question paper questions."""
    job_id = str(uuid.uuid4())

    job = GenerationJobInfo(
        job_id=job_id,
        course_id=str(course_id),
        user_id=str(user_id),
        session_id=session_id,
        exam_type=exam_type,
        status="queued",
        progress=0,
        current_message="Queued for question generation...",
    )

    with _GEN_JOBS_LOCK:
        _GEN_JOBS[job_id] = job

    # Start worker thread
    thread = threading.Thread(
        target=_run_generation_worker,
        args=(job_id, course_id, user_id, session_id, exam_type, course_name, structure_settings, all_chunks, course_context),
        daemon=True,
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
    all_chunks: List[Dict[str, Any]],
    course_context: Optional[Dict[str, Any]],
):
    """Worker executing planner, retrieval, generator, and verifier per sub-question."""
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
        job.current_message = "Planning distinct subtopic assignments and diversity distribution..."

    try:
        questions_config = structure_settings.get("questions_config", [])
        planned_slots = plan_paper_slots(course_name, questions_config, course_context)

        total_slots = len(planned_slots)
        generated_questions: List[Dict[str, Any]] = []
        generated_texts: List[str] = []

        for idx, slot in enumerate(planned_slots):
            q_num = slot.get("question_number", 1)
            sub_letter = slot.get("sub_letter", "A")
            topic = slot.get("subtopic", f"Module {slot.get('module_no', 1)}")

            # Update progress
            pct = 5 + int(((idx) / max(1, total_slots)) * 90)
            with _GEN_JOBS_LOCK:
                job.progress = pct
                job.current_message = f"Generating Q{q_num}.{sub_letter}: {topic}..."

            # Generate and verify single slot
            question_data = generate_and_verify_slot(
                course_name=course_name,
                slot=slot,
                all_chunks=all_chunks,
                session_id=session_id,
                existing_questions_text=generated_texts,
                course_context=course_context,
            )

            generated_questions.append(question_data)
            if question_data.get("question_text"):
                generated_texts.append(question_data["question_text"])

            with _GEN_JOBS_LOCK:
                job.questions = list(generated_questions)

        # Persist generated questions to database
        db: Session = SessionLocal()
        try:
            # Query source files from materials or chunks
            materials = db.query(ReferenceMaterial).filter(
                ReferenceMaterial.course_id == course_id,
                ReferenceMaterial.session_id == session_id,
            ).all()
            source_file_names = list(set([m.filename for m in materials if m.filename]))
            if not source_file_names:
                source_file_names = list(set([c.get("filename") for c in all_chunks if c.get("filename")]))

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

            # Update workflow draft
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
                b_cfg = draft.blueprint_config or {}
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
            job.current_message = f"Successfully generated and verified {len(generated_questions)} questions."
            job.completed_at = datetime.now(timezone.utc).isoformat()
            job.questions = generated_questions

    except Exception as e:
        logger.exception(f"Background generation job {job_id} failed: {e}")
        with _GEN_JOBS_LOCK:
            job.status = "failed"
            job.error = str(e)
            job.current_message = f"Generation failed: {str(e)}"
            job.completed_at = datetime.now(timezone.utc).isoformat()
