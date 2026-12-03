"""
Phase 1 tests: Per-run Programme Structure PDF scanner, validation, catalogue search,
prerequisite resolution, and job/Detailed Syllabus persistence.

Tests run against the real INFT NEP R-2023 Programme Structure PDF and print all
required extracted results, semester credit totals vs "Total Credits" rows, and
any parse failures.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.programme_structure_scanner import (
    _INDEX_CACHE,
    scan_structure,
    search_scanned_catalogue,
    select_course_from_cached_structure,
    validate_extracted_course,
)

# Locate the real INFT Programme Structure PDF
_CANDIDATE_PDF_PATHS = [
    Path(os.getenv("INFT_STRUCTURE_PDF", "")) if os.getenv("INFT_STRUCTURE_PDF") else None,
    Path(r"C:\Users\Kirtana Singh\Downloads\courseinput\INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf"),
    BACKEND_ROOT.parent / "tests" / "fixtures" / "INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf",
]
INFT_PDF = next((p for p in _CANDIDATE_PDF_PATHS if p and p.is_file()), None)


@pytest.fixture(scope="module")
def inft_pdf_path() -> Path:
    if INFT_PDF is None:
        pytest.skip("INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf not found on disk")
    return INFT_PDF


def test_pcit15t_full_extraction_and_paired_lab(inft_pdf_path: Path):
    res = scan_structure(
        inft_pdf_path,
        course_code="PCIT15T",
        prerequisite_codes=["VSEC01T", "PCIT01T"],
        prerequisite_for_codes=["PEIT21T"],
        allow_llm_fallback=False,
    )
    print("\n[TEST PCIT15T]", json.dumps({
        "confidence": res["confidence"],
        "source_pages": res["source_pages"],
        "course": res["course"],
        "paired_lab_course": res["paired_lab_course"],
        "assessment": res["assessment"],
        "prerequisites_resolved": res["prerequisites_resolved"],
        "warnings": res["warnings"],
        "validation": {k: v for k, v in res["validation"].items() if k != "checks"},
    }, indent=2))

    assert res["confidence"] == "exact_code"
    c = res["course"]
    assert c is not None
    assert c["code"] == "PCIT15T"
    assert c["title"] == "Machine Learning"
    assert c["vertical"] == "PC_PCC"
    assert c["theory_hours"] == 2
    assert c["practical_hours"] == 0
    assert c["tutorial_hours"] == 0
    assert c["credits"] == 2
    assert c["preferred_semester"] == 5

    # Theory assessment: 15 / 20 / 40 / 75
    assert res["assessment"]["theory"] == {"isa": 15, "mse": 20, "ese": 40, "total": 75}

    # Paired lab: PCIT15P -> 2 hrs, credit 1, 25 / None / 25 / 50
    lab = res["paired_lab_course"]
    assert lab is not None
    assert lab["code"] == "PCIT15P"
    assert lab["practical_hours"] == 2
    assert lab["credits"] == 1
    assert lab["preferred_semester"] == 5
    assert res["assessment"]["practical"] == {"isa": 25, "mse": None, "ese": 25, "total": 50}

    # Prerequisite & prerequisite_for resolution
    prereqs = {p["code"]: p for p in res["prerequisites_resolved"]["prerequisites"]}
    assert prereqs["VSEC01T"]["found"] is True
    assert prereqs["VSEC01T"]["title"] == "Structured Programming"
    assert prereqs["VSEC01T"]["semester"] == 1
    assert prereqs["PCIT01T"]["found"] is True
    assert prereqs["PCIT01T"]["semester"] == 3

    prereq_for = {p["code"]: p for p in res["prerequisites_resolved"]["prerequisite_for"]}
    assert prereq_for["PEIT21T"]["found"] is True
    assert prereq_for["PEIT21T"]["title"] == "Artificial Intelligence"
    assert prereq_for["PEIT21T"]["semester"] == 5

    assert res["validation"]["credit_formula_ok"] is True
    assert res["validation"]["assessment_sum_ok"] is True
    assert res["validation"]["catalogue_semester_credits_ok"] is True
    assert res["warnings"] == []
    assert 6 in res["source_pages"] and 24 in res["source_pages"]


def test_pcit03t_extraction(inft_pdf_path: Path):
    res = scan_structure(inft_pdf_path, course_code="PCIT03T", allow_llm_fallback=False)
    print("\n[TEST PCIT03T]", json.dumps({
        "confidence": res["confidence"],
        "cached": res["cached"],
        "source_pages": res["source_pages"],
        "course": res["course"],
        "paired_lab_course": res["paired_lab_course"],
        "assessment": res["assessment"],
    }, indent=2))

    assert res["confidence"] == "exact_code"
    assert res["cached"] is True  # Disposable SHA-256 cache hit
    c = res["course"]
    assert c["code"] == "PCIT03T"
    assert c["title"] == "Computer Graphics"
    assert c["vertical"] == "PC_PCC"
    assert c["preferred_semester"] == 5
    assert c["credits"] == 2
    assert res["paired_lab_course"]["code"] == "PCIT03P"
    assert res["paired_lab_course"]["credits"] == 1


def test_pcit09_theory_plus_tutorial(inft_pdf_path: Path):
    res = scan_structure(inft_pdf_path, course_code="PCIT09", allow_llm_fallback=False)
    print("\n[TEST PCIT09]", json.dumps({
        "confidence": res["confidence"],
        "source_pages": res["source_pages"],
        "course": res["course"],
        "assessment": res["assessment"],
        "validation": {k: v for k, v in res["validation"].items() if k != "checks"},
    }, indent=2))

    assert res["confidence"] == "exact_code"
    c = res["course"]
    assert c["code"] == "PCIT09"
    assert c["title"] == "Automata Theory"
    assert c["vertical"] == "PC_PCC"
    assert c["theory_hours"] == 2
    assert c["tutorial_hours"] == 1
    assert c["practical_hours"] == 0
    assert c["credits"] == 3
    assert c["preferred_semester"] == 4
    assert res["paired_lab_course"] is None
    assert res["assessment"]["theory"] == {"isa": 40, "mse": 20, "ese": 40, "total": 100}
    assert res["validation"]["credit_formula_ok"] is True
    assert res["validation"]["assessment_sum_ok"] is True


def test_title_only_lookup_operating_systems(inft_pdf_path: Path):
    res = scan_structure(
        inft_pdf_path,
        course_code=None,
        course_title="Operating Systems",
        allow_llm_fallback=False,
    )
    print("\n[TEST TITLE-ONLY 'Operating Systems']", json.dumps({
        "confidence": res["confidence"],
        "match_score": res["match_score"],
        "course": res["course"],
        "paired_lab_course": res["paired_lab_course"],
        "candidates": res["candidates"],
    }, indent=2))

    assert res["course"] is not None
    assert res["course"]["code"] == "PCIT05T"
    assert res["course"]["title"] == "Operating Systems"
    assert res["course"]["preferred_semester"] == 4
    assert res["course"]["credits"] == 2
    assert res["paired_lab_course"]["code"] == "PCIT05P"
    assert len(res["candidates"]) == 3


def test_base_code_ignoring_tp_suffix(inft_pdf_path: Path):
    res = scan_structure(inft_pdf_path, course_code="PCIT15", allow_llm_fallback=False)
    assert res["confidence"] == "base_code"
    assert res["course"]["code"] == "PCIT15T"
    assert res["paired_lab_course"]["code"] == "PCIT15P"
    assert len(res["candidates"]) == 3


def test_course_not_in_pdf_returns_candidates_no_crash(inft_pdf_path: Path):
    res = scan_structure(
        inft_pdf_path,
        course_code="ZZZ999",
        course_title="Quantum Underwater Weaving",
        allow_llm_fallback=False,
    )
    print("\n[TEST NOT IN PDF]", json.dumps({
        "confidence": res["confidence"],
        "course": res["course"],
        "candidates": res["candidates"],
        "warnings": res["warnings"],
    }, indent=2))

    assert res["confidence"] == "not_found"
    assert res["course"] is None
    assert res["paired_lab_course"] is None
    assert len(res["candidates"]) == 3
    assert any("not found" in w.lower() for w in res["warnings"])


def test_semester_credit_totals_and_parse_failures(inft_pdf_path: Path):
    # Force a fresh parse once (bypassing memory cache) to verify full pdfplumber pass
    _INDEX_CACHE.clear()
    res = scan_structure(inft_pdf_path, course_code="PCIT15T", allow_llm_fallback=False, use_cache=True)

    print("\n[SEMESTER CREDIT TOTALS VS 'Total Credits' ROWS]")
    for st in res["semester_totals"]:
        print(
            f"  Page {st['page']:2d} | {st['semester_label']:42s} | "
            f"courses={st['course_count']:2d} | computed={st['computed_credits']} | "
            f"declared={st['declared_credits']} | match={st['matches']}"
        )

    print("\n[PARSE FAILURES]", json.dumps(res["parse_failures"], indent=2))
    print(f"[INDEX SUMMARY] total_courses={res['catalogue_count']}, file_hash={res['file_hash'][:16]}...")

    # Every semester table that has a "Total Credits" row must match computed sum exactly
    tables_with_declared = [st for st in res["semester_totals"] if st["declared_credits"] is not None]
    assert len(tables_with_declared) >= 9  # Sem I..VIII + Sem VI Summer Break
    for st in tables_with_declared:
        assert st["matches"] is True, (
            f"Semester total mismatch on page {st['page']} ({st['semester_label']}): "
            f"computed={st['computed_credits']} vs declared={st['declared_credits']}"
        )

    assert res["parse_failures"] == []
    assert res["catalogue_count"] >= 140


def test_cached_catalogue_search_and_select(inft_pdf_path: Path):
    res = scan_structure(inft_pdf_path, course_code="PCIT15T", allow_llm_fallback=False)
    file_hash = res["file_hash"]

    hits_title = search_scanned_catalogue(file_hash, "Operating Systems")
    assert any(h["code"] == "PCIT05T" for h in hits_title)

    hits_code = search_scanned_catalogue(file_hash, "PCIT09")
    assert hits_code and hits_code[0]["code"] == "PCIT09"

    selected = select_course_from_cached_structure(file_hash, "PCIT03T")
    assert selected is not None
    assert selected["course"]["code"] == "PCIT03T"
    assert selected["cached"] is True


def test_validation_catches_discrepancies():
    # 1. Credit formula mismatch: 2L + 0T + 0.5*2P = 3.0 != 2
    # 2. Assessment sum mismatch: 15 + 20 + 40 = 75 != 80
    # 3. Catalogue vs semester credits mismatch: 3 != 2
    bad_course = {
        "code": "TEST01T",
        "title": "Test Course",
        "theory_hours": 2,
        "practical_hours": 2,
        "tutorial_hours": 0,
        "credits": 2,
        "needs_review": True,
    }
    bad_assessment = {
        "theory": {"isa": 15, "mse": 20, "ese": 40, "total": 80},
        "practical": None,
    }
    warnings, validation = validate_extracted_course(
        bad_course,
        None,
        bad_assessment,
        catalogue_entry={"credits": 3, "preferred_semester": 5, "source_page": 6},
        semester_entry={"credits": 2, "semester": 6, "source_page": 27},
    )
    assert validation["credit_formula_ok"] is False
    assert validation["assessment_sum_ok"] is False
    assert validation["catalogue_semester_credits_ok"] is False
    assert any("Credit formula mismatch" in w for w in warnings)
    assert any("Assessment total mismatch" in w for w in warnings)
    assert any("Catalogue vs semester credit mismatch" in w for w in warnings)
    assert any("needs review" in w.lower() for w in warnings)


def test_persistence_with_course_job_and_detailed_syllabus(inft_pdf_path: Path, tmp_path: Path, monkeypatch):
    """Verify confirmed facts persist onto Course, Job state, and approved Detailed Syllabus
    so later steps reuse them without ever re-scanning the PDF."""
    import uuid
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base
    from app.models.course import Course
    from app.models.aap_section import AAPSection
    from app.models.generation_job import GenerationJob
    from app.models.user import User
    from app.api.routes import structure as structure_routes

    monkeypatch.setattr(structure_routes, "JOB_STATE_DIR", tmp_path)

    engine = create_engine("sqlite:///:memory:")
    # Create only the tables needed for this unit test without PG-specific types failing
    # Use a tiny fake session/objects if PG UUID fails on sqlite, else real SQLAlchemy
    class _FakeQuery:
        def __init__(self, rows):
            self._rows = rows

        def filter(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

        def all(self):
            return list(self._rows)

        def first(self):
            return self._rows[0] if self._rows else None

    class _FakeDB:
        def __init__(self, sections, jobs):
            self._sections = sections
            self._jobs = jobs
            self.committed = False

        def query(self, model):
            if model is AAPSection:
                return _FakeQuery(self._sections)
            if model is GenerationJob:
                return _FakeQuery(self._jobs)
            return _FakeQuery([])

        def commit(self):
            self.committed = True

        def refresh(self, obj):
            pass

    cid = uuid.uuid4()
    jid = uuid.uuid4()
    course = Course(
        id=cid,
        user_id=uuid.uuid4(),
        course_name="Machine Learning",
        course_code="PCIT15T",
        semester="5",
        context_snapshot={},
    )
    ds_info = AAPSection(
        course_id=cid,
        document_type="detailed_syllabus",
        section_key="course_info",
        content={"course_name": "Machine Learning"},
        status="approved",
    )
    ds_scheme = AAPSection(
        course_id=cid,
        document_type="detailed_syllabus",
        section_key="scheme_tables",
        content={},
        status="approved",
    )
    job = GenerationJob(id=jid, course_id=cid, status="queued", progress={})
    db = _FakeDB([ds_info, ds_scheme], [job])

    scan_res = scan_structure(inft_pdf_path, course_code="PCIT15T", allow_llm_fallback=False)
    saved = structure_routes.save_confirmed_structure_facts_for_course(
        db,
        course,
        {**scan_res, "source_filename": inft_pdf_path.name},
        confirmed_by="faculty@vit.edu.in",
    )

    assert saved["confirmed"] is True
    assert db.committed is True
    # 1. Saved on Course snapshot
    assert course.context_snapshot["confirmed_structure_facts"]["course"]["code"] == "PCIT15T"
    assert course.context_snapshot["course"]["vertical"] == "PC_PCC"
    # 2. Saved with Job state file
    job_file = tmp_path / f"job_{jid}_structure_facts.json"
    assert job_file.exists()
    job_data = json.loads(job_file.read_text(encoding="utf-8"))
    assert job_data["course"]["code"] == "PCIT15T"
    assert job_data["paired_lab_course"]["code"] == "PCIT15P"
    # 3. Saved inside Detailed Syllabus sections
    assert ds_info.content["confirmed_structure_facts"]["course"]["code"] == "PCIT15T"
    assert ds_info.content["vertical"] == "PC_PCC"
    assert ds_scheme.content["assessment"]["theory"]["total"] == 75
    # 4. Reloads from approved Detailed Syllabus even if course snapshot is cleared (no re-scan)
    course.context_snapshot = {}
    reloaded = structure_routes.load_saved_structure_facts_for_course(db, course)
    assert reloaded is not None
    assert reloaded["confirmed"] is True
    assert reloaded["course"]["code"] == "PCIT15T"


def test_http_endpoints_scan_search_select_validate(inft_pdf_path: Path):
    import fastapi
    from fastapi.testclient import TestClient
    from app.api.routes import structure
    from app.core.dependencies import get_current_user

    app = fastapi.FastAPI()
    app.include_router(structure.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: type(
        "U", (), {"id": "00000000-0000-0000-0000-000000000001", "email": "t@vit.edu.in", "full_name": "Prof Test"}
    )()

    client = TestClient(app)
    with open(inft_pdf_path, "rb") as f:
        r = client.post(
            "/api/structure/scan",
            files={"file": (inft_pdf_path.name, f, "application/pdf")},
            data={"course_code": "PCIT15T"},
        )
    assert r.status_code == 200
    body = r.json()
    assert body["course"]["code"] == "PCIT15T"
    assert body["paired_lab_course"]["code"] == "PCIT15P"
    fh = body["file_hash"]

    r_search = client.get(f"/api/structure/{fh}/search?q=Operating+Systems")
    assert r_search.status_code == 200
    assert any(item["code"] == "PCIT05T" for item in r_search.json()["results"])

    r_sel = client.post(f"/api/structure/{fh}/select", json={"course_code": "PCIT09"})
    assert r_sel.status_code == 200
    assert r_sel.json()["course"]["code"] == "PCIT09"
    assert r_sel.json()["course"]["credits"] == 3

    r_val = client.post(
        "/api/structure/validate",
        json={
            "course": {"code": "X", "theory_hours": 2, "practical_hours": 2, "tutorial_hours": 0, "credits": 2},
            "assessment": {"theory": {"isa": 10, "mse": 10, "ese": 10, "total": 50}},
        },
    )
    assert r_val.status_code == 200
    assert len(r_val.json()["warnings"]) == 2

