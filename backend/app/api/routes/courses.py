import uuid
from typing import Optional, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.models.section_version import SectionVersion
from app.models.generation_job import GenerationJob
from app.models.document_chunk import DocumentChunk
from app.models.question_paper import QuestionPaper, ReferenceMaterial, QuestionPaperWorkflowDraft
from app.schemas.enums import ProgramName
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/courses", tags=["courses"])


class CourseCreateRequest(BaseModel):
    course_name: str
    code: str
    semester: str
    program: Optional[str] = None


class CourseUpdateRequest(BaseModel):
    course_name: Optional[str] = None
    code: Optional[str] = None
    semester: Optional[str] = None
    status: Optional[str] = None
    program: Optional[str] = None


class CourseResponse(BaseModel):
    id: uuid.UUID
    course_name: str
    course_code: str
    semester: str
    status: str
    program: Optional[str] = None
    syllabus_path: Optional[str] = None

    class Config:
        from_attributes = True


class SectionSummary(BaseModel):
    content: Any
    status: str
    version: int
    needs_review: bool = False


class CourseDetailResponse(CourseResponse):
    sections: dict[str, SectionSummary] = {}


def _get_owned_course(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


@router.post("", response_model=CourseResponse, status_code=201)
def create_course(
    body: CourseCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = Course(
        user_id=user.id,
        course_name=body.course_name,
        course_code=body.code,
        semester=body.semester,
        program=body.program,
        status="draft",
    )
    db.add(course)
    db.commit()
    db.refresh(course)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="course_created",
        course_id=course.id,
        metadata={"description": f"Created course {course.course_code}: {course.course_name}"},
    )

    return course


@router.get("", response_model=list[CourseResponse])
def list_courses(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Course).where(Course.user_id == user.id).order_by(Course.id.desc())
    return list(db.execute(stmt).scalars().all())


@router.get("/{course_id}", response_model=CourseDetailResponse)
def get_course(
    course_id: uuid.UUID,
    include_sections: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _get_owned_course(db, course_id, user)

    sections: dict[str, SectionSummary] = {}
    if include_sections:
        section_stmt = (
            select(AAPSection)
            .where(AAPSection.course_id == course_id, AAPSection.document_type == "aap")
        )
        section_rows = db.execute(section_stmt).scalars().all()

        sections = {
            row.section_key: SectionSummary(
                content=row.content,
                status=row.status,
                version=row.version,
                needs_review=getattr(row, "needs_review", False),
            )
            for row in section_rows
            if row.section_key != "verification_audit"
        }

    return CourseDetailResponse(
        id=course.id,
        course_name=course.course_name,
        course_code=course.course_code,
        semester=course.semester,
        status=course.status,
        program=course.program,
        syllabus_path=course.syllabus_path,
        sections=sections,
    )


@router.put("/{course_id}", response_model=CourseResponse)
def update_course(
    course_id: uuid.UUID,
    body: CourseUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _get_owned_course(db, course_id, user)
    update_data = body.model_dump(exclude_unset=True)
    if "code" in update_data:
        course.course_code = update_data.pop("code")
    for field, value in update_data.items():
        setattr(course, field, value)
    db.commit()
    db.refresh(course)
    return course


@router.delete("/{course_id}", status_code=204)
def delete_course(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _get_owned_course(db, course_id, user)
    # Clean up all dependent records across all tables for complete isolation
    db.query(GenerationJob).filter(GenerationJob.course_id == course_id).delete()
    db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).delete()
    db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == course_id).delete()
    db.query(QuestionPaperWorkflowDraft).filter(QuestionPaperWorkflowDraft.course_id == course_id).delete()
    db.query(DocumentChunk).filter(DocumentChunk.course_id == course_id).delete()
    
    # Section versions
    section_ids = [s.id for s in db.query(AAPSection.id).filter(AAPSection.course_id == course_id).all()]
    if section_ids:
        db.query(SectionVersion).filter(SectionVersion.section_id.in_(section_ids)).delete(synchronize_session=False)
    
    db.query(AAPSection).filter(AAPSection.course_id == course_id).delete()
    db.delete(course)
    db.commit()


@router.get("/{course_id}/grounding-report")
def get_course_grounding_report(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _get_owned_course(db, course_id, user)
    from app.services.grounding_verifier import generate_grounding_report
    record = course.context_snapshot or {
        "course": {
            "course_code": course.course_code,
            "course_name": course.course_name,
            "semester": course.semester,
            "program": course.program,
        },
        "modules": [],
        "textbooks": [],
        "references": [],
        "course_outcomes": [],
        "marking_scheme": {},
    }
    return generate_grounding_report(record)
