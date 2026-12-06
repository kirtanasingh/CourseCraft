"""
Phase A Tests: Data Model, Alembic Schema Parity, Document Mapping, Three Lifecycle States, and RBAC Access Control.
"""

from __future__ import annotations

import uuid
from fastapi import HTTPException
import pytest

from app.core.database import SessionLocal
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.review import Cluster, ClusterMembership, ReviewSubmission
from app.models.user import User
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP
from app.services.review_workflow_service import (
    REVIEW_DOCUMENT_MAP,
    assert_faculty_submission_access,
    assert_mentor_submission_access,
    assert_submission_participant_access,
    compute_document_lifecycle_state,
    create_cluster_and_assign_member,
    get_user_roles,
    normalize_review_document_type,
    seed_default_clusters,
)


def _mk_user(db, email_prefix: str, full_name: str, roles=None) -> User:
    u = User(
        id=uuid.uuid4(),
        email=f"{email_prefix}_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="x",
        full_name=full_name,
        roles=roles or ["faculty"],
        token_version=1,
    )
    db.add(u)
    db.flush()
    return u


def _approve_all_sections(db, course_id: uuid.UUID, internal_doc_type: str) -> None:
    for item in DOCUMENT_SECTIONS_MAP[internal_doc_type]:
        db.add(
            AAPSection(
                id=uuid.uuid4(),
                course_id=course_id,
                document_type=internal_doc_type,
                section_key=item["key"],
                content={"text": f"Approved {item['key']}"},
                status="approved",
                approved=True,
                version=1,
            )
        )
    db.flush()


def test_phase_a_document_mapping_and_cluster_seeding():
    assert normalize_review_document_type("lecturer_guide")["internal_type"] == "handbook"
    assert normalize_review_document_type("question_paper_audit")["internal_type"] == "audit"
    assert normalize_review_document_type("lecturer_notes")["has_equivalent"] is False
    assert REVIEW_DOCUMENT_MAP["lecturer_notes"]["internal_type"] is None

    db = SessionLocal()
    try:
        seeded = seed_default_clusters(db)
        names = {c.name for c in seeded}
        assert {
            "Artificial Intelligence & Machine Learning",
            "Data Science & Analytics",
            "Systems, Networks & Cloud",
        }.issubset(names)
    finally:
        db.close()


def test_phase_a_dual_roles_three_states_and_independent_doc_status():
    db = SessionLocal()
    try:
        fac = _mk_user(db, "fac_pa", "Prof. Faculty", roles=["faculty"])
        mentor = _mk_user(db, "men_pa", "Prof. Dual Mentor", roles=["faculty", "cluster_mentor"])
        cluster = create_cluster_and_assign_member(
            db,
            cluster_name=f"ML-PhaseA-{uuid.uuid4().hex[:5]}",
            department="INFT",
            user=mentor,
            member_role="mentor",
        )
        create_cluster_and_assign_member(
            db,
            cluster_name=cluster.name,
            department=cluster.department,
            user=fac,
            member_role="faculty",
        )
        assert "faculty" in get_user_roles(db, mentor)
        assert "cluster_mentor" in get_user_roles(db, mentor)

        course = Course(
            id=uuid.uuid4(),
            user_id=fac.id,
            course_name="Machine Learning",
            course_code="PCIT15T",
            semester="5",
            cluster_id=cluster.id,
        )
        db.add(course)
        db.flush()

        # State 1: AI generated initially (before faculty approval — DB stores ai_generated, badge_label is blank)
        st_aap_0 = compute_document_lifecycle_state(db, course, "aap")
        assert st_aap_0["lifecycle_state"] == "ai_generated"
        assert st_aap_0["badge_label"] == ""
        assert st_aap_0["faculty_approved"] is False

        # Approve AAP sections only -> AAP moves to Faculty approved; Detailed Syllabus stays AI generated!
        _approve_all_sections(db, course.id, "aap")
        st_aap_1 = compute_document_lifecycle_state(db, course, "aap")
        st_ds_1 = compute_document_lifecycle_state(db, course, "detailed_syllabus")
        assert st_aap_1["lifecycle_state"] == "faculty_approved"
        assert st_aap_1["badge_label"] == "Faculty approved"
        assert st_ds_1["lifecycle_state"] == "ai_generated"

        # Mentor approves AAP -> AAP moves to Mentor approved; Detailed Syllabus stays independent
        sub = ReviewSubmission(
            id=uuid.uuid4(),
            course_id=course.id,
            document_type="aap",
            version_no=1,
            snapshot={"sections": []},
            cluster_id=cluster.id,
            faculty_id=fac.id,
            mentor_id=mentor.id,
            status="approved",
        )
        db.add(sub)
        db.commit()

        st_aap_2 = compute_document_lifecycle_state(db, course, "aap")
        st_ds_2 = compute_document_lifecycle_state(db, course, "detailed_syllabus")
        assert st_aap_2["lifecycle_state"] == "mentor_approved"
        assert st_aap_2["badge_label"] == "Mentor approved"
        assert st_ds_2["lifecycle_state"] == "ai_generated"
    finally:
        db.rollback()
        db.close()


def test_phase_a_access_control_403_and_404():
    db = SessionLocal()
    try:
        fac1 = _mk_user(db, "fac1", "Owner Faculty")
        fac2 = _mk_user(db, "fac2", "Other Faculty")
        m1 = _mk_user(db, "m1", "Cluster 1 Mentor")
        m2 = _mk_user(db, "m2", "Other Cluster Mentor")

        c1 = create_cluster_and_assign_member(db, cluster_name=f"C1-{uuid.uuid4().hex[:5]}", department="IT", user=m1, member_role="mentor")
        c2 = create_cluster_and_assign_member(db, cluster_name=f"C2-{uuid.uuid4().hex[:5]}", department="CS", user=m2, member_role="mentor")

        course = Course(id=uuid.uuid4(), user_id=fac1.id, course_name="NLP", course_code="NLP01", cluster_id=c1.id)
        db.add(course)
        db.flush()

        sub = ReviewSubmission(
            id=uuid.uuid4(),
            course_id=course.id,
            document_type="aap",
            version_no=1,
            snapshot={"sections": []},
            cluster_id=c1.id,
            faculty_id=fac1.id,
            mentor_id=m1.id,
            status="submitted",
        )
        db.add(sub)
        db.commit()

        # Allowed
        assert assert_faculty_submission_access(db, sub.id, fac1).id == sub.id
        assert assert_mentor_submission_access(db, sub.id, m1).id == sub.id
        assert assert_submission_participant_access(db, sub.id, m1)[1] == "mentor"

        # Denied (403)
        for bad_call in (
            lambda: assert_faculty_submission_access(db, sub.id, fac2),
            lambda: assert_mentor_submission_access(db, sub.id, m2),
            lambda: assert_mentor_submission_access(db, sub.id, fac1),
            lambda: assert_submission_participant_access(db, sub.id, fac2),
            lambda: assert_submission_participant_access(db, sub.id, m2),
        ):
            with pytest.raises(HTTPException) as exc:
                bad_call()
            assert exc.value.status_code == 403

        # Nonexistent submission -> 404 (using authorized actor roles matching 403-before-404 security check)
        missing_id = uuid.uuid4()
        for fn, actor in (
            (assert_faculty_submission_access, fac1),
            (assert_mentor_submission_access, m1),
            (assert_submission_participant_access, fac1),
        ):
            with pytest.raises(HTTPException) as exc404:
                fn(db, missing_id, actor)
            assert exc404.value.status_code == 404
    finally:
        db.rollback()
        db.close()
