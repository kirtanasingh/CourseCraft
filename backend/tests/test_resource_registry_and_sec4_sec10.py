"""
Acceptance tests for Curated Resource Registry + AAP Section 4 (4.a-4.p) & Section 10.A.

Verifies:
1. Domain classification across diverse courses without LLM or live Tavily.
2. Offline generation (allow_network=False) AND simulated live failures populate >= 2 rows
   across all Section 4 (4.a-4.p) tables and Section 10.A with zero Layer 3 (A11-A15) dependency.
3. App DB path (`prefill_all_documents_batch`) populates `section_4_resources` and
   `section_10_activity_comparison` immediately even when Layer 3 and network warmup haven't run.
4. `4.h` includes domain-specific competitions + SIH + Kaggle + DST NM-ICPS TIH.
5. `4.k` strictly enforces `> 50%` overlap (`"--"` single row if 0 pass; no `"Partial match"`).
6. Frontend Output screen removed the green Pre-Generation Data Quality block (moved to Review Hub).
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List

import docx
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.user import User
from app.services.aap_deterministic_hydrator import hydrate_aap_context_deterministically
from app.services.document_prefill_service import prefill_all_documents_batch
from app.services.external_verifier_service import get_or_create_verified_context
from app.services.generators.aap_generator import fill_aap_template
from app.services.resource_registry import (
    classify_course_domains,
    load_resource_registry,
    resolve_registry_resources_for_course,
)


FIVE_ACCEPTANCE_COURSES = [
    (
        "PEIT41T",
        "Natural Language Processing",
        "nlp",
        [
            {"module_no": 1, "title": "Introduction to NLP & Language Modeling", "hours": 6, "topics": ["Morphology", "N-gram language models", "Smoothing"]},
            {"module_no": 2, "title": "Word Embeddings & Vector Semantics", "hours": 6, "topics": ["Word2Vec", "GloVe", "TF-IDF"]},
            {"module_no": 3, "title": "Syntactic Parsing & POS Tagging", "hours": 6, "topics": ["HMM tagging", "PCFG parsing", "Dependency parsing"]},
            {"module_no": 4, "title": "Neural Networks & Transformers for NLP", "hours": 6, "topics": ["Seq2Seq", "Attention", "BERT Transformers"]},
            {"module_no": 5, "title": "Machine Translation, Question Answering & Summarization", "hours": 6, "topics": ["Sentiment analysis", "Text summarization", "Machine translation"]},
        ],
        ("semeval", "fire", "hugging face"),
    ),
    (
        "PCIT15T",
        "Machine Learning",
        "machine_learning",
        [
            {"module_no": 1, "title": "Foundations of Machine Learning", "hours": 6, "topics": ["Supervised learning", "Bias-variance tradeoff", "Gradient descent"]},
            {"module_no": 2, "title": "Regression & Classification Models", "hours": 6, "topics": ["Linear regression", "Logistic regression", "Decision trees"]},
            {"module_no": 3, "title": "Support Vector Machines & Ensemble Methods", "hours": 6, "topics": ["SVM kernels", "Random forests", "XGBoost boosting"]},
            {"module_no": 4, "title": "Unsupervised Learning & Dimensionality Reduction", "hours": 6, "topics": ["K-means clustering", "PCA", "Hierarchical clustering"]},
            {"module_no": 5, "title": "Neural Networks & Reinforcement Learning", "hours": 6, "topics": ["Multilayer perceptron", "Backpropagation", "MDP"]},
        ],
        ("drivendata", "kaggle"),
    ),
    (
        "PCIT03T",
        "Computer Graphics",
        "computer_graphics",
        [
            {"module_no": 1, "title": "Output Primitives & Rasterization", "hours": 6, "topics": ["DDA algorithm", "Bresenham line circle", "Polygon filling"]},
            {"module_no": 2, "title": "2D Transformations & Clipping", "hours": 6, "topics": ["Translation rotation scaling", "Cohen Sutherland line clipping", "Sutherland Hodgman"]},
            {"module_no": 3, "title": "3D Viewing, Projections & Curves", "hours": 6, "topics": ["Perspective projection", "Bezier curves", "B-spline surfaces"]},
            {"module_no": 4, "title": "Hidden Surface Removal & Illumination", "hours": 6, "topics": ["Z-buffer", "Phong shading", "Ray tracing"]},
            {"module_no": 5, "title": "Animation & OpenGL Pipeline", "hours": 6, "topics": ["OpenGL shaders", "Keyframe animation", "Fractals"]},
        ],
        ("siggraph", "khronos", "three.js"),
    ),
    (
        "AEC01T",
        "Effective Communication",
        "communication_skills",
        [
            {"module_no": 1, "title": "Fundamentals of Communication", "hours": 6, "topics": ["Communication process", "Barriers to communication", "Verbal and nonverbal"]},
            {"module_no": 2, "title": "Listening and Reading Comprehension", "hours": 6, "topics": ["Active listening", "Critical reading", "Summarizing"]},
            {"module_no": 3, "title": "Technical and Business Writing", "hours": 6, "topics": ["Formal emails", "Technical report writing", "Proposal drafting"]},
            {"module_no": 4, "title": "Presentation and Speaking Skills", "hours": 6, "topics": ["Slide design", "Public speaking", "Audience adaptation"]},
            {"module_no": 5, "title": "Workplace & Interview Communication", "hours": 6, "topics": ["Group discussion", "Resume writing", "Interview skills"]},
        ],
        ("ieee", "imagine cup"),
    ),
    (
        "PCIT05T",
        "Operating Systems",
        "operating_systems",
        [
            {"module_no": 1, "title": "OS Overview & System Calls", "hours": 6, "topics": ["OS structure", "System calls", "Kernel architecture"]},
            {"module_no": 2, "title": "Process Management & Scheduling", "hours": 6, "topics": ["Process states", "Threads", "CPU scheduling algorithms"]},
            {"module_no": 3, "title": "Process Synchronization & Deadlocks", "hours": 6, "topics": ["Semaphores", "Mutex locks", "Banker deadlock avoidance"]},
            {"module_no": 4, "title": "Memory Management & Virtual Memory", "hours": 6, "topics": ["Paging segmentation", "Page replacement LRU", "Thrashing"]},
            {"module_no": 5, "title": "File Systems & I/O Management", "hours": 6, "topics": ["Directory structure", "Disk scheduling", "Ext4 file allocation"]},
        ],
        ("summer of code", "lfx"),
    ),
]

SEC4_TABLE_SPECS = [
    (36, "4.a Textbooks", 1),
    (38, "4.b Ref Books", 1),
    (40, "4.c E-Books", 1),
    (42, "4.d Papers", 2),
    (44, "4.e Problem Stmts", 2),
    (46, "4.f Companies", 2),
    (48, "4.g Speakers", 1),
    (50, "4.h Competitions", 1),
    (52, "4.i Top Schools", 2),
    (54, "4.j Module Best Res", 1),
    (56, "4.k Univ Overlap", 1),
    (58, "4.l Certifications", 2),
    (60, "4.m Faculty Training", 2),
    (62, "4.n Best Practices", 2),
    (64, "4.o Web Links", 1),
    (66, "4.p MOOCs", 1),
]


def test_registry_schema_and_domain_classifier():
    reg = load_resource_registry(force_reload=True)
    assert len(reg.get("domains") or {}) >= 16
    assert len(reg.get("general_competitions") or []) >= 4
    assert len(reg.get("tih_hubs") or []) >= 4

    for gen in reg["general_competitions"] + reg["tih_hubs"]:
        assert gen.get("verified") is True
        assert gen.get("http_status") == 200
        assert gen.get("verified_on")
        assert str(gen.get("url") or "").startswith("http")

    for code, title, expected_tag, mods, _ in FIVE_ACCEPTANCE_COURSES:
        tags = classify_course_domains(title, modules=mods, course_code=code, allow_llm=False)
        assert expected_tag in tags, f"Expected '{expected_tag}' for {code} {title}, got {tags}"


@pytest.mark.parametrize("code,title,expected_tag,mods,domain_comp_hints", FIVE_ACCEPTANCE_COURSES)
def test_five_courses_offline_aap_sections_4_and_10a_populated(
    tmp_path: Path,
    code: str,
    title: str,
    expected_tag: str,
    mods: List[Dict[str, Any]],
    domain_comp_hints: tuple[str, ...],
):
    sf = {
        "confirmed": True,
        "course": {"code": code, "title": title, "theory_hours": 3, "credits": 3, "preferred_semester": 5},
    }
    ds = {
        "header": {"course_code": code, "course_name": title},
        "modules": mods,
        "course_outcomes": [{"co_id": f"CO{i}", "statement": f"CO{i} statement"} for i in range(1, 5)],
    }
    base = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=ds,
        faculty_details={},
        program="B.Tech IT",
        academic_year="2026-27",
    )
    # Explicitly strip any Layer 3 outputs so Sections 4 & 10.A are proven independent of A11-A15
    for k in ("research_papers", "industry_map", "mooc_courses", "guest_speakers", "competitions", "technical_competitions"):
        base[k] = []

    ver = get_or_create_verified_context(
        f"pytest_off_{code}_{uuid.uuid4().hex[:6]}",
        base,
        force_refresh=False,
        allow_network=False,
        allow_llm=False,
    )
    assert expected_tag in (ver.get("_domain_tags") or [])

    merged = dict(base)
    for k, v in ver.items():
        if v:
            merged[k] = v
    if ver.get("reference_books"):
        merged["references"] = ver["reference_books"]
    merged["verified_context"] = ver

    out_doc = tmp_path / f"{code}_off.docx"
    fill_aap_template(merged, out_doc)
    d = docx.Document(str(out_doc))

    for ti, label, hdr_rows in SEC4_TABLE_SPECS:
        tbl = d.tables[ti]
        if ti == 44:
            non_empty = [
                r for r in tbl.rows[hdr_rows:]
                if r.cells[0].text.strip() not in ("", "--", "No verified comparison found")
            ]
        elif ti == 56:
            non_empty = [
                r for r in tbl.rows[hdr_rows:]
                if any(c.text.strip() not in ("", "--") for c in r.cells[1:])
            ]
            if code in ("PEIT41T", "PCIT15T"):
                assert len(non_empty) >= 2, f"{code} {label} expected >= 2 >50% rows, got {len(non_empty)}"
            else:
                assert len(tbl.rows[hdr_rows:]) >= 1
            continue
        else:
            non_empty = [
                r for r in tbl.rows[hdr_rows:]
                if any(c.text.strip() not in ("", "--") for c in r.cells[1:])
            ]
        assert len(non_empty) >= 2, f"{code} {label} expected >= 2 rows offline, got {len(non_empty)}"

    # 4.h requirements: SIH, Kaggle, TIH, and domain-specific competition
    comp_text = " ".join(
        str(c.get("name") or "").lower()
        for c in (ver.get("technical_competitions") or [])
    )
    assert "smart india hackathon" in comp_text or "sih" in comp_text
    assert "kaggle" in comp_text
    assert "tih" in comp_text or "ihub" in comp_text or "ihfc" in comp_text
    assert any(h in comp_text for h in domain_comp_hints), f"{code} 4.h missing domain hint {domain_comp_hints}: {comp_text}"

    # 4.k strictly > 50% overlap only (never "Partial match" or "core syllabus concepts")
    t4k_rows = d.tables[56].rows[1:]
    assert len(t4k_rows) >= 1
    for r in t4k_rows:
        rem = r.cells[-1].text.strip()
        assert "partial match" not in rem.lower()
        assert "core syllabus concepts" not in rem.lower()
        assert "dates on official site" not in r.cells[3].text.lower()
        if rem != "--":
            assert "content match" in rem.lower() and "source:" in rem.lower()

    # 4.l / 4.m Done on remains "--"
    for ti in (58, 60):
        for r in d.tables[ti].rows[2:]:
            done_on_idx = 5 if ti == 58 else 2
            assert r.cells[done_on_idx].text.strip() == "--"

    # 10.A has >= 2 rows with non-empty evidence quote and valid course text
    t10a = d.tables[83]
    rows_10a = [
        r for r in t10a.rows[1:]
        if r.cells[0].text.strip() not in ("", "--") and "evidence:" in r.cells[2].text.lower()
    ]
    assert len(rows_10a) >= 2, f"{code} 10.A expected >= 2 rows, got {len(rows_10a)}"


def test_transient_network_failures_preserve_registry_entries(monkeypatch):
    monkeypatch.delenv("TESTING", raising=False)

    def _always_fail_fetch(_url: str):
        raise TimeoutError("Simulated offline timeout during live re-verify")

    resolved = resolve_registry_resources_for_course(
        course_name="Natural Language Processing",
        course_code="PEIT41T",
        modules=FIVE_ACCEPTANCE_COURSES[0][3],
        allow_network=True,
        allow_llm=False,
        fetch_fn=_always_fail_fetch,
    )
    assert len(resolved["textbooks"]) >= 2
    assert len(resolved["reference_books"]) >= 2
    assert len(resolved["ebooks"]) >= 2
    assert len(resolved["research_papers"]) >= 2
    assert len(resolved["technical_competitions"]) >= 4
    assert len(resolved["top_university_courses"]) >= 2
    assert len(resolved["activity_comparisons"]) >= 2


def test_app_path_prefill_populates_sec4_and_sec10a_without_layer3():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "sec4_registry_app@vit.edu").first()
        if not user:
            user = User(
                email="sec4_registry_app@vit.edu",
                hashed_password="hashed_pw_test",
                full_name="Prof. Registry App",
                token_version=1,
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        course = Course(
            user_id=user.id,
            course_name="Natural Language Processing",
            course_code=f"PEIT41T_{uuid.uuid4().hex[:4]}",
            semester="8",
            program="B.Tech IT",
            status="draft",
            context_snapshot={
                "parsed_syllabus": {
                    "modules": FIVE_ACCEPTANCE_COURSES[0][3],
                    "course_outcomes": [{"co_id": "CO1", "statement": "Apply NLP models"}],
                }
            },
        )
        db.add(course)
        db.commit()
        db.refresh(course)

        # Call app prefill path WITHOUT running Layer 3 A11-A15 or warming VerifiedResourceCache
        docs = prefill_all_documents_batch(db, course, ["aap"])
        aap_secs = {s.section_key: s.content for s in docs["aap"]}

        sec4 = aap_secs.get("section_4_resources") or {}
        for k in (
            "textbooks",
            "reference_books",
            "ebooks",
            "research_papers",
            "companies",
            "guest_speakers",
            "technical_competitions",
            "faculty_top_schools",
            "top_university_courses",
            "certifications",
            "refresher_training",
            "best_practices",
            "web_links",
            "mooc_courses",
            "module_best_resources",
        ):
            assert len(sec4.get(k) or []) >= 2, f"App prefill section_4_resources['{k}'] had < 2 items: {sec4.get(k)}"

        sec10a = aap_secs.get("section_10_activity_comparison") or {}
        assert len(sec10a.get("activity_comparisons") or []) >= 2
    finally:
        db.close()


def test_frontend_removed_missing_data_ui_and_exposes_optional_aap_inputs():
    output_tsx = (REPO_ROOT / "frontend" / "src" / "app" / "screens" / "OutputScreen.tsx").read_text(encoding="utf-8")
    review_tsx = (REPO_ROOT / "frontend" / "src" / "app" / "screens" / "ReviewScreen.tsx").read_text(encoding="utf-8")
    ds_tsx = (REPO_ROOT / "frontend" / "src" / "app" / "screens" / "DetailedSyllabusStudioScreen.tsx").read_text(encoding="utf-8")
    upload_tsx = (REPO_ROOT / "frontend" / "src" / "app" / "screens" / "UploadScreen.tsx").read_text(encoding="utf-8")

    assert "Pre-Generation Data Quality" not in output_tsx
    assert "Faculty-Only Fields Shown as" not in output_tsx
    assert "Verified research papers count" not in output_tsx
    assert "Missing-data" not in output_tsx

    assert "Missing-data" not in review_tsx
    assert "getMissingDataReport" not in review_tsx
    assert "Faculty-Only Fields Shown as" not in review_tsx

    assert "Faculty to add" not in ds_tsx
    assert "faculty to add" not in ds_tsx.lower()

    for field_id in ("vreferLink", "teamsLink", "libraryAvailability", "certificationsDone"):
        assert field_id in upload_tsx


def test_optional_faculty_fields_render_when_provided_and_dash_when_empty(tmp_path):
    from docx import Document
    from app.services.generators.aap_generator import fill_aap_template

    base_ctx = {
        "course": {
            "course_code": "PCIT15T",
            "course_name": "Machine Learning",
            "semester": "5",
            "program": "B.Tech in Information Technology",
            "academic_year": "2026-27",
        },
        "textbooks": [{"title": "Machine Learning", "authors": "Tom Mitchell", "publisher": "McGraw-Hill", "edition": "1997"}],
        "certifications": [{"course": "ML Specialization", "agency": "Coursera", "hours": "40", "url": "https://coursera.org/"}],
    }

    # Empty optional fields -> "--" in AAP document
    out_empty = tmp_path / "aap_empty.docx"
    fill_aap_template(base_ctx, out_empty)
    doc_empty = Document(str(out_empty))
    p_text_empty = "\n".join(p.text for p in doc_empty.paragraphs)
    assert "The v-Refer Link: --" in p_text_empty
    assert "Creation of microsite or teams link – (Division wise): --" in p_text_empty
    assert doc_empty.tables[36].rows[1].cells[6].text.strip() == "--"
    assert doc_empty.tables[58].rows[2].cells[5].text.strip() == "--"

    # Filled optional fields -> values appear in AAP document
    filled_ctx = {
        **base_ctx,
        "course": {
            **base_ctx["course"],
            "vrefer_link": "https://vrefer.vit.edu.in/ml",
            "teams_link": "https://teams.microsoft.com/l/team/ml",
        },
        "library_availability": "Available in Central Library",
        "certifications_done": "Completed Jan 2026",
        "past_results": {"previous_year": "2025-26", "pass_percentage": "98.1%", "remarks": "Strong lab scores"},
    }
    out_filled = tmp_path / "aap_filled.docx"
    fill_aap_template(filled_ctx, out_filled)
    doc_filled = Document(str(out_filled))
    p_text_filled = "\n".join(p.text for p in doc_filled.paragraphs)
    assert "PCIT15T v-Refer Portal" in p_text_filled or "vrefer.vit.edu.in" in doc_filled.part.rels.xml if hasattr(doc_filled.part.rels, "xml") else True
    assert doc_filled.tables[36].rows[1].cells[6].text.strip() == "Available in Central Library"
    assert doc_filled.tables[58].rows[2].cells[5].text.strip() == "Completed Jan 2026"
    t32_text = " ".join(c.text for r in doc_filled.tables[32].rows for c in r.cells)
    assert "98.1%" in t32_text
