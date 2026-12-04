"""
Phase B & D Backend API Tests:
- Full cycle: submit -> mentor open (under_review) -> section comments -> rate -> request changes ->
  faculty reply -> edit section + re-approve -> resubmit (v2) -> resubmission diff & previous comments ->
  mentor approve -> three-state badges + notifications.
- Independent review status per (course, document_type)
- Blocking submission when document is not faculty-approved
- Resubmit allowed ONLY from changes_requested
- Strict 401/403/404 access control matrix (unauthenticated, other faculty, mentor of another cluster)
- Chronological ReviewEvent history & rating persistence
"""

from __future__ import annotations

import uuid
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.review import Notification, ReviewComment, ReviewEvent, ReviewSubmission
from app.models.user import User
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP
from app.services.review_workflow_service import create_cluster_and_assign_member

client = TestClient(app)


def _auth_header(u: User) -> dict[str, str]:
    tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
    return {"Authorization": f"Bearer {tok}"}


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


def _populate_sections(db, course_id: uuid.UUID, doc_type: str, approved: bool) -> None:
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


def test_full_cluster_mentor_cycle_rbac_and_doc_independence():
    db = SessionLocal()
    try:
        fac = _mk_user(db, "fac_b", "Prof. Faculty Owner", roles=["faculty"])
        other_fac = _mk_user(db, "fac_other", "Prof. Intruder Faculty", roles=["faculty"])
        mentor_ml = _mk_user(db, "men_ml", "Dr. ML Mentor", roles=["faculty", "cluster_mentor"])
        mentor_other = _mk_user(db, "men_other", "Dr. NLP Other Mentor", roles=["faculty", "cluster_mentor"])

        c_ml = create_cluster_and_assign_member(
            db, cluster_name=f"ML-API-{uuid.uuid4().hex[:5]}", department="IT", user=mentor_ml, member_role="mentor"
        )
        create_cluster_and_assign_member(
            db, cluster_name=c_ml.name, department=c_ml.department, user=fac, member_role="faculty"
        )
        c_nlp = create_cluster_and_assign_member(
            db, cluster_name=f"NLP-API-{uuid.uuid4().hex[:5]}", department="IT", user=mentor_other, member_role="mentor"
        )

        course = Course(
            id=uuid.uuid4(),
            user_id=fac.id,
            course_name="Machine Learning",
            course_code="PCIT15T",
            semester="5",
            cluster_id=c_ml.id,
        )
        db.add(course)
        db.flush()

        # AAP is draft (AI generated); Detailed Syllabus is Faculty approved
        _populate_sections(db, course.id, "aap", approved=False)
        _populate_sections(db, course.id, "detailed_syllabus", approved=True)
        db.commit()

        # 0. Unauthenticated blocked (401/403)
        r_noauth = client.post("/api/reviews/submit", json={
            "course_id": str(course.id), "document_type": "aap", "cluster_id": str(c_ml.id), "mentor_id": str(mentor_ml.id)
        })
        assert r_noauth.status_code in (401, 403)

        # 1. Submitting unapproved AAP must fail (400)
        r_unappr = client.post(
            "/api/reviews/submit",
            headers=_auth_header(fac),
            json={"course_id": str(course.id), "document_type": "aap", "cluster_id": str(c_ml.id), "mentor_id": str(mentor_ml.id)},
        )
        assert r_unappr.status_code == 400
        assert "faculty-approved" in r_unappr.json()["detail"].lower()

        # 2. Lecturer Notes explicit mapping has no standalone generator -> 400
        r_notes = client.post(
            "/api/reviews/submit",
            headers=_auth_header(fac),
            json={"course_id": str(course.id), "document_type": "lecturer_notes", "cluster_id": str(c_ml.id), "mentor_id": str(mentor_ml.id)},
        )
        assert r_notes.status_code == 400

        # 3. Approve AAP sections -> now BOTH AAP and Detailed Syllabus can submit independently
        db.query(AAPSection).filter(AAPSection.course_id == course.id, AAPSection.document_type == "aap").update(
            {"status": "approved", "approved": True}
        )
        db.commit()

        r_sub_aap = client.post(
            "/api/reviews/submit",
            headers=_auth_header(fac),
            json={"course_id": str(course.id), "document_type": "aap", "cluster_id": str(c_ml.id), "mentor_id": str(mentor_ml.id)},
        )
        assert r_sub_aap.status_code == 201, r_sub_aap.text
        v1 = r_sub_aap.json()
        assert v1["status"] == "submitted"
        assert v1["version_no"] == 1
        sub_id = v1["id"]

        r_sub_ds = client.post(
            "/api/reviews/submit",
            headers=_auth_header(fac),
            json={"course_id": str(course.id), "document_type": "detailed_syllabus", "cluster_id": str(c_ml.id), "mentor_id": str(mentor_ml.id)},
        )
        assert r_sub_ds.status_code == 201
        ds_sub_id = r_sub_ds.json()["id"]

        # Verify mentor received notification
        r_notif = client.get("/api/notifications", headers=_auth_header(mentor_ml))
        assert r_notif.status_code == 200
        assert any("PCIT15T" in n["title"] for n in r_notif.json())

        # 4. Access control matrix on submission `sub_id`
        assert client.get(f"/api/reviews/{sub_id}", headers=_auth_header(other_fac)).status_code == 403
        assert client.get(f"/api/reviews/{sub_id}/document", headers=_auth_header(mentor_other)).status_code == 403
        assert client.post(
            f"/api/reviews/{sub_id}/comments",
            headers=_auth_header(mentor_other),
            json={"section_key": "course_outcomes", "kind": "suggestion", "text": "Unauthorized"},
        ).status_code == 403
        assert client.post(
            f"/api/reviews/{sub_id}/approve",
            headers=_auth_header(other_fac),
            json={},
        ).status_code == 403
        # Faculty without mentor role calling /reviews/assigned gets 403
        assert client.get("/api/reviews/assigned", headers=_auth_header(other_fac)).status_code == 403
        # Nonexistent submission returns 404
        assert client.get(f"/api/reviews/{uuid.uuid4()}", headers=_auth_header(fac)).status_code == 404

        # 5. Mentor lists assigned -> opens document -> transitions to under_review
        r_assigned = client.get("/api/reviews/assigned", headers=_auth_header(mentor_ml))
        assert r_assigned.status_code == 200
        assert any(item["id"] == sub_id for item in r_assigned.json())
        # Other mentor does NOT see ML submission
        assert all(item["id"] != sub_id for item in client.get("/api/reviews/assigned", headers=_auth_header(mentor_other)).json())

        r_doc1 = client.get(f"/api/reviews/{sub_id}/document", headers=_auth_header(mentor_ml))
        assert r_doc1.status_code == 200
        assert r_doc1.json()["submission"]["status"] == "under_review"
        assert len(r_doc1.json()["sections"]) >= 5

        # 6. Resubmit blocked when NOT in changes_requested
        assert client.post(f"/api/reviews/{sub_id}/resubmit", headers=_auth_header(fac)).status_code == 400

        # 7. Mentor posts section-anchored comments + rating + requests changes
        r_cm1 = client.post(
            f"/api/reviews/{sub_id}/comments",
            headers=_auth_header(mentor_ml),
            json={"section_key": "course_outcomes", "kind": "required_change", "text": "Add measurable Bloom Level 4 verb to CO2."},
        )
        assert r_cm1.status_code == 201
        cm1_id = r_cm1.json()["id"]

        r_rate = client.post(
            f"/api/reviews/{sub_id}/rate",
            headers=_auth_header(mentor_ml),
            json={"rating": 3, "comment": "Good structure, needs CO refinement."},
        )
        assert r_rate.status_code == 200
        assert r_rate.json()["rating"] == 3

        r_req = client.post(
            f"/api/reviews/{sub_id}/request-changes",
            headers=_auth_header(mentor_ml),
            json={"overall_feedback": "Please strengthen CO2 Bloom verb and update Section 4 reference edition.", "rating": 3},
        )
        assert r_req.status_code == 200
        assert r_req.json()["status"] == "changes_requested"

        # Detailed Syllabus remains untouched ('submitted') — independent status!
        r_ds_det = client.get(f"/api/reviews/{ds_sub_id}", headers=_auth_header(fac))
        assert r_ds_det.json()["submission"]["status"] == "submitted"
        assert len(r_ds_det.json()["comments"]) == 0

        # 8. Faculty replies to comment, updates course_outcomes section, and resubmits -> creates v2
        r_rep = client.post(
            f"/api/reviews/{sub_id}/reply",
            headers=_auth_header(fac),
            json={"comment_id": cm1_id, "faculty_reply": "Updated CO2 to 'Analyze regression error surfaces'.", "resolve": True},
        )
        assert r_rep.status_code == 200
        assert r_rep.json()["resolved"] is True

        co_sec = db.query(AAPSection).filter(
            AAPSection.course_id == course.id, AAPSection.document_type == "aap", AAPSection.section_key == "course_outcomes"
        ).first()
        co_sec.content = {"note": "Revised course_outcomes with Bloom Level 4 verb"}
        co_sec.version = 2
        db.commit()

        r_resub = client.post(f"/api/reviews/{sub_id}/resubmit", headers=_auth_header(fac))
        assert r_resub.status_code == 201
        v2 = r_resub.json()
        assert v2["version_no"] == 2
        assert v2["status"] == "resubmitted"
        assert v2["previous_submission_id"] == sub_id
        v2_id = v2["id"]

        # Verify v1 snapshot remained immutable while v2 diff highlights 'course_outcomes'
        r_doc2 = client.get(f"/api/reviews/{v2_id}/document", headers=_auth_header(mentor_ml))
        assert r_doc2.status_code == 200
        d2 = r_doc2.json()
        assert "course_outcomes" in d2["changed_section_keys"]
        assert len(d2["previous_unresolved_comments"]) == 1
        assert "Analyze regression" in d2["previous_unresolved_comments"][0]["faculty_reply"]

        # 9. Mentor approves v2 -> lifecycle state becomes mentor_approved ONLY for AAP, detailed_syllabus stays faculty_approved!
        r_app = client.post(
            f"/api/reviews/{v2_id}/approve",
            headers=_auth_header(mentor_ml),
            json={"overall_feedback": "Verified CO2 revision. Approved!", "rating": 5},
        )
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "approved"
        assert r_app.json()["rating"] == 5

        r_lc = client.get(f"/api/reviews/course-status/{course.id}", headers=_auth_header(fac))
        assert r_lc.status_code == 200
        docs_lc = r_lc.json()["documents"]
        assert docs_lc["aap"]["lifecycle_state"] == "mentor_approved"
        assert docs_lc["aap"]["badge_label"] == "Mentor approved"
        assert docs_lc["detailed_syllabus"]["lifecycle_state"] == "faculty_approved"
        assert docs_lc["detailed_syllabus"]["badge_label"] == "Faculty approved"

        # 10. Verify chronological event order on v1 and v2
        r_v1_hist = [e["event"] for e in client.get(f"/api/reviews/{sub_id}", headers=_auth_header(fac)).json()["history"]]
        assert r_v1_hist == ["submitted", "opened", "commented", "rated", "changes_requested", "replied", "resubmitted"]
        r_v2_hist = [e["event"] for e in client.get(f"/api/reviews/{v2_id}", headers=_auth_header(fac)).json()["history"]]
        assert r_v2_hist == ["resubmitted", "opened", "approved"]
    finally:
        db.rollback()
        db.close()
