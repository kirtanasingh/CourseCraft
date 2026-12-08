"""
Per-run Programme Structure scan, search, validation, and confirmation endpoints.

No master ProgrammeStructure database tables and no admin upload flow:
- POST /api/structure/scan                Scan an uploaded PDF per run (cached by SHA-256 hash)
- GET  /api/structure/{file_hash}/search  Search the cached catalogue ("Not the right course?")
- POST /api/structure/{file_hash}/select  Select a course from the cached catalogue without re-scanning
- POST /api/structure/validate            Re-validate faculty-edited facts live
- GET  /api/structure/course/{course_id}  Load saved confirmed facts (from course or approved Detailed Syllabus)
- POST /api/structure/confirm/{course_id} Confirm and save facts with the course, job state, and Detailed Syllabus
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.paths import JOB_STATE_DIR
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.generation_job import GenerationJob
from app.models.user import User
from app.services.programme_structure_scanner import (
    load_cached_index,
    match_course_in_index,
    scan_structure,
    search_scanned_catalogue,
    select_course_from_cached_structure,
    validate_extracted_course,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/structure", tags=["programme-structure"])

MAX_STRUCTURE_PDF_BYTES = 25 * 1024 * 1024  # 25 MB


class StructureSelectRequest(BaseModel):
    course_code: str
    prerequisite_codes: Optional[list[str] | str] = None
    prerequisite_for_codes: Optional[list[str] | str] = None


class StructureValidateRequest(BaseModel):
    course: Optional[dict[str, Any]] = None
    paired_lab_course: Optional[dict[str, Any]] = None
    assessment: dict[str, Any] = {}


class StructureConfirmRequest(BaseModel):
    file_hash: Optional[str] = None
    source_filename: Optional[str] = None
    course: dict[str, Any]
    paired_lab_course: Optional[dict[str, Any]] = None
    assessment: dict[str, Any] = {}
    prerequisites_resolved: dict[str, Any] = {}
    source_pages: list[int] = []
    confidence: Optional[str] = None
    warnings: list[str] = []
    validation: dict[str, Any] = {}
    confirmed: bool = True


def _get_owned_course(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


def _parse_prereq_form_value(raw: Optional[str]) -> Optional[list[str] | str]:
    if not raw or not raw.strip():
        return None
    s = raw.strip()
    if s.startswith("["):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return [str(x) for x in parsed if str(x).strip()]
        except Exception:
            pass
    return s


def save_confirmed_structure_facts_for_course(
    db: Session,
    course: Course,
    facts: dict[str, Any],
    *,
    confirmed_by: Optional[str] = None,
) -> dict[str, Any]:
    """
    Persist faculty-confirmed Programme Structure facts with:
      1. `course.context_snapshot["confirmed_structure_facts"]` (and sync core course metadata)
      2. Latest `GenerationJob` state file (`JOB_STATE_DIR/<job_id>_structure_facts.json`) if a job exists
      3. The course's Detailed Syllabus sections (`course_info` and `scheme_tables`) if present,
         so an approved Detailed Syllabus carries the facts and later AAP steps never re-scan.
    """
    course_facts = dict(facts.get("course") or {})
    paired_lab = dict(facts["paired_lab_course"]) if isinstance(facts.get("paired_lab_course"), dict) else None
    assessment = dict(facts.get("assessment") or {})
    prereqs = dict(facts.get("prerequisites_resolved") or {})

    # Re-run live validation on the confirmed (possibly edited) facts
    live_warnings, live_validation = validate_extracted_course(course_facts, paired_lab, assessment)
    merged_warnings = list(dict.fromkeys([*(facts.get("warnings") or []), *live_warnings]))

    record: dict[str, Any] = {
        "confirmed": True,
        "confirmed_at": datetime.now(timezone.utc).isoformat(),
        "confirmed_by": confirmed_by,
        "file_hash": facts.get("file_hash"),
        "source_filename": facts.get("source_filename"),
        "course": course_facts,
        "paired_lab_course": paired_lab,
        "assessment": assessment,
        "prerequisites_resolved": prereqs,
        "source_pages": sorted({int(p) for p in (facts.get("source_pages") or []) if isinstance(p, (int, float))}),
        "confidence": facts.get("confidence") or "faculty_confirmed",
        "warnings": merged_warnings,
        "validation": live_validation,
    }

    # 1. Persist onto Course columns + context_snapshot
    if course_facts.get("code"):
        course.course_code = str(course_facts["code"]).strip()
    if course_facts.get("title"):
        course.course_name = str(course_facts["title"]).strip()
    if course_facts.get("preferred_semester") is not None and str(course_facts["preferred_semester"]).strip():
        course.semester = str(course_facts["preferred_semester"]).strip()
    if course_facts.get("credits") is not None:
        try:
            course.credits = int(round(float(course_facts["credits"])))
        except (TypeError, ValueError):
            pass

    # Build resolved prerequisite text if prerequisites were resolved
    resolved_prereqs = prereqs.get("prerequisites") if isinstance(prereqs, dict) else None
    if isinstance(resolved_prereqs, list) and resolved_prereqs:
        formatted_prereqs = []
        for item in resolved_prereqs:
            if not isinstance(item, dict):
                continue
            code = item.get("code") or item.get("input") or ""
            title = item.get("title") or ""
            sem = item.get("semester")
            if title and sem:
                formatted_prereqs.append(f"{code} - {title} (Sem {sem})")
            elif title:
                formatted_prereqs.append(f"{code} - {title}")
            elif code:
                formatted_prereqs.append(str(code))
        if formatted_prereqs and not (course.prerequisites and course.prerequisites.strip()):
            course.prerequisites = ", ".join(formatted_prereqs)

    snap = dict(course.context_snapshot or {})
    snap["confirmed_structure_facts"] = record
    c_sub = dict(snap.get("course") or {})
    c_sub.update({
        "course_code": course.course_code,
        "course_name": course.course_name,
        "semester": course.semester,
        "credits": course.credits,
        "vertical": course_facts.get("vertical"),
        "theory_hours": course_facts.get("theory_hours"),
        "practical_hours": course_facts.get("practical_hours"),
        "tutorial_hours": course_facts.get("tutorial_hours"),
        "paired_lab_course": paired_lab,
        "structure_assessment": assessment,
        "prerequisites_resolved": prereqs,
    })
    snap["course"] = c_sub
    course.context_snapshot = snap

    # 2. Persist into Detailed Syllabus sections if they already exist for this course
    sync_structure_facts_to_detailed_syllabus_sections(db, course.id, record)

    db.commit()
    db.refresh(course)

    # 3. Persist alongside the latest GenerationJob (if one exists)
    latest_job = (
        db.query(GenerationJob)
        .filter(GenerationJob.course_id == course.id)
        .order_by(GenerationJob.created_at.desc())
        .first()
    )
    if latest_job:
        persist_structure_facts_for_job(str(latest_job.id), record)

    return record


def persist_structure_facts_for_job(job_id: str, record: dict[str, Any]) -> None:
    """Write a frozen copy of confirmed structure facts with the generation job."""
    try:
        JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
        path = JOB_STATE_DIR / f"job_{job_id}_structure_facts.json"
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("Could not persist structure facts for job %s: %s", job_id, exc)


def sync_structure_facts_to_detailed_syllabus_sections(
    db: Session,
    course_id: uuid.UUID,
    record: dict[str, Any],
) -> None:
    """
    Embed confirmed Programme Structure facts into the course's Detailed Syllabus
    `course_info` and `scheme_tables` sections (when those rows exist), so an
    approved Detailed Syllabus permanently carries the confirmed facts.
    """
    if not record or not record.get("confirmed"):
        return

    c_facts = record.get("course") or {}
    paired_lab = record.get("paired_lab_course")
    assessment = record.get("assessment") or {}
    prereqs = record.get("prerequisites_resolved") or {}

    ds_sections = (
        db.query(AAPSection)
        .filter(
            AAPSection.course_id == course_id,
            AAPSection.document_type == "detailed_syllabus",
            AAPSection.section_key.in_(["course_info", "scheme_tables"]),
        )
        .all()
    )
    for sec in ds_sections:
        content = dict(sec.content) if isinstance(sec.content, dict) else {}
        if sec.section_key == "course_info":
            content["confirmed_structure_facts"] = record
            if c_facts.get("code"):
                content["course_code"] = c_facts["code"]
            if c_facts.get("title"):
                content["course_name"] = c_facts["title"]
            if c_facts.get("vertical"):
                content["vertical"] = c_facts["vertical"]
            if c_facts.get("preferred_semester") is not None:
                content["recommended_semester"] = str(c_facts["preferred_semester"])
                content["semester"] = str(c_facts["preferred_semester"])
            if c_facts.get("credits") is not None:
                content["credits"] = c_facts["credits"]
            if paired_lab:
                content["paired_lab_course"] = paired_lab
            if prereqs:
                content["prerequisites_resolved"] = prereqs
            sec.content = content
        elif sec.section_key == "scheme_tables":
            content["confirmed_structure_facts"] = {
                "file_hash": record.get("file_hash"),
                "source_pages": record.get("source_pages", []),
                "course": c_facts,
                "paired_lab_course": paired_lab,
                "assessment": assessment,
            }
            content["theory_hours"] = c_facts.get("theory_hours")
            content["practical_hours"] = c_facts.get("practical_hours")
            content["tutorial_hours"] = c_facts.get("tutorial_hours")
            content["credits"] = c_facts.get("credits")
            content["assessment"] = assessment
            sec.content = content


def load_saved_structure_facts_for_course(db: Session, course: Course) -> Optional[dict[str, Any]]:
    """
    Return previously confirmed Programme Structure facts for a course without
    re-scanning any PDF. Checks:
      1. `course.context_snapshot["confirmed_structure_facts"]`
      2. Approved Detailed Syllabus `course_info` section
    """
    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    saved = snap.get("confirmed_structure_facts")
    if isinstance(saved, dict) and saved.get("confirmed"):
        return saved

    ds_info = (
        db.query(AAPSection)
        .filter(
            AAPSection.course_id == course.id,
            AAPSection.document_type == "detailed_syllabus",
            AAPSection.section_key == "course_info",
        )
        .first()
    )
    if ds_info and isinstance(ds_info.content, dict):
        embedded = ds_info.content.get("confirmed_structure_facts")
        if isinstance(embedded, dict) and embedded.get("confirmed"):
            return embedded

    return None


@router.post("/scan")
async def scan_programme_structure_pdf(
    file: UploadFile = File(...),
    course_code: Optional[str] = Form(None),
    course_title: Optional[str] = Form(None),
    semester_hint: Optional[int] = Form(None),
    credits_hint: Optional[float] = Form(None),
    header_text: Optional[str] = Form(None),
    footer_text: Optional[str] = Form(None),
    module_titles: Optional[str] = Form(None),
    prerequisite_codes: Optional[str] = Form(None),
    prerequisite_for_codes: Optional[str] = Form(None),
    user: User = Depends(get_current_user),
):
    """Scan a per-run Programme Structure PDF and return extracted facts + validation warnings."""
    filename = file.filename or "programme_structure.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported for Programme Structure scanning.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")
    if len(pdf_bytes) > MAX_STRUCTURE_PDF_BYTES:
        raise HTTPException(status_code=413, detail="Programme Structure PDF exceeds 25 MB limit.")

    prereq_in = _parse_prereq_form_value(prerequisite_codes)
    prereq_for_in = _parse_prereq_form_value(prerequisite_for_codes)
    mod_titles_in: Optional[list[str]] = None
    if module_titles and module_titles.strip():
        parsed_mt = _parse_prereq_form_value(module_titles)
        if isinstance(parsed_mt, list):
            mod_titles_in = parsed_mt
        elif isinstance(parsed_mt, str):
            mod_titles_in = [x.strip() for x in parsed_mt.split("|") if x.strip()]

    try:
        result = await run_in_threadpool(
            scan_structure,
            pdf_bytes,
            course_code=course_code,
            course_title=course_title,
            semester_hint=semester_hint,
            credits_hint=credits_hint,
            header_text=header_text,
            footer_text=footer_text,
            module_titles=mod_titles_in,
            prerequisite_codes=prereq_in,
            prerequisite_for_codes=prereq_for_in,
        )
    except Exception as exc:
        logger.exception("Programme Structure scan failed: %s", exc)
        raise HTTPException(status_code=422, detail=f"Failed to parse Programme Structure PDF: {exc}")

    result["source_filename"] = filename
    return result


@router.get("/lookup-code")
def lookup_course_in_cached_structure(
    code: str = Query(..., min_length=2, description="Course code to look up across cached Programme Structure indices"),
    user: User = Depends(get_current_user),
):
    """Looks up a typed course code in cached Programme Structure JSON indices (for courses not yet created)."""
    from app.core.paths import STRUCTURE_CACHE_DIR
    from app.services.paper_audit_builder import build_exam_defaults_from_assessment

    if not STRUCTURE_CACHE_DIR.exists():
        return {"found": False, "code": code.strip().upper()}

    q_code = code.strip().upper()
    for cache_file in sorted(STRUCTURE_CACHE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        idx = load_cached_index(cache_file.stem)
        if not idx:
            continue
        res = match_course_in_index(idx, course_code=q_code, was_cached=True)
        matched_course = res.get("course") if isinstance(res, dict) else None
        if matched_course and str(matched_course.get("code") or "").strip().upper() == q_code:
            assessment = res.get("assessment") or matched_course.get("assessment") or {}
            return {
                "found": True,
                "file_hash": cache_file.stem,
                "course": matched_course,
                "assessment": assessment,
                "exam_defaults": build_exam_defaults_from_assessment(assessment),
            }
    return {"found": False, "code": q_code}


@router.get("/{file_hash}/search")
def search_structure_catalogue(
    file_hash: str,
    q: str = Query(default="", description="Course code or title search query"),
    limit: int = Query(default=15, ge=1, le=50),
    course_code: Optional[str] = Query(default=None),
    course_title: Optional[str] = Query(default=None),
    semester_hint: Optional[int] = Query(default=None),
    credits_hint: Optional[float] = Query(default=None),
    user: User = Depends(get_current_user),
):
    """Search the disposable cached index by code or title sorted by relevance ('Not the right course?')."""
    if load_cached_index(file_hash) is None:
        raise HTTPException(
            status_code=404,
            detail="Scanned structure cache not found for this file hash. Please re-upload the Programme Structure PDF.",
        )
    results = search_scanned_catalogue(
        file_hash,
        query=q,
        limit=limit,
        course_code=course_code,
        course_title=course_title,
        semester_hint=semester_hint,
        credits_hint=credits_hint,
    )
    return {"file_hash": file_hash, "query": q, "results": results}


@router.post("/{file_hash}/select")
def select_structure_course(
    file_hash: str,
    body: StructureSelectRequest,
    user: User = Depends(get_current_user),
):
    """Pick a specific course code from the cached scanned catalogue without re-parsing the PDF."""
    result = select_course_from_cached_structure(
        file_hash,
        body.course_code,
        prerequisite_codes=body.prerequisite_codes,
        prerequisite_for_codes=body.prerequisite_for_codes,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Scanned structure cache not found for this file hash. Please re-upload the Programme Structure PDF.",
        )
    return result


@router.post("/validate")
def validate_structure_facts(
    body: StructureValidateRequest,
    user: User = Depends(get_current_user),
):
    """Re-run credit formula and assessment sum validation on faculty-edited facts."""
    warnings, validation = validate_extracted_course(
        body.course,
        body.paired_lab_course,
        body.assessment,
    )
    return {"warnings": warnings, "validation": validation}


@router.get("/course/{course_id}")
def get_course_structure_facts(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return previously confirmed Programme Structure facts for this course (if any)."""
    course = _get_owned_course(db, course_id, user)
    saved = load_saved_structure_facts_for_course(db, course)
    return {
        "course_id": str(course.id),
        "confirmed": bool(saved and saved.get("confirmed")),
        "confirmed_structure_facts": saved,
    }


@router.post("/confirm/{course_id}")
def confirm_course_structure_facts(
    course_id: uuid.UUID,
    body: StructureConfirmRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Save faculty-confirmed Programme Structure facts with the course, job, and Detailed Syllabus."""
    course = _get_owned_course(db, course_id, user)
    record = save_confirmed_structure_facts_for_course(
        db,
        course,
        body.model_dump(),
        confirmed_by=user.email or user.full_name or str(user.id),
    )
    return {
        "status": "confirmed",
        "course_id": str(course.id),
        "confirmed_structure_facts": record,
    }
