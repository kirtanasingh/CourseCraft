"""
Celery task that wraps orchestrator.run_pipeline so POST /generate/{course_id}
can return immediately with a job_id. The DOCX is built later, on demand,
from reviewed sections (see GET /generate/{course_id}/download).
"""
import uuid

from app.core.celery_app import celery_app
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.generation_job import GenerationJob
from app.schemas.aap_context import CourseMeta
from app.services.orchestrator import run_pipeline, OrchestratorError
from app.services.analytics_service import log_activity_event


def _mark_failed(db, job_id: str, message: str) -> None:
    db.rollback()
    job = db.get(GenerationJob, uuid.UUID(job_id))
    if job:
        job.status = "failed"
        job.current_agent = None
        job.error = message
        db.commit()


def _mark_course_status(db, course_id: str, status: str) -> None:
    course = db.get(Course, uuid.UUID(course_id))
    if course:
        course.status = status
        db.commit()


@celery_app.task(name="generate_aap")
def generate_aap_task(job_id: str, course_id: str) -> dict:
    db = SessionLocal()
    try:
        course = db.get(Course, uuid.UUID(course_id))
        if not course:
            _mark_failed(db, job_id, f"course {course_id} not found")
            return {"status": "failed", "reason": "course not found"}

        # Marks the course as locked the moment generation actually begins,
        # so the Upload screen can refuse to let it be re-triggered or
        # duplicated once this is set.
        course.status = "generating"
        db.commit()

        course_meta = CourseMeta(
            course_id=str(course.id),
            course_name=course.course_name,
            course_code=course.course_code,
            semester=course.semester,
        )
        run_pipeline(db, uuid.UUID(job_id), course_meta)

        _mark_course_status(db, course_id, "complete")
        if course.user_id:
            log_activity_event(
                db=db,
                user_id=course.user_id,
                event_type="document_generated",
                course_id=course.id,
                metadata={"description": f"Generated complete AAP dossier for {course.course_code or 'course'}"},
            )
        return {"status": "complete"}

    except OrchestratorError as e:
        _mark_course_status(db, course_id, "failed")
        course = db.get(Course, uuid.UUID(course_id))
        if course and course.user_id:
            log_activity_event(
                db=db,
                user_id=course.user_id,
                event_type="document_generated",
                course_id=course.id,
                status="failed",
                metadata={"description": f"Failed generating AAP dossier for {course.course_code or 'course'}"},
            )
        return {"status": "failed", "failed_agents": e.failed_agents}

    except Exception as e:
        _mark_failed(db, job_id, f"{type(e).__name__}: {e}")
        _mark_course_status(db, course_id, "failed")
        raise

    finally:
        db.close()