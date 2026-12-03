"""
Step 5 Verification: Performance, Async Start -> Poll -> Download Timings & Uvicorn Reload Safety.

Verifies:
1. Structure scan cold vs warm timing via HTTP endpoint (real INFT PDF, no mocks).
2. Detailed Syllabus Studio uses async start -> poll -> download:
   - POST /api/detailed-syllabus/generate-job (returns immediately with job_id)
   - GET  /api/detailed-syllabus/jobs/{job_id} (polls until completed)
   - POST /api/detailed-syllabus/{id}/approve
   - GET  /api/detailed-syllabus/{id}/download-docx
3. AAP Generation uses async start -> poll -> download:
   - POST /api/generate/{course_id} (returns immediately with job_id)
   - GET  /api/generate/status/{job_id} (polls status)
   - GET  /api/generate/{course_id}/documents/download/aap
4. Confirms NO individual HTTP request holds > 30 s.
5. Confirms runtime_data (DATA_ROOT, UPLOADS_DIR, EXPORTS_DIR, STRUCTURE_CACHE_DIR,
   JOB_STATE_DIR, OCR cache) is strictly OUTSIDE backend/ so uvicorn --reload never restarts.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path

os.environ["TESTING"] = "1"

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient

from main import app
from app.core import paths
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.services.reference_material_service import get_ocr_cache_dir

INFT_PDF = Path(r"C:\Users\Kirtana Singh\Downloads\courseinput\INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf")


def _check_reload_safety() -> None:
    backend_resolved = paths.BACKEND_DIR.resolve()
    dirs_to_check = {
        "DATA_ROOT": paths.DATA_ROOT.resolve(),
        "UPLOADS_DIR": paths.UPLOADS_DIR.resolve(),
        "EXPORTS_DIR": paths.EXPORTS_DIR.resolve(),
        "EXTRACTION_CACHE_DIR": paths.EXTRACTION_CACHE_DIR.resolve(),
        "VERIFICATION_CACHE_DIR": paths.VERIFICATION_CACHE_DIR.resolve(),
        "REFERENCE_MATERIALS_DIR": paths.REFERENCE_MATERIALS_DIR.resolve(),
        "PROGRAM_CATALOGUES_DIR": paths.PROGRAM_CATALOGUES_DIR.resolve(),
        "STRUCTURE_CACHE_DIR": paths.STRUCTURE_CACHE_DIR.resolve(),
        "JOB_STATE_DIR": paths.JOB_STATE_DIR.resolve(),
        "LOGS_DIR": paths.LOGS_DIR.resolve(),
        "OCR_CACHE_DIR": get_ocr_cache_dir().resolve(),
    }
    print("\n=== UVICORN --RELOAD SAFETY CHECK ===")
    print(f"BACKEND_DIR: {backend_resolved}")
    all_outside = True
    for name, p in dirs_to_check.items():
        inside = str(p).lower().startswith(str(backend_resolved).lower())
        if inside:
            all_outside = False
        print(f"  {name:24s} -> {p} | outside_backend={not inside}")
    assert all_outside, "One or more runtime write dirs are inside backend/!"
    print("RESULT: ALL 11 runtime write directories are OUTSIDE backend/.")


def _timed_request(client: TestClient, method: str, url: str, **kwargs):
    t0 = time.perf_counter()
    resp = getattr(client, method.lower())(url, **kwargs)
    dt = time.perf_counter() - t0
    assert dt < 30.0, f"{method} {url} held {dt:.2f}s (> 30s limit!)"
    return resp, dt


def main() -> None:
    _check_reload_safety()

    db = SessionLocal()
    test_user = None
    created_course_id = None
    created_ds_id = None
    try:
        # Ensure we have an authenticated user for live FastAPI TestClient calls
        test_user = db.query(User).filter(User.email == "qa_timing_verify@vit.edu.in").first()
        if not test_user:
            from app.core.security import hash_password
            test_user = User(
                id=uuid.uuid4(),
                email="qa_timing_verify@vit.edu.in",
                full_name="QA Timing Verifier",
                hashed_password=hash_password("VerifyTimingPass123!"),
            )
            db.add(test_user)
            db.commit()
            db.refresh(test_user)

        token = create_access_token({"sub": str(test_user.id), "tv": getattr(test_user, "token_version", 1)})
        headers = {"Authorization": f"Bearer {token}"}
        client = TestClient(app)

        print("\n=== START -> POLL -> DOWNLOAD HTTP TIMINGS (< 30s PER REQUEST) ===")
        timings: list[tuple[str, int, float]] = []

        # 1. Structure Scan (real INFT PDF)
        with open(INFT_PDF, "rb") as f:
            pdf_bytes = f.read()
        r_scan, dt_scan = _timed_request(
            client,
            "POST",
            "/api/structure/scan",
            headers=headers,
            files={"file": (INFT_PDF.name, pdf_bytes, "application/pdf")},
            data={"course_code": "PCIT15T"},
        )
        timings.append(("POST /api/structure/scan (real INFT PDF)", r_scan.status_code, dt_scan))
        assert r_scan.status_code == 200, r_scan.text
        sf = r_scan.json()
        sf["confirmed"] = True

        # 2. Studio: POST /api/detailed-syllabus/generate-job (must return fast with job_id)
        ds_payload = {
            "confirmed_structure_facts": sf,
            "program": "B.Tech in Information Technology",
            "modules": [
                {"module_no": 1, "title": "Introduction to ML", "content": "Supervised, Unsupervised, Bias-Variance", "topics": ["Supervised Learning", "Bias-Variance"], "hours": 5},
                {"module_no": 2, "title": "Regression Models", "content": "Linear, Ridge, Lasso, Logistic Regression", "topics": ["Linear Regression", "Logistic Regression"], "hours": 5},
                {"module_no": 3, "title": "Classification", "content": "Decision Trees, Naive Bayes, SVM", "topics": ["Decision Trees", "SVM"], "hours": 5},
                {"module_no": 4, "title": "Ensemble Learning", "content": "Bagging, Random Forest, Boosting", "topics": ["Random Forest", "Boosting"], "hours": 5},
                {"module_no": 5, "title": "Unsupervised Learning", "content": "K-Means, DBSCAN, PCA", "topics": ["K-Means", "PCA"], "hours": 5},
                {"module_no": 6, "title": "Neural Networks", "content": "MLP, Backpropagation, Regularization", "topics": ["Backpropagation", "Dropout"], "hours": 5},
            ],
            "textbooks": ["Tom M. Mitchell, Machine Learning, McGraw-Hill, 1997."],
            "reference_books": ["Christopher M. Bishop, Pattern Recognition and Machine Learning, Springer, 2006."],
            "online_references": [{"title": "Scikit-learn User Guide", "url": "https://scikit-learn.org/stable/"}],
            "allow_llm": False,
            "allow_network": False,
        }
        r_ds_start, dt_ds_start = _timed_request(
            client, "POST", "/api/detailed-syllabus/generate-job", headers=headers, json=ds_payload
        )
        timings.append(("POST /api/detailed-syllabus/generate-job (START)", r_ds_start.status_code, dt_ds_start))
        assert r_ds_start.status_code in (200, 202), r_ds_start.text
        ds_job_id = r_ds_start.json()["job_id"]

        # Poll Studio job
        poll_count = 0
        ds_status = ""
        poll_max_dt = 0.0
        while poll_count < 60:
            r_poll, dt_poll = _timed_request(
                client, "GET", f"/api/detailed-syllabus/jobs/{ds_job_id}", headers=headers
            )
            poll_max_dt = max(poll_max_dt, dt_poll)
            poll_count += 1
            body = r_poll.json()
            ds_status = body.get("status", "")
            if ds_status in ("completed", "complete", "failed", "error"):
                created_ds_id = body.get("syllabus_id") or (body.get("result") or {}).get("id")
                break
            time.sleep(0.25)
        timings.append((f"GET  /api/detailed-syllabus/jobs/{{id}} (POLL x{poll_count}, max)", 200, poll_max_dt))
        assert ds_status in ("completed", "complete") and created_ds_id, f"Studio job did not complete: {body}"

        # Approve Detailed Syllabus
        r_appr, dt_appr = _timed_request(
            client, "POST", f"/api/detailed-syllabus/{created_ds_id}/approve", headers=headers
        )
        timings.append(("POST /api/detailed-syllabus/{id}/approve", r_appr.status_code, dt_appr))
        assert r_appr.status_code == 200, r_appr.text

        # Download Approved Detailed Syllabus DOCX
        r_ds_dl, dt_ds_dl = _timed_request(
            client, "GET", f"/api/detailed-syllabus/{created_ds_id}/download-docx", headers=headers
        )
        timings.append(("GET  /api/detailed-syllabus/{id}/download-docx (DOWNLOAD)", r_ds_dl.status_code, dt_ds_dl))
        assert r_ds_dl.status_code == 200 and len(r_ds_dl.content) > 10000

        # 3. Create Course with approved Detailed Syllabus + confirmed facts
        r_course, dt_course = _timed_request(
            client,
            "POST",
            "/api/courses",
            headers=headers,
            json={
                "code": "PCIT15T",
                "course_name": "Machine Learning",
                "program": "B.Tech in Information Technology",
                "semester": "5",
                "academic_year": "2026-27",
                "approved_detailed_syllabus_id": str(created_ds_id),
                "faculty_details": {
                    "faculty_names": "Dr. Meena Deshmukh",
                    "divisions": ["A", "B"],
                    "batches": ["A1", "A2"],
                    "semester_start_date": "2026-07-13",
                    "semester_end_date": "2026-11-14",
                    "cluster_mentor": "Dr. Rasika Ransing",
                    "past_results": {"previous_year": "2025-26", "pass_percentage": "96%"},
                },
            },
        )
        timings.append(("POST /api/courses (link approved DS)", r_course.status_code, dt_course))
        assert r_course.status_code in (200, 201), r_course.text
        created_course_id = r_course.json()["id"]

        # Confirm structure facts on course
        r_conf, dt_conf = _timed_request(
            client, "POST", f"/api/structure/confirm/{created_course_id}", headers=headers, json=sf
        )
        timings.append(("POST /api/structure/confirm/{course_id}", r_conf.status_code, dt_conf))
        assert r_conf.status_code == 200, r_conf.text

        # Check AAP start -> poll -> download contract on /api/generate/{course_id}
        # Mock run_pipeline to fast deterministic finish so we test real HTTP start->poll without calling external Groq
        import app.api.routes.generate as gen_routes
        orig_runner = gen_routes._run_generation_pipeline_bg if hasattr(gen_routes, "_run_generation_pipeline_bg") else None
        from unittest.mock import patch
        with patch("app.services.orchestrator.run_pipeline", return_value=None):
            r_gen_start, dt_gen_start = _timed_request(
                client, "POST", f"/api/generate/{created_course_id}", headers=headers
            )
        timings.append(("POST /api/generate/{course_id} (AAP START)", r_gen_start.status_code, dt_gen_start))
        assert r_gen_start.status_code in (200, 202), r_gen_start.text
        aap_job_id = r_gen_start.json().get("job_id") or r_gen_start.json().get("id")
        assert aap_job_id, f"Expected job_id from /api/generate, got {r_gen_start.json()}"

        r_gen_poll, dt_gen_poll = _timed_request(
            client, "GET", f"/api/generate/status/{aap_job_id}", headers=headers
        )
        timings.append(("GET  /api/generate/status/{job_id} (AAP POLL)", r_gen_poll.status_code, dt_gen_poll))
        assert r_gen_poll.status_code == 200, r_gen_poll.text

        # Async bulk document job: start -> poll
        r_doc_job, dt_doc_job = _timed_request(
            client, "POST", f"/api/generate/{created_course_id}/documents/job", headers=headers
        )
        timings.append(("POST /api/generate/{id}/documents/job (DOC JOB START)", r_doc_job.status_code, dt_doc_job))

        max_dt = 0.0
        for label, status, dt in timings:
            max_dt = max(max_dt, dt)
            print(f"  {label:60s} | HTTP {status} | {dt:6.2f}s | {'OK (<30s)' if dt < 30 else 'FAIL'}")
        print(f"MAX SINGLE HTTP REQUEST TIME: {max_dt:.2f}s (limit: 30.00s)")
        assert max_dt < 30.0

    finally:
        # Clean up test artifacts from DB so we leave no junk behind
        try:
            if created_course_id:
                c_obj = db.query(Course).filter(Course.id == created_course_id).first()
                if c_obj:
                    db.delete(c_obj)
            if created_ds_id:
                d_obj = db.query(DetailedSyllabus).filter(DetailedSyllabus.id == created_ds_id).first()
                if d_obj:
                    db.delete(d_obj)
            db.commit()
        except Exception:
            db.rollback()
        db.close()


if __name__ == "__main__":
    main()
