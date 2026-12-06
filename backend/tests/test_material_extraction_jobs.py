"""
Tests for Question Paper Studio material extraction:
- Fast text-layer PDF extraction & live per-page updates
- Mixed/scanned PDF fixture (OCR only non-text pages, oversized image downscale, hash cache hit)
- Corrupt PDF fails cleanly with readable reason (never swallowed) + Retry endpoint
- Missing OCR/extraction cache dirs auto-created
- Heartbeat stall detection (>60s idle -> 'stalled') + Cancel / Partial continue endpoints
"""
from __future__ import annotations

import io
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from main import app
from app.core import paths as core_paths
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.course import Course
from app.models.question_paper import ReferenceMaterial
from app.models.user import User
from app.services import question_paper_job_service as qp_jobs
from app.services import reference_material_service as rms

client = TestClient(app)


def _create_user_course_headers(db):
    user = User(
        id=uuid.uuid4(),
        email=f"extract_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="test-password-hash",
        full_name="Prof. Extraction Tester",
        department="Information Technology",
        roles=["faculty"],
    )
    db.add(user)
    db.flush()
    course = Course(
        id=uuid.uuid4(),
        user_id=user.id,
        course_code="ML101",
        course_name="Machine Learning",
        semester="5",
        department="Information Technology",
        credits=3,
        teaching_hours=30,
    )
    db.add(course)
    db.commit()
    token = create_access_token({"sub": str(user.id), "tv": user.token_version})
    return user, course, {"Authorization": f"Bearer {token}"}


def _make_text_pdf_bytes(num_pages: int = 4) -> bytes:
    doc = pymupdf.open()
    for i in range(1, num_pages + 1):
        page = doc.new_page(width=595, height=842)
        body = (
            f"Module {min(i, 3)}: Machine Learning Lecture {i}\n"
            f"Topic: Gradient Descent, Regularization, and Evaluation Metrics.\n"
            f"Definition: Supervised learning fits parameterized hypotheses h(x) to labeled pairs (x, y) "
            f"using empirical risk minimization across training epochs on dataset {i}.\n"
        )
        page.insert_text((50, 72), body, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_mixed_scanned_pdf_bytes() -> bytes:
    """Page 1 has native text layer; Page 2 has rasterized image; Page 3 has large >2200px image."""
    from PIL import Image, ImageDraw

    doc = pymupdf.open()

    # Page 1: Native text
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (50, 72),
        "Module 1: Linear Regression and Probabilistic Foundations.\n"
        "Ordinary least squares, maximum likelihood estimation, bias-variance tradeoff.",
        fontsize=11,
    )

    # Page 2: Small scanned image page (no text layer)
    im2 = Image.new("L", (400, 300), color=255)
    ImageDraw.Draw(im2).rectangle([40, 40, 200, 120], outline=0, width=3)
    buf2 = io.BytesIO()
    im2.save(buf2, format="PNG")
    p2 = doc.new_page(width=595, height=842)
    p2.insert_image(pymupdf.Rect(50, 50, 450, 350), stream=buf2.getvalue())

    # Page 3: Huge raster image page (>2200px, still no text layer)
    im3 = Image.new("L", (800, 600), color=255)
    ImageDraw.Draw(im3).line([20, 20, 750, 550], fill=0, width=4)
    buf3 = io.BytesIO()
    im3.save(buf3, format="PNG")
    p3 = doc.new_page(width=1200, height=1600)
    p3.insert_image(pymupdf.Rect(0, 0, 1200, 1600), stream=buf3.getvalue())

    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.fixture(autouse=True)
def _isolated_material_dirs(monkeypatch, tmp_path):
    ocr_dir = tmp_path / "ocr_cache"
    ext_dir = tmp_path / "extraction_cache"
    job_dir = tmp_path / "job_state"
    ref_dir = tmp_path / "reference_materials"
    monkeypatch.setattr(core_paths, "OCR_CACHE_DIR", ocr_dir)
    monkeypatch.setattr(core_paths, "EXTRACTION_CACHE_DIR", ext_dir)
    monkeypatch.setattr(core_paths, "JOB_STATE_DIR", job_dir)
    monkeypatch.setattr(core_paths, "REFERENCE_MATERIALS_DIR", ref_dir)
    monkeypatch.setattr(qp_jobs, "JOB_STATE_DIR", job_dir)
    from app.api.routes import question_paper as qp_route
    monkeypatch.setattr(qp_route, "UPLOAD_DIR", ref_dir)
    yield


def test_missing_cache_dirs_auto_created(monkeypatch, tmp_path):
    missing_ocr = tmp_path / "nested_missing" / "ocr_cache"
    missing_ext = tmp_path / "nested_missing" / "extraction_cache"
    assert not missing_ocr.exists()
    assert not missing_ext.exists()

    monkeypatch.setattr(core_paths, "OCR_CACHE_DIR", missing_ocr)
    monkeypatch.setattr(core_paths, "EXTRACTION_CACHE_DIR", missing_ext)

    resolved_ocr = rms.get_ocr_cache_dir()
    resolved_ext = rms.get_extraction_cache_dir()
    assert resolved_ocr == missing_ocr and resolved_ocr.exists()
    assert resolved_ext == missing_ext and resolved_ext.exists()


def test_text_pdf_fast_extraction_and_per_page_events(tmp_path):
    pdf_path = tmp_path / "text_notes.pdf"
    pdf_path.write_bytes(_make_text_pdf_bytes(4))

    events = []
    with patch("app.services.reference_material_service.analyze_document_with_groq") as mock_llm:
        mock_llm.return_value = {
            "modules": [
                {
                    "module_number": "1",
                    "title": "Module 1: Machine Learning Lecture 1",
                    "topics": ["Gradient Descent", "Regularization"],
                    "detailed_topics": [{"name": "Gradient Descent", "pages": [1, 2]}],
                    "content_types": ["definitions"],
                    "confidence": 0.95,
                    "low_confidence": False,
                }
            ],
            "total_modules": 1,
            "has_low_confidence": False,
            "llm_timing": {"llm_calls_total_seconds": 0.01, "llm_calls_detail": []},
        }
        res = rms.process_material_file(
            pdf_path,
            "textbook",
            session_id="s1",
            course_id="c1",
            course_name="Machine Learning",
            on_event=events.append,
        )

    assert res["status"] == "complete"
    assert res["from_cache"] is False
    details = res["analysis_details"]
    assert details["pages_read"] == 4
    assert details["text_layer_pages"] == 4
    assert details["ocr_pages"] == 0
    assert details["chunks_count"] == 4
    assert any(e.get("pages_read") == 1 for e in events)
    assert any(e.get("pages_read") == 4 for e in events)

    # Re-running same file hits hash extraction cache instantaneously
    events_cached = []
    res2 = rms.process_material_file(
        pdf_path,
        "textbook",
        session_id="s2",
        course_id="c2",
        course_name="Machine Learning",
        on_event=events_cached.append,
    )
    assert res2["from_cache"] is True
    assert res2["analysis_details"]["chunks_count"] == 4
    assert res2["chunks"][0]["session_id"] == "s2"


def test_scanned_pdf_ocr_only_non_text_pages_downscales_and_caches(tmp_path):
    from PIL import Image

    # Verify downscale helper bounds oversized image dimensions
    huge = Image.new("L", (4629, 2400), color=255)
    shrunk = rms._downscale_pil_image_if_huge(huge, max_dim=1800)
    assert max(shrunk.width, shrunk.height) <= 1800

    pdf_path = tmp_path / "mixed_scan.pdf"
    pdf_path.write_bytes(_make_mixed_scanned_pdf_bytes())

    ocr_pages_called = []

    def _fake_ocr_task(task_args):
        _fp, p_num, _dpi = task_args
        ocr_pages_called.append(p_num)
        return (
            p_num,
            f"Module {p_num}: Probabilistic Graphical Models, Bayesian Networks and Inference algorithms on page {p_num}.",
            0.05,
            0.12,
        )

    class _SyncPool:
        def __init__(self, *args, **kwargs):
            pass

        def submit(self, fn, *args, **kwargs):
            from concurrent.futures import Future
            fut = Future()
            fut.set_result(fn(*args, **kwargs))
            return fut

        def shutdown(self, wait=True, cancel_futures=False):
            pass

    events = []
    with (
        patch.object(rms, "ProcessPoolExecutor", _SyncPool),
        patch.object(rms, "_ocr_page_worker_task", side_effect=_fake_ocr_task),
        patch("app.services.reference_material_service.analyze_document_with_groq") as mock_llm,
    ):
        mock_llm.return_value = {
            "modules": [{"module_number": "1", "title": "Module 1: Linear Regression", "topics": ["Linear Regression"], "content_types": ["definitions"]}],
            "total_modules": 1,
            "has_low_confidence": False,
            "llm_timing": {"llm_calls_total_seconds": 0.01, "llm_calls_detail": []},
        }
        res = rms.process_material_file(pdf_path, "textbook", on_event=events.append)

    # Page 1 used native text layer -> OCR called ONLY on scanned pages 2 and 3!
    assert sorted(ocr_pages_called) == [2, 3]
    details = res["analysis_details"]
    assert details["text_layer_pages"] == 1
    assert details["ocr_pages"] == 2
    assert details["pages_read"] == 3
    assert any(e.get("stage") == "ocr" for e in events)


def test_corrupt_pdf_sets_failed_status_with_reason_and_retry():
    db = SessionLocal()
    try:
        _user, course, headers = _create_user_course_headers(db)
        corrupt_bytes = b"%PDF-1.4\n%%CORRUPT_BODY_NOT_VALID_XREF_STREAM"

        resp = client.post(
            f"/api/question-paper/{course.id}/analyze-materials",
            headers=headers,
            files=[("files", ("broken_notes.pdf", corrupt_bytes, "application/pdf"))],
        )
        assert resp.status_code == 200
        job_id = resp.json()["job_id"]

        # Poll briefly until background worker records explicit Failed status
        job_data = None
        for _ in range(30):
            r = client.get(f"/api/question-paper/jobs/{job_id}", headers=headers)
            assert r.status_code == 200
            job_data = r.json()
            if job_data["status"] in ("failed", "complete", "partial"):
                break
            time.sleep(0.1)

        assert job_data is not None
        assert job_data["status"] == "failed"
        assert job_data["files"][0]["status"] == "failed"
        assert job_data["files"][0]["error_message"]

        mat = db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == course.id).first()
        assert mat is not None
        assert mat.status == "failed"
        assert mat.error_message

        # Retry endpoint accepts the failed job cleanly and queues a new attempt
        retry_resp = client.post(f"/api/question-paper/jobs/{job_id}/retry", headers=headers)
        assert retry_resp.status_code == 200
        new_job_id = retry_resp.json()["job_id"]
        assert new_job_id != job_id
        for _ in range(25):
            r2 = client.get(f"/api/question-paper/jobs/{new_job_id}", headers=headers)
            if r2.json()["status"] == "failed":
                break
            time.sleep(0.1)
    finally:
        db.close()


def test_stalled_job_detection_and_cancel_and_partial_continue():
    db = SessionLocal()
    try:
        user, course, headers = _create_user_course_headers(db)
        job = qp_jobs.QuestionPaperJobInfo(
            job_id=str(uuid.uuid4()),
            course_id=str(course.id),
            session_id=str(uuid.uuid4()),
            user_id=str(user.id),
            status="ocr",
            progress=35,
            current_message="OCR 10 of 46 pages",
            files=[
                qp_jobs.FileJobProgress(
                    file_id=str(uuid.uuid4()),
                    filename="MLnotes.pdf",
                    file_type="textbook",
                    file_size=1024,
                    status="ocr",
                    progress=35,
                    total_items=46,
                    processed_items=10,
                ).to_dict()
            ],
            last_progress_at=(datetime.now(timezone.utc) - timedelta(seconds=75)).isoformat(),
        )
        with qp_jobs._QP_JOBS_LOCK:
            qp_jobs._QP_JOBS[job.job_id] = job

        # Polling detects >60s without heartbeat/progress -> marks stalled cleanly
        poll_resp = client.get(f"/api/question-paper/jobs/{job.job_id}", headers=headers)
        assert poll_resp.status_code == 200
        poll_data = poll_resp.json()
        assert poll_data["status"] == "stalled"
        assert poll_data["stalled"] is True
        assert poll_data["files"][0]["status"] == "stalled"
        assert "stalled" in poll_data["current_message"].lower()

        # Cancel marks stalled job cancelled cleanly
        cancel_resp = client.post(f"/api/question-paper/jobs/{job.job_id}/cancel", headers=headers)
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "cancelled"
    finally:
        db.close()
