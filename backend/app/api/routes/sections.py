"""
Phase 3 — Review and edit loop.

GET    /sections/{course_id}/{section_key}
PUT    /sections/{course_id}/{section_key}
POST   /sections/{course_id}/{section_key}/approve
POST   /sections/{course_id}/{section_key}/regenerate
GET    /sections/{course_id}/{section_key}/versions
POST   /sections/{course_id}/{section_key}/versions/{version_number}/restore
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.course import Course
from app.schemas.section import (
    SectionResponse,
    SectionUpdateRequest,
    SectionRegenerateRequest,
    CascadeFlagResponse,
    SectionVersionListResponse,
    SectionVersionResponse,
)
from app.services import section_service
from app.services.orchestrator import RegenerationError

router = APIRouter(prefix="/sections", tags=["sections"])


def _assert_owns_course(db: Session, course_id: uuid.UUID, user: User) -> None:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")


def _to_response(course_id: uuid.UUID, section) -> SectionResponse:
    return SectionResponse(
        course_id=course_id,
        section_key=section.section_key,
        content=section.content,
        status=section.status,
        version=section.version,
        faculty_override=section.faculty_override,
        needs_review=getattr(section, "needs_review", False),
        updated_at=getattr(section, "updated_at", None),
    )


@router.get("/{course_id}/{section_key}", response_model=SectionResponse)
def get_section(
    course_id: uuid.UUID,
    section_key: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _assert_owns_course(db, course_id, user)
    try:
        section = section_service.get_section(db, course_id, section_key)
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _to_response(course_id, section)


@router.put("/{course_id}/{section_key}", response_model=CascadeFlagResponse)
def update_section(
    course_id: uuid.UUID,
    section_key: str,
    body: SectionUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _assert_owns_course(db, course_id, user)
    try:
        _, flagged = section_service.apply_faculty_edit(
            db, course_id, section_key, body.content, edited_by=user.id
        )
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))

    return CascadeFlagResponse(edited_section=section_key, flagged_sections=flagged)


@router.post("/{course_id}/{section_key}/approve", response_model=SectionResponse)
def approve_section(
    course_id: uuid.UUID,
    section_key: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _assert_owns_course(db, course_id, user)
    try:
        section = section_service.approve_section(db, course_id, section_key)
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _to_response(course_id, section)


@router.post("/{course_id}/{section_key}/regenerate", response_model=SectionResponse)
def regenerate_section(
    course_id: uuid.UUID,
    section_key: str,
    body: SectionRegenerateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _assert_owns_course(db, course_id, user)
    try:
        section = section_service.regenerate_section(
            db, course_id, section_key, instruction=body.instruction, triggered_by=user.id
        )
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RegenerationError as e:
        # 409: the request is well-formed but there's no context_snapshot to
        # regenerate from yet (course has never been through full generation).
        raise HTTPException(status_code=409, detail=str(e))
    return _to_response(course_id, section)


@router.get("/{course_id}/{section_key}/versions", response_model=SectionVersionListResponse)
def get_versions(
    course_id: uuid.UUID,
    section_key: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _assert_owns_course(db, course_id, user)
    try:
        versions = section_service.list_versions(db, course_id, section_key)
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))

    return SectionVersionListResponse(
        course_id=course_id,
        section_key=section_key,
        versions=[
            SectionVersionResponse(
                version_number=v.version_number,
                edit_type=v.edit_type,
                edited_by=v.edited_by,
                created_at=v.created_at,
                content=v.content,
            )
            for v in versions
        ],
    )


@router.post("/{course_id}/{section_key}/versions/{version_number}/restore", response_model=SectionResponse)
def restore_version(
    course_id: uuid.UUID,
    section_key: str,
    version_number: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _assert_owns_course(db, course_id, user)
    try:
        section = section_service.restore_version(
            db, course_id, section_key, version_number, restored_by=user.id
        )
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _to_response(course_id, section)
