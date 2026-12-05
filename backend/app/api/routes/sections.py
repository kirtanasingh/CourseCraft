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
from pydantic import BaseModel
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
from app.services.document_prefill_service import (
    prefill_document_sections,
    prefill_all_documents_batch,
    compute_section_diagnostics,
    compute_section_warnings,
)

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
    diag = compute_section_diagnostics(section.content)
    warns = diag["na_warnings"]
    fac_warns = diag["faculty_only_warnings"]
    is_appr = (section.status == "approved" or bool(section.approved))
    approved_by = None
    badge = None
    if isinstance(section.content, dict):
        approved_by = section.content.get("approved_by")
        badge = section.content.get("badge")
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
        faculty_only_warnings=fac_warns,
        approved_by=approved_by,
        badge=badge,
        updated_at=getattr(section, "updated_at", None),
    )


def _build_documents_summary_response(db: Session, course: Course) -> AllDocumentsApprovalStatusResponse:
    FIVE_CORE_DOCUMENTS = ["aap", "detailed_syllabus", "handbook", "audit", "question_paper"]
    all_by_doc = prefill_all_documents_batch(db, course, list(DOCUMENT_TYPES))
    docs_status: dict[str, DocumentApprovalStatus] = {}
    approved_doc_count = 0

    for doc_type in DOCUMENT_TYPES:
        doc_name = DOCUMENT_DISPLAY_NAMES.get(doc_type, doc_type.replace("_", " ").title())
        canonical_defs = DOCUMENT_SECTIONS_MAP.get(doc_type, [])
        sections = all_by_doc.get(doc_type, [])
        total_cnt = max(len(canonical_defs), len(sections))
        approved_cnt = sum(1 for s in sections if s.status == "approved" or bool(s.approved))
        unapproved = [s.section_key for s in sections if s.status != "approved" and not bool(s.approved)]
        is_all = (total_cnt > 0 and approved_cnt >= total_cnt)
        if is_all and doc_type in FIVE_CORE_DOCUMENTS:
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
        course_id=course.id,
        course_name=course.course_name,
        course_code=course.course_code,
        all_5_approved=(approved_doc_count >= len(FIVE_CORE_DOCUMENTS)),
        total_approved_documents=approved_doc_count,
        documents=docs_status,
    )


@router.get("/{course_id}/documents/summary", response_model=AllDocumentsApprovalStatusResponse)
@router.get("/{course_id}/documents/approval-status", response_model=AllDocumentsApprovalStatusResponse)
def get_all_documents_approval_status(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    return _build_documents_summary_response(db, course)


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
    except (ValueError, Exception) as e:
        raise HTTPException(status_code=400, detail=str(e))

    if doc_type == "detailed_syllabus":
        from app.api.routes.structure import (
            load_saved_structure_facts_for_course,
            sync_structure_facts_to_detailed_syllabus_sections,
        )
        saved_facts = load_saved_structure_facts_for_course(db, course)
        if saved_facts:
            sync_structure_facts_to_detailed_syllabus_sections(db, course_id, saved_facts)
            db.commit()
            db.refresh(approved)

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

    try:
        approved_list = section_service.approve_all_document_sections(db, course_id, doc_type)
    except (ValueError, Exception) as e:
        raise HTTPException(status_code=400, detail=str(e))

    if doc_type == "detailed_syllabus":
        from app.api.routes.structure import (
            load_saved_structure_facts_for_course,
            sync_structure_facts_to_detailed_syllabus_sections,
        )
        saved_facts = load_saved_structure_facts_for_course(db, course)
        if saved_facts:
            sync_structure_facts_to_detailed_syllabus_sections(db, course_id, saved_facts)
            db.commit()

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


from fastapi import UploadFile, File
import shutil
import tempfile
from pathlib import Path


@router.post("/{course_id}/mapping/catalogue/upload")
def upload_program_catalogue_route(
    course_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    from app.services.catalogue_service import parse_catalogue_file, save_catalogue
    from app.services.mapping_engine import draft_evidence_chain, derive_curriculum_mappings, validate_mapping_chain
    from app.services.document_prefill_service import prefill_document_sections

    suffix = Path(file.filename or "").suffix.lower()
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)

    try:
        prog = course.program or "General"
        parsed_cat = parse_catalogue_file(tmp_path, prog)
        save_catalogue(prog, parsed_cat)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    # Refresh course mapping section with newly uploaded catalogue
    ctx = dict(course.context_snapshot or {})
    chain = draft_evidence_chain(ctx, parsed_cat)
    derived = derive_curriculum_mappings(chain, ctx, parsed_cat)
    val = validate_mapping_chain(chain, ctx, parsed_cat)

    mapping_sec = section_service.get_document_section(db, course_id, "mapping", "curriculum_mapping")
    mapping_sec.content = {
        "chain": chain,
        "derived": derived,
        "catalogue": parsed_cat,
        "validation": val,
        "status": "pending",
    }
    mapping_sec.status = "pending"
    mapping_sec.approved = False
    db.commit()

    return {
        "message": f"Successfully uploaded and stored catalogue for programme '{prog}'",
        "catalogue": {
            "program_name": parsed_cat["program_name"],
            "pos_count": len(parsed_cat.get("pos", [])),
            "psos_count": len(parsed_cat.get("psos", [])),
            "pis_count": len(parsed_cat.get("pis", [])),
        },
        "validation": val,
    }


@router.post("/{course_id}/mapping/suggest")
def suggest_mapping_chain_route(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    from app.services.catalogue_service import get_catalogue
    from app.services.mapping_engine import draft_evidence_chain, derive_curriculum_mappings, validate_mapping_chain

    prog = course.program or "General"
    cat = get_catalogue(prog)
    if not cat:
        raise HTTPException(status_code=400, detail="Upload the PO/PSO/PI list for this programme")

    ctx = dict(course.context_snapshot or {})
    chain = draft_evidence_chain(ctx, cat)
    derived = derive_curriculum_mappings(chain, ctx, cat)
    val = validate_mapping_chain(chain, ctx, cat)

    mapping_sec = section_service.get_document_section(db, course_id, "mapping", "curriculum_mapping")
    mapping_sec.content = {
        "chain": chain,
        "derived": derived,
        "catalogue": cat,
        "validation": val,
        "status": "pending",
    }
    mapping_sec.status = "pending"
    mapping_sec.approved = False
    db.commit()

    return {
        "chain": chain,
        "derived": derived,
        "catalogue": cat,
        "validation": val,
    }


class AddFacultyPIRequest(BaseModel):
    code: str
    blooms_level: str
    text: str


@router.post("/{course_id}/mapping/catalogue/add-pi")
def add_faculty_pi_route(
    course_id: uuid.UUID,
    payload: AddFacultyPIRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    from app.services.catalogue_service import add_faculty_pi, get_catalogue
    from app.services.mapping_engine import derive_curriculum_mappings, validate_mapping_chain

    prog = course.program or "General"
    try:
        updated_cat = add_faculty_pi(
            program_name=prog,
            code=payload.code,
            blooms_level=payload.blooms_level,
            text=payload.text,
            faculty_name=getattr(user, "name", "Faculty") or "Faculty",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    mapping_sec = section_service.get_document_section(db, course_id, "mapping", "curriculum_mapping")
    content = dict(mapping_sec.content or {})
    chain = content.get("chain") or {}
    ctx = dict(course.context_snapshot or {})

    derived = derive_curriculum_mappings(chain, ctx, updated_cat)
    val = validate_mapping_chain(chain, ctx, updated_cat)

    content["catalogue"] = updated_cat
    content["derived"] = derived
    content["validation"] = val
    mapping_sec.content = content
    db.commit()

    return {
        "message": f"Successfully added PI {payload.code} to programme catalogue.",
        "catalogue": updated_cat,
        "derived": derived,
        "validation": val,
    }

