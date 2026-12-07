"""
Phase 1 Assignment Batch Service:
- Faculty RBAC & course ownership checks
- Auto-fetching canonical course, Detailed Syllabus, CO/LO/Resource counts & ISA marks
- Creating anonymous cohort batches, divisions, student slots, and initial v1 history rows
- Explicit Phase 2+ boundary stubs for design generation, DOCX rendering, ZIP/Excel, and PDF on demand
"""

from __future__ import annotations

import secrets
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.api.routes.structure import load_saved_structure_facts_for_course
from app.models.aap_section import AAPSection
from app.models.assignment import (
    AssignmentBatch,
    AssignmentDivision,
    AssignmentItem,
    AssignmentItemVersion,
)
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.user import User
from app.schemas.assignment import (
    AssignmentBatchCreateRequest,
    CourseAssignmentSummaryResponse,
    ModuleSummaryItem,
)
from app.services.review_workflow_service import get_user_roles

SUGGESTED_DEFAULT_MARKS = 15


def format_student_identifier(division_name: str, student_index: int) -> str:
    """Format canonical anonymous identifier: '<Division> – Student <k>'."""
    clean_div = " ".join(division_name.strip().split())
    return f"{clean_div} \u2013 Student {student_index}"


def require_faculty_role(db: Session, user: User) -> None:
    """Reject mentor-only or non-faculty users with HTTP 403."""
    roles = get_user_roles(db, user)
    if "faculty" not in roles:
        raise HTTPException(
            status_code=403,
            detail="Faculty role required to access Assignment Generator.",
        )


def get_owned_course_for_assignment(db: Session, course_id: uuid.UUID, user: User) -> Course:
    require_faculty_role(db, user)
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    if course.user_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this course.")
    return course


def get_owned_batch(db: Session, batch_id: uuid.UUID, user: User) -> AssignmentBatch:
    require_faculty_role(db, user)
    batch = db.get(AssignmentBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Assignment batch not found")
    if batch.user_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this assignment batch.")
    return batch


def _extract_isa_marks(facts: Optional[Dict[str, Any]]) -> Optional[int]:
    if not isinstance(facts, dict):
        return None
    assessment = facts.get("assessment")
    if isinstance(assessment, dict):
        for key in ("isa", "isa_marks", "ia", "internal_assessment", "term_work"):
            val = assessment.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return int(val)
        theory = assessment.get("theory")
        if isinstance(theory, dict):
            val = theory.get("isa") or theory.get("isa_marks")
            if isinstance(val, (int, float)) and val > 0:
                return int(val)
    c_facts = facts.get("course")
    if isinstance(c_facts, dict):
        for key in ("isa", "isa_marks"):
            val = c_facts.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return int(val)
    return None


def _count_verified_resources(content: Dict[str, Any]) -> int:
    count = 0
    for key in ("textbooks", "reference_books"):
        items = content.get(key)
        if isinstance(items, list):
            count += sum(1 for item in items if item)
    online_refs = content.get("online_references")
    if isinstance(online_refs, list):
        for ref in online_refs:
            if isinstance(ref, dict) and (ref.get("url") or ref.get("link")):
                count += 1
            elif isinstance(ref, str) and ref.strip():
                count += 1
    return count


def build_course_assignment_summary(
    db: Session,
    course: Course,
) -> CourseAssignmentSummaryResponse:
    """Gather all verified syllabus, CO/LO, resource, and structure facts for a course."""
    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}

    approved_ds = (
        db.query(DetailedSyllabus)
        .filter(DetailedSyllabus.course_id == course.id, DetailedSyllabus.status == "Approved")
        .order_by(DetailedSyllabus.version.desc())
        .first()
    )
    draft_ds = (
        db.query(DetailedSyllabus)
        .filter(DetailedSyllabus.course_id == course.id, DetailedSyllabus.status != "Approved")
        .order_by(DetailedSyllabus.version.desc())
        .first()
    )
    active_ds = approved_ds or draft_ds
    ds_content: Dict[str, Any] = active_ds.content if (active_ds and isinstance(active_ds.content, dict)) else {}

    # Fallback module/CO extraction from AAPSection / context_snapshot when DetailedSyllabus isn't created yet
    aap_rows = (
        db.query(AAPSection)
        .filter(
            AAPSection.course_id == course.id,
            AAPSection.section_key.in_(["course_outcomes", "syllabus_analysis", "course_info"]),
        )
        .all()
    )
    aap_map = {r.section_key: r.content for r in aap_rows}

    raw_modules = ds_content.get("modules")
    if not isinstance(raw_modules, list) and isinstance(aap_map.get("syllabus_analysis"), dict):
        raw_modules = aap_map["syllabus_analysis"].get("modules")
    if not isinstance(raw_modules, list):
        raw_modules = snap.get("modules") if isinstance(snap.get("modules"), list) else []

    modules_list: List[ModuleSummaryItem] = []
    for idx, mod in enumerate(raw_modules, start=1):
        if isinstance(mod, dict):
            title = str(mod.get("title") or mod.get("module_name") or mod.get("name") or f"Module {idx}").strip()
            num = mod.get("module_number") or mod.get("number") or idx
            hrs = mod.get("hours") or mod.get("contact_hours")
            try:
                num_int = int(num)
            except Exception:
                num_int = idx
            try:
                hrs_flt = float(hrs) if hrs is not None else None
            except Exception:
                hrs_flt = None
            modules_list.append(ModuleSummaryItem(module_number=num_int, title=title, hours=hrs_flt))
        elif isinstance(mod, str) and mod.strip():
            modules_list.append(ModuleSummaryItem(module_number=idx, title=mod.strip(), hours=None))

    raw_cos = ds_content.get("course_outcomes")
    if not isinstance(raw_cos, list):
        raw_cos = aap_map.get("course_outcomes") if isinstance(aap_map.get("course_outcomes"), list) else None
    if not isinstance(raw_cos, list):
        raw_cos = snap.get("course_outcomes") if isinstance(snap.get("course_outcomes"), list) else []

    co_codes: List[str] = []
    for idx, co in enumerate(raw_cos, start=1):
        if isinstance(co, dict):
            code = str(co.get("code") or co.get("co_code") or f"CO{idx}").strip()
            co_codes.append(code)
        elif isinstance(co, str) and co.strip():
            co_codes.append(f"CO{idx}")

    raw_los = ds_content.get("learning_outcomes")
    los_count = len(raw_los) if isinstance(raw_los, list) else 0
    verified_resources_count = _count_verified_resources(ds_content)

    confirmed_facts = load_saved_structure_facts_for_course(db, course)
    has_confirmed_structure = bool(confirmed_facts and confirmed_facts.get("confirmed"))
    isa_marks = _extract_isa_marks(confirmed_facts) if has_confirmed_structure else None

    if isa_marks is not None:
        default_total_marks = isa_marks
        marks_suggested = False
        marks_source = "programme_structure_isa"
    else:
        default_total_marks = SUGGESTED_DEFAULT_MARKS
        marks_suggested = True
        marks_source = "suggested"

    missing_notes: List[str] = []
    if not modules_list:
        missing_notes.append("No syllabus modules found yet. Generate or import a Detailed Syllabus first for deeper topic grounding.")
    if not co_codes:
        missing_notes.append("Course Outcomes (COs) are not yet defined for this course.")
    if los_count == 0 and active_ds is None:
        missing_notes.append("Learning Outcomes (LOs) and verified references require a Detailed Syllabus draft or approval.")
    if not has_confirmed_structure or isa_marks is None:
        missing_notes.append(
            f"Confirmed Programme Structure ISA marks were not found; total marks default to {SUGGESTED_DEFAULT_MARKS} (suggested) unless edited."
        )

    code_label = (course.course_code or "").strip()
    name_label = (course.course_name or "").strip()
    course_heading = f"{code_label} – {name_label}".strip(" –") if (code_label or name_label) else "Course Assignment"
    suggested_title = f"{course_heading} Personalised Assignment"

    if modules_list:
        if len(modules_list) == 1:
            suggested_module_scope = f"Module {modules_list[0].module_number}: {modules_list[0].title}"
        else:
            suggested_module_scope = f"Modules 1–{len(modules_list)} ({name_label or code_label})"
    else:
        suggested_module_scope = "Full Course Scope"

    return CourseAssignmentSummaryResponse(
        course_id=course.id,
        course_code=code_label,
        course_name=name_label,
        semester=course.semester or "",
        program=course.program,
        department=course.department,
        academic_year=course.academic_year,
        credits=course.credits,
        teaching_hours=course.teaching_hours,
        has_approved_detailed_syllabus=approved_ds is not None,
        has_draft_detailed_syllabus=draft_ds is not None,
        has_confirmed_structure=has_confirmed_structure,
        modules_count=len(modules_list),
        modules=modules_list,
        cos_count=len(co_codes),
        co_codes=co_codes,
        los_count=los_count,
        verified_resources_count=verified_resources_count,
        isa_marks=isa_marks,
        default_total_marks=default_total_marks,
        marks_suggested=marks_suggested,
        marks_source=marks_source,
        suggested_title=suggested_title,
        suggested_module_scope=suggested_module_scope,
        suggested_duration="1 week from date of issue",
        missing_notes=missing_notes,
    )


def create_assignment_batch(
    db: Session,
    user: User,
    payload: AssignmentBatchCreateRequest,
) -> Tuple[AssignmentBatch, Course]:
    """Validate ownership/inputs and create a persisted anonymous cohort batch."""
    course = get_owned_course_for_assignment(db, payload.course_id, user)
    summary = build_course_assignment_summary(db, course)

    title = (payload.title or "").strip() or summary.suggested_title
    module_scope = (payload.module_scope or "").strip() or summary.suggested_module_scope
    duration = (payload.duration or "").strip() or summary.suggested_duration
    mode = (payload.mode or "").strip() or "Individual"
    assignment_type = (payload.assignment_type or "").strip() or None
    co_target = (payload.co_target or "").strip() or None
    issue_date = (payload.issue_date or "").strip() or None
    deadline_date = (payload.deadline_date or "").strip() or None

    if payload.total_marks is not None:
        total_marks = payload.total_marks
        marks_suggested = False
        marks_source = "user_override"
    else:
        total_marks = summary.default_total_marks
        marks_suggested = summary.marks_suggested
        marks_source = summary.marks_source

    seed = payload.allocator_seed if payload.allocator_seed is not None else secrets.randbelow(2_147_483_646) + 1
    total_students = sum(d.student_count for d in payload.divisions)

    batch = AssignmentBatch(
        course_id=course.id,
        user_id=user.id,
        title=title,
        assignment_type=assignment_type,
        module_scope=module_scope,
        co_target=co_target,
        mode=mode,
        total_marks=total_marks,
        marks_suggested=marks_suggested,
        marks_source=marks_source,
        duration=duration,
        issue_date=issue_date,
        deadline_date=deadline_date,
        extra_options=payload.extra_options,
        allocator_seed=seed,
        status="created",
        total_students=total_students,
    )
    db.add(batch)
    db.flush()

    global_idx = 0
    for div_idx, div_in in enumerate(payload.divisions, start=1):
        division = AssignmentDivision(
            batch_id=batch.id,
            division_index=div_idx,
            division_name=div_in.division_name,
            student_count=div_in.student_count,
        )
        db.add(division)
        db.flush()

        for student_idx in range(1, div_in.student_count + 1):
            global_idx += 1
            ident = format_student_identifier(div_in.division_name, student_idx)
            item = AssignmentItem(
                batch_id=batch.id,
                division_id=division.id,
                global_index=global_idx,
                division_student_index=student_idx,
                student_identifier=ident,
                current_version=1,
                status="pending_design",
            )
            db.add(item)
            db.flush()

            ver = AssignmentItemVersion(
                item_id=item.id,
                version=1,
                created_by_action="batch_created",
            )
            db.add(ver)

    db.commit()
    db.refresh(batch)
    return batch, course


# ---------------------------------------------------------------------------
# Phase 2+ Service Stubs (intentionally unimplemented in Phase 1)
# ---------------------------------------------------------------------------


def run_design_step_stub(batch_id: uuid.UUID) -> None:
    raise NotImplementedError("Phase 2: LLM Assignment Design Step is not implemented yet.")


def render_batch_documents_stub(batch_id: uuid.UUID) -> None:
    raise NotImplementedError("Phase 2: Per-student scenario rendering & DOCX/ZIP builders are not implemented yet.")


def render_item_pdf_stub(item_id: uuid.UUID) -> None:
    raise NotImplementedError("Phase 2+: On-demand single-item PDF conversion is not implemented yet.")
