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
    stmt = select(AAPSection).where(
        AAPSection.course_id == course_id, AAPSection.section_key == section_key
    )
    section = db.execute(stmt).scalar_one_or_none()
    if not section:
        raise SectionNotFound(f"No section '{section_key}' for course {course_id}")
    return section


def get_section_by_key(db: Session, course_id: uuid.UUID, section_key: str) -> Optional[AAPSection]:
    stmt = select(AAPSection).where(
        AAPSection.course_id == course_id, AAPSection.section_key == section_key
    )
    return db.execute(stmt).scalar_one_or_none()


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
    stmt = select(AAPSection).where(
        AAPSection.course_id == course_id,
        AAPSection.document_type == doc_type,
        AAPSection.section_key == section_key,
    )
    section = db.execute(stmt).scalar_one_or_none()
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
    section = get_document_section(db, course_id, doc_type, section_key)
    section.content = new_content
    section.faculty_override = True
    section.status = "faculty_edited"
    section.version += 1
    _snapshot_version(db, section, edit_type="faculty_edit", edited_by=edited_by)
    db.commit()
    db.refresh(section)
    return section


def approve_document_section(
    db: Session, course_id: uuid.UUID, doc_type: str, section_key: str
) -> AAPSection:
    section = get_document_section(db, course_id, doc_type, section_key)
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

    stmt = select(AAPSection).where(
        AAPSection.course_id == course_id,
        AAPSection.document_type == doc_type,
    )
    sections = list(db.execute(stmt).scalars().all())
    if not sections:
        course = db.query(Course).filter(Course.id == course_id).first()
        if course:
            sections = prefill_document_sections(db, course, doc_type)

    for s in sections:
        s.status = "approved"
        s.approved = True
        s.needs_review = False
    db.commit()
    for s in sections:
        db.refresh(s)
    return sections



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
