"""
Tests for resilience, CORS-safe error handling, async Question Paper polling jobs,
and Review Hub summary performance (Step 3 verification).
"""

import os
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

os.environ["TESTING"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import app  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.aap_section import AAPSection  # noqa: E402
from app.models.course import Course  # noqa: E402
from app.models.question_paper import QuestionPaper, QuestionPaperWorkflowDraft  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import question_generation_job_service as qg_svc  # noqa: E402


# Register a test-only route that triggers an unhandled RuntimeError
@app.get("/api/_test_internal_error")
def _test_internal_error_route():
    raise RuntimeError("Simulated unexpected backend crash")


@pytest.fixture(scope="function")
def test_env():
    db = SessionLocal()
    client = TestClient(app, raise_server_exceptions=False)
    email = f"resilience_test_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        id=uuid.uuid4(),
        email=email,
        full_name="Prof. Resilience Tester",
        hashed_password=hash_password("TestPass123!"),
        department="Computer Engineering",
        program="B.Tech Computer Engineering",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    course = Course(
        id=uuid.uuid4(),
        user_id=user.id,
        course_name="Machine Learning",
        course_code="ML999",
        semester="VI",
        program="B.Tech Computer Engineering",
        status="complete",
        context_snapshot={
            "course": {
                "course_name": "Machine Learning",
                "course_code": "ML999",
                "semester": "VI",
                "program": "B.Tech Computer Engineering",
            },
            "parsed_syllabus": {
                "raw_units": [
                    {"unit_title": "Module 1: Supervised Learning", "topics": ["Linear Regression", "Decision Trees"], "hours": 6},
                    {"unit_title": "Module 2: Neural Networks", "topics": ["Backpropagation", "CNNs"], "hours": 6},
                ],
                "textbooks": ["Pattern Recognition and Machine Learning - Bishop"],
                "references": ["Deep Learning - Goodfellow"],
                "prerequisites": ["Linear Algebra"],
                "keywords": ["machine learning", "classification", "neural networks"],
            },
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Explain supervised learning algorithms", "blooms_level": "understand"},
                {"co_id": "CO2", "statement": "Apply neural network architectures", "blooms_level": "apply"},
            ],
        },
    )
    db.add(course)
    db.commit()
    db.refresh(course)

    token = create_access_token({"sub": str(user.id), "token_version": getattr(user, "token_version", 1)})
    headers = {
        "Authorization": f"Bearer {token}",
        "Origin": "http://localhost:5173",
    }
    yield {"db": db, "client": client, "user": user, "course": course, "headers": headers}

    # Cleanup
    try:
        db.query(QuestionPaper).filter(QuestionPaper.course_id == course.id).delete()
        db.query(QuestionPaperWorkflowDraft).filter(QuestionPaperWorkflowDraft.course_id == course.id).delete()
        db.query(AAPSection).filter(AAPSection.course_id == course.id).delete()
        db.query(Course).filter(Course.id == course.id).delete()
        db.query(User).filter(User.id == user.id).delete()
        db.commit()
    finally:
        db.close()


def test_unhandled_500_returns_json_error_id_and_cors_headers(test_env):
    client = test_env["client"]
    resp = client.get(
        "/api/_test_internal_error",
        headers={"Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 500
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert resp.headers.get("access-control-allow-credentials") == "true"
    assert resp.headers.get("x-error-id")
    body = resp.json()
    assert "detail" in body
    assert "error_id" in body and len(body["error_id"]) >= 8
    assert body["error_id"] == resp.headers.get("x-error-id")


def test_http_404_returns_json_error_id_and_cors_headers(test_env):
    client = test_env["client"]
    fake_id = str(uuid.uuid4())
    resp = client.get(
        f"/api/sections/{fake_id}/documents/summary",
        headers=test_env["headers"],
    )
    assert resp.status_code == 404
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    body = resp.json()
    assert body["detail"] == "Course not found"
    assert "error_id" in body and len(body["error_id"]) >= 8


def test_review_hub_summary_endpoint_fast_and_no_n_plus_1(test_env):
    client = test_env["client"]
    cid = str(test_env["course"].id)

    # First call populates missing sections in a single batch
    resp1 = client.get(f"/api/sections/{cid}/documents/summary", headers=test_env["headers"])
    assert resp1.status_code == 200
    data = resp1.json()
    assert data["course_id"] == cid
    assert data["course_name"] == "Machine Learning"
    assert data["course_code"] == "ML999"
    assert "documents" in data
    for key in ("mapping", "aap", "detailed_syllabus", "handbook", "audit", "question_paper"):
        assert key in data["documents"]
        assert data["documents"][key]["total_count"] > 0

    # Second (warm) call must stay well under 10 SQL queries (vs 71 before fix)
    sql_queries = [0]

    def _cnt(conn, cursor, statement, parameters, context, executemany):
        sql_queries[0] += 1

    event.listen(engine, "before_cursor_execute", _cnt)
    try:
        t0 = time.perf_counter()
        resp2 = client.get(f"/api/sections/{cid}/documents/summary", headers=test_env["headers"])
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
    finally:
        event.remove(engine, "before_cursor_execute", _cnt)

    assert resp2.status_code == 200
    assert sql_queries[0] <= 6, f"Expected <=6 SQL queries on warm summary, got {sql_queries[0]}"
    assert elapsed_ms < 2000.0, f"Summary endpoint took too long: {elapsed_ms:.1f}ms"


def test_question_paper_polling_job_lifecycle_and_disk_persistence(test_env):
    client = test_env["client"]
    cid = str(test_env["course"].id)

    def fake_plan_slots(course_name, questions_config, course_context=None):
        return [
            {"question_number": 1, "sub_letter": "A", "marks": 10, "module_no": 1, "subtopic": "Linear Regression"},
            {"question_number": 1, "sub_letter": "B", "marks": 10, "module_no": 2, "subtopic": "Backpropagation"},
        ]

    def fake_generate_slot(**kwargs):
        slot = kwargs["slot"]
        time.sleep(0.05)
        return {
            "id": str(uuid.uuid4()),
            "question_number": slot["question_number"],
            "sub_letter": slot["sub_letter"],
            "question_text": f"Explain {slot['subtopic']} with an example.",
            "marks": slot["marks"],
            "module_no": slot["module_no"],
            "co_mapped": "CO1",
            "bloom_level": "Understand",
            "status": "generated",
        }

    payload = {
        "exam_type": "MSE-2",
        "total_marks": 20,
        "override_weightage_warning": True,
        "modules_config": [
            {"id": "1", "name": "Module 1: Supervised Learning", "weightage": 50},
            {"id": "2", "name": "Module 2: Neural Networks", "weightage": 50},
        ],
        "structure_settings": {
            "total_marks": 20,
            "modules_config": [
                {"id": "1", "name": "Module 1: Supervised Learning", "weightage": 50},
                {"id": "2", "name": "Module 2: Neural Networks", "weightage": 50},
            ],
            "questions_config": [
                {
                    "question_number": 1,
                    "attempt_rule": "attempt_all",
                    "sub_questions": [
                        {"sub_letter": "A", "marks": 10, "module_id": "1", "bloom_level": "Understand"},
                        {"sub_letter": "B", "marks": 10, "module_id": "2", "bloom_level": "Apply"},
                    ],
                }
            ],
        },
    }

    with (
        patch("app.services.question_paper_service.plan_paper_slots", side_effect=fake_plan_slots),
        patch("app.services.question_paper_service.generate_and_verify_slot", side_effect=fake_generate_slot),
    ):
        t0 = time.perf_counter()
        start_resp = client.post(
            f"/api/question-paper/{cid}/generate-job",
            json=payload,
            headers=test_env["headers"],
        )
        start_ms = (time.perf_counter() - t0) * 1000.0
        assert start_resp.status_code == 200, start_resp.text
        assert start_ms < 2000.0, f"POST /generate-job blocked for {start_ms:.1f}ms"
        start_data = start_resp.json()
        job_id = start_data["job_id"]
        assert start_data["total_questions"] == 2

        # Poll until complete
        final_data = None
        for _ in range(60):
            poll_resp = client.get(
                f"/api/question-paper/generation-jobs/{job_id}",
                headers=test_env["headers"],
            )
            assert poll_resp.status_code == 200
            final_data = poll_resp.json()
            if final_data["status"] in ("complete", "failed"):
                break
            time.sleep(0.1)

        assert final_data is not None
        assert final_data["status"] == "complete", final_data
        assert final_data["progress"] == 100
        assert final_data["completed_questions"] == 2
        assert final_data["total_questions"] == 2
        assert len(final_data["questions"]) == 2
        assert final_data["paper_id"] is not None

        # Simulate server restart wiping in-memory dict -> disk fallback recovers completed job
        with qg_svc._GEN_JOBS_LOCK:
            qg_svc._GEN_JOBS.pop(job_id, None)

        recovered_resp = client.get(
            f"/api/question-paper/generation-jobs/{job_id}",
            headers=test_env["headers"],
        )
        assert recovered_resp.status_code == 200
        recovered = recovered_resp.json()
        assert recovered["status"] == "complete"
        assert len(recovered["questions"]) == 2
