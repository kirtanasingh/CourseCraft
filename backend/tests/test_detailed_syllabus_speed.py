from __future__ import annotations

import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from docx import Document

from app.services import aap_section4_verifier as a4v
from app.services import detailed_syllabus_agents as dsa
from app.services.generators.detailed_syllabus_studio_docx import build_studio_detailed_syllabus_docx


def _sample_sf_and_mods():
    sf = {
        "confirmed": True,
        "course": {
            "code": "PCIT15T",
            "title": "Machine Learning",
            "theory_hours": 3,
            "tutorial_hours": 0,
            "practical_hours": 2,
            "credits": 3,
            "preferred_semester": 5,
            "vertical": "Core",
        },
        "paired_lab_course": {"code": "PCIT15P", "title": "Machine Learning Lab", "credits": 1, "practical_hours": 2},
        "assessment": {"theory": {"isa": 20, "mse": 30, "ese": 50, "total": 100}},
    }
    mods = [
        {"module_no": 1, "title": "Introduction to Machine Learning", "hours": 6, "topics": ["Supervised learning", "Unsupervised learning", "Bias-variance tradeoff"]},
        {"module_no": 2, "title": "Regression & Classification", "hours": 8, "topics": ["Linear regression", "Logistic regression", "Decision trees"]},
        {"module_no": 3, "title": "Support Vector Machines & Ensembles", "hours": 8, "topics": ["SVM kernels", "Bagging", "Boosting & Random Forest"]},
        {"module_no": 4, "title": "Clustering & Dimensionality Reduction", "hours": 7, "topics": ["K-Means", "Hierarchical clustering", "PCA & SVD"]},
        {"module_no": 5, "title": "Neural Networks", "hours": 8, "topics": ["Perceptron", "Backpropagation", "Regularization"]},
        {"module_no": 6, "title": "Reinforcement Learning", "hours": 5, "topics": ["MDP", "Q-learning", "Policy gradient"]},
    ]
    return sf, mods


def test_parallel_lo_numbering_and_matrices_integrity() -> None:
    sf, mods = _sample_sf_and_mods()
    sections_emitted = []
    res = dsa.run_detailed_syllabus_agents(
        confirmed_structure_facts=sf,
        modules=mods,
        program="B.Tech in Information Technology",
        allow_llm=False,
        allow_network=False,
        section_cb=lambda k, _v: sections_emitted.append(k),
    )
    assert {"header", "preamble", "objectives", "course_outcomes", "modules", "learning_outcomes", "matrices", "resources"}.issubset(set(sections_emitted))

    los = res["learning_outcomes"]
    expected_codes = [f"LO{m['module_no']}.{j}" for m in mods for j in range(1, 7)]
    assert [lo["id"] for lo in los] == expected_codes
    assert res["matrices"]["denominator"] == len(los)
    assert len(res["matrices"]["co_po"]) == len(res["course_outcomes"])
    assert len(res["matrices"]["co_pso"]) == len(res["course_outcomes"])


def test_verification_timeout_still_produces_valid_docx(tmp_path: Path) -> None:
    sf, mods = _sample_sf_and_mods()

    def _slow_fetch(url, *args, **kwargs):
        time.sleep(2.5)
        return None

    with patch.object(a4v, "default_fetch_url", side_effect=_slow_fetch):
        t0 = time.perf_counter()
        content = dsa.run_detailed_syllabus_agents(
            confirmed_structure_facts=sf,
            modules=mods,
            program="B.Tech in Information Technology",
            textbooks=["Slow Uncached Textbook — Example Author, 2025"],
            online_references=[
                {"title": "Slow Resource 1", "url": "https://slow-example-1.invalid/page"},
                {"title": "Slow Resource 2", "url": "https://slow-example-2.invalid/page"},
            ],
            allow_llm=False,
            allow_network=True,
            verification_budget_s=1.0,
        )
        elapsed = time.perf_counter() - t0

    assert elapsed < 4.5, f"Verification cap exceeded: took {elapsed:.2f}s"
    assert content["verification_pending"] is True

    out_docx = tmp_path / "PCIT15T_studio_capped.docx"
    build_studio_detailed_syllabus_docx(content, out_docx, confirmed_structure_facts=sf)
    assert out_docx.exists() and out_docx.stat().st_size > 10000
    doc = Document(str(out_docx))
    assert len(doc.tables) >= 7


def test_cache_hit_skips_http_requests(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(a4v, "_ds_cache_path", lambda: tmp_path / "ds_cache.json")
    http_calls = {"n": 0}

    class _Resp:
        def __init__(self, target_url: str, html_body: str):
            self.status_code = 200
            self.text = html_body
            self.url = target_url
            self.headers = {"Content-Type": "text/html"}
            self.content = b""

    def _fake_get(url, *args, **kwargs):
        http_calls["n"] += 1
        return _Resp(
            url,
            "<html><title>Stanford MIT Machine Learning Course</title><body>Stanford MIT Machine Learning Course syllabus lectures</body></html>",
        )

    with patch("app.services.aap_section4_verifier.requests.get", side_effect=_fake_get):
        res1 = a4v.discover_and_verify_resources_shared(
            [],
            [],
            [
                {"title": "Stanford Machine Learning Course", "url": "https://cs229.stanford.edu/syllabus.html"},
                {"title": "MIT Machine Learning Notes", "url": "https://ocw.mit.edu/ml"},
            ],
            course_name="Machine Learning",
            modules=[],
            allow_network=True,
            allow_llm=False,
            budget_seconds=10.0,
        )
        calls_first = http_calls["n"]
        assert calls_first >= 2
        assert len(res1["online_references"]) >= 2

        # Second call with 2 textbooks + 2 reference books + 2 URLs in 30d cache MUST skip all HTTP requests
        http_calls["n"] = 0
        for b_sec, b_title in (
            ("4.a", "Cached ML Book 1"),
            ("4.a", "Cached ML Book 2"),
            ("4.b", "Cached Ref Book 1"),
            ("4.b", "Cached Ref Book 2"),
        ):
            a4v._set_ds_cached(
                f"book|{b_sec}|{b_title.lower()}|tom mitchell",
                {
                    "title": b_title,
                    "authors": "Tom Mitchell",
                    "publisher": "McGraw-Hill",
                    "edition": "1997",
                    "year": "1997",
                    "modules": "1, 2",
                    "url": "https://openlibrary.org/works/OL1W",
                    "available_in_library": "--",
                    "verified": True,
                    "source": "Open Library",
                },
            )
        res2 = a4v.discover_and_verify_resources_shared(
            [{"title": "Cached ML Book 1", "authors": "Tom Mitchell"}, {"title": "Cached ML Book 2", "authors": "Tom Mitchell"}],
            [{"title": "Cached Ref Book 1", "authors": "Tom Mitchell"}, {"title": "Cached Ref Book 2", "authors": "Tom Mitchell"}],
            [
                {"title": "Stanford Machine Learning Course", "url": "https://cs229.stanford.edu/syllabus.html"},
                {"title": "MIT Machine Learning Notes", "url": "https://ocw.mit.edu/ml"},
            ],
            course_name="Machine Learning",
            modules=[],
            allow_network=True,
            allow_llm=False,
            budget_seconds=10.0,
        )
        assert http_calls["n"] == 0, f"Expected 0 HTTP calls on cache hit, got {http_calls['n']}"
        assert len(res2["textbooks"]) == 2
        assert len(res2["reference_books"]) == 2
        assert len(res2["online_references"]) == 2
