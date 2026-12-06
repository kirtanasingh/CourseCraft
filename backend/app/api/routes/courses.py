import uuid
from typing import Optional, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.services.bloom_utils import CANONICAL_BLOOM_ORDER, normalize_bloom_levels
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.models.section_version import SectionVersion
from app.models.generation_job import GenerationJob
from app.models.document_chunk import DocumentChunk
from app.models.question_paper import QuestionPaper, ReferenceMaterial, QuestionPaperWorkflowDraft
from app.models.user import User
from app.schemas.enums import ProgramName
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/courses", tags=["courses"])


class OfficeHourEntry(BaseModel):
    division: str = ""
    day: str = ""
    time: str = ""
    venue: str = ""


class CourseCreateRequest(BaseModel):
    course_name: str
    code: str
    semester: str
    program: Optional[str] = None
    academic_year: Optional[str] = None
    department: Optional[str] = None
    cluster_id: Optional[uuid.UUID] = None
    teaching_hours: Optional[int] = None
    credits: Optional[int] = None
    prerequisites: Optional[str] = None
    faculty_name: Optional[str] = None
    office_hours: Optional[list[OfficeHourEntry]] = None
    confirmed_structure_facts: Optional[dict[str, Any]] = None
    approved_detailed_syllabus_id: Optional[str] = None
    faculty_details: Optional[dict[str, Any]] = None


class CourseUpdateRequest(BaseModel):
    course_name: Optional[str] = None
    code: Optional[str] = None
    semester: Optional[str] = None
    status: Optional[str] = None
    program: Optional[str] = None
    academic_year: Optional[str] = None
    department: Optional[str] = None
    cluster_id: Optional[uuid.UUID] = None
    teaching_hours: Optional[int] = None
    credits: Optional[int] = None
    prerequisites: Optional[str] = None
    faculty_name: Optional[str] = None
    office_hours: Optional[list[OfficeHourEntry]] = None
    confirmed_structure_facts: Optional[dict[str, Any]] = None
    approved_detailed_syllabus_id: Optional[str] = None
    faculty_details: Optional[dict[str, Any]] = None


class CourseResponse(BaseModel):
    id: uuid.UUID
    course_name: str
    course_code: str
    semester: str
    status: str
    program: Optional[str] = None
    academic_year: Optional[str] = None
    department: Optional[str] = None
    cluster_id: Optional[uuid.UUID] = None
    teaching_hours: Optional[int] = None
    credits: Optional[int] = None
    prerequisites: Optional[str] = None
    faculty_name: Optional[str] = None
    office_hours: list[dict[str, Any]] = []
    syllabus_path: Optional[str] = None
    confirmed_structure_facts: Optional[dict[str, Any]] = None
    approved_detailed_syllabus_id: Optional[str] = None
    faculty_details: Optional[dict[str, Any]] = None

    class Config:
        from_attributes = True


def _normalize_office_hours(entries: Optional[list[Any]]) -> list[dict[str, str]]:
    """Normalizes office hour entries into clean dicts, dropping completely empty rows."""
    cleaned: list[dict[str, str]] = []
    if not entries:
        return cleaned
    for item in entries:
        if isinstance(item, OfficeHourEntry):
            d = item.model_dump()
        elif isinstance(item, dict):
            d = item
        else:
            continue
        div = str(d.get("division") or "").strip()
        day = str(d.get("day") or "").strip()
        tm = str(d.get("time") or "").strip()
        ven = str(d.get("venue") or "").strip()
        if any((div, day, tm, ven)):
            cleaned.append({
                "division": div,
                "day": day,
                "time": tm,
                "venue": ven,
            })
    return cleaned


def _extract_course_faculty_and_office_hours(course: Course, user: Optional[User] = None) -> tuple[Optional[str], list[dict[str, str]]]:
    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    c_sub = snap.get("course") if isinstance(snap.get("course"), dict) else {}
    fac = (
        c_sub.get("faculty_name")
        or snap.get("faculty_name")
        or c_sub.get("faculty_list")
        or (user.full_name if user and user.full_name else None)
    )
    fac_clean = str(fac).strip() if fac and str(fac).strip() else None
    raw_oh = snap.get("office_hours") if snap.get("office_hours") is not None else c_sub.get("office_hours")
    if isinstance(raw_oh, dict):
        raw_oh = [raw_oh]
    return fac_clean, _normalize_office_hours(raw_oh if isinstance(raw_oh, list) else [])


def _serialize_course(
    course: Course,
    user: Optional[User] = None,
    approved_ds_map: Optional[dict[uuid.UUID, Any]] = None,
) -> CourseResponse:
    fac_name, oh_list = _extract_course_faculty_and_office_hours(course, user)
    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    ds_row = approved_ds_map.get(course.id) if approved_ds_map else None
    ds_content = ds_row.content if (ds_row and isinstance(ds_row.content, dict)) else {}
    confirmed_facts = (
        snap.get("confirmed_structure_facts")
        if isinstance(snap.get("confirmed_structure_facts"), dict)
        else (ds_content.get("confirmed_structure_facts") if isinstance(ds_content.get("confirmed_structure_facts"), dict) else None)
    )
    approved_ds_id = snap.get("approved_detailed_syllabus_id") or (str(ds_row.id) if ds_row else None)
    fac_details = snap.get("faculty_details") if isinstance(snap.get("faculty_details"), dict) else None
    return CourseResponse(
        id=course.id,
        course_name=course.course_name,
        course_code=course.course_code or "",
        semester=course.semester or "",
        status=course.status or "draft",
        program=course.program,
        academic_year=course.academic_year,
        department=course.department,
        cluster_id=course.cluster_id,
        teaching_hours=course.teaching_hours,
        credits=course.credits,
        prerequisites=course.prerequisites,
        faculty_name=fac_name,
        office_hours=oh_list,
        syllabus_path=course.syllabus_path,
        confirmed_structure_facts=confirmed_facts,
        approved_detailed_syllabus_id=str(approved_ds_id) if approved_ds_id else None,
        faculty_details=fac_details,
    )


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
    from app.services.review_workflow_service import get_user_roles

    if "faculty" not in get_user_roles(db, user):
        raise HTTPException(status_code=403, detail="Faculty role required to create courses")
    resolved_faculty = (
        body.faculty_name.strip()
        if body.faculty_name and body.faculty_name.strip()
        else (user.full_name.strip() if user and user.full_name and user.full_name.strip() else None)
    )
    resolved_dept = (
        body.department.strip()
        if body.department and body.department.strip()
        else (user.department.strip() if user and user.department and user.department.strip() else None)
    )
    cleaned_oh = _normalize_office_hours(body.office_hours)
    initial_snapshot: dict[str, Any] = {
        "course": {
            "course_name": body.course_name,
            "course_code": body.code,
            "semester": body.semester,
            "program": body.program,
            "academic_year": body.academic_year,
            "department": resolved_dept,
            "teaching_hours": body.teaching_hours,
            "credits": body.credits,
            "prerequisites": body.prerequisites,
            "faculty_name": resolved_faculty,
            "office_hours": cleaned_oh,
        },
        "faculty_name": resolved_faculty,
        "office_hours": cleaned_oh,
    }
    if isinstance(body.confirmed_structure_facts, dict) and body.confirmed_structure_facts.get("confirmed"):
        initial_snapshot["confirmed_structure_facts"] = body.confirmed_structure_facts
        cf_course = body.confirmed_structure_facts.get("course") or {}
        if cf_course.get("vertical"):
            initial_snapshot["course"]["vertical"] = cf_course.get("vertical")
        if body.confirmed_structure_facts.get("paired_lab_course"):
            initial_snapshot["course"]["paired_lab_course"] = body.confirmed_structure_facts.get("paired_lab_course")
        if body.confirmed_structure_facts.get("assessment"):
            initial_snapshot["course"]["structure_assessment"] = body.confirmed_structure_facts.get("assessment")
    if body.approved_detailed_syllabus_id:
        initial_snapshot["approved_detailed_syllabus_id"] = body.approved_detailed_syllabus_id
    if isinstance(body.faculty_details, dict):
        initial_snapshot["faculty_details"] = body.faculty_details
        if body.faculty_details.get("cluster_mentor"):
            initial_snapshot["cluster_mentor"] = body.faculty_details["cluster_mentor"]
            initial_snapshot["course"]["cluster_mentor"] = body.faculty_details["cluster_mentor"]
        if body.faculty_details.get("semester_start_date") or body.faculty_details.get("semester_end_date"):
            initial_snapshot["semester_duration"] = {
                "from_date": body.faculty_details.get("semester_start_date") or "",
                "to_date": body.faculty_details.get("semester_end_date") or "",
                "total_weeks": "15",
            }
        if body.faculty_details.get("past_results"):
            initial_snapshot["past_results"] = body.faculty_details["past_results"]
        for opt_k, sub_keys in (
            ("vrefer_link", ("vrefer_link", "v_refer_link")),
            ("teams_link", ("teams_link", "microsite_link")),
            ("library_availability", ("library_availability",)),
            ("certifications_done", ("certifications_done",)),
        ):
            opt_val = str(body.faculty_details.get(opt_k) or "").strip()
            if opt_val:
                initial_snapshot[opt_k] = opt_val
                for sk in sub_keys:
                    initial_snapshot["course"][sk] = opt_val
    course = Course(
        user_id=user.id,
        course_name=body.course_name,
        course_code=body.code,
        semester=body.semester,
        program=body.program,
        academic_year=body.academic_year,
        department=resolved_dept,
        teaching_hours=body.teaching_hours,
        credits=body.credits,
        prerequisites=body.prerequisites,
        context_snapshot=initial_snapshot,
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

    return _serialize_course(course, user)


@router.get("", response_model=list[CourseResponse])
def list_courses(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from sqlalchemy import func
    from app.models.detailed_syllabus import DetailedSyllabus

    stmt = select(Course).where(Course.user_id == user.id).order_by(Course.id.desc())
    course_rows = db.execute(stmt).scalars().all()
    approved_ds_map: dict[uuid.UUID, DetailedSyllabus] = {}
    if course_rows:
        cids = [c.id for c in course_rows]
        ds_rows = (
            db.query(DetailedSyllabus)
            .filter(
                DetailedSyllabus.course_id.in_(cids),
                func.lower(DetailedSyllabus.status) == "approved",
            )
            .order_by(DetailedSyllabus.version.desc(), DetailedSyllabus.updated_at.desc())
            .all()
        )
        for d in ds_rows:
            if d.course_id not in approved_ds_map:
                approved_ds_map[d.course_id] = d
    return [_serialize_course(c, user, approved_ds_map=approved_ds_map) for c in course_rows]


@router.get("/{course_id}", response_model=CourseDetailResponse)
def get_course(
    course_id: uuid.UUID,
    include_sections: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _get_owned_course(db, course_id, user)

    sections: dict[str, SectionSummary] = {}
    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    approved_ds_id = snap.get("approved_detailed_syllabus_id")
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

        # Hydrate course_outcomes & nba_annexure consistently from Approved Detailed Syllabus / snapshot
        ds_row = None
        if approved_ds_id:
            try:
                ds_row = db.get(DetailedSyllabus, uuid.UUID(str(approved_ds_id)))
            except Exception:
                ds_row = None
        if ds_row is None:
            ds_row = (
                db.query(DetailedSyllabus)
                .filter(DetailedSyllabus.course_id == course_id, DetailedSyllabus.status == "Approved")
                .order_by(DetailedSyllabus.version.desc())
                .first()
            )
        ds_cos = (ds_row.content or {}).get("course_outcomes") if ds_row and isinstance(ds_row.content, dict) else None
        snap_cos = snap.get("course_outcomes") if isinstance(snap.get("course_outcomes"), list) else None
        cur_co_content = sections["course_outcomes"].content if "course_outcomes" in sections else None
        has_valid_aap_cos = isinstance(cur_co_content, list) and any(isinstance(x, dict) and (x.get("blooms_level") or x.get("bloom_level")) for x in cur_co_content)

        # Pick the richest authoritative CO source so AAP and Detailed Syllabus agree
        resolved_cos = cur_co_content if has_valid_aap_cos else (ds_cos or snap_cos or cur_co_content)
        if isinstance(resolved_cos, list) and resolved_cos:
            if "course_outcomes" in sections:
                sections["course_outcomes"] = SectionSummary(
                    content=resolved_cos,
                    status=sections["course_outcomes"].status,
                    version=sections["course_outcomes"].version,
                    needs_review=sections["course_outcomes"].needs_review,
                )
            else:
                sections["course_outcomes"] = SectionSummary(
                    content=resolved_cos,
                    status="approved" if ds_row else "pending",
                    version=1,
                    needs_review=False,
                )

            co_bloom_set = {
                lvl
                for co in resolved_cos
                if isinstance(co, dict)
                for lvl in normalize_bloom_levels(co.get("blooms_level") or co.get("bloom_level"))
            }
            if "nba_annexure" in sections and isinstance(sections["nba_annexure"].content, dict):
                nba_c = dict(sections["nba_annexure"].content)
                checks = dict(nba_c.get("checks") or {})
                checks["blooms_spread"] = len(co_bloom_set) >= 3
                nba_c["checks"] = checks
                nba_c["bloom_coverage"] = {lvl: (lvl in co_bloom_set) for lvl in CANONICAL_BLOOM_ORDER}
                sections["nba_annexure"] = SectionSummary(
                    content=nba_c,
                    status=sections["nba_annexure"].status,
                    version=sections["nba_annexure"].version,
                    needs_review=sections["nba_annexure"].needs_review,
                )

    fac_name, oh_list = _extract_course_faculty_and_office_hours(course, user)
    confirmed_facts = snap.get("confirmed_structure_facts") if isinstance(snap.get("confirmed_structure_facts"), dict) else None
    fac_details = snap.get("faculty_details") if isinstance(snap.get("faculty_details"), dict) else None
    return CourseDetailResponse(
        id=course.id,
        course_name=course.course_name,
        course_code=course.course_code or "",
        semester=course.semester or "",
        status=course.status or "draft",
        program=course.program,
        academic_year=course.academic_year,
        department=course.department,
        cluster_id=course.cluster_id,
        teaching_hours=course.teaching_hours,
        credits=course.credits,
        prerequisites=course.prerequisites,
        faculty_name=fac_name,
        office_hours=oh_list,
        syllabus_path=course.syllabus_path,
        confirmed_structure_facts=confirmed_facts,
        approved_detailed_syllabus_id=str(approved_ds_id) if approved_ds_id else None,
        faculty_details=fac_details,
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

    faculty_update = update_data.pop("faculty_name", None) if "faculty_name" in update_data else None
    has_faculty_update = "faculty_name" in body.model_fields_set
    office_hours_update = update_data.pop("office_hours", None) if "office_hours" in update_data else None
    has_oh_update = "office_hours" in body.model_fields_set
    structure_facts_update = update_data.pop("confirmed_structure_facts", None) if "confirmed_structure_facts" in update_data else None
    has_structure_update = "confirmed_structure_facts" in body.model_fields_set
    approved_ds_update = update_data.pop("approved_detailed_syllabus_id", None) if "approved_detailed_syllabus_id" in update_data else None
    has_ds_update = "approved_detailed_syllabus_id" in body.model_fields_set
    fac_details_update = update_data.pop("faculty_details", None) if "faculty_details" in update_data else None
    has_fac_details_update = "faculty_details" in body.model_fields_set

    for field, value in update_data.items():
        setattr(course, field, value)

    if has_faculty_update or has_oh_update or has_structure_update or has_ds_update or has_fac_details_update or update_data:
        snap = dict(course.context_snapshot or {})
        c_sub = dict(snap.get("course") or {})
        c_sub.update({
            "course_name": course.course_name,
            "course_code": course.course_code,
            "semester": course.semester,
            "program": course.program,
            "academic_year": course.academic_year,
            "department": course.department,
            "teaching_hours": course.teaching_hours,
            "credits": course.credits,
            "prerequisites": course.prerequisites,
        })
        if has_faculty_update:
            fac_clean = faculty_update.strip() if isinstance(faculty_update, str) and faculty_update.strip() else None
            snap["faculty_name"] = fac_clean
            c_sub["faculty_name"] = fac_clean
            c_sub["faculty_list"] = fac_clean
        if has_oh_update:
            cleaned_oh = _normalize_office_hours(office_hours_update)
            snap["office_hours"] = cleaned_oh
            c_sub["office_hours"] = cleaned_oh
        if has_structure_update and isinstance(structure_facts_update, dict) and structure_facts_update.get("confirmed"):
            snap["confirmed_structure_facts"] = structure_facts_update
            cf_course = structure_facts_update.get("course") or {}
            if cf_course.get("vertical"):
                c_sub["vertical"] = cf_course.get("vertical")
            if structure_facts_update.get("paired_lab_course"):
                c_sub["paired_lab_course"] = structure_facts_update.get("paired_lab_course")
            if structure_facts_update.get("assessment"):
                c_sub["structure_assessment"] = structure_facts_update.get("assessment")
        if has_ds_update:
            snap["approved_detailed_syllabus_id"] = approved_ds_update
        if has_fac_details_update and isinstance(fac_details_update, dict):
            snap["faculty_details"] = fac_details_update
            if fac_details_update.get("cluster_mentor"):
                snap["cluster_mentor"] = fac_details_update["cluster_mentor"]
                c_sub["cluster_mentor"] = fac_details_update["cluster_mentor"]
            if fac_details_update.get("semester_start_date") or fac_details_update.get("semester_end_date"):
                snap["semester_duration"] = {
                    "from_date": fac_details_update.get("semester_start_date") or "",
                    "to_date": fac_details_update.get("semester_end_date") or "",
                    "total_weeks": "15",
                }
            if fac_details_update.get("past_results"):
                snap["past_results"] = fac_details_update["past_results"]
            for opt_k, sub_keys in (
                ("vrefer_link", ("vrefer_link", "v_refer_link")),
                ("teams_link", ("teams_link", "microsite_link")),
                ("library_availability", ("library_availability",)),
                ("certifications_done", ("certifications_done",)),
            ):
                opt_val = str(fac_details_update.get(opt_k) or "").strip()
                if opt_val:
                    snap[opt_k] = opt_val
                    for sk in sub_keys:
                        c_sub[sk] = opt_val
                else:
                    snap.pop(opt_k, None)
                    for sk in sub_keys:
                        c_sub.pop(sk, None)
        snap["course"] = c_sub
        course.context_snapshot = snap

    db.commit()
    db.refresh(course)
    return _serialize_course(course, user)


@router.delete("/{course_id}", status_code=204)
def delete_course(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _get_owned_course(db, course_id, user)
    # Clean up all dependent records across all tables for complete isolation
    db.query(GenerationJob).filter(GenerationJob.course_id == course_id).delete()
    db.query(DetailedSyllabus).filter(DetailedSyllabus.course_id == course_id).delete()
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
