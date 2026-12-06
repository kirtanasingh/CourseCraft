"""
Detailed Syllabus Studio API routes (mirrors Question Paper Studio architecture).

Endpoints (mounted under /api/detailed-syllabus):
  POST   /parse-input                              Parse uploaded docx/pdf/txt or pasted text + validate hours
  POST   /validate-hours                           Validate module hours against theory_hours * 15 (+ proportional fix)
  POST   /import-docx                              Import an existing VIT Detailed Syllabus (.docx), recompute matrices & warn on diffs
  POST   /generate-job                             Start async Detailed Syllabus generation job (requires confirmed structure facts & valid hours)
  GET    /jobs/{job_id}                            Poll async generation job status
  GET    ""                                        List saved versioned Detailed Syllabi (optionally filtered by course_id)
  GET    /{syllabus_id}                            Get a versioned Detailed Syllabus + version history
  PUT    /{syllabus_id}/sections/{section_key}     Edit a section (forks a new Draft version if current version is Approved/frozen)
  POST   /{syllabus_id}/sections/{section_key}/regenerate  Regenerate a single section (forks if Approved)
  POST   /{syllabus_id}/sections/{section_key}/approve     Approve an individual section
  POST   /{syllabus_id}/approve                    Approve & freeze the Detailed Syllabus version (syncs facts to Course)
  GET    /{syllabus_id}/download-docx              Download CG-aligned DOCX with real Word tables & clickable hyperlinks
  DELETE /{syllabus_id}                            Delete a version owned by the user
"""

from __future__ import annotations

import copy
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.paths import EXPORTS_DIR
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.user import User
from app.services.detailed_syllabus_agents import (
    compute_studio_matrices,
    generate_assessment_criteria,
    generate_course_outcomes,
    generate_learning_outcomes,
    generate_module_co_mapping,
    generate_objectives,
    generate_preamble,
    verify_resources,
)
from app.services.detailed_syllabus_job_service import (
    cancel_detailed_syllabus_job,
    get_detailed_syllabus_job,
    start_detailed_syllabus_job,
)
from app.services.detailed_syllabus_parser import (
    import_existing_detailed_syllabus_docx,
    parse_syllabus_input,
    validate_and_propose_module_hours,
)
from app.services.generators.detailed_syllabus_studio_docx import (
    build_studio_detailed_syllabus_docx,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/detailed-syllabus", tags=["detailed-syllabus-studio"])

EDITABLE_SECTIONS = {
    "header",
    "preamble",
    "objectives",
    "course_outcomes",
    "modules",
    "learning_outcomes",
    "assessment_criteria",
    "resources",
    "practicals",
}

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class ValidateHoursRequest(BaseModel):
    modules: List[Dict[str, Any]]
    theory_hours_per_week: float


class GenerateDetailedSyllabusJobRequest(BaseModel):
    course_id: Optional[str] = None
    program: Optional[str] = None
    confirmed_structure_facts: Dict[str, Any]
    modules: List[Dict[str, Any]]
    prerequisites_input: str = ""
    prerequisite_for_input: str = ""
    ksa_mapping: str = ""
    textbooks: List[str] = []
    reference_books: List[str] = []
    online_references: List[Dict[str, str]] = []
    practicals: List[Dict[str, Any]] = []
    allow_llm: bool = True
    allow_network: bool = True


class SectionEditRequest(BaseModel):
    value: Any


class SectionRegenerateRequest(BaseModel):
    instruction: Optional[str] = None
    allow_llm: bool = True
    allow_network: bool = True


def _get_owned_syllabus(db: Session, syllabus_id: uuid.UUID, user: User) -> DetailedSyllabus:
    rec = db.get(DetailedSyllabus, syllabus_id)
    if not rec or rec.user_id != user.id:
        raise HTTPException(status_code=404, detail="Detailed Syllabus not found")
    return rec


def _serialize_syllabus(rec: DetailedSyllabus, versions: Optional[List[DetailedSyllabus]] = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "id": str(rec.id),
        "course_id": str(rec.course_id) if rec.course_id else None,
        "parent_version_id": str(rec.parent_version_id) if rec.parent_version_id else None,
        "title": rec.title,
        "course_code": rec.course_code,
        "version": rec.version,
        "status": rec.status,
        "source_type": rec.source_type,
        "content": rec.content or {},
        "approved_at": rec.approved_at.isoformat() if rec.approved_at else None,
        "approved_by": rec.approved_by,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }
    if versions is not None:
        out["versions"] = [
            {
                "id": str(v.id),
                "version": v.version,
                "status": v.status,
                "source_type": v.source_type,
                "approved_at": v.approved_at.isoformat() if v.approved_at else None,
                "created_at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in versions
        ]
    return out


def _get_sibling_versions(db: Session, rec: DetailedSyllabus) -> List[DetailedSyllabus]:
    q = db.query(DetailedSyllabus).filter(DetailedSyllabus.user_id == rec.user_id)
    if rec.course_id:
        q = q.filter(DetailedSyllabus.course_id == rec.course_id)
    elif rec.course_code:
        q = q.filter(DetailedSyllabus.course_code == rec.course_code)
    else:
        q = q.filter(DetailedSyllabus.id == rec.id)
    return q.order_by(DetailedSyllabus.version.desc()).all()


def _fork_if_approved(db: Session, rec: DetailedSyllabus) -> Tuple[DetailedSyllabus, bool]:
    """
    Versioning invariant: Approve freezes a version permanently.
    Any edit or regeneration on an Approved version forks a new Draft version (version + 1).
    """
    if rec.status != "Approved":
        return rec, False

    siblings = _get_sibling_versions(db, rec)
    next_ver = (max(s.version for s in siblings) + 1) if siblings else (rec.version + 1)
    cloned_content = copy.deepcopy(rec.content or {})
    new_rec = DetailedSyllabus(
        user_id=rec.user_id,
        course_id=rec.course_id,
        parent_version_id=rec.id,
        title=rec.title,
        course_code=rec.course_code,
        version=next_ver,
        status="Draft",
        source_type=rec.source_type,
        content=cloned_content,
    )
    db.add(new_rec)
    db.flush()
    return new_rec, True


def _recompute_matrices_inplace(content: Dict[str, Any], program: Optional[str] = None) -> None:
    sf = content.get("confirmed_structure_facts") or {}
    modules = content.get("modules") or []
    cos = content.get("course_outcomes") or []
    los = content.get("learning_outcomes") or []
    content["module_co_map"] = generate_module_co_mapping(modules, cos)
    content["matrices"] = compute_studio_matrices(
        sf,
        modules,
        cos,
        los,
        program=program,
    )


# ---------------------------------------------------------------------------
# 1. Input parsing & strict module hours validation
# ---------------------------------------------------------------------------


@router.post("/parse-input")
async def parse_syllabus_input_route(
    file: Optional[UploadFile] = File(None),
    raw_text: Optional[str] = Form(None),
    theory_hours_per_week: Optional[float] = Form(None),
    user: User = Depends(get_current_user),
):
    """Parse uploaded .docx/.pdf/.txt or pasted text into modules and validate hours."""
    file_bytes: Optional[bytes] = None
    filename: Optional[str] = None

    if file is not None:
        filename = file.filename or "syllabus.txt"
        ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
        if ext not in ("docx", "pdf", "txt"):
            raise HTTPException(status_code=400, detail="Supported syllabus formats: .docx, .pdf, .txt")
        file_bytes = await file.read()
        if len(file_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Uploaded syllabus file exceeds 20 MB limit.")

    if not file_bytes and not (raw_text and raw_text.strip()):
        raise HTTPException(status_code=400, detail="Provide either a syllabus file (.docx/.pdf/.txt) or pasted text.")

    parsed = await run_in_threadpool(
        parse_syllabus_input,
        file_bytes=file_bytes,
        filename=filename,
        raw_text=raw_text,
    )

    hours_validation = None
    if theory_hours_per_week is not None and theory_hours_per_week > 0:
        hours_validation = validate_and_propose_module_hours(parsed["modules"], theory_hours_per_week)

    return {
        **parsed,
        "hours_validation": hours_validation,
    }


@router.post("/validate-hours")
def validate_module_hours_route(
    body: ValidateHoursRequest,
    user: User = Depends(get_current_user),
):
    """Validate that module hours total `theory_hours_per_week * 15` and return proportional fix if not."""
    if body.theory_hours_per_week <= 0:
        raise HTTPException(status_code=400, detail="theory_hours_per_week must be greater than 0.")
    return validate_and_propose_module_hours(body.modules, body.theory_hours_per_week)


# ---------------------------------------------------------------------------
# 2. Import existing Detailed Syllabus (.docx)
# ---------------------------------------------------------------------------


@router.post("/import-docx")
async def import_existing_detailed_syllabus_route(
    file: UploadFile = File(...),
    course_id: Optional[str] = Form(None),
    program: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Upload an existing Detailed Syllabus (.docx), parse into Studio JSON, recompute matrices, and save version."""
    filename = file.filename or "existing_detailed_syllabus.docx"
    if not filename.lower().endswith(".docx"):
        raise HTTPException(status_code=400, detail="Only .docx files are supported for Detailed Syllabus import.")
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded DOCX file is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded DOCX file exceeds 20 MB limit.")

    linked_course_uuid: Optional[uuid.UUID] = None
    if course_id and course_id.strip():
        try:
            linked_course_uuid = uuid.UUID(course_id.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid course_id UUID.")
        c_obj = db.get(Course, linked_course_uuid)
        if not c_obj or c_obj.user_id != user.id:
            raise HTTPException(status_code=404, detail="Course not found.")
        if not program:
            program = c_obj.program

    imported = await run_in_threadpool(
        import_existing_detailed_syllabus_docx,
        raw_bytes,
        filename=filename,
        program=program,
    )

    hdr = imported.get("header") or {}
    c_code = str(hdr.get("course_code") or "").strip() or None
    c_name = str(hdr.get("course_name") or filename).strip()

    q = db.query(DetailedSyllabus).filter(DetailedSyllabus.user_id == user.id)
    if linked_course_uuid:
        q = q.filter(DetailedSyllabus.course_id == linked_course_uuid)
    elif c_code:
        q = q.filter(DetailedSyllabus.course_code == c_code)
    latest = q.order_by(DetailedSyllabus.version.desc()).first()
    next_version = (latest.version + 1) if latest else 1

    rec = DetailedSyllabus(
        user_id=user.id,
        course_id=linked_course_uuid,
        parent_version_id=latest.id if latest else None,
        title=f"{c_code} — {c_name}".strip(" —") if c_code else c_name,
        course_code=c_code,
        version=next_version,
        status="Draft",
        source_type="imported",
        content=imported,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)

    return _serialize_syllabus(rec, versions=_get_sibling_versions(db, rec))


# ---------------------------------------------------------------------------
# 3. Async Generation Job (start -> poll -> review -> download)
# ---------------------------------------------------------------------------


@router.post("/generate-job")
def start_generation_job_route(
    body: GenerateDetailedSyllabusJobRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Start async Detailed Syllabus generation. Blocks if structure facts are unconfirmed or hours mismatch."""
    sf = body.confirmed_structure_facts or {}
    if not sf.get("confirmed"):
        raise HTTPException(
            status_code=400,
            detail="Confirmed Programme Structure facts are required before generating a Detailed Syllabus.",
        )

    sf_course = sf.get("course") or {}
    theory_hrs = float(sf_course.get("theory_hours") or 0)
    if theory_hrs > 0:
        h_check = validate_and_propose_module_hours(body.modules, theory_hrs)
        if not h_check["valid"]:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": h_check.get("error") or h_check.get("message") or "Module hours must equal theory_hours × 15.",
                    "hours_validation": h_check,
                },
            )

    course_uuid: Optional[uuid.UUID] = None
    program = body.program
    if body.course_id and body.course_id.strip():
        try:
            course_uuid = uuid.UUID(body.course_id.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid course_id UUID.")
        c_obj = db.get(Course, course_uuid)
        if not c_obj or c_obj.user_id != user.id:
            raise HTTPException(status_code=404, detail="Course not found.")
        if not program:
            program = c_obj.program

    from app.services.generators.base_generator import coerce_topics_list
    normalized_modules = []
    for idx, mod in enumerate(body.modules or []):
        m_copy = dict(mod) if isinstance(mod, dict) else {}
        t_list = coerce_topics_list(m_copy.get("topics"))
        if t_list:
            m_copy["topics"] = t_list
        normalized_modules.append(m_copy)

    job = start_detailed_syllabus_job(
        user_id=user.id,
        course_id=course_uuid,
        confirmed_structure_facts=sf,
        modules=normalized_modules,
        program=program,
        prerequisites_input=body.prerequisites_input,
        prerequisite_for_input=body.prerequisite_for_input,
        ksa_mapping=body.ksa_mapping,
        textbooks=body.textbooks,
        reference_books=body.reference_books,
        online_references=body.online_references,
        practicals=body.practicals,
        allow_llm=body.allow_llm,
        allow_network=body.allow_network,
    )
    return job.to_dict()


@router.get("/jobs/{job_id}")
def poll_generation_job_route(
    job_id: str,
    user: User = Depends(get_current_user),
):
    """Poll status/progress of a background Detailed Syllabus generation job."""
    job = get_detailed_syllabus_job(job_id)
    if not job or job.user_id != str(user.id):
        raise HTTPException(status_code=404, detail="Detailed Syllabus job not found.")
    return job.to_dict()


@router.post("/jobs/{job_id}/cancel")
def cancel_generation_job_route(
    job_id: str,
    user: User = Depends(get_current_user),
):
    """Cancel an active Detailed Syllabus generation job."""
    job = get_detailed_syllabus_job(job_id)
    if not job or job.user_id != str(user.id):
        raise HTTPException(status_code=404, detail="Detailed Syllabus job not found.")
    updated = cancel_detailed_syllabus_job(job_id)
    return (updated or job).to_dict()


# ---------------------------------------------------------------------------
# 4. Versioned Library, Per-Section Edit/Regenerate/Approve, Freeze & Download
# ---------------------------------------------------------------------------


@router.get("")
def list_detailed_syllabi_route(
    course_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(DetailedSyllabus).filter(DetailedSyllabus.user_id == user.id)
    if course_id:
        try:
            q = q.filter(DetailedSyllabus.course_id == uuid.UUID(course_id))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid course_id UUID.")
    rows = q.order_by(DetailedSyllabus.updated_at.desc().nullslast(), DetailedSyllabus.created_at.desc()).all()
    return [
        {
            "id": str(r.id),
            "course_id": str(r.course_id) if r.course_id else None,
            "title": r.title,
            "course_code": r.course_code,
            "version": r.version,
            "status": r.status,
            "source_type": r.source_type,
            "approved_at": r.approved_at.isoformat() if r.approved_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "lo_count": len((r.content or {}).get("learning_outcomes") or []),
            "module_count": len((r.content or {}).get("modules") or []),
        }
        for r in rows
    ]


@router.get("/{syllabus_id}")
def get_detailed_syllabus_route(
    syllabus_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rec = _get_owned_syllabus(db, syllabus_id, user)
    return _serialize_syllabus(rec, versions=_get_sibling_versions(db, rec))


@router.put("/{syllabus_id}/sections/{section_key}")
def edit_section_route(
    syllabus_id: uuid.UUID,
    section_key: str,
    body: SectionEditRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if section_key not in EDITABLE_SECTIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported section '{section_key}'.")

    rec = _get_owned_syllabus(db, syllabus_id, user)
    target, forked = _fork_if_approved(db, rec)
    content = copy.deepcopy(target.content or {})

    if section_key == "resources" and isinstance(body.value, dict):
        if "textbooks" in body.value:
            content["textbooks"] = body.value["textbooks"]
        if "reference_books" in body.value:
            content["reference_books"] = body.value["reference_books"]
        if "online_references" in body.value:
            content["online_references"] = body.value["online_references"]
    elif section_key == "header" and isinstance(body.value, dict):
        # Never overwrite vertical/code/semester from arbitrary header edit if confirmed structure facts lock them
        hdr = dict(content.get("header") or {})
        for k in ("ksa_mapping", "prerequisites", "prerequisite_for"):
            if k in body.value:
                hdr[k] = body.value[k]
        content["header"] = hdr
    else:
        content[section_key] = body.value

    if section_key in ("course_outcomes", "modules", "learning_outcomes"):
        _recompute_matrices_inplace(content)

    approvals = dict(content.get("section_approvals") or {})
    approvals[section_key] = False
    if section_key in ("course_outcomes", "modules", "learning_outcomes"):
        approvals["matrices"] = False
    content["section_approvals"] = approvals

    target.content = content
    db.commit()
    db.refresh(target)

    payload = _serialize_syllabus(target, versions=_get_sibling_versions(db, target))
    payload["forked_new_version"] = forked
    return payload


@router.post("/{syllabus_id}/sections/{section_key}/regenerate")
async def regenerate_section_route(
    syllabus_id: uuid.UUID,
    section_key: str,
    body: SectionRegenerateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if section_key not in ("preamble", "objectives", "course_outcomes", "learning_outcomes", "assessment_criteria", "resources"):
        raise HTTPException(status_code=400, detail=f"Section '{section_key}' cannot be regenerated.")

    rec = _get_owned_syllabus(db, syllabus_id, user)
    target, forked = _fork_if_approved(db, rec)
    content = copy.deepcopy(target.content or {})
    sf = content.get("confirmed_structure_facts") or {}
    modules = content.get("modules") or []
    cos = content.get("course_outcomes") or []
    los = content.get("learning_outcomes") or []

    def _run_regen():
        if section_key == "preamble":
            content["preamble"] = generate_preamble(sf, modules, instruction=body.instruction, allow_llm=body.allow_llm)
        elif section_key == "objectives":
            content["objectives"] = generate_objectives(sf, modules, instruction=body.instruction, allow_llm=body.allow_llm)
        elif section_key == "course_outcomes":
            new_cos = generate_course_outcomes(sf, modules, instruction=body.instruction, allow_llm=body.allow_llm)
            content["course_outcomes"] = new_cos
            _recompute_matrices_inplace(content)
        elif section_key == "learning_outcomes":
            mod_co_map = generate_module_co_mapping(modules, cos)
            new_los = generate_learning_outcomes(
                sf, modules, cos, mod_co_map, instruction=body.instruction, allow_llm=body.allow_llm
            )
            content["learning_outcomes"] = new_los
            _recompute_matrices_inplace(content)
            content["assessment_criteria"] = generate_assessment_criteria(
                modules, new_los, has_paired_lab=bool(sf.get("paired_lab_course")), allow_llm=body.allow_llm
            )
        elif section_key == "assessment_criteria":
            content["assessment_criteria"] = generate_assessment_criteria(
                modules,
                los,
                has_paired_lab=bool(sf.get("paired_lab_course")),
                instruction=body.instruction,
                allow_llm=body.allow_llm,
            )
        elif section_key == "resources":
            c_name = str(((sf.get("course") or {}).get("title")) or ((content.get("header") or {}).get("course_name")) or rec.title or "").strip()
            res_check = verify_resources(
                content.get("textbooks") or [],
                content.get("reference_books") or [],
                content.get("online_references") or [],
                course_name=c_name,
                modules=modules,
                allow_network=body.allow_network,
                allow_llm=body.allow_llm,
            )
            content["textbooks"] = res_check["textbooks"]
            content["reference_books"] = res_check["reference_books"]
            content["online_references"] = res_check["online_references"]
            content["dropped_resources"] = res_check["dropped"]

    await run_in_threadpool(_run_regen)

    approvals = dict(content.get("section_approvals") or {})
    approvals[section_key] = False
    content["section_approvals"] = approvals
    target.content = content
    db.commit()
    db.refresh(target)

    payload = _serialize_syllabus(target, versions=_get_sibling_versions(db, target))
    payload["forked_new_version"] = forked
    return payload


@router.post("/{syllabus_id}/sections/{section_key}/approve")
def approve_section_route(
    syllabus_id: uuid.UUID,
    section_key: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rec = _get_owned_syllabus(db, syllabus_id, user)
    if rec.status == "Approved":
        return _serialize_syllabus(rec, versions=_get_sibling_versions(db, rec))
    content = copy.deepcopy(rec.content or {})
    approvals = dict(content.get("section_approvals") or {})
    approvals[section_key] = True
    content["section_approvals"] = approvals
    rec.content = content
    db.commit()
    db.refresh(rec)
    return _serialize_syllabus(rec, versions=_get_sibling_versions(db, rec))


@router.post("/{syllabus_id}/approve")
def approve_and_freeze_detailed_syllabus_route(
    syllabus_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Approve and freeze this Detailed Syllabus version. Editing afterwards forks a new version."""
    rec = _get_owned_syllabus(db, syllabus_id, user)
    content = copy.deepcopy(rec.content or {})
    approvals = dict(content.get("section_approvals") or {})
    for k in ("preamble", "objectives", "course_outcomes", "modules", "learning_outcomes", "matrices", "assessment_criteria", "resources"):
        approvals[k] = True
    content["section_approvals"] = approvals
    rec.content = content
    rec.status = "Approved"
    rec.approved_at = datetime.now(timezone.utc)
    rec.approved_by = user.email or user.full_name or str(user.id)

    # Sync approved Detailed Syllabus + confirmed structure facts onto linked Course so AAP never re-scans
    if rec.course_id:
        course_obj = db.get(Course, rec.course_id)
        if course_obj and course_obj.user_id == user.id:
            snap = dict(course_obj.context_snapshot or {})
            if isinstance(content.get("confirmed_structure_facts"), dict):
                snap["confirmed_structure_facts"] = content["confirmed_structure_facts"]
            snap["approved_detailed_syllabus_id"] = str(rec.id)
            snap["approved_detailed_syllabus_version"] = rec.version
            course_obj.context_snapshot = snap

    db.commit()
    db.refresh(rec)
    return _serialize_syllabus(rec, versions=_get_sibling_versions(db, rec))


@router.get("/{syllabus_id}/download-docx")
async def download_detailed_syllabus_docx_route(
    syllabus_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Build and download the CG-aligned Detailed Syllabus DOCX."""
    rec = _get_owned_syllabus(db, syllabus_id, user)
    safe_code = re.sub(r"[^A-Za-z0-9_-]+", "_", rec.course_code or "Course").strip("_") or "Course"
    filename = f"{safe_code}_v{rec.version}_Detailed_Syllabus.docx"
    out_path = EXPORTS_DIR / f"ds_{rec.id}_{filename}"

    await run_in_threadpool(build_studio_detailed_syllabus_docx, rec.content or {}, out_path)
    return FileResponse(
        path=str(out_path),
        filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@router.delete("/{syllabus_id}", status_code=204)
def delete_detailed_syllabus_route(
    syllabus_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rec = _get_owned_syllabus(db, syllabus_id, user)
    db.delete(rec)
    db.commit()
