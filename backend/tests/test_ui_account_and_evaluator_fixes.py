"""
Regression & acceptance tests for:
1e. Multi-select Send for Review, unapproved submission allowed, Lecturer Notes removed,
    "AI generated" badge suppressed on UI payload, independent per-document status,
    re-submission guards (409 on submitted/under_review, allowed on changes_requested/approved).
3e. Signup full_name validation -> /api/auth/me -> course prefill & display-name fallback.
4.  NBA Bloom's Taxonomy Coverage normalizer across L1-L6 (-ing, British Analysing, DetailedSyllabus sync).
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from app.agents.compliance_agent import NBAComplianceAgent
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.review import Notification, ReviewSubmission
from app.models.user import User
from app.services.bloom_utils import normalize_bloom_levels
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP
from app.services.review_workflow_service import (
    compute_document_lifecycle_state,
    create_cluster_and_assign_member,
)

client = TestClient(app)


def _auth_header(u: User) -> dict[str, str]:
    tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
    return {"Authorization": f"Bearer {tok}"}


def _mk_user(db, email_prefix: str, full_name: str = "", department: str = "Information Technology", roles=None) -> User:
    u = User(
        id=uuid.uuid4(),
        email=f"{email_prefix}_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="x",
        full_name=full_name,
        department=department,
        roles=roles or ["faculty"],
        token_version=1,
    )
    db.add(u)
    db.flush()
    return u


def _populate_sections(db, course_id: uuid.UUID, doc_type: str, approved: bool = False) -> None:
    for d in DOCUMENT_SECTIONS_MAP[doc_type]:
        db.add(
            AAPSection(
                id=uuid.uuid4(),
                course_id=course_id,
                document_type=doc_type,
                section_key=d["key"],
                content={"note": f"Initial {d['key']}"},
                status="approved" if approved else "pending",
                approved=approved,
                version=1,
            )
        )
    db.flush()


def test_1e_multi_select_unapproved_submission_and_resubmit_guards():
    db = SessionLocal()
    try:
        fac = _mk_user(db, "fac_batch", "Dr. Kavita Iyer")
        mentor = _mk_user(db, "men_batch", "Dr. Arvind Kulkarni", roles=["faculty", "cluster_mentor"])

        cluster = create_cluster_and_assign_member(
            db, cluster_name=f"ML-Batch-{uuid.uuid4().hex[:5]}", department="IT", user=mentor, member_role="mentor"
        )
        create_cluster_and_assign_member(
            db, cluster_name=cluster.name, department=cluster.department, user=fac, member_role="faculty"
        )
        course = Course(
            id=uuid.uuid4(),
            user_id=fac.id,
            course_name="Applied Machine Learning",
            course_code="PCIT20T",
            semester="6",
            department="Information Technology",
            cluster_id=cluster.id,
        )
        db.add(course)
        db.flush()

        # Keep ALL documents unapproved (ai_generated in DB)
        _populate_sections(db, course.id, "aap", approved=False)
        _populate_sections(db, course.id, "detailed_syllabus", approved=False)
        _populate_sections(db, course.id, "handbook", approved=False)
        db.commit()

        # Lifecycle endpoint omits lecturer_notes, keeps lecturer_guide, and suppresses "AI generated" badge
        r_lc = client.get(f"/api/reviews/course-status/{course.id}", headers=_auth_header(fac))
        assert r_lc.status_code == 200
        docs_map = r_lc.json()["documents"]
        assert "lecturer_notes" not in docs_map
        assert "lecturer_guide" in docs_map
        assert docs_map["aap"]["lifecycle_state"] == "ai_generated"
        assert docs_map["aap"]["badge_label"] == ""

        notifs_before = db.query(Notification).filter(Notification.user_id == mentor.id).count()

        # Submit 3 unapproved documents in one batch request -> 3 independent submissions + 1 summary notification
        r_batch = client.post(
            "/api/reviews/submit",
            headers=_auth_header(fac),
            json={
                "course_id": str(course.id),
                "document_types": ["aap", "detailed_syllabus", "lecturer_guide"],
                "cluster_id": str(cluster.id),
                "mentor_id": str(mentor.id),
            },
        )
        assert r_batch.status_code == 201, r_batch.text
        batch_data = r_batch.json()
        assert batch_data["count"] == 3
        subs = batch_data["submissions"]
        assert len(subs) == 3
        assert {s["document_type"] for s in subs} == {"aap", "detailed_syllabus", "lecturer_guide"}
        assert all(s["status"] == "submitted" and s["version_no"] == 1 for s in subs)

        # Stored DB state still records ai_generated at submit time
        for s in subs:
            row = db.get(ReviewSubmission, uuid.UUID(s["id"]))
            assert row is not None
            assert row.snapshot.get("lifecycle_state_at_submit") == "ai_generated"

        notifs_after = db.query(Notification).filter(Notification.user_id == mentor.id).count()
        assert notifs_after == notifs_before + 1

        # Resubmitting an already-submitted document via /submit must be rejected (409)
        r_dup = client.post(
            "/api/reviews/submit",
            headers=_auth_header(fac),
            json={
                "course_id": str(course.id),
                "document_type": "aap",
                "cluster_id": str(cluster.id),
                "mentor_id": str(mentor.id),
            },
        )
        assert r_dup.status_code == 409

        # Calling /{id}/resubmit while still 'submitted' is rejected (400)
        aap_sub_id = next(s["id"] for s in subs if s["document_type"] == "aap")
        r_resub_early = client.post(f"/api/reviews/{aap_sub_id}/resubmit", headers=_auth_header(fac))
        assert r_resub_early.status_code == 400

        # Mentor approves AAP ONLY -> Detailed Syllabus and Lecturer Guide stay 'submitted'
        r_open = client.get(f"/api/reviews/{aap_sub_id}", headers=_auth_header(mentor))
        assert r_open.status_code == 200
        r_appr = client.post(
            f"/api/reviews/{aap_sub_id}/approve",
            headers=_auth_header(mentor),
            json={"overall_feedback": "Good AAP draft", "rating": 5},
        )
        assert r_appr.status_code == 200

        ds_sub_id = next(s["id"] for s in subs if s["document_type"] == "detailed_syllabus")
        assert client.get(f"/api/reviews/{ds_sub_id}", headers=_auth_header(fac)).json()["submission"]["status"] == "submitted"

        # Approved document CAN be re-selected and submitted as a fresh v2 without blocking
        r_reselect_approved = client.post(
            "/api/reviews/submit",
            headers=_auth_header(fac),
            json={
                "course_id": str(course.id),
                "document_type": "aap",
                "cluster_id": str(cluster.id),
                "mentor_id": str(mentor.id),
            },
        )
        assert r_reselect_approved.status_code == 201, r_reselect_approved.text
        assert r_reselect_approved.json()["version_no"] == 2
    finally:
        db.rollback()
        db.close()


def test_3e_signup_full_name_me_course_prefill_and_legacy_fallback():
    db = SessionLocal()
    try:
        # Blank full_name rejected cleanly
        r_bad = client.post(
            "/api/auth/register",
            json={
                "email": f"blank_{uuid.uuid4().hex[:6]}@vit.edu",
                "password": "Password123!",
                "full_name": "   ",
                "department": "Information Technology",
            },
        )
        assert r_bad.status_code == 422

        # Valid signup stores full_name -> /api/auth/me returns it -> course prefill uses it
        email = f"meenakshi_{uuid.uuid4().hex[:6]}@vit.edu"
        r_reg = client.post(
            "/api/auth/register",
            json={
                "email": email,
                "password": "Password123!",
                "full_name": "  Dr. Meenakshi Rao  ",
                "department": "Information Technology",
            },
        )
        assert r_reg.status_code == 201, r_reg.text
        tok = r_reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        r_me = client.get("/api/auth/me", headers=headers)
        assert r_me.status_code == 200
        me = r_me.json()
        assert me["full_name"] == "Dr. Meenakshi Rao"
        assert me["department"] == "Information Technology"

        r_course = client.post(
            "/api/courses",
            headers=headers,
            json={
                "course_name": "Pattern Recognition",
                "code": f"PEIT{uuid.uuid4().hex[:3].upper()}",
                "semester": "7",
            },
        )
        assert r_course.status_code in (200, 201), r_course.text
        course_data = r_course.json()
        assert course_data["department"] == "Information Technology"

        r_det = client.get(f"/api/courses/{course_data['id']}", headers=headers)
        assert r_det.status_code == 200
        assert r_det.json()["faculty_name"] == "Dr. Meenakshi Rao"

        # Legacy user with empty full_name shows nicely formatted email prefix in review/cluster APIs
        legacy = User(
            id=uuid.uuid4(),
            email=f"anita.verma_{uuid.uuid4().hex[:4]}@vit.edu",
            hashed_password="x",
            full_name="",
            roles=["faculty", "cluster_mentor"],
            token_version=1,
        )
        db.add(legacy)
        db.flush()
        cl = create_cluster_and_assign_member(
            db, cluster_name=f"LegCl-{uuid.uuid4().hex[:5]}", department="IT", user=legacy, member_role="mentor"
        )
        db.commit()

        r_clusters = client.get("/api/clusters", headers=headers)
        assert r_clusters.status_code == 200
        found_cl = next(c for c in r_clusters.json() if c["id"] == str(cl.id))
        assert found_cl["mentors"][0]["full_name"].startswith("Anita Verma")
    finally:
        db.rollback()
        db.close()


def test_4_bloom_normalizer_compliance_and_course_evaluator_sync():
    # Unit normalizer: Applying + Analysing + Evaluating -> apply, analyze, evaluate ONLY
    used: set[str] = set()
    for raw in ["Applying", "Analysing", "Evaluating"]:
        used.update(normalize_bloom_levels(raw))
    assert used == {"apply", "analyze", "evaluate"}
    for unused in ("remember", "understand", "create"):
        assert unused not in used

    # Synonyms, prefixes, lists, combined phrases
    assert normalize_bloom_levels("L1 - Remembering") == ["remember"]
    assert normalize_bloom_levels("Understand and Apply / Analysing") == ["understand", "apply", "analyze"]

    # NBAComplianceAgent deterministic check with fake CO objects & mocked LLM
    class _CO:
        def __init__(self, co_id: str, blooms_level: str):
            self.co_id = co_id
            self.blooms_level = blooms_level

        def model_dump(self):
            return {"co_id": self.co_id, "blooms_level": self.blooms_level}

    class _Map:
        def __init__(self, co_id: str):
            self.co_id = co_id

    class _Ctx:
        course_outcomes = [
            _CO("CO1", "Applying"),
            _CO("CO2", "Analysing"),
            _CO("CO3", "Evaluating"),
            _CO("CO4", "Applying"),
            _CO("CO5", "Analysing"),
        ]
        co_po_mapping = [_Map(f"CO{i}") for i in range(1, 6)]
        assessment_plan = [{"co_tags": ["CO1", "CO2", "CO3", "CO4", "CO5"]}]
        nba_compliance = {}

    agent = NBAComplianceAgent()
    with patch.object(agent, "call_llm", return_value={"notes": {}, "summary": "OK"}):
        ctx = agent.run(_Ctx())

    assert ctx.nba_compliance["checks"]["blooms_spread"] is True
    bc = ctx.nba_compliance["bloom_coverage"]
    assert bc["apply"] == ["CO1", "CO4"]
    assert bc["analyze"] == ["CO2", "CO5"]
    assert bc["evaluate"] == ["CO3"]
    assert bc["remember"] == []
    assert bc["understand"] == []
    assert bc["create"] == []

    # Course detail API syncs Approved DetailedSyllabus COs into course_outcomes & nba_annexure
    db = SessionLocal()
    try:
        fac = _mk_user(db, "fac_bloom", "Prof. Bloom Checker")
        course = Course(
            id=uuid.uuid4(),
            user_id=fac.id,
            course_name="NLP Engineering",
            course_code=f"PCIT{uuid.uuid4().hex[:3].upper()}",
            semester="6",
            context_snapshot={
                "course_outcomes": [
                    {"co_id": "CO1", "statement": "Apply tokenization", "blooms_level": ""},
                    {"co_id": "CO2", "statement": "Analyse syntactic parse trees", "blooms_level": ""},
                    {"co_id": "CO3", "statement": "Evaluate language models", "blooms_level": ""},
                ],
                "nba_compliance": {"checks": {"blooms_spread": False}},
            },
        )
        db.add(course)
        db.flush()

        ds = DetailedSyllabus(
            id=uuid.uuid4(),
            course_id=course.id,
            user_id=fac.id,
            title="NLP Engineering Syllabus",
            version=1,
            status="Approved",
            content={
                "course_outcomes": [
                    {"co_no": "CO1", "statement": "Apply tokenization", "bloom_level": "Applying"},
                    {"co_no": "CO2", "statement": "Analyse syntactic parse trees", "bloom_level": "Analysing"},
                    {"co_no": "CO3", "statement": "Evaluate language models", "bloom_level": "Evaluating"},
                ]
            },
        )
        db.add(ds)
        db.flush()
        course.context_snapshot = {
            **course.context_snapshot,
            "approved_detailed_syllabus_id": str(ds.id),
        }
        db.add(
            AAPSection(
                id=uuid.uuid4(),
                course_id=course.id,
                document_type="aap",
                section_key="course_outcomes",
                content=[
                    {"co_id": "CO1", "statement": "Apply tokenization", "blooms_level": ""},
                    {"co_id": "CO2", "statement": "Analyse syntactic parse trees", "blooms_level": ""},
                    {"co_id": "CO3", "statement": "Evaluate language models", "blooms_level": ""},
                ],
                status="pending",
                approved=False,
                version=1,
            )
        )
        db.add(
            AAPSection(
                id=uuid.uuid4(),
                course_id=course.id,
                document_type="aap",
                section_key="nba_annexure",
                content={"checks": {"blooms_spread": False}, "notes": {}, "summary": "Draft"},
                status="pending",
                approved=False,
                version=1,
            )
        )
        db.commit()

        r_det = client.get(f"/api/courses/{course.id}", headers=_auth_header(fac))
        assert r_det.status_code == 200, r_det.text
        data = r_det.json()
        nba_content = data["sections"]["nba_annexure"]["content"]
        assert nba_content["checks"]["blooms_spread"] is True
        cov = nba_content["bloom_coverage"]
        assert cov["apply"] is True
        assert cov["analyze"] is True
        assert cov["evaluate"] is True
        assert cov["remember"] is False
        assert cov["understand"] is False
        assert cov["create"] is False
    finally:
        db.rollback()
        db.close()
