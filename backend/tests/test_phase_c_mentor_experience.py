"""
Phase C Tests:
- Strict role isolation (mentor-only roles == ['cluster_mentor'], 403 on POST /api/courses;
  faculty-only 403 on all /api/mentor/* & /api/reviews/assigned; dual-role retains both)
- Mentor Overview KPI counts match exact DB counts for seeded demo data
- 5-criterion rubric average calculation + explicit override persistence
- Automatic Pre-Review Checks on PCIT15T (module hours, matrix agreement, leak scan, -- count, links)
- Review queue filters, cluster matrix, insights, history, and async 1-page review report DOCX download
"""
from __future__ import annotations

import time
import uuid
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.review import ReviewSubmission
from app.models.user import User
from app.services.demo_seed import seed_demo_data
from app.services.review_workflow_service import get_user_roles

client = TestClient(app)


def _headers(u: User) -> dict[str, str]:
    tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
    return {"Authorization": f"Bearer {tok}"}


def test_role_isolation_mentor_only_vs_faculty_only_and_dual():
    db = SessionLocal()
    try:
        seed_demo_data(db)
        faculty_only = db.query(User).filter(User.email == "meera.iyer@vit.edu").one()
        dual_mentor = db.query(User).filter(User.email == "anil.deshpande@vit.edu").one()
        mentor_only = db.query(User).filter(User.email == "kavita.rao@vit.edu").one()

        assert get_user_roles(db, faculty_only) == ["faculty"]
        assert set(get_user_roles(db, dual_mentor)) == {"faculty", "cluster_mentor"}
        assert get_user_roles(db, mentor_only) == ["cluster_mentor"]

        sub = db.query(ReviewSubmission).first()
        assert sub is not None

        # Faculty-only receives 403 on every mentor endpoint
        for ep in (
            "/api/mentor/overview",
            "/api/mentor/queue",
            "/api/mentor/clusters-matrix",
            "/api/mentor/insights",
            "/api/mentor/history",
            f"/api/mentor/submissions/{sub.id}/pre-review-checks",
            "/api/reviews/assigned",
        ):
            r = client.get(ep, headers=_headers(faculty_only))
            assert r.status_code == 403, f"Expected 403 on {ep}, got {r.status_code}"

        # Mentor-only receives 403 when attempting to create faculty courses
        r_course = client.post(
            "/api/courses",
            headers=_headers(mentor_only),
            json={
                "course_name": "Unauthorized Course",
                "code": "BAD01",
                "semester": "5",
                "academic_year": "2026-27",
                "program": "B.Tech IT",
            },
        )
        assert r_course.status_code == 403
    finally:
        db.close()


def test_overview_counts_match_db_and_pre_review_checks_on_pcit15t():
    db = SessionLocal()
    try:
        seed_demo_data(db)
        anil = db.query(User).filter(User.email == "anil.deshpande@vit.edu").one()
        h = _headers(anil)

        r_ov = client.get("/api/mentor/overview", headers=h)
        assert r_ov.status_code == 200
        kpis = r_ov.json()["kpis"]

        # Seeded data for Anil (Machine Learning + Data Visualisation):
        # 1 approved (DS PCIT15T, rating=5), 1 changes_requested (AAP PCIT15T, rating=4), 1 submitted (AAP PCIT18T)
        db_subs = (
            db.query(ReviewSubmission)
            .filter(ReviewSubmission.mentor_id == anil.id)
            .all()
        )
        assert kpis["waiting_for_review"] == sum(1 for s in db_subs if s.status in ("submitted", "resubmitted")) == 1
        assert kpis["under_review"] == sum(1 for s in db_subs if s.status == "under_review") == 0
        assert kpis["changes_requested"] == sum(1 for s in db_subs if s.status == "changes_requested") == 1
        assert kpis["approved_this_month"] == sum(1 for s in db_subs if s.status == "approved") == 1
        assert kpis["avg_rating_given"] == 4.5
        assert kpis["avg_turnaround_days"] is not None

        # Check Queue, Clusters Matrix, Insights, History all succeed with consistent counts
        r_q = client.get("/api/mentor/queue", headers=h)
        assert r_q.status_code == 200
        assert len(r_q.json()["items"]) == len(db_subs)

        r_m = client.get("/api/mentor/clusters-matrix", headers=h)
        assert r_m.status_code == 200
        cluster_names = [cl["name"] for cl in r_m.json()]
        assert "Artificial Intelligence & Machine Learning" in cluster_names and "Data Science & Analytics" in cluster_names

        r_ins = client.get("/api/mentor/insights", headers=h)
        assert r_ins.status_code == 200
        assert r_ins.json()["has_data"] is True

        r_hist = client.get("/api/mentor/history", headers=h)
        assert r_hist.status_code == 200
        assert len(r_hist.json()) == 2

        # Pre-review checks on PCIT15T submission
        pcit_sub = next(s for s in db_subs if s.document_type == "aap" and s.status == "changes_requested")
        r_chk = client.get(f"/api/mentor/submissions/{pcit_sub.id}/pre-review-checks", headers=h)
        assert r_chk.status_code == 200
        checks_by_key = {c["key"]: c for c in r_chk.json()["checks"]}
        assert checks_by_key["module_hours_total"]["value"] == 30
        assert checks_by_key["module_hours_total"]["status"] == "pass"
        assert checks_by_key["leak_scan"]["status"] == "pass"
        assert checks_by_key["broken_link_count"]["count"] == 0
    finally:
        db.close()


def test_rubric_average_and_async_review_report_download():
    db = SessionLocal()
    try:
        seed_demo_data(db)
        anil = db.query(User).filter(User.email == "anil.deshpande@vit.edu").one()
        h = _headers(anil)

        sub = (
            db.query(ReviewSubmission)
            .filter(ReviewSubmission.mentor_id == anil.id, ReviewSubmission.status == "submitted")
            .one()
        )

        # Rubric avg: (5 + 4 + 4 + 3 + 4) / 5 = 4.0 -> auto rating = 4
        r_rate = client.post(
            f"/api/reviews/{sub.id}/rate",
            headers=h,
            json={
                "rubric_scores": {
                    "syllabus_coverage": 5,
                    "co_po_pso_mapping": 4,
                    "assessment_alignment": 4,
                    "resource_quality": 3,
                    "presentation": 4,
                },
                "comment": "Balanced coverage.",
            },
        )
        assert r_rate.status_code == 200
        assert r_rate.json()["rating"] == 4
        assert r_rate.json()["rubric_scores"]["syllabus_coverage"] == 5

        # Explicit rating override on approve (editable avg)
        r_app = client.post(
            f"/api/reviews/{sub.id}/approve",
            headers=h,
            json={
                "rubric_scores": {
                    "syllabus_coverage": 5,
                    "co_po_pso_mapping": 4,
                    "assessment_alignment": 4,
                    "resource_quality": 4,
                    "presentation": 4,
                },
                "rating": 5,
                "overall_feedback": "Ready for delivery.",
            },
        )
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "approved"
        assert r_app.json()["rating"] == 5

        # Async report start -> poll + DOCX download
        r_job = client.post(f"/api/mentor/reports/job/{sub.id}", headers=h)
        assert r_job.status_code == 200
        job_id = r_job.json()["job_id"]
        job_status = None
        for _ in range(25):
            r_poll = client.get(f"/api/mentor/reports/jobs/{job_id}", headers=h)
            assert r_poll.status_code == 200
            job_status = r_poll.json()
            if job_status["status"] in ("complete", "failed"):
                break
            time.sleep(0.15)
        assert job_status and job_status["status"] == "complete"

        r_dl = client.get(f"/api/mentor/submissions/{sub.id}/report-docx", headers=h)
        assert r_dl.status_code == 200
        assert len(r_dl.content) > 2000
        assert "wordprocessingml" in r_dl.headers.get("content-type", "")
    finally:
        db.close()
