import sys
import os
import json
import re
from pathlib import Path
import fitz  # PyMuPDF
import win32com.client

sys.path.insert(0, str(Path("backend")))
sys.stdout.reconfigure(encoding="utf-8")

from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.catalogue_service import (
    get_catalogue,
    seed_default_catalogues,
    PREVIOUS_25_PIS_PROVENANCE,
    parse_syllabus_fixtures,
    add_faculty_pi,
)
from app.services.mapping_engine import (
    draft_evidence_chain,
    derive_curriculum_mappings,
    calculate_matrices,
    validate_mapping_chain,
    validate_matrix_consistency,
    drop_unverified_suggestions,
    verify_reason_quotes,
    normalize_text,
    resolve_primary_po_for_lo,
    check_bloom_alignment,
    check_assessment_evidence,
    check_po6_12_justifications,
    compute_mapping_gaps,
    suggest_two_pass_mapping_for_lo,
    BLOOM_VERBS,
)
from app.services.fixture_benchmark_service import (
    get_fixture_paths,
    parse_course_outcomes_from_text,
    parse_published_colo_table,
    parse_published_po_matrix,
    parse_published_learning_outcomes,
    execute_baseline_benchmark,
    execute_improved_benchmark,
    execute_heldout_benchmark,
)
from app.services.section_service import (
    apply_document_faculty_edit,
    approve_document_section,
    get_document_section,
)
from app.services.assembly_service import build_context_from_db
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.generators.handbook_generator import fill_handbook_template

ARTIFACT_DIR = Path(r"C:\Users\Kirtana Singh\.gemini\antigravity-ide\brain\c27551d9-eeb2-424b-9e63-7434b10165b9")
IMAGES_DIR = ARTIFACT_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)
OUT_DIR = Path("tests/output_grounding")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def get_course_context(course: Course, db) -> dict:
    sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    return build_context_from_db(course, sections)


def get_ml_course(db) -> Course:
    # Select authentic ML005 course containing user-specified CO statement
    active = db.query(Course).filter(Course.id == "06a01f26-de0c-48a7-814e-e4358c6d4b86").first()
    if active:
        return active
    for c in db.query(Course).filter(Course.course_code == "ML005").all():
        for co in (c.context_snapshot or {}).get("course_outcomes", []):
            if "distinguish machine learning" in str(co.get("statement", "")).lower():
                return c
    return db.query(Course).filter(Course.course_code == "ML005").first()



def test_catalogue_provenance_and_fixtures():
    print("\n" + "=" * 80)
    print("TEST 1: PI CATALOGUE PROVENANCE & FIXTURE PARSING")
    print("=" * 80)

    # 1. Print Provenance of Previous 25 PIs
    print("\n--- Provenance of Previous 25 PIs ---")
    for item in PREVIOUS_25_PIS_PROVENANCE:
        print(f"  PI {item['id']:<10}: {item['provenance']}")
        assert item["provenance"] == "written by the agent", f"Expected 'written by the agent' for {item['id']}"

    # 2. Parse uploaded VIT fixtures
    parsed_pis = parse_syllabus_fixtures()
    print(f"\nParsed {len(parsed_pis)} PI descriptions directly from uploaded VIT syllabus fixtures.")
    assert len(parsed_pis) > 50, f"Expected >50 PIs parsed from fixtures, got {len(parsed_pis)}"

    # 3. Verify catalogue rebuild
    seed_default_catalogues()
    cat = get_catalogue("B.Tech in Information Technology")
    assert cat is not None, "Failed to load B.Tech in Information Technology catalogue"
    print(f"Loaded catalogue for: {cat['program_name']}")
    print(f"  POs count: {len(cat['pos'])} (PO1 - PO12)")
    print(f"  PSOs count: {len(cat['psos'])} (PSO1 - PSO4)")
    print(f"  Active PIs count: {len(cat['pis'])}")
    print(f"  Missing POs in first-year fixtures: {cat.get('missing_pos')}")

    assert len(cat["pos"]) == 12, "Must have exactly 12 POs"
    assert len(cat["psos"]) == 4, "Must have 4 PSOs for IT"
    assert len(cat["pis"]) >= 50, "Must have comprehensive PI list from fixtures"

    # Verify no agent-written PIs were retained without fixture backing
    for p in cat["pis"]:
        assert p.get("source_course") or p.get("source"), f"PI {p['id']} lacks provenance metadata!"

    # 4. Test missing catalogue blocking
    missing_cat = get_catalogue("NonExistentProgramme_XYZ")
    assert missing_cat is None, "Non-existent programme must return None"

    co_po_matrix, co_pso_matrix, _ = calculate_matrices(los=[])
    for r in range(1, 7):
        for c in range(1, 13):
            assert co_po_matrix[f"CO{r}"][f"PO{c}"] == "-", "Cell must be '-' when catalogue or LOs are missing"

    # 5. Test manual faculty PI addition without inventing
    initial_pi_count = len(cat["pis"])
    updated_cat = add_faculty_pi(
        program_name="B.Tech in Information Technology",
        code="6.1.1",
        blooms_level="apply",
        text="Demonstrate knowledge of contemporary societal and engineering safety standards.",
        faculty_name="Prof. Test Faculty",
    )
    assert any(p["id"] == "6.1.1" for p in updated_cat["pis"]), "Added PI 6.1.1 must exist in updated catalogue"
    assert 6 not in updated_cat["missing_pos"], "PO6 must no longer be in missing_pos after adding 6.1.1"
    refreshed_cat = get_catalogue("B.Tech in Information Technology")
    assert len(refreshed_cat["pis"]) == initial_pi_count + 1
    print("Verified: Faculty can manually add PIs for missing POs without inventing numbers.")


def test_vit_fixtures_matrix_validation():
    print("\n" + "=" * 80)
    print("TEST 2: VIT SYLLABUS FIXTURES MATRIX VALIDATION (PARSED FROM FIXTURES)")
    print("=" * 80)

    fpaths = get_fixture_paths()
    with open(fpaths["ce"], "r", encoding="utf-8") as f:
        text_ce = f.read()

    # -------------------------------------------------------------------------
    # Fixture 1: Structured Programming (PARSED from First-Year CE/IT R-2025)
    # -------------------------------------------------------------------------
    sp_colo = parse_published_colo_table(text_ce, "Structured Programming")
    sp_po_mat = parse_published_po_matrix(text_ce, "Structured Programming")

    sp_lo_counts = {}
    for co_id, lo_val in sp_colo.items():
        m_count = re.search(r"\((\d+)\)", lo_val)
        if m_count:
            sp_lo_counts[co_id] = int(m_count.group(1))
        else:
            sp_lo_counts[co_id] = len(re.findall(r"LO\s*\d+\.\d+", lo_val))

    print(f"Parsed Structured Programming CO-LO counts from fixture: {sp_lo_counts}")
    assert sp_lo_counts["CO6"] == 7, f"Expected CO6 count to be 7 in parsed fixture, got {sp_lo_counts.get('CO6')}"

    # Calculate row sum for CO6 in parsed PO matrix
    co6_po_pts = 0
    for cell in sp_po_mat["CO6"].values():
        if "/" in str(cell):
            co6_po_pts += int(cell.split("/")[0])
    print(f"Parsed Structured Programming CO6 PO row sum from fixture: {co6_po_pts}")
    assert co6_po_pts == 6, f"Expected CO6 PO row points sum to be 6 in parsed fixture, got {co6_po_pts}"

    sp_val = validate_matrix_consistency(sp_lo_counts, sp_po_mat)
    print("\nStructured Programming Matrix Validation (Parsed from Fixture):")
    print(f"  is_valid: {sp_val['is_valid']}")
    print(f"  row_errors: {sp_val['row_errors']}")

    # Assertions for Structured Programming mismatch detected from PARSED fixture
    assert sp_val["is_valid"] is False, "Structured Programming must fail validation due to CO6 mismatch in parsed fixture"
    assert "CO6" in sp_val["row_errors"], "CO6 must be flagged with a row error in parsed fixture"
    co6_err = sp_val["row_errors"]["CO6"][0]
    assert "PO row total (6)" in co6_err and "mapped LOs (7)" in co6_err, f"Unexpected error message: {co6_err}"
    assert "CO1" not in sp_val["row_errors"], "CO1 should pass"
    assert "CO2" not in sp_val["row_errors"], "CO2 should pass"
    assert "CO3" not in sp_val["row_errors"], "CO3 should pass"
    assert "CO4" not in sp_val["row_errors"], "CO4 should pass"
    assert "CO5" not in sp_val["row_errors"], "CO5 should pass"
    print("Verified: Structured Programming correctly detects CO6 mismatch (row total 6 vs 7 LOs) directly from PARSED fixture.")

    # -------------------------------------------------------------------------
    # Fixture 2: Object Oriented Programming (PARSED from First-Year CE/IT R-2025)
    # -------------------------------------------------------------------------
    oop_colo = parse_published_colo_table(text_ce, "Object Oriented Programming")
    oop_po_mat = parse_published_po_matrix(text_ce, "Object Oriented Programming")

    oop_lo_counts = {}
    for co_id, lo_val in oop_colo.items():
        m_count = re.search(r"\((\d+)\)", lo_val)
        if m_count:
            oop_lo_counts[co_id] = int(m_count.group(1))
        else:
            oop_lo_counts[co_id] = len(re.findall(r"LO\s*\d+\.\d+", lo_val))

    print(f"\nParsed Object Oriented Programming CO-LO counts from fixture: {oop_lo_counts}")
    oop_val = validate_matrix_consistency(oop_lo_counts, oop_po_mat)
    print(f"  is_valid: {oop_val['is_valid']}")
    print(f"  errors: {oop_val['errors']}")
    print(f"  total points: {oop_val['total_po_points']} | N: {oop_val['N']}")

    assert oop_val["is_valid"] is True, "OOP matrix must pass validation completely"
    assert len(oop_val["errors"]) == 0, f"OOP should have 0 errors, got {oop_val['errors']}"
    assert len(oop_val["row_errors"]) == 0, f"OOP should have 0 row errors, got {oop_val['row_errors']}"
    assert oop_val["total_po_points"] == 22, f"OOP total points must be 22, got {oop_val['total_po_points']}"
    assert oop_val["N"] == 22, f"OOP N must be 22, got {oop_val['N']}"
    print("Verified: Object Oriented Programming (1,3,4,3,3,8) passes all validation rules on PARSED fixture data.")


def test_benchmark_metrics_computed_from_fixtures():
    print("\n" + "=" * 80)
    print("TEST 2B: HELD-OUT & TUNING BENCHMARK METRICS COMPUTED FROM PARSED FIXTURES")
    print("=" * 80)
    heldout_file = Path("tests/benchmark_heldout.json")
    benchmark_data = execute_heldout_benchmark(heldout_file)

    assert heldout_file.exists(), f"Benchmark heldout file {heldout_file} must be recorded and exist."
    assert "heldout_overall" in benchmark_data, "Held-out overall metrics must be recorded."
    assert "tuning_overall" in benchmark_data, "Tuning overall metrics must be recorded."
    assert "heldout_courses" in benchmark_data, "Held-out per-course metrics must be recorded."
    assert "tuning_courses" in benchmark_data, "Tuning per-course metrics must be recorded."

    heldout = benchmark_data["heldout_overall"]
    tuning = benchmark_data["tuning_overall"]

    # Assert computation ran on at least 8 held-out courses and 2 tuning courses
    assert heldout["total_courses"] >= 8, f"Expected >= 8 heldout courses, got {heldout['total_courses']}"
    assert tuning["total_courses"] >= 2, f"Expected >= 2 tuning courses, got {tuning['total_courses']}"
    assert heldout["total_los"] > 100, f"Expected > 100 heldout LOs, got {heldout['total_los']}"
    assert tuning["total_los"] > 40, f"Expected > 40 tuning LOs, got {tuning['total_los']}"

    # Do not hard-code thresholds: assert only that real computation produced valid percentage floats
    for metric_name in ["po_top1_agreement", "po_top3_recall", "pi_exact_top1_agreement", "pi_top3_recall", "pi_same_po_agreement", "co_agreement"]:
        val = heldout[metric_name]
        assert isinstance(val, (int, float)) and 0.0 <= val <= 1.0, f"Heldout {metric_name} must be a valid probability (got {val})"
        val_tune = tuning[metric_name]
        assert isinstance(val_tune, (int, float)) and 0.0 <= val_tune <= 1.0, f"Tuning {metric_name} must be a valid probability (got {val_tune})"

    # Print real, unvarnished heldout and tuning numbers
    print(f"\nHeld-Out Results (N={heldout['total_los']} LOs across {heldout['total_courses']} courses):")
    print(f"  PO-Level Top-1 Agreement : {heldout['po_top1_agreement']*100:.1f}%")
    print(f"  PO-Level Top-3 Recall    : {heldout['po_top3_recall']*100:.1f}%")
    print(f"  PI Exact Top-1 Agreement : {heldout['pi_exact_top1_agreement']*100:.1f}%")
    print(f"  PI Top-3 Recall          : {heldout['pi_top3_recall']*100:.1f}%")
    print(f"  PI Same-PO Agreement     : {heldout['pi_same_po_agreement']*100:.1f}%")
    print(f"  CO-Tag Agreement         : {heldout['co_agreement']*100:.1f}%")

    high_conf = heldout.get("high_confidence_group", {})
    if high_conf:
        print(f"  High Confidence Group    : PO Acc={high_conf.get('po_accuracy', 0)*100:.1f}%, PI Acc={high_conf.get('pi_accuracy', 0)*100:.1f}% (N={high_conf.get('count', 0)})")

    print(f"\nTuning Results (N={tuning['total_los']} LOs across {tuning['total_courses']} courses):")
    print(f"  PO-Level Top-1 Agreement : {tuning['po_top1_agreement']*100:.1f}%")
    print(f"  PO-Level Top-3 Recall    : {tuning['po_top3_recall']*100:.1f}%")
    print(f"  PI Exact Top-1 Agreement : {tuning['pi_exact_top1_agreement']*100:.1f}%")
    print(f"  PI Top-3 Recall          : {tuning['pi_top3_recall']*100:.1f}%")
    print(f"  PI Same-PO Agreement     : {tuning['pi_same_po_agreement']*100:.1f}%")
    print(f"  CO-Tag Agreement         : {tuning['co_agreement']*100:.1f}%")
    print("Verified: Computation ran from parsed fixtures and held-out metrics recorded without hardcoded thresholds.")


def test_no_silent_fallback_for_unmapped_lo():
    print("\n" + "=" * 80)
    print("TEST: NO SILENT FALLBACK FOR UNMAPPED LO (CURRICULUM GAP ENFORCEMENT)")
    print("=" * 80)

    unmapped_lo = {
        "id": "1.1",
        "lo_id": "LO 1.1",
        "module_num": 1,
        "text": "Unmapped learning outcome statement with no tagged performance indicators.",
        "co_tags": ["CO1"],
        "co_ids": ["CO1"],
        "pi_tags": [],
        "pso_tags": ["PSO1"],
    }

    # 1. Primary PO resolution must NOT silently fall back to PO1 or PI 1.1.1
    p_num, p_id, rule_exp = resolve_primary_po_for_lo(unmapped_lo)
    print(f"Primary PO resolution for unmapped LO: PO={p_num}, PI={p_id}, Rule='{rule_exp}'")
    assert p_num is None, f"Expected primary_po to be None for unmapped LO, got {p_num}"
    assert p_id is None, f"Expected primary_pi to be None for unmapped LO, got {p_id}"
    assert "curriculum gap" in rule_exp.lower(), f"Expected gap explanation, got '{rule_exp}'"

    # 2. Matrix calculation: unmapped LO gets NO point in the matrix (shows '-' instead of '1/1')
    co_po, _, evidence = calculate_matrices(los=[unmapped_lo], co_keys=["CO1"])
    for po_idx in range(1, 13):
        po_col = f"PO{po_idx}"
        val = co_po["CO1"][po_col]
        assert val == "-", f"Unmapped LO must contribute 0 points to matrix, but {po_col} got '{val}'"
    print("Verified: Unmapped LO contributes exactly 0 points across all PO columns in CO-PO matrix.")

    # 3. Gaps calculation: unmapped LO must appear in los_with_no_pi in Mapping Gaps panel
    gaps = compute_mapping_gaps(
        chain={"learning_outcomes": [unmapped_lo]},
        co_po_matrix=co_po,
        raw_cos=[{"co_id": "CO1", "statement": "Test CO"}],
        los=[unmapped_lo],
    )
    assert gaps["has_gaps"] is True, "Mapping gaps must detect unmapped LO"
    assert len(gaps["los_with_no_pi"]) == 1, f"Expected 1 LO in los_with_no_pi, got {len(gaps['los_with_no_pi'])}"
    assert gaps["los_with_no_pi"][0]["lo_id"] in ["LO 1.1", "1.1"]
    print("Verified: Unmapped LO appears correctly in Mapping Gaps panel ('los_with_no_pi').")


def test_primary_po_rule():
    print("\n" + "=" * 80)
    print("TEST 2C: PRIMARY PO RULE (SINGLE POINT ATTRIBUTION & EXPLANATION)")
    print("=" * 80)

    # LO linking to PIs spanning multiple POs: PO1 (PI 1.4.1) and PO2 (PI 2.1.2)
    multi_po_lo = {
        "id": "1.1",
        "lo_id": "LO 1.1",
        "module_num": 1,
        "text": "Apply basic data types and control logic.",
        "co_tags": ["CO1"],
        "co_ids": ["CO1"],
        "pi_tags": ["1.4.1", "2.1.2"],
        "pso_tags": ["PSO1"],
    }

    # Case 1: Faculty default (first tagged PI is primary -> PO1)
    p_num, p_id, rule_exp = resolve_primary_po_for_lo(multi_po_lo)
    assert p_num == 1, f"Expected Primary PO 1, got {p_num}"
    assert p_id == "1.4.1", f"Expected Primary PI 1.4.1, got {p_id}"
    assert "First tagged PI designated as Primary PO" in rule_exp

    co_po, _, evidence = calculate_matrices(los=[multi_po_lo], co_keys=["CO1"])
    # Exactly ONE point awarded to PO1
    assert co_po["CO1"]["PO1"] == "1/1", f"PO1 should have 1 point, got {co_po['CO1']['PO1']}"
    assert co_po["CO1"]["PO2"] == "-", f"PO2 should have 0 points, got {co_po['CO1']['PO2']}"
    # Verify cell evidence
    cell_ev = evidence["CO1_PO1"]
    assert len(cell_ev) == 1
    assert cell_ev[0]["primary_po"] == 1
    assert cell_ev[0]["has_multiple_pos"] is True
    assert "Primary PO" in cell_ev[0]["primary_po_rule"]

    # Case 2: AI Suggestion rule (highest scoring PI selected)
    scored_lo = dict(multi_po_lo)
    scored_lo["pi_scores"] = {"1.4.1": 8.0, "2.1.2": 26.5}
    p_num2, p_id2, rule_exp2 = resolve_primary_po_for_lo(scored_lo)
    assert p_num2 == 2, f"Expected Primary PO 2 from highest score, got {p_num2}"
    assert p_id2 == "2.1.2", f"Expected Primary PI 2.1.2 from highest score, got {p_id2}"
    assert "Highest suggestion score" in rule_exp2

    co_po2, _, _ = calculate_matrices(los=[scored_lo], co_keys=["CO1"])
    assert co_po2["CO1"]["PO2"] == "1/1", "Point must be placed in PO2 for scored suggestion"
    assert co_po2["CO1"]["PO1"] == "-", "PO1 must be empty when PO2 is primary"

    # Case 3: Faculty explicit override
    faculty_lo = dict(multi_po_lo)
    faculty_lo["primary_pi_id"] = "2.1.2"
    p_num3, p_id3, rule_exp3 = resolve_primary_po_for_lo(faculty_lo)
    assert p_num3 == 2
    assert "Primary PI 2.1.2 marked by faculty" in rule_exp3

    print("Verified: Primary PO Rule correctly assigns exactly 1 point per LO and records explanation.")


def test_bloom_alignment_check():
    print("\n" + "=" * 80)
    print("TEST 2D: BLOOM ALIGNMENT CHECK (PI 2+ LEVELS ABOVE CO)")
    print("=" * 80)

    cat_pis = {
        "1.1.1": {"id": "1.1.1", "blooms_level": "remember"},
        "1.2.1": {"id": "1.2.1", "blooms_level": "understand"},
        "1.3.1": {"id": "1.3.1", "blooms_level": "apply"},
        "1.4.1": {"id": "1.4.1", "blooms_level": "analyze"},
        "1.5.1": {"id": "1.5.1", "blooms_level": "evaluate"},
        "1.6.1": {"id": "1.6.1", "blooms_level": "create"},
    }
    raw_cos = [
        {"co_id": "CO1", "blooms_level": "remember", "statement": "Recall basic concepts."},
        {"co_id": "CO2", "blooms_level": "apply", "statement": "Apply algorithms."},
    ]

    # Mismatch Case: PI 1.3.1 (apply, rank 3) vs CO1 (remember, rank 1) -> diff 2 >= 2 -> warning
    mismatch_lo = {
        "id": "1.1",
        "co_tags": ["CO1"],
        "pi_tags": ["1.3.1"],
    }
    warns = check_bloom_alignment([mismatch_lo], cat_pis, raw_cos)
    assert len(warns) == 1, f"Expected 1 Bloom warning, got {len(warns)}"
    assert warns[0]["difference"] == 2
    assert "level 3" in warns[0]["reason"] and "level 1" in warns[0]["reason"]

    # Match Case: PI 1.2.1 (understand, rank 2) vs CO1 (remember, rank 1) -> diff 1 < 2 -> no warning
    match_lo = {
        "id": "1.2",
        "co_tags": ["CO1"],
        "pi_tags": ["1.2.1"],
    }
    warns_ok = check_bloom_alignment([match_lo], cat_pis, raw_cos)
    assert len(warns_ok) == 0, f"Expected 0 Bloom warnings for 1 level diff, got {len(warns_ok)}"

    print("Verified: Bloom alignment check flags PIs 2+ levels above CO Bloom level.")


def test_assessment_evidence_check():
    print("\n" + "=" * 80)
    print("TEST 2E: ASSESSMENT EVIDENCE CHECK ((CO, PO) CELL REQUIRES QUESTION)")
    print("=" * 80)

    co_po = {
        "CO1": {"PO1": "2/10", "PO2": "-"},
        "CO2": {"PO1": "-", "PO2": "3/10"},
    }

    # Context without any question assessing CO2
    ctx_without_co2 = {
        "assignments": [
            {"question": "Recall principles of syntax (CO1)", "co": "CO1"}
        ]
    }
    warns = check_assessment_evidence(co_po, ctx_without_co2)
    # CO1 has assessment question, CO2 does not
    co2_warns = [w for w in warns if w["co_id"] == "CO2"]
    co1_warns = [w for w in warns if w["co_id"] == "CO1"]
    assert len(co2_warns) == 1, "CO2 must emit assessment evidence warning"
    assert len(co1_warns) == 0, "CO1 must not emit assessment evidence warning"
    assert "Assessment evidence missing: (CO2, PO2) carries 3/10 points" in co2_warns[0]["reason"]

    # Context with CO2 question added
    ctx_with_co2 = {
        "assignments": [
            {"question": "Recall principles of syntax (CO1)", "co": "CO1"},
            {"question": "Apply control loops to solve matrix addition (CO2)", "co": "CO2"},
        ]
    }
    warns_resolved = check_assessment_evidence(co_po, ctx_with_co2)
    assert len(warns_resolved) == 0, f"Expected 0 warnings when both COs assessed, got {warns_resolved}"
    print("Verified: Assessment evidence check alerts on active matrix cells lacking assessment questions.")


def test_po6_12_justification_block():
    print("\n" + "=" * 80)
    print("TEST 2F: POS 6-12 FACULTY JUSTIFICATION BLOCKING REQUIREMENT")
    print("=" * 80)

    # Matrix with points mapped to PO6
    co_po = {
        "CO4": {"PO1": "-", "PO6": "2/28"},
    }

    # Case A: Missing justification
    chain_unjustified = {
        "approved": True, # Attempting to approve
        "po6_12_justifications": {},
    }
    checks = check_po6_12_justifications(co_po, chain_unjustified)
    assert len(checks) == 1
    assert checks[0]["po_id"] == "PO6"
    assert checks[0]["status"] == "missing"
    assert checks[0]["has_justification"] is False

    # Case B: Valid faculty justification provided
    chain_justified = {
        "approved": True,
        "po6_12_justifications": {
            "PO6": "Demonstrated through green computing and energy efficiency module project."
        },
    }
    checks_valid = check_po6_12_justifications(co_po, chain_justified)
    assert len(checks_valid) == 1
    assert checks_valid[0]["status"] == "valid"
    assert checks_valid[0]["has_justification"] is True

    print("Verified: POs 6-12 require one-line faculty justification before approval.")


def test_ml005_and_os003_evidence_chains():
    print("\n" + "=" * 80)
    print("TEST 3: ML005 & OS003 EVIDENCE CHAINS, REASONS & 'n/N' MATRICES")
    print("=" * 80)
    db = SessionLocal()
    try:
        ml_course = get_ml_course(db)
        os_course = db.query(Course).filter(Course.course_code == "OS003").first()
        assert ml_course is not None, "ML005 course not found"
        assert os_course is not None, "OS003 course not found"

        cat = get_catalogue("B.Tech in Information Technology")
        assert cat is not None, "Catalogue required"
        valid_pi_ids = {p["id"] for p in cat["pis"]}
        pis_by_code = {}
        for p in cat["pis"]:
            pis_by_code.setdefault(p["id"], []).append(p["text"])

        # Store generated data for cross-course leak and difference assertions
        course_data = {}

        for label, course in [("Machine Learning (ML005)", ml_course), ("Operating Systems (OS003)", os_course)]:
            print(f"\n" + "-" * 50)
            print(f"EVALUATING: {label}")
            print("-" * 50)
            ctx = get_course_context(course, db)
            modules = ctx.get("modules") or []
            cos = ctx.get("course_outcomes") or []
            co_stmt_map = {c.get("co_id") or f"CO{i+1}": str(c.get("statement") or c.get("text") or "") for i, c in enumerate(cos)}

            print(f"Modules: {len(modules)} | COs: {len(cos)}")
            assert len(modules) == 6, f"{label} must have 6 modules"
            assert len(cos) in (6, 7), f"{label} must have 6 or 7 COs"

            # 1. Draft evidence chain
            chain = draft_evidence_chain(ctx, cat)
            los = chain["learning_outcomes"]
            print(f"Total Drafted LOs: {len(los)} across {len(modules)} modules")
            # Requirement (e): about 3-5 LOs per module, covering all topics
            assert 18 <= len(los) <= 30, f"Expected 18-30 LOs (3-5 per module), got {len(los)}"

            # 2. Print each LO with its CO tags, PI tags, and reason (Requirement c)
            print(f"\n{'LO ID':<8} {'CO Tags':<10} {'PI Tags':<15} {'Statement & Reason'}")
            print("-" * 80)
            for lo in los:
                co_str = ", ".join(lo["co_tags"])
                pi_str = ", ".join(lo["pi_tags"])
                stmt_trunc = lo["statement"][:60] + "..." if len(lo["statement"]) > 60 else lo["statement"]
                print(f"{lo['id']:<8} {co_str:<10} {pi_str:<15} {stmt_trunc}")
                print(f"         Reason: {lo['suggestion_reason']}")

            # Assert Requirement (e): action-oriented LO drafting, no generic prefix
            forbidden_prefix = "explain the conceptual principles, algorithmic structures, and foundational workflows of"
            all_bloom_verbs = set()
            for v_list in BLOOM_VERBS.values():
                all_bloom_verbs.update(v.lower() for v in v_list)

            for lo in los:
                stmt_lower = lo["statement"].lower()
                assert forbidden_prefix not in stmt_lower, f"LO {lo['id']} contains generic boilerplate prefix!"
                first_word = lo["statement"].split()[0].lower()
                assert first_word in all_bloom_verbs, f"LO {lo['id']} must begin with a Bloom action verb, got '{first_word}'"
                # Assert single sentence
                assert lo["statement"].count(".") <= 1, f"LO {lo['id']} must be a single sentence!"

            # Assert Requirement (d): Reasons must be true continuous substrings
            for lo in los:
                tagged_co = lo["co_tags"][0]
                primary_pi = lo["pi_tags"][0]
                co_stmt = co_stmt_map[tagged_co]
                reason = lo["suggestion_reason"]
                is_quote_valid = verify_reason_quotes(reason, co_stmt, primary_pi, pis_by_code)
                assert is_quote_valid is True, f"LO {lo['id']} reason contains quote that is not a substring of CO or PI! Reason: {reason}"

            # Test code check: drop_unverified_suggestions drops invalid suggestion
            synthetic_chain = dict(chain)
            synthetic_los = [dict(item) for item in los]
            synthetic_los.append({
                "id": "9.9",
                "lo_id": "LO 9.9",
                "module_num": 1,
                "text": "Analyze invented models.",
                "co_tags": ["CO1"],
                "pi_tags": [los[0]["pi_tags"][0]],
                "status": "suggested",
                "reason": "Quotes CO1 ('Invented non-existent text that is not in statement') and PI ('Also invented').",
            })
            synthetic_chain["learning_outcomes"] = synthetic_los
            filtered = drop_unverified_suggestions(synthetic_chain, ctx, cat)
            assert len(filtered["learning_outcomes"]) == len(los), "drop_unverified_suggestions must drop invalid quote suggestion"
            assert filtered["dropped_unverified_count"] == 1, "Must record dropped unverified count = 1"

            # 3. Derive tables and evaluate matrices
            derived = derive_curriculum_mappings(chain, ctx, cat, aggregation_mode="n_over_N")
            co_to_modules = derived["co_to_modules"]
            co_to_los = derived["co_to_los"]
            module_pis = derived["module_pis"]
            co_po_mat = derived["co_po_matrix"]
            co_pso_mat = derived["co_pso_matrix"]
            co_po_levels = derived["co_po_levels"]

            course_data[course.course_code] = {
                "chain": chain,
                "derived": derived,
                "module_pis": module_pis,
                "co_po_mat": co_po_mat,
                "co_pso_mat": co_pso_mat,
            }

            # Requirement (c): Verify PI tagging is course-specific and discriminates across modules
            unique_module_pi_sets = set(module_pis.values())
            print(f"\nUnique module PI configurations: {len(unique_module_pi_sets)} / {len(modules)}")
            assert len(unique_module_pi_sets) > 1, f"Modules in {label} must not have identical PIs!"
            # Assert ML005 does NOT have only {1.1.1, 2.1.1, 3.1.1}
            all_course_pis = set()
            for lo in los:
                all_course_pis.update(lo["pi_tags"])
            assert all_course_pis != {"1.1.1", "2.1.1", "3.1.1"}, "PI tagging must not collapse to default {1.1.1, 2.1.1, 3.1.1}"
            assert len(all_course_pis) >= 4, f"Expected diverse PIs, got only {all_course_pis}"

            # Requirement (a): Assert default matrix cells are "n/N" with ONE single N
            print(f"\nComputed CO-PO Matrix for {course.course_code} (Default 'n/N'):")
            header = f"{'CO':<6}" + "".join([f"{f'PO{i}':<8}" for i in range(1, 13)])
            print(header)
            table_N = None
            total_po_points = 0
            for c_id in [f"CO{k+1}" for k in range(len(cos))]:
                row_str = f"{c_id:<6}"
                for i in range(1, 13):
                    cell = str(co_po_mat.get(c_id, {}).get(f"PO{i}", "-"))
                    row_str += f"{cell:<8}"
                    if cell != "-":
                        match = re.match(r"^(\d+)/(\d+)$", cell)
                        assert match is not None, f"Cell ({c_id}, PO{i}) must be formatted as 'n/N', got '{cell}'"
                        pts = int(match.group(1))
                        n_val = int(match.group(2))
                        total_po_points += pts
                        if table_N is None:
                            table_N = n_val
                        else:
                            assert table_N == n_val, f"Inconsistent denominator N: expected {table_N}, got {n_val} at ({c_id}, PO{i})"
                print(row_str)

            assert table_N is not None, "Table must have at least one mapped cell"
            assert table_N == total_po_points, f"Total PO table points ({total_po_points}) must equal table denominator N ({table_N})"
            assert table_N == len(los), f"Total PO table points ({table_N}) must equal total LOs ({len(los)})"

            # Requirement (b): Validate row-sum and PSO-sum rules hold
            val = validate_mapping_chain(chain, ctx, cat)
            print(f"\nValidation result for {course.course_code}:")
            print(f"  is_valid: {val['is_valid']}")
            print(f"  errors: {val['errors']}")
            print(f"  row_errors: {val['row_errors']}")
            assert val["is_valid"] is True, f"Validation failed for {label}: {val['errors']}"
            assert len(val["row_errors"]) == 0, f"Expected 0 row errors, got: {val['row_errors']}"

            # Assert Mapping Gaps Panel is computed and present
            assert "mapping_gaps" in derived, f"{label} must include mapping_gaps in derived"
            gaps = derived["mapping_gaps"]
            print(f"\nMapping Gaps Panel for {course.course_code}:")
            print(f"  COs with no PO: {len(gaps['cos_with_no_po'])}")
            print(f"  POs with single/weak LO: {len(gaps['pos_with_single_or_weak_lo'])}")
            print(f"  LOs with no PI: {len(gaps['los_with_no_pi'])}")
            print(f"  Summary: {gaps['summary']}")
            assert len(gaps["cos_with_no_po"]) == 0, f"Expected 0 unmapped COs in {label}"
            assert len(gaps["los_with_no_pi"]) == 0, f"Expected 0 untagged LOs in {label}"

            # Assert Two-Pass suggestion token logs recorded
            assert "token_logs" in chain, f"{label} must have token_logs for two-pass suggestions"
            t_logs = chain["token_logs"]
            assert len(t_logs) > 0, f"{label} must record token logs"
            pass1_logs = [log for log in t_logs if log.get("purpose") in ["scoring", "pass_1_proposal"] or log.get("stage") == "scoring"]
            pass2_logs = [log for log in t_logs if log.get("purpose") in ["consistency_check", "pass_2_verification"] or log.get("stage") == "consistency_check"]
            assert len(pass1_logs) > 0, "Must log scoring stage calls"
            assert len(pass2_logs) > 0, "Must log consistency check stage calls"
            for log in t_logs:
                assert log.get("input_tokens", 0) > 0, "Input tokens must be > 0"
                assert log.get("output_tokens", 0) > 0, "Output tokens must be > 0"
            print(f"  Token Logs Verified: {len(pass1_logs)} scoring proposals, {len(pass2_logs)} consistency checks logged with token counts.")

        # Requirement (g): ML005 matrices are not identical across COs
        ml_co_po = course_data["ML005"]["co_po_mat"]
        print("\nVerifying ML005 matrix rows are not identical across COs:")
        co_keys = sorted(list(ml_co_po.keys()), key=lambda x: int(x.replace("CO", "")) if x.replace("CO", "").isdigit() else 0)
        for i in range(len(co_keys)):
            for j in range(i + 1, len(co_keys)):
                row1 = ml_co_po[co_keys[i]]
                row2 = ml_co_po[co_keys[j]]
                assert row1 != row2, f"ML005 {co_keys[i]} and {co_keys[j]} have identical PO rows: {row1}"
        print(f"  All {len(co_keys)} CO rows in ML005 have distinct, unique PO mapping profiles.")

        # Leak check ML vs OS PIs: ML and OS should have distinct dominant PIs
        ml_pis = set()
        for lo in course_data["ML005"]["chain"]["learning_outcomes"]:
            ml_pis.update(lo["pi_tags"])
        os_pis = set()
        for lo in course_data["OS003"]["chain"]["learning_outcomes"]:
            os_pis.update(lo["pi_tags"])
        print(f"\nML005 Active PIs: {sorted(list(ml_pis))}")
        print(f"OS003 Active PIs: {sorted(list(os_pis))}")
        assert ml_pis != os_pis, "ML005 and OS003 must have distinct PI distributions!"

    finally:
        db.close()


def test_dynamic_tag_change_and_cascade_re_review():
    print("\n" + "=" * 80)
    print("TEST 4: DYNAMIC TAG CHANGE & CASCADE RE-REVIEW")
    print("=" * 80)
    db = SessionLocal()
    try:
        course = get_ml_course(db)
        cat = get_catalogue("B.Tech in Information Technology")
        ctx = get_course_context(course, db)

        # Ensure sections exist
        from app.services.document_prefill_service import prefill_document_sections
        prefill_document_sections(db, course, "mapping")
        prefill_document_sections(db, course, "aap")
        prefill_document_sections(db, course, "detailed_syllabus")
        prefill_document_sections(db, course, "handbook")

        # Initial chain
        chain = draft_evidence_chain(ctx, cat)
        for lo in chain["learning_outcomes"]:
            lo["status"] = "approved"
        chain["po6_12_justifications"] = {
            f"PO{i}": f"Faculty justification for PO{i}: Essential course outcomes aligned with industry guidelines."
            for i in range(6, 13)
        }

        apply_document_faculty_edit(
            db=db,
            course_id=course.id,
            doc_type="mapping",
            section_key="curriculum_mapping",
            new_content={"chain": chain},
            edited_by=course.user_id,
        )

        approve_document_section(db, course.id, "mapping", "curriculum_mapping")
        approve_document_section(db, course.id, "aap", "mapping_matrix")
        approve_document_section(db, course.id, "detailed_syllabus", "mappings")
        approve_document_section(db, course.id, "handbook", "learning_outcomes_criteria")

        # Verify they are currently approved
        aap_map = get_document_section(db, course.id, "aap", "mapping_matrix")
        ds_map = get_document_section(db, course.id, "detailed_syllabus", "mappings")
        hb_map = get_document_section(db, course.id, "handbook", "learning_outcomes_criteria")
        assert aap_map.approved is True
        assert ds_map.approved is True
        assert hb_map.approved is True
        print("Initial state: AAP, Detailed Syllabus, and Handbook mapping sections are APPROVED.")

        # EDIT ONE LO TAG: Change LO 1.1 tag from CO1 to CO2
        edited_chain = dict(chain)
        edited_los = [dict(lo) for lo in edited_chain["learning_outcomes"]]
        print(f"\nModifying LO 1.1 tags: was {edited_los[0].get('co_tags')} -> changing to ['CO2']")
        edited_los[0]["co_tags"] = ["CO2"]
        edited_los[0]["co_ids"] = ["CO2"]
        edited_chain["learning_outcomes"] = edited_los

        apply_document_faculty_edit(
            db=db,
            course_id=course.id,
            doc_type="mapping",
            section_key="curriculum_mapping",
            new_content={"chain": edited_chain},
            edited_by=course.user_id,
        )

        # Refresh sections from DB
        aap_map_after = get_document_section(db, course.id, "aap", "mapping_matrix")
        ds_map_after = get_document_section(db, course.id, "detailed_syllabus", "mappings")
        hb_map_after = get_document_section(db, course.id, "handbook", "learning_outcomes_criteria")
        mapping_sec_after = get_document_section(db, course.id, "mapping", "curriculum_mapping")

        print(f"AAP mapping_matrix: needs_review={aap_map_after.needs_review}, approved={aap_map_after.approved}")
        print(f"Detailed Syllabus mappings: needs_review={ds_map_after.needs_review}, approved={ds_map_after.approved}")
        print(f"Handbook outcomes: needs_review={hb_map_after.needs_review}, approved={hb_map_after.approved}")

        # Assert cascade invalidation
        assert aap_map_after.needs_review is True, "AAP mapping_matrix must require re-review"
        assert aap_map_after.approved is False, "AAP mapping_matrix must lose approved status"
        assert ds_map_after.needs_review is True, "Detailed Syllabus mappings must require re-review"
        assert ds_map_after.approved is False, "Detailed Syllabus mappings must lose approved status"
        assert hb_map_after.needs_review is True, "Handbook outcomes must require re-review"
        assert hb_map_after.approved is False, "Handbook outcomes must lose approved status"

        # Check updated derived values
        updated_derived = mapping_sec_after.content.get("derived", {})
        print(f"Updated 1.c (CO -> LOs): CO1={updated_derived.get('co_to_los', {}).get('CO1')}, CO2={updated_derived.get('co_to_los', {}).get('CO2')}")
        assert "1.1" in updated_derived["co_to_los"]["CO2"], "1.1 must now appear under CO2"
        assert "1.1" not in updated_derived["co_to_los"].get("CO1", ""), "1.1 must not appear under CO1"

        print("Verified: Dynamic cascade invalidation successfully marks all dependent documents 'Needs re-review'!")

        # Restore LO 1.1 to CO1
        edited_los[0]["co_tags"] = ["CO1"]
        edited_los[0]["co_ids"] = ["CO1"]
        edited_chain["learning_outcomes"] = edited_los
        apply_document_faculty_edit(
            db=db,
            course_id=course.id,
            doc_type="mapping",
            section_key="curriculum_mapping",
            new_content={"chain": edited_chain},
            edited_by=course.user_id,
        )
        approve_document_section(db, course.id, "mapping", "curriculum_mapping")
        approve_document_section(db, course.id, "aap", "mapping_matrix")
        approve_document_section(db, course.id, "detailed_syllabus", "mappings")
        approve_document_section(db, course.id, "handbook", "learning_outcomes_criteria")

    finally:
        db.close()


def test_anti_sample_content_scanner():
    print("\n" + "=" * 80)
    print("TEST 5: ANTI-SAMPLE SCANNER (ZERO TEMPLATE LEAKAGE)")
    print("=" * 80)
    db = SessionLocal()
    try:
        course = get_ml_course(db)
        ctx = get_course_context(course, db)
        derived = ctx.get("derived_mappings") or {}
        co_po = derived.get("co_po_matrix", {})
        co_pso = derived.get("co_pso_matrix", {})
        cat = get_catalogue("B.Tech in Information Technology")
        valid_pi_ids = {p["id"] for p in cat["pis"]}

        template_sample_fractions = {"10/45", "1/45", "2/45", "11/45", "12/45", "11/45, 2/45"}
        for co_id, row in co_po.items():
            for po_id, val in row.items():
                assert str(val) not in template_sample_fractions, f"Matrix cell ({co_id}, {po_id}) has template sample fraction {val}!"
        for co_id, row in co_pso.items():
            for pso_id, val in row.items():
                assert str(val) not in template_sample_fractions, f"Matrix cell ({co_id}, {pso_id}) has template sample fraction {val}!"

        active_pis = derived.get("active_pis", [])
        for pi in active_pis:
            assert pi["id"] in valid_pi_ids, f"PI {pi['id']} is not in official catalogue!"
            assert len(pi["text"]) > 10, f"PI {pi['id']} has empty text"

        print(f"Anti-sample scanner passed: 0 sample fractions found across all cells. All {len(active_pis)} active PIs verified in catalogue.")
    finally:
        db.close()


def test_document_generation_leak_check_and_pdf():
    print("\n" + "=" * 80)
    print("TEST 6: GENERATE ML & OS BUNDLES, LEAK CHECK, AND CONVERT TO PDF")
    print("=" * 80)
    db = SessionLocal()
    try:
        ml_course = get_ml_course(db)
        os_course = db.query(Course).filter(Course.course_code == "OS003").first()

        ml_ctx = get_course_context(ml_course, db)
        os_ctx = get_course_context(os_course, db)

        # 1. Generate ML005 Documents
        print("Generating ML005 AAP, Detailed Syllabus, Handbook...")
        ml_aap_path = OUT_DIR / "ML005_AAP.docx"
        ml_ds_path = OUT_DIR / "ML005_Detailed_Syllabus.docx"
        ml_hb_path = OUT_DIR / "ML005_Handbook.docx"

        fill_aap_template(ml_ctx, ml_aap_path)
        fill_detailed_syllabus_template(ml_ctx, ml_ds_path)
        fill_handbook_template(ml_ctx, ml_hb_path)

        # 2. Generate OS003 Documents
        print("Generating OS003 AAP, Detailed Syllabus, Handbook...")
        os_aap_path = OUT_DIR / "OS003_AAP.docx"
        os_ds_path = OUT_DIR / "OS003_Detailed_Syllabus.docx"
        os_hb_path = OUT_DIR / "OS003_Handbook.docx"

        fill_aap_template(os_ctx, os_aap_path)
        fill_detailed_syllabus_template(os_ctx, os_ds_path)
        fill_handbook_template(os_ctx, os_hb_path)

        # 3. Leak check ML vs OS
        from docx import Document
        def get_all_docx_text(p: Path) -> str:
            d = Document(str(p))
            parts = [para.text for para in d.paragraphs]
            for t in d.tables:
                for r in t.rows:
                    for c in r.cells:
                        parts.append(c.text)
            return " ".join(parts).lower()

        ml_aap_text = get_all_docx_text(ml_aap_path)
        os_aap_text = get_all_docx_text(os_aap_path)

        # ML must not have OS kernel / semaphores
        assert "semaphores" not in ml_aap_text, "OS term 'semaphores' leaked into ML AAP!"
        assert "kernel structures" not in ml_aap_text, "OS term 'kernel structures' leaked into ML AAP!"

        # OS must not have ML gradient descent / neural networks
        assert "gradient descent" not in os_aap_text, "ML term 'gradient descent' leaked into OS AAP!"
        assert "supervised learning" not in os_aap_text, "ML term 'supervised learning' leaked into OS AAP!"

        print("Cross-course leak check passed: Zero contamination between ML005 and OS003.")

        # 4. Convert ML005 to PDF and render page images for 1.b-1.e and 2.a
        print("\nConverting ML005 documents to PDF via Microsoft Word...")
        word_app = win32com.client.Dispatch("Word.Application")
        word_app.Visible = False

        try:
            ml_aap_pdf = OUT_DIR / "ML005_AAP.pdf"
            ml_ds_pdf = OUT_DIR / "ML005_Detailed_Syllabus.pdf"
            ml_hb_pdf = OUT_DIR / "ML005_Handbook.pdf"

            for docx_p, pdf_p in [(ml_aap_path, ml_aap_pdf), (ml_ds_path, ml_ds_pdf), (ml_hb_path, ml_hb_pdf)]:
                doc = word_app.Documents.Open(str(docx_p.resolve()))
                doc.SaveAs(str(pdf_p.resolve()), FileFormat=17)
                doc.Close()
                print(f"Generated {pdf_p.name}")

            # Render page images of AAP 1.b - 1.e (matrices) and 2.a (modules with derived PIs)
            doc_aap = fitz.open(str(ml_aap_pdf))
            print(f"ML005 AAP PDF has {len(doc_aap)} pages.")

            for i, page in enumerate(doc_aap):
                txt = page.get_text()
                if "1.b" in txt and ("Module" in txt or "Course Outcome" in txt):
                    img_path = IMAGES_DIR / f"ml005_aap_matrices_1b_1e_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered AAP 1.b-1.e (matrices) image: {img_path.name} (page {i+1})")
                if "1.e" in txt and ("PSO" in txt or "Programme Specific" in txt):
                    img_path = IMAGES_DIR / f"ml005_aap_sec_1e_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered AAP 1.e (matrices) image: {img_path.name} (page {i+1})")
                if "2.a" in txt and ("Module" in txt or "Teaching Hours" in txt or "Learning Outcomes" in txt):
                    img_path = IMAGES_DIR / f"ml005_aap_sec_2a_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered AAP 2.a (modules & derived PIs) image: {img_path.name} (page {i+1})")

            # Render Detailed Syllabus matrices
            doc_ds = fitz.open(str(ml_ds_pdf))
            for i, page in enumerate(doc_ds):
                txt = page.get_text()
                if "CO to PO" in txt and "CO to PSO" in txt:
                    img_path = IMAGES_DIR / f"ml005_ds_matrices_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered Detailed Syllabus matrices image: {img_path.name} (page {i+1})")

            # Render Handbook outcomes
            doc_hb = fitz.open(str(ml_hb_pdf))
            for i, page in enumerate(doc_hb):
                txt = page.get_text()
                if "Learning Outcomes" in txt and "Assessment Criteria" in txt:
                    img_path = IMAGES_DIR / f"ml005_hb_outcomes_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered Handbook outcomes table image: {img_path.name} (page {i+1})")

        finally:
            word_app.Quit()

        print("\nAll documents generated, verified, converted to PDF, and page images saved.")

    finally:
        db.close()


if __name__ == "__main__":
    test_catalogue_provenance_and_fixtures()
    test_vit_fixtures_matrix_validation()
    test_benchmark_metrics_computed_from_fixtures()
    test_no_silent_fallback_for_unmapped_lo()
    test_primary_po_rule()
    test_ml005_and_os003_evidence_chains()
    test_dynamic_tag_change_and_cascade_re_review()
    test_anti_sample_content_scanner()
    test_document_generation_leak_check_and_pdf()
    print("\n" + "=" * 80)
    print("ALL TESTS PASSED SUCCESSFULLY WITH STRICT ASSERTIONS!")
    print("=" * 80)
