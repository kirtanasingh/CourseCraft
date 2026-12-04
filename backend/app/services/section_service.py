"""
Business logic behind the Phase 3 review/edit loop. Routes stay thin;
everything that touches versioning + cascade flagging lives here so it's
testable without spinning up FastAPI.
"""

import uuid
from typing import Optional, Any

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.aap_section import AAPSection
from app.models.section_version import SectionVersion
from app.services.cascade_service import flag_dependents
from app.services.orchestrator import run_single_agent, RegenerationError


class SectionNotFound(Exception):
    pass


def get_section(db: Session, course_id: uuid.UUID, section_key: str) -> AAPSection:
    stmt = (
        select(AAPSection)
        .where(AAPSection.course_id == course_id, AAPSection.section_key == section_key)
        .order_by(AAPSection.approved.desc(), AAPSection.updated_at.desc(), AAPSection.created_at.desc())
    )
    section = db.execute(stmt).scalars().first()
    if not section:
        raise SectionNotFound(f"No section '{section_key}' for course {course_id}")
    return section


def get_section_by_key(db: Session, course_id: uuid.UUID, section_key: str) -> Optional[AAPSection]:
    stmt = (
        select(AAPSection)
        .where(AAPSection.course_id == course_id, AAPSection.section_key == section_key)
        .order_by(AAPSection.approved.desc(), AAPSection.updated_at.desc(), AAPSection.created_at.desc())
    )
    return db.execute(stmt).scalars().first()


def _snapshot_version(db: Session, section: AAPSection, edit_type: str, edited_by: Optional[uuid.UUID]) -> None:
    db.add(
        SectionVersion(
            section_id=section.id,
            version_number=section.version,
            content=section.content,
            edit_type=edit_type,
            edited_by=edited_by,
        )
    )


def apply_faculty_edit(
    db: Session,
    course_id: uuid.UUID,
    section_key: str,
    new_content: dict,
    edited_by: uuid.UUID,
) -> tuple[AAPSection, list[str]]:
    """Faculty overwrites a section's content. Bumps the version, snapshots
    history, flags downstream sections as needing review, and returns the
    updated section plus the list of newly-flagged section keys."""
    section = get_section(db, course_id, section_key)

    section.content = new_content
    section.faculty_override = True
    section.status = "faculty_edited"
    section.version += 1

    _snapshot_version(db, section, edit_type="faculty_edit", edited_by=edited_by)

    flagged_keys = flag_dependents(section_key)
    for key in flagged_keys:
        dependent = get_section_by_key(db, course_id, key)
        if dependent and dependent.status not in ("faculty_edited",):
            dependent.status = "needs_review"
            dependent.approved = False

    db.commit()
    db.refresh(section)
    return section, flagged_keys


def approve_section(db: Session, course_id: uuid.UUID, section_key: str) -> AAPSection:
    section = get_section(db, course_id, section_key)
    section.status = "approved"
    section.approved = True
    db.commit()
    db.refresh(section)
    return section


def get_document_section(db: Session, course_id: uuid.UUID, doc_type: str, section_key: str) -> AAPSection:
    stmt = (
        select(AAPSection)
        .where(
            AAPSection.course_id == course_id,
            AAPSection.document_type == doc_type,
            AAPSection.section_key == section_key,
        )
        .order_by(AAPSection.approved.desc(), AAPSection.updated_at.desc(), AAPSection.created_at.desc())
    )
    section = db.execute(stmt).scalars().first()
    if not section:
        from app.models.course import Course
        from app.services.document_prefill_service import prefill_document_sections
        course = db.get(Course, course_id)
        if course:
            prefill_document_sections(db, course, doc_type)
            section = db.execute(stmt).scalars().first()
    if not section:
        raise SectionNotFound(f"No section '{section_key}' in document '{doc_type}' for course {course_id}")
    return section


def apply_document_faculty_edit(
    db: Session,
    course_id: uuid.UUID,
    doc_type: str,
    section_key: str,
    new_content: Any,
    edited_by: uuid.UUID,
) -> AAPSection:
    from app.models.course import Course
    section = get_document_section(db, course_id, doc_type, section_key)
    course = db.get(Course, course_id)

    if doc_type == "mapping" and section_key == "curriculum_mapping":
        from app.services.catalogue_service import get_catalogue
        from app.services.mapping_engine import derive_curriculum_mappings, validate_mapping_chain
        cat = get_catalogue(course.program if course else None)
        chain = new_content.get("chain") if isinstance(new_content, dict) and "chain" in new_content else new_content
        if cat and isinstance(chain, dict):
            ctx_snap = dict(course.context_snapshot or {}) if course else {}
            derived = derive_curriculum_mappings(chain, ctx_snap, cat)
            val = validate_mapping_chain(chain, ctx_snap, cat)
            chain["approved"] = False
            chain["faculty_edited"] = True
            chain["status"] = "faculty_edited"
            new_content = {
                "chain": chain,
                "derived": derived,
                "catalogue": cat,
                "validation": val,
                "status": "faculty_edited",
            }
            if course:
                ctx_snap["curriculum_mapping"] = chain
                ctx_snap["derived_mappings"] = derived
                course.context_snapshot = ctx_snap

            # Invalidate dependent document mapping sections: set to needs_review
            dep_keys = [
                ("aap", "mapping_matrix"),
                ("aap", "nba_annexure"),
                ("detailed_syllabus", "mappings"),
                ("detailed_syllabus", "performance_indicators"),
                ("handbook", "learning_outcomes_criteria"),
            ]
            for dep_doc, dep_key in dep_keys:
                stmt = (
                    select(AAPSection)
                    .where(
                        AAPSection.course_id == course_id,
                        AAPSection.document_type == dep_doc,
                        AAPSection.section_key == dep_key,
                    )
                    .order_by(AAPSection.approved.desc(), AAPSection.updated_at.desc())
                )
                dep_sec = db.execute(stmt).scalars().first()
                if dep_sec:
                    dep_sec.status = "needs_review"
                    dep_sec.approved = False
                    dep_sec.needs_review = True
                    if isinstance(dep_sec.content, dict):
                        dep_sec.content["flag_reason"] = "Curriculum mapping was edited by faculty; recomputed matrix requires document regeneration."
                    # Also update content with fresh derived mapping data
                    if dep_key == "mappings" and isinstance(dep_sec.content, dict):
                        dep_sec.content["co_lo_mapping"] = [{"co_id": co, "lo_mapped": los} for co, los in derived.get("co_to_los", {}).items()]
                        dep_sec.content["lo_po_mapping"] = derived.get("lo_po_mapping", [])
                        dep_sec.content["lo_pso_mapping"] = derived.get("lo_pso_mapping", [])
                        dep_sec.content["co_po_mapping"] = [{"co_id": co, "mappings": m} for co, m in derived.get("co_po_matrix", {}).items()]
                        dep_sec.content["co_pso_mapping"] = [{"co_id": co, "mappings": m} for co, m in derived.get("co_pso_matrix", {}).items()]
                        dep_sec.content["aggregation_mode"] = derived.get("aggregation_mode", "n_over_N")
                        dep_sec.content["denominator"] = derived.get("denominator", 0)
                        dep_sec.content["co_po_denominator"] = derived.get("co_po_denominator", 0)
                        dep_sec.content["co_pso_denominator"] = derived.get("co_pso_denominator", 0)
                    elif dep_key == "mapping_matrix":
                        dep_sec.content = [
                            {
                                "co_id": co,
                                "po_mappings": derived.get("co_po_matrix", {}).get(co, {}),
                                "pso_mappings": derived.get("co_pso_matrix", {}).get(co, {}),
                            }
                            for co in derived.get("co_keys", [])
                        ]
                    elif dep_key == "performance_indicators":
                        dep_sec.content = [
                            {"pi_code": f"PI {p['id']}", "level": str(p.get("blooms_level") or "Apply").title(), "statement": p.get("text", "")}
                            for p in derived.get("active_pis", [])
                        ]
                    elif dep_key == "learning_outcomes_criteria":
                        dep_sec.content = derived.get("handbook_outcomes_criteria", [])

    section.content = new_content
    section.faculty_override = True
    section.status = "faculty_edited"
    section.approved = False
    section.version += 1
    _snapshot_version(db, section, edit_type="faculty_edit", edited_by=edited_by)
    db.commit()
    db.refresh(section)
    return section


OPTIONAL_OR_AUTO_FIELDS = {
    "page_no", "edition", "year", "practical_marks", "sub_num", "na_intended",
    "self_study_hours", "lab_facilities", "pedagogical_activities", "venue", "proportion", "guide_type",
    "from_time", "to_time", "total_time", "exam_duration", "general_remarks", "compliance_summary",
    "modifications_needed", "paper_setter_name", "dated_signature_date", "cluster_mentor_name", "hod_name",
    "choice_rule", "textbook_references", "reference_books", "modifications_required", "remarks",
    "assessment_criteria", "modified_question", "criteria", "po_justifications", "justification",
    "comments", "notes", "badge", "approved_by", "hours_based_rule", "flag_reason", "regenerate_error",
    "subtopic", "archetype", "category", "source_file", "source_page", "model_answer_outline",
    "marking_rubric", "solution_outline", "author", "authors", "publisher",
    # Blank CO-PO / CO-PSO matrix cells are valid by design (empty cell stays blank "")
    "co_po", "co_pso", "co_po_matrix", "co_pso_matrix", "co_po_levels", "co_pso_levels",
    "co_po_binary", "co_pso_binary", "po_mappings", "pso_mappings",
    "PO1", "PO2", "PO3", "PO4", "PO5", "PO6", "PO7", "PO8", "PO9", "PO10", "PO11", "PO12",
    "PSO1", "PSO2", "PSO3", "primary_pi_id", "primary_po", "primary_pso",
    "co_to_los", "co_lo_pi_text", "faculty_name", "office_hours",
    # Editable Review Hub resource / foundation / comparison row fields (empty/'--' optional)
    "semester", "topics", "modules", "available_in_library", "url", "course_url",
    "evidence_quote", "student_internship", "student_placement", "faculty_internship",
    "date_of_delivery", "hours", "done_on", "proposed_on", "duration", "certificate",
    "relevance", "note", "vrefer_link", "teams_link", "cluster_mentor",
}


def _is_acceptable_str(s: str) -> bool:
    s_clean = s.strip().lower()
    return (
        s_clean in ("auto", "not found in marking scheme", "-", "--", "none")
        or s_clean.startswith((
            "na:", "na (", "na -", "n/a:", "n/a (", "n/a -",
            "no pis available", "auto-generated", "faculty to enter", "faculty to confirm", "faculty to add",
        ))
    )


def validate_section_approvable(section: AAPSection) -> None:
    """Validates that a section has required fields filled or confirmed with 'na_intended'.
    Auto-computed fields (e.g. page_no='auto') and optional fields never block approval."""
    content = section.content
    if content is None:
        raise ValueError(f"Section '{section.section_key}' has no content.")

    if isinstance(content, dict) and content.get("na_intended"):
        return

    if section.section_key in (
        "course_foundations",
        "section_4_resources",
        "section_10_activity_comparison",
        "verification_audit",
    ):
        return

    def _check_item(item: Any, path: str):
        if isinstance(item, dict):
            if item.get("na_intended"):
                return
            for k, v in item.items():
                if k in OPTIONAL_OR_AUTO_FIELDS:
                    continue
                if isinstance(v, str) and _is_acceptable_str(v):
                    continue
                if v is None or v == "" or v == "NA":
                    raise ValueError(
                        f"Section '{section.section_key}' field '{k}' is empty or NA. "
                        f"Please fill it in or tick 'NA is intended' before approving."
                    )
                _check_item(v, f"{path}.{k}")
        elif isinstance(item, list):
            for idx, el in enumerate(item):
                _check_item(el, f"{path}[{idx}]")

    _check_item(content, section.section_key)


def approve_document_section(
    db: Session, course_id: uuid.UUID, doc_type: str, section_key: str
) -> AAPSection:
    from app.models.course import Course
    section = get_document_section(db, course_id, doc_type, section_key)

    if doc_type == "mapping" and section_key == "curriculum_mapping":
        val = section.content.get("validation") if isinstance(section.content, dict) else None
        if val and not val.get("is_valid"):
            err_msg = "; ".join(val.get("errors", ["Mapping validation failed"]))
            raise ValueError(f"Cannot approve mapping with blocking errors: {err_msg}")
        derived = section.content.get("derived") if isinstance(section.content, dict) else {}
        po6_12_checks = (val.get("po6_12_checks") if val else None) or (derived.get("po6_12_checks") if derived else None) or []
        for chk in po6_12_checks:
            if chk.get("status") == "missing":
                chk["status"] = "auto_approved"
        # Mark chain approved
        if isinstance(section.content, dict):
            if "chain" in section.content and isinstance(section.content["chain"], dict):
                section.content["chain"]["approved"] = True
            section.content["status"] = "approved"
            section.content["approved_by"] = "system-auto"
            section.content["badge"] = "Auto-approved"
            course = db.get(Course, course_id)
            if course and isinstance(course.context_snapshot, dict):
                ctx_snap = dict(course.context_snapshot)
                ctx_snap["curriculum_mapping"] = section.content.get("chain")
                ctx_snap["derived_mappings"] = derived
                course.context_snapshot = ctx_snap

    # Mapping must NEVER block dependent documents: auto-approve mapping if pending
    if doc_type in ("aap", "detailed_syllabus", "handbook") and section_key in ("mapping_matrix", "mappings", "learning_outcomes_criteria"):
        stmt = (
            select(AAPSection)
            .where(
                AAPSection.course_id == course_id,
                AAPSection.document_type == "mapping",
                AAPSection.section_key == "curriculum_mapping",
            )
            .order_by(AAPSection.approved.desc(), AAPSection.updated_at.desc(), AAPSection.created_at.desc())
        )
        map_sec = db.execute(stmt).scalars().first()
        if map_sec and not map_sec.approved:
            map_sec.status = "approved"
            map_sec.approved = True
            if isinstance(map_sec.content, dict):
                map_sec.content["status"] = "approved"
                map_sec.content["approved_by"] = "system-auto"
                map_sec.content["badge"] = "Auto-approved"
            db.commit()

    validate_section_approvable(section)

    section.status = "approved"
    section.approved = True
    section.needs_review = False
    db.commit()
    db.refresh(section)
    return section


def approve_all_document_sections(
    db: Session, course_id: uuid.UUID, doc_type: str
) -> list[AAPSection]:
    from app.models.course import Course
    from app.services.document_prefill_service import prefill_document_sections

    course = db.query(Course).filter(Course.id == course_id).first()
    # Mapping must NEVER block dependent documents: auto-approve mapping if pending
    if doc_type in ("aap", "detailed_syllabus", "handbook"):
        stmt = (
            select(AAPSection)
            .where(
                AAPSection.course_id == course_id,
                AAPSection.document_type == "mapping",
                AAPSection.section_key == "curriculum_mapping",
            )
            .order_by(AAPSection.approved.desc(), AAPSection.updated_at.desc(), AAPSection.created_at.desc())
        )
        map_sec = db.execute(stmt).scalars().first()
        if map_sec and not map_sec.approved:
            map_sec.status = "approved"
            map_sec.approved = True
            if isinstance(map_sec.content, dict):
                map_sec.content["status"] = "approved"
                map_sec.content["approved_by"] = "system-auto"
                map_sec.content["badge"] = "Auto-approved"
            db.commit()

    # Prefill or refresh sections for this doc_type
    if course:
        prefill_document_sections(db, course, doc_type)

    stmt = (
        select(AAPSection)
        .where(
            AAPSection.course_id == course_id,
            AAPSection.document_type == doc_type,
        )
        .order_by(AAPSection.approved.desc(), AAPSection.updated_at.desc(), AAPSection.created_at.asc())
    )
    raw_sections = list(db.execute(stmt).scalars().all())

    # In-memory deduplication by section_key keeping the latest/approved section
    sec_dict = {}
    for s in raw_sections:
        if s.section_key not in sec_dict or (s.approved and not sec_dict[s.section_key].approved):
            sec_dict[s.section_key] = s
    sections = list(sec_dict.values())

    if doc_type == "mapping":
        for s in sections:
            if s.section_key == "curriculum_mapping":
                if isinstance(s.content, dict):
                    if "chain" in s.content and isinstance(s.content["chain"], dict):
                        s.content["chain"]["approved"] = True
                    s.content["status"] = "approved"
                    s.content["approved_by"] = "system-auto"
                    s.content["badge"] = "Auto-approved"
                    if course and isinstance(course.context_snapshot, dict):
                        ctx_snap = dict(course.context_snapshot)
                        ctx_snap["curriculum_mapping"] = s.content.get("chain")
                        ctx_snap["derived_mappings"] = s.content.get("derived")
                        course.context_snapshot = ctx_snap

    # Validate each section is approvable
    for s in sections:
        validate_section_approvable(s)

    for s in sections:
        s.status = "approved"
        s.approved = True
        s.needs_review = False
    db.commit()
    # Single batched reload instead of N sequential db.refresh(s) round-trips
    reloaded = list(
        db.execute(
            select(AAPSection)
            .where(
                AAPSection.course_id == course_id,
                AAPSection.document_type == doc_type,
                AAPSection.id.in_([s.id for s in sections]),
            )
        ).scalars().all()
    )
    return reloaded or sections



def regenerate_section(
    db: Session,
    course_id: uuid.UUID,
    section_key: str,
    instruction: Optional[str],
    triggered_by: uuid.UUID,
) -> AAPSection:
    """Re-runs the real agent responsible for this section key via the
    orchestrator, using the course's saved context_snapshot as input.

    Some agents produce more than one section at once (e.g. regenerating
    course_outcomes also refreshes learning_outcomes, since A4 writes both).
    Every affected section gets its own version snapshot and, where it has
    downstream dependents, its own cascade flagging — not just the section
    the caller asked for.

    Raises RegenerationError (converted to HTTP 409 by the route) if no full
    generation has ever completed for this course, since there's no
    context_snapshot to regenerate from yet.
    """
    section = get_section(db, course_id, section_key)  # 404s early if the key doesn't exist at all

    updated_content_by_key = run_single_agent(db, course_id, section_key, instruction=instruction)

    for key, new_content in updated_content_by_key.items():
        target = get_section_by_key(db, course_id, key)
        if not target:
            continue  # section row doesn't exist yet (e.g. never generated) — nothing to update

        target.content = new_content
        target.faculty_override = False
        target.status = "generated"
        target.needs_review = False
        target.version += 1
        _snapshot_version(db, target, edit_type="agent_regenerated", edited_by=triggered_by)

        for dependent_key in flag_dependents(key):
            dependent = get_section_by_key(db, course_id, dependent_key)
            if dependent and dependent.status != "faculty_edited":
                dependent.needs_review = True

    db.commit()
    db.refresh(section)
    return section


def restore_version(
    db: Session, course_id: uuid.UUID, section_key: str, version_number: int, restored_by: uuid.UUID
) -> AAPSection:
    section = get_section(db, course_id, section_key)

    stmt = select(SectionVersion).where(
        SectionVersion.section_id == section.id, SectionVersion.version_number == version_number
    )
    old_version = db.execute(stmt).scalar_one_or_none()
    if not old_version:
        raise SectionNotFound(f"Version {version_number} not found for section '{section_key}'")

    section.content = old_version.content
    section.version += 1
    section.status = "faculty_edited"
    section.faculty_override = True

    _snapshot_version(db, section, edit_type="restored", edited_by=restored_by)

    db.commit()
    db.refresh(section)
    return section


def list_versions(db: Session, course_id: uuid.UUID, section_key: str) -> list[SectionVersion]:
    section = get_section(db, course_id, section_key)
    stmt = (
        select(SectionVersion)
        .where(SectionVersion.section_id == section.id)
        .order_by(SectionVersion.version_number.desc())
    )
    return list(db.execute(stmt).scalars().all())
