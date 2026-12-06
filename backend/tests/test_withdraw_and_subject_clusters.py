"""
Tests for Send-for-Review Withdraw flow and Subject-Area IT Clusters & Subject Mapping.

Verifies:
1. Withdraw submission:
   - Only owning faculty can withdraw while status in ('submitted', 'under_review', 'resubmitted').
   - Sets status='withdrawn', unlocks document so card is selectable & re-submittable again.
   - Withdrawn submissions NEVER reach the mentor queue (`/api/reviews/assigned` or `/api/mentor/queue`).
   - History timeline keeps the 'withdrawn' event.
2. Clusters by subject area:
   - Seeding & legacy rename ("Machine Learning" -> "Artificial Intelligence & Machine Learning" preserving memberships & history).
   - Subject prefix resolution ignoring T/P suffix:
       * PCIT15T / PCIT15P -> Artificial Intelligence & Machine Learning
       * PEIT41T / PEIT41P -> Artificial Intelligence & Machine Learning
       * PCIT06T / PCIT06P -> Systems, Networks & Cloud
       * VSEC01T / BSC01 / AEC01T -> mapped clusters
       * unknown code XYZ999 -> Unassigned (cluster_id=None, is_unassigned=True)
   - Mentor list per cluster matches only that cluster's mentors.
   - Only mentors/admins can create clusters, add/remove members, or move subjects (faculty gets 403).
   - Moving a subject updates auto-selection and course cluster_id.
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.review import Cluster, ClusterMembership, ReviewSubmission
from app.models.user import User
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP
from app.services.review_workflow_service import (
    create_cluster_and_assign_member,
    seed_default_clusters,
)

client = TestClient(app)


def _headers(u: User) -> dict[str, str]:
    tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
    return {"Authorization": f"Bearer {tok}"}


def _mk_user(db, tag: str, full_name: str, roles: list[str], dept: str = "INFT") -> User:
    u = User(
        id=uuid.uuid4(),
        email=f"{tag}_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="x",
        full_name=full_name,
        department=dept,
        roles=roles,
        token_version=1,
    )
    db.add(u)
    db.flush()
    return u


def _approve_doc(db, course_id, doc_type: str):
    for item in DOCUMENT_SECTIONS_MAP[doc_type]:
        db.add(
            AAPSection(
                id=uuid.uuid4(),
                course_id=course_id,
                document_type=doc_type,
                section_key=item["key"],
                content={"ok": True},
                status="approved",
                approved=True,
                version=1,
            )
        )
    db.flush()


def test_withdraw_unlocks_card_exposes_history_and_excludes_from_mentor_queue():
    db = SessionLocal()
    try:
        fac = _mk_user(db, "fac_wd", "Prof. Kirtana", ["faculty"])
        mentor = _mk_user(db, "men_wd", "Dr. Anil Mentor", ["cluster_mentor"])
        seed_default_clusters(db)
        aiml = (
            db.query(Cluster)
            .filter(Cluster.name == "Artificial Intelligence & Machine Learning")
            .first()
        )
        assert aiml is not None
        create_cluster_and_assign_member(
            db,
            cluster_name=aiml.name,
            department=aiml.department,
            user=mentor,
            member_role="mentor",
        )
        course = Course(
            id=uuid.uuid4(),
            user_id=fac.id,
            course_name="Machine Learning",
            course_code="PCIT15T",
            department="Information Technology",
            semester="5",
            cluster_id=aiml.id,
        )
        db.add(course)
        db.flush()
        _approve_doc(db, course.id, "aap")
        db.commit()

        # Submit AAP -> status='submitted', card locked
        r_sub = client.post(
            "/api/reviews/submit",
            headers=_headers(fac),
            json={
                "course_id": str(course.id),
                "document_types": ["aap"],
                "cluster_id": str(aiml.id),
                "mentor_id": str(mentor.id),
            },
        )
        assert r_sub.status_code == 201, r_sub.text
        sub_id = r_sub.json()["submissions"][0]["id"]

        # Mentor cannot withdraw faculty submission -> 403
        r_forbidden = client.post(f"/api/reviews/{sub_id}/withdraw", headers=_headers(mentor))
        assert r_forbidden.status_code == 403

        # Faculty withdraws -> 200, status='withdrawn'
        r_wd = client.post(f"/api/reviews/{sub_id}/withdraw", headers=_headers(fac))
        assert r_wd.status_code == 200, r_wd.text
        assert r_wd.json()["status"] == "withdrawn"

        # Withdrawn submission NEVER appears in mentor's /api/reviews/assigned or /api/mentor/queue
        r_assigned = client.get("/api/reviews/assigned", headers=_headers(mentor))
        assert r_assigned.status_code == 200
        assert all(s["id"] != sub_id for s in r_assigned.json())

        r_mq = client.get("/api/mentor/queue", headers=_headers(mentor))
        assert r_mq.status_code == 200
        assert all(s["id"] != sub_id for s in r_mq.json()["items"])

        # History timeline retains the 'withdrawn' event
        r_det = client.get(f"/api/reviews/{sub_id}", headers=_headers(fac))
        assert r_det.status_code == 200
        ev_names = [e["event"] for e in r_det.json()["history"]]
        assert "submitted" in ev_names and "withdrawn" in ev_names

        # Course status exposes mentor info & latest_review_status='withdrawn' so document is selectable again
        r_lc = client.get(f"/api/reviews/course-status/{course.id}", headers=_headers(fac))
        assert r_lc.status_code == 200
        aap_lc = r_lc.json()["documents"]["aap"]
        assert aap_lc["latest_review_status"] == "withdrawn"
        assert aap_lc["latest_mentor_name"] == "Dr. Anil Mentor"

        # Faculty can re-select and submit again (becomes v2)
        r_resub = client.post(
            "/api/reviews/submit",
            headers=_headers(fac),
            json={
                "course_id": str(course.id),
                "document_types": ["aap"],
                "cluster_id": str(aiml.id),
                "mentor_id": str(mentor.id),
            },
        )
        assert r_resub.status_code == 201, r_resub.text
        assert r_resub.json()["submissions"][0]["version_no"] == 2
        assert r_resub.json()["submissions"][0]["status"] == "submitted"
    finally:
        db.close()


def test_rename_ml_cluster_and_subject_code_prefix_mapping_and_permissions():
    db = SessionLocal()
    try:
        fac = _mk_user(db, "fac_cl", "Prof. Faculty", ["faculty"])
        mentor_aiml = _mk_user(db, "men_aiml", "Dr. AI Mentor", ["cluster_mentor"])
        mentor_sys = _mk_user(db, "men_sys", "Dr. Systems Mentor", ["cluster_mentor"])

        # Create a legacy "Machine Learning" cluster with a membership + history submission first
        legacy_ml = create_cluster_and_assign_member(
            db,
            cluster_name="Machine Learning",
            department="Information Technology",
            user=mentor_aiml,
            member_role="mentor",
        )
        legacy_ml_id = legacy_ml.id
        course_ml = Course(
            id=uuid.uuid4(),
            user_id=fac.id,
            course_name="Machine Learning",
            course_code="PCIT15T",
            department="Information Technology",
            semester="5",
            cluster_id=legacy_ml_id,
        )
        db.add(course_ml)
        db.flush()
        old_sub = ReviewSubmission(
            id=uuid.uuid4(),
            course_id=course_ml.id,
            document_type="aap",
            version_no=1,
            snapshot={"sections": []},
            cluster_id=legacy_ml_id,
            faculty_id=fac.id,
            mentor_id=mentor_aiml.id,
            status="approved",
        )
        db.add(old_sub)
        db.commit()

        # Seeding migrates Machine Learning -> Artificial Intelligence & Machine Learning keeping ID, membership & history!
        clusters = seed_default_clusters(db)
        names = {c.name for c in clusters}
        assert "Artificial Intelligence & Machine Learning" in names
        assert "Machine Learning" not in names

        aiml = db.get(Cluster, legacy_ml_id)
        assert aiml is not None and aiml.name == "Artificial Intelligence & Machine Learning"
        db.refresh(old_sub)
        assert old_sub.cluster_id == aiml.id
        assert (
            db.query(ClusterMembership)
            .filter(
                ClusterMembership.cluster_id == aiml.id,
                ClusterMembership.user_id == mentor_aiml.id,
                ClusterMembership.role == "mentor",
            )
            .first()
            is not None
        )

        # Assign distinct mentor to Systems, Networks & Cloud so mentor isolation is verified
        sys_cl = (
            db.query(Cluster)
            .filter(Cluster.name == "Systems, Networks & Cloud", Cluster.department == "Information Technology")
            .one()
        )
        create_cluster_and_assign_member(
            db,
            cluster_name=sys_cl.name,
            department=sys_cl.department,
            user=mentor_sys,
            member_role="mentor",
        )
        db.commit()

        # Verify /api/clusters returns mapped subjects & cluster-scoped mentors
        r_cl = client.get("/api/clusters", headers=_headers(fac))
        assert r_cl.status_code == 200
        by_name = {c["name"]: c for c in r_cl.json()}
        assert [m["full_name"] for m in by_name["Artificial Intelligence & Machine Learning"]["mentors"]] == ["Dr. AI Mentor"]
        assert [m["full_name"] for m in by_name["Systems, Networks & Cloud"]["mentors"]] == ["Dr. Systems Mentor"]
        assert len(by_name["Artificial Intelligence & Machine Learning"]["subjects"]) >= 8

        # Course resolution tests (ignoring T/P suffix)
        for code, expected in (
            ("PCIT15T", "Artificial Intelligence & Machine Learning"),
            ("PCIT15P", "Artificial Intelligence & Machine Learning"),
            ("PEIT41T", "Artificial Intelligence & Machine Learning"),
            ("PEIT41P", "Artificial Intelligence & Machine Learning"),
            ("PCIT06T", "Systems, Networks & Cloud"),
            ("PCIT06P", "Systems, Networks & Cloud"),
            ("VSEC01T", "Software Engineering & Development"),
            ("ESC08", "Computing Foundations"),
            ("BSC01", "Computing Foundations"),
            ("AEC01T", "Communication & Humanities"),
        ):
            r_res = client.get(f"/api/clusters/resolve?course_code={code}&department=INFT", headers=_headers(fac))
            assert r_res.status_code == 200
            data = r_res.json()
            assert data["cluster_name"] == expected, f"{code} -> {data}"
            assert data["assigned"] is True and data["is_unassigned"] is False

        # Unknown code -> Unassigned
        r_unk = client.get("/api/clusters/resolve?course_code=XYZ999&department=INFT", headers=_headers(fac))
        assert r_unk.status_code == 200
        assert r_unk.json()["cluster_id"] is None
        assert r_unk.json()["cluster_name"] == "Unassigned"
        assert r_unk.json()["is_unassigned"] is True

        # Only mentors/admins can edit mapping: faculty gets 403 on create / move / member add
        assert (
            client.post(
                "/api/clusters/subjects/move",
                headers=_headers(fac),
                json={"subject_prefix": "PCIT15", "target_cluster_id": str(sys_cl.id)},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/clusters",
                headers=_headers(fac),
                json={"name": "Unauthorized Cluster"},
            ).status_code
            == 403
        )

        # Mentor moves PCIT15 to Systems, Networks & Cloud -> auto-selection updates for PCIT15T & PCIT15P
        r_move = client.post(
            "/api/clusters/subjects/move",
            headers=_headers(mentor_sys),
            json={"subject_prefix": "PCIT15", "target_cluster_id": str(sys_cl.id)},
        )
        assert r_move.status_code == 200, r_move.text
        r_after_t = client.get("/api/clusters/resolve?course_code=PCIT15T&department=INFT", headers=_headers(fac))
        r_after_p = client.get("/api/clusters/resolve?course_code=PCIT15P&department=INFT", headers=_headers(fac))
        assert r_after_t.json()["cluster_id"] == str(sys_cl.id)
        assert r_after_p.json()["cluster_id"] == str(sys_cl.id)

        # Course lifecycle / Send-for-Review sees updated cluster too
        r_lc = client.get(f"/api/reviews/course-status/{course_ml.id}", headers=_headers(fac))
        assert r_lc.status_code == 200
        assert r_lc.json()["cluster_id"] == str(sys_cl.id)

        # Mentor can add & remove faculty/mentor member and create a custom cluster
        r_add_fac = client.post(
            f"/api/clusters/{sys_cl.id}/members",
            headers=_headers(mentor_sys),
            json={"email": fac.email, "role": "faculty"},
        )
        assert r_add_fac.status_code == 200
        assert any(u["id"] == str(fac.id) for u in r_add_fac.json()["faculty"])

        r_rm_fac = client.delete(
            f"/api/clusters/{sys_cl.id}/members/{fac.id}?role=faculty",
            headers=_headers(mentor_sys),
        )
        assert r_rm_fac.status_code == 200
        assert all(u["id"] != str(fac.id) for u in r_rm_fac.json()["faculty"])

        r_create = client.post(
            "/api/clusters",
            headers=_headers(mentor_sys),
            json={"name": "Robotics & Control", "department": "Information Technology"},
        )
        assert r_create.status_code == 201
        assert r_create.json()["name"] == "Robotics & Control"
    finally:
        db.close()
