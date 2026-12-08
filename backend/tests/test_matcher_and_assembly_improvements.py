"""
Comprehensive verification tests for:
A. Multi-signal syllabus course matcher (tolerant codes, real syllabi, stripped/wrong code fallbacks, relevance search)
B. Canonical assembly section counts (no 55/55 or 21/10 inflation from legacy keys), idempotent auto-start & re-assemble guard
C. Parallel offline assembly (zero external network/LLM calls at assembly time)
"""
from __future__ import annotations

import uuid
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.user import User
from app.services.detailed_syllabus_parser import parse_syllabus_input
from app.services.document_job_service import (
    compute_canonical_section_counts,
    start_document_job,
)
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP
from app.services.programme_structure_scanner import (
    AUTO_SELECT_MARGIN_THRESHOLD,
    AUTO_SELECT_SCORE_THRESHOLD,
    clean_course_code,
    load_cached_index,
    match_course_in_index,
    search_scanned_catalogue,
)

client = TestClient(app)

CACHED_HASH = "3a96c7d637313ccfb767bdc5dea70f338fcbe11496b8e776883a176fa3564376"


def _sample_index() -> dict:
    cached = load_cached_index(CACHED_HASH)
    if cached:
        return cached
    return {
        "file_hash": "synthetic_hash",
        "courses": {
            "PCIT05T": {
                "code": "PCIT05T",
                "title": "Operating Systems",
                "normalized_title": "operating systems",
                "vertical": "PC_PCC",
                "credits": 2,
                "preferred_semester": 4,
                "source_pages": [5],
            },
            "PCIT05P": {
                "code": "PCIT05P",
                "title": "Operating Systems Lab",
                "normalized_title": "operating systems lab",
                "vertical": "PC_PCC",
                "credits": 1,
                "preferred_semester": 4,
                "source_pages": [5],
            },
            "PEIT41T": {
                "code": "PEIT41T",
                "title": "Natural Language Processing",
                "normalized_title": "natural language processing",
                "vertical": "PC_PEC",
                "credits": 2,
                "preferred_semester": 8,
                "source_pages": [12],
            },
            "PEIT41P": {
                "code": "PEIT41P",
                "title": "Natural Language Processing Lab",
                "normalized_title": "natural language processing lab",
                "vertical": "PC_PEC",
                "credits": 1,
                "preferred_semester": 8,
                "source_pages": [12],
            },
            "PEIT29T": {
                "code": "PEIT29T",
                "title": "Probabilistic Graphical Model",
                "normalized_title": "probabilistic graphical model",
                "vertical": "PC_PEC",
                "credits": 2,
                "preferred_semester": 7,
                "source_pages": [11],
            },
            "AEC01T": {
                "code": "AEC01T",
                "title": "Effective Communication",
                "normalized_title": "effective communication",
                "vertical": "HSSM_AEC",
                "credits": 2,
                "preferred_semester": 1,
                "source_pages": [1],
            },
            "PCIT15T": {
                "code": "PCIT15T",
                "title": "Machine Learning",
                "normalized_title": "machine learning",
                "vertical": "PC_PCC",
                "credits": 2,
                "preferred_semester": 5,
                "source_pages": [7],
            },
            "PCIT15P": {
                "code": "PCIT15P",
                "title": "Machine Learning Lab",
                "normalized_title": "machine learning lab",
                "vertical": "PC_PCC",
                "credits": 1,
                "preferred_semester": 5,
                "source_pages": [7],
            },
        },
        "semester_totals": [],
        "parse_failures": [],
    }


def test_clean_course_code_tolerant_styles():
    assert clean_course_code("PE IT 41 T") == "PEIT41T"
    assert clean_course_code("pcit-05t") == "PCIT05T"
    assert clean_course_code("AEC01T*") == "AEC01T"


def test_multisignal_matcher_code_removed_and_wrong_code():
    idx = _sample_index()

    # 1. Code removed completely, title present -> auto-select with score >= threshold & clear margin
    res_no_code = match_course_in_index(
        idx,
        course_code="",
        course_title="Probabilistic Graphical Model",
    )
    assert res_no_code["course"] is not None
    assert res_no_code["course"]["code"] == "PEIT29T"
    assert res_no_code["match_score"] >= AUTO_SELECT_SCORE_THRESHOLD
    assert len(res_no_code["candidates"]) >= 2
    assert (res_no_code["candidates"][0]["score"] - res_no_code["candidates"][1]["score"]) >= AUTO_SELECT_MARGIN_THRESHOLD

    # 2. Spaced code inside header/footer text -> auto-select
    res_spaced = match_course_in_index(
        idx,
        course_code="",
        header_text="VIT Mumbai | Course Code: PE IT 41 T",
        course_title="Natural Language Processing (NLP)",
    )
    assert res_spaced["course"] is not None
    assert res_spaced["course"]["code"] == "PEIT41T"

    # 3. Module-title only (no code, no explicit course title header) -> matches Operating Systems PCIT05T #1
    res_mod_only = match_course_in_index(
        idx,
        course_code="",
        course_title="",
        header_text="1. Module 1 – Overview of Operating System",
        module_titles=[
            "Overview of Operating System",
            "Process Management",
            "Special Purpose Operating Systems",
        ],
    )
    assert res_mod_only["candidates"][0]["code"] == "PCIT05T"

    # 4. Explicit wrong code triggers ambiguity/fallback with PCIT15T ranked #1
    res_wrong_code = match_course_in_index(
        idx,
        course_code="CE3051",
        course_title="Machine Learning",
        semester_hint=6,
        credits_hint=4.0,
    )
    assert res_wrong_code["course"] is None
    assert res_wrong_code["confidence"] == "ambiguous"
    assert res_wrong_code["candidates"][0]["code"] == "PCIT15T"
    assert res_wrong_code["candidates"][0]["score"] > res_wrong_code["candidates"][1]["score"]


def test_real_five_syllabi_end_to_end():
    dl_dir = Path(r"C:\Users\Kirtana Singh\Downloads\courseinput")
    idx = load_cached_index(CACHED_HASH)
    if not dl_dir.exists() or not idx:
        return  # skip cleanly in environments without local sample files

    expectations = [
        ("os-syllabus.pdf", "PCIT05T", True),
        ("VIT_NLP_Module_Wise_Syllabus.docx", "PEIT41T", True),
        ("PGM_Module_Wise_Syllabus_VIT.pdf", "PEIT29T", True),
        ("VIT_Effective_Communication_Syllabus.docx", "AEC01T", True),
        ("machine_learning_syllabus.pdf", "PCIT15T", False),  # wrong code CE3051 -> top candidate PCIT15T
    ]
    for fname, expected_code, expect_auto in expectations:
        fpath = dl_dir / fname
        assert fpath.exists(), f"Missing sample syllabus: {fpath}"
        parsed = parse_syllabus_input(file_bytes=fpath.read_bytes(), filename=fname, allow_llm=False)
        meta = parsed["extracted_metadata"]
        res = match_course_in_index(
            idx,
            course_code=meta["course_code"],
            course_title=meta["course_title"],
            semester_hint=meta["semester"],
            credits_hint=meta["credits"],
            header_text=meta["header_text"],
            footer_text=meta["footer_text"],
            module_titles=meta["module_titles"],
        )
        assert res["candidates"][0]["code"] == expected_code, f"{fname} top1 was {res['candidates'][0]}"
        if expect_auto:
            assert res["course"] is not None
            assert res["course"]["code"] == expected_code


def test_catalogue_search_relevance_order():
    idx = load_cached_index(CACHED_HASH)
    if not idx:
        return
    results = search_scanned_catalogue(CACHED_HASH, query="", limit=3, course_title="Machine Learning")
    assert results[0]["code"] == "PCIT15T"
    q_results = search_scanned_catalogue(CACHED_HASH, query="Operating Systems", limit=5)
    assert q_results[0]["code"] == "PCIT05T"


def test_canonical_section_counts_ignore_legacy_rows_and_prevent_55_of_55():
    db = SessionLocal()
    try:
        owner = User(
            id=uuid.uuid4(),
            email=f"cnt_{uuid.uuid4().hex[:6]}@vit.edu",
            hashed_password="x",
            full_name="Test Faculty",
            department="Information Technology",
            roles=["faculty"],
            token_version=1,
        )
        db.add(owner)
        db.flush()

        course = Course(
            id=uuid.uuid4(),
            user_id=owner.id,
            course_code="TEST99T",
            course_name="Count Canonicalization Course",
            semester="5",
            department="Information Technology",
            program="B.Tech Information Technology",
            teaching_hours=30,
            credits=2,
            context_snapshot={"course": {"course_code": "TEST99T", "course_name": "Count Canonicalization Course"}},
        )
        db.add(course)
        db.flush()

        # Insert all 44 canonical rows
        for dt, defs in DOCUMENT_SECTIONS_MAP.items():
            for sec in defs:
                db.add(
                    AAPSection(
                        id=uuid.uuid4(),
                        course_id=course.id,
                        document_type=dt,
                        section_key=sec["key"],
                        content={"text": f"Approved {sec['key']}"},
                        status="approved",
                        approved=True,
                        version=1,
                    )
                )

        # Insert 11 legacy non-canonical AAP keys (matching PCIT05T DB legacy rows!)
        for legacy_key in (
            "co_po_mapping", "co_pso_mapping", "learning_outcomes", "mooc_recommendations",
            "references", "research_papers", "assessment_plan", "lab_practicals",
            "industry_map", "course_objectives", "assignments",
        ):
            db.add(
                AAPSection(
                    id=uuid.uuid4(),
                    course_id=course.id,
                    document_type="aap",
                    section_key=legacy_key,
                    content={"legacy": True},
                    status="approved",
                    approved=True,
                    version=1,
                )
            )
        db.commit()

        all_rows = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
        assert len(all_rows) == 55  # 44 canonical + 11 legacy rows in DB

        counts = compute_canonical_section_counts(all_rows)
        assert counts["approved_sections_count"] == 44
        assert counts["total_sections_count"] == 44
        assert counts["aap_approved_count"] == 10
        assert counts["aap_total_count"] == 10
        assert counts["all_approved"] is True
        assert counts["missing_sections"] == []

        headers = {"Authorization": f"Bearer {create_access_token({'sub': str(owner.id), 'token_version': owner.token_version})}"}
        r_prev = client.get(f"/api/generate/{course.id}/documents/assembly-preview", headers=headers)
        assert r_prev.status_code == 200
        prev = r_prev.json()
        assert prev["approved_sections_count"] == 44
        assert prev["total_sections_count"] == 44
        assert prev["aap_approved_count"] == 10
        assert prev["aap_total_count"] == 10
        assert prev["all_approved"] is True
        assert prev["needs_reassembly"] is True

        # Unapprove 1 section -> must set all_approved False and list exact missing item
        target_key = DOCUMENT_SECTIONS_MAP["aap"][0]["key"]
        one_row = (
            db.query(AAPSection)
            .filter(AAPSection.course_id == course.id, AAPSection.section_key == target_key)
            .first()
        )
        assert one_row is not None
        one_row.status = "draft"
        one_row.approved = False
        db.commit()

        r_prev2 = client.get(f"/api/generate/{course.id}/documents/assembly-preview", headers=headers)
        assert r_prev2.status_code == 200
        prev2 = r_prev2.json()
        assert prev2["approved_sections_count"] == 43
        assert prev2["total_sections_count"] == 44
        assert prev2["all_approved"] is False
        assert any(m["section_key"] == target_key for m in prev2["missing_sections"])
    finally:
        db.rollback()
        db.query(AAPSection).filter(AAPSection.course_id == course.id).delete()
        db.query(Course).filter(Course.id == course.id).delete()
        db.query(User).filter(User.id == owner.id).delete()
        db.commit()
        db.close()


def test_assembly_double_start_idempotent_and_no_network():
    import time
    from app.services.document_job_service import get_document_job

    db = SessionLocal()
    owner = User(
        id=uuid.uuid4(),
        email=f"idem_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="x",
        full_name="Idem Faculty",
        department="Information Technology",
        roles=["faculty"],
        token_version=1,
    )
    course = Course(
        id=uuid.uuid4(),
        user_id=owner.id,
        course_code="IDEM01T",
        course_name="Idempotency Test Course",
        semester="4",
        department="Information Technology",
        program="B.Tech Information Technology",
        teaching_hours=30,
        credits=2,
        context_snapshot={
            "course": {"course_code": "IDEM01T", "course_name": "Idempotency Test Course", "semester": "4"},
            "modules": [{"module_no": 1, "title": "Intro Module", "topics": "Basics", "hours": 30}],
            "course_outcomes": [{"co_code": "CO1", "statement": "Understand basics", "blooms_level": "L2"}],
        },
    )
    try:
        db.add(owner)
        db.flush()
        db.add(course)
        db.commit()

        with patch.object(httpx.Client, "post", side_effect=AssertionError("LLM HTTP call forbidden during assembly")), \
             patch.object(httpx.Client, "get", side_effect=AssertionError("External HTTP GET forbidden during assembly")):
            j1 = start_document_job(course.id, owner.id, doc_type="all", force=False)
            j2 = start_document_job(course.id, owner.id, doc_type="all", force=False)
            assert j1.job_id == j2.job_id
            # Wait for background worker to settle before cleanup to avoid colliding with subsequent tests
            for _ in range(120):
                cur = get_document_job(j1.job_id)
                if cur and cur.status in ("success", "complete", "partial", "failed"):
                    break
                time.sleep(0.25)
    finally:
        db.rollback()
        from app.models.activity_event import ActivityEvent
        db.query(ActivityEvent).filter(ActivityEvent.course_id == course.id).delete()
        db.query(AAPSection).filter(AAPSection.course_id == course.id).delete()
        db.query(Course).filter(Course.id == course.id).delete()
        db.query(User).filter(User.id == owner.id).delete()
        db.commit()
        db.close()
