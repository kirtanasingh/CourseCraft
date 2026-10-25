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
from typing import Optional, Any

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
    DocumentSectionItem,
    DocumentSectionsResponse,
    DocumentApprovalStatus,
    AllDocumentsApprovalStatusResponse,
)
from app.services import section_service
from app.services.orchestrator import RegenerationError
from app.services.document_schemas import DOCUMENT_TYPES, DOCUMENT_DISPLAY_NAMES, DOCUMENT_SECTIONS_MAP
from app.services.document_prefill_service import prefill_document_sections, compute_section_warnings

router = APIRouter(prefix="/sections", tags=["sections"])


def _assert_owns_course(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course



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


def _to_doc_item(course_id: uuid.UUID, doc_type: str, section, meta: Optional[dict] = None) -> DocumentSectionItem:
    meta = meta or {}
    title = meta.get("title") or section.section_key.replace("_", " ").title()
    desc = meta.get("description")
    warns = compute_section_warnings(section.content)
    is_appr = (section.status == "approved" or bool(section.approved))
    return DocumentSectionItem(
        id=section.id,
        course_id=course_id,
        document_type=doc_type,
        section_key=section.section_key,
        title=title,
        description=desc,
        content=section.content,
        status="approved" if is_appr else section.status,
        approved=is_appr,
        version=section.version,
        warnings=warns,
        updated_at=getattr(section, "updated_at", None),
    )


@router.get("/{course_id}/documents/approval-status", response_model=AllDocumentsApprovalStatusResponse)
def get_all_documents_approval_status(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    docs_status: dict[str, DocumentApprovalStatus] = {}
    approved_doc_count = 0

    for doc_type in DOCUMENT_TYPES:
        doc_name = DOCUMENT_DISPLAY_NAMES.get(doc_type, doc_type.replace("_", " ").title())
        canonical_defs = DOCUMENT_SECTIONS_MAP.get(doc_type, [])
        sections = prefill_document_sections(db, course, doc_type)
        total_cnt = max(len(canonical_defs), len(sections))
        approved_cnt = sum(1 for s in sections if s.status == "approved" or bool(s.approved))
        unapproved = [s.section_key for s in sections if s.status != "approved" and not bool(s.approved)]
        is_all = (total_cnt > 0 and approved_cnt >= total_cnt)
        if is_all:
            approved_doc_count += 1
        docs_status[doc_type] = DocumentApprovalStatus(
            document_type=doc_type,
            document_name=doc_name,
            all_approved=is_all,
            approved_count=approved_cnt,
            total_count=total_cnt,
            unapproved_keys=unapproved,
        )

    return AllDocumentsApprovalStatusResponse(
        course_id=course_id,
        all_5_approved=(approved_doc_count == len(DOCUMENT_TYPES)),
        total_approved_documents=approved_doc_count,
        documents=docs_status,
    )


@router.get("/{course_id}/documents/{doc_type}", response_model=DocumentSectionsResponse)
def get_document_sections_route(
    course_id: uuid.UUID,
    doc_type: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    if doc_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid document type '{doc_type}'. Expected one of {DOCUMENT_TYPES}")

    doc_name = DOCUMENT_DISPLAY_NAMES.get(doc_type, doc_type.replace("_", " ").title())
    canonical_defs = DOCUMENT_SECTIONS_MAP.get(doc_type, [])
    meta_by_key = {d["key"]: d for d in canonical_defs}

    sections = prefill_document_sections(db, course, doc_type)
    items = [_to_doc_item(course_id, doc_type, s, meta_by_key.get(s.section_key)) for s in sections]
    appr_cnt = sum(1 for it in items if it.approved)
    total_cnt = len(items)

    return DocumentSectionsResponse(
        course_id=course_id,
        document_type=doc_type,
        document_name=doc_name,
        all_approved=(total_cnt > 0 and appr_cnt == total_cnt),
        approved_count=appr_cnt,
        total_count=total_cnt,
        sections=items,
    )


@router.put("/{course_id}/documents/{doc_type}/{section_key}", response_model=DocumentSectionItem)
def update_document_section_route(
    course_id: uuid.UUID,
    doc_type: str,
    section_key: str,
    body: SectionUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    try:
        updated = section_service.apply_document_faculty_edit(
            db, course_id, doc_type, section_key, body.content, edited_by=user.id
        )
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))

    meta = next((d for d in DOCUMENT_SECTIONS_MAP.get(doc_type, []) if d["key"] == section_key), None)
    return _to_doc_item(course_id, doc_type, updated, meta)


@router.post("/{course_id}/documents/{doc_type}/{section_key}/approve", response_model=DocumentSectionItem)
def approve_document_section_route(
    course_id: uuid.UUID,
    doc_type: str,
    section_key: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    try:
        approved = section_service.approve_document_section(db, course_id, doc_type, section_key)
    except section_service.SectionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))

    meta = next((d for d in DOCUMENT_SECTIONS_MAP.get(doc_type, []) if d["key"] == section_key), None)
    return _to_doc_item(course_id, doc_type, approved, meta)


@router.post("/{course_id}/documents/{doc_type}/approve-all", response_model=DocumentSectionsResponse)
def approve_all_document_sections_route(
    course_id: uuid.UUID,
    doc_type: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    if doc_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid document type '{doc_type}'")

    approved_list = section_service.approve_all_document_sections(db, course_id, doc_type)
    canonical_defs = DOCUMENT_SECTIONS_MAP.get(doc_type, [])
    meta_by_key = {d["key"]: d for d in canonical_defs}
    items = [_to_doc_item(course_id, doc_type, s, meta_by_key.get(s.section_key)) for s in approved_list]

    doc_name = DOCUMENT_DISPLAY_NAMES.get(doc_type, doc_type.replace("_", " ").title())
    return DocumentSectionsResponse(
        course_id=course_id,
        document_type=doc_type,
        document_name=doc_name,
        all_approved=True,
        approved_count=len(items),
        total_count=len(items),
        sections=items,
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
