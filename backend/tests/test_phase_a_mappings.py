"""Phase A tests — Single-source Mapping Engine (AAP + Detailed Syllabus parity,
CG reference reproduction, dynamic N = total LOs, 3 PSOs, blank empty cells, clean official PIs).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import docx
import pytest

from app.services.catalogue_service import (
    DEFAULT_IT_PSOS,
    DEFAULT_NBA_POS,
    get_catalogue,
    is_other_subject_pi,
    sanitize_official_pi_text,
    seed_default_catalogues,
)
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.mapping_engine import compute_mappings, validate_mapping_chain


BANNED_PI_FRAGMENTS = (
    "fit this indicator",
    "exactly",
    "intermediary base",
    "involute of a circle",
    "cad software",
    "engineering drawings",
    "campus placement",
    "resume writing",
    "face gds",
    "students will ",
    "students can ",
)


def _sample_course_context(course_code: str, course_name: str, num_modules: int = 6, hours_each: int = 6) -> Dict[str, Any]:
    modules = []
    cos = []
    blooms = ["understand", "apply", "analyze", "evaluate", "apply", "create"]
    for i in range(1, num_modules + 1):
        modules.append({
            "module_no": i,
            "title": f"{course_name} Module {i}",
            "hours": hours_each,
            "topics": [
                f"Foundational concept {i}.A in {course_name}",
                f"Algorithmic method {i}.B in {course_name}",
                f"System analysis {i}.C in {course_name}",
                f"Implementation workflow {i}.D in {course_name}",
            ],
        })
        cos.append({
            "co_id": f"CO{i}",
            "statement": f"{blooms[(i - 1) % len(blooms)].title()} core methods and systems of {course_name} Module {i}.",
            "blooms_level": blooms[(i - 1) % len(blooms)],
            "related_modules": [i],
        })
    return {
        "course": {
            "course_code": course_code,
            "course_name": course_name,
            "semester": "V",
            "program": "B.Tech in Information Technology",
            "department": "Information Technology",
            "credits": 2,
        },
        "modules": modules,
        "course_outcomes": cos,
    }


def test_cg_reference_reproduction_exact():
    """Reproduces the reference R24NEP_PCIT03T Computer Graphics CO-PO matrix
    from its exact 36 LO-PI tags (6 COs x 6 LOs, N = 36) and asserts equality.
    """
    cg_lo_pis: Dict[str, List[str]] = {
        "CO1": ["1.4.1", "1.4.2", "1.4.2", "1.4.2", "2.3.2", "1.4.2"],
        "CO2": ["5.2.3", "5.2.3", "5.2.3", "2.4.3", "5.2.3", "5.2.3"],
        "CO3": ["3.4.3", "3.4.3", "3.4.6", "3.4.6", "3.4.3", "5.2.3"],
        "CO4": ["1.4.2", "2.4.4", "2.4.4", "1.4.2", "5.2.3", "4.3.5"],
        "CO5": ["1.4.2", "3.4.3", "5.2.3", "5.2.3", "5.2.3", "2.4.4"],
        "CO6": ["3.4.6", "3.4.6", "3.4.6", "3.4.6", "4.3.5", "5.2.3"],
    }
    cg_pis = [
        {"id": "1.4.1", "po_num": 1, "blooms_level": "Apply", "text": "Apply theory and principles of computer science and engineering to solve engineering problems."},
        {"id": "1.4.2", "po_num": 1, "blooms_level": "Understand", "text": "Explain the functions of specialized engineering systems in the computer-engineering domain."},
        {"id": "2.3.2", "po_num": 2, "blooms_level": "Understand", "text": "Identify mathematical and algorithmic representations for engineering problems."},
        {"id": "2.4.3", "po_num": 2, "blooms_level": "Analyze", "text": "Compare alternative computational algorithms and trade-offs."},
        {"id": "2.4.4", "po_num": 2, "blooms_level": "Analyze", "text": "Analyze performance and efficiency of algorithmic solutions."},
        {"id": "3.4.3", "po_num": 3, "blooms_level": "Apply", "text": "Verify functionalities and validate the design."},
        {"id": "3.4.6", "po_num": 3, "blooms_level": "Create", "text": "Construct geometric and system models meeting specifications."},
        {"id": "4.3.5", "po_num": 4, "blooms_level": "Evaluate", "text": "Evaluate experimental results and comparative performance metrics."},
        {"id": "5.2.3", "po_num": 5, "blooms_level": "Apply", "text": "Implement engineering algorithms using modern software tools and libraries."},
    ]
    cg_catalogue = {
        "program_name": "B.Tech in Information Technology",
        "pos": DEFAULT_NBA_POS,
        "psos": DEFAULT_IT_PSOS,
        "pis": cg_pis,
    }
    modules = [{"module_no": i, "title": f"CG Module {i}", "hours": 5, "topics": [f"Topic {i}"]} for i in range(1, 7)]
    cos = [{"co_id": f"CO{i}", "statement": f"CG CO{i}", "blooms_level": "apply", "related_modules": [i]} for i in range(1, 7)]

    los = []
    for m_idx, (co_id, pi_list) in enumerate(cg_lo_pis.items(), start=1):
        for s_idx, pi_code in enumerate(pi_list, start=1):
            los.append({
                "id": f"{m_idx}.{s_idx}",
                "lo_id": f"LO {m_idx}.{s_idx}",
                "module_num": m_idx,
                "text": f"Perform CG task {m_idx}.{s_idx}.",
                "co_tags": [co_id],
                "pi_tags": [pi_code],
                "pso_tags": ["PSO1" if s_idx % 2 == 1 else "PSO2"],
            })

    ctx = {
        "course": {"course_code": "PCIT03T", "course_name": "Computer Graphics", "program": "B.Tech in Information Technology"},
        "modules": modules,
        "course_outcomes": cos,
        "curriculum_mapping": {
            "aggregation_mode": "n_over_N",
            "counting_rule": "all_tagged_pis",
            "denominator_basis": "total_los",
            "learning_outcomes": los,
        },
    }

    res = compute_mappings(ctx, cg_catalogue)
    assert res is not None
    assert len(res["LOs"]) == 36
    assert res["co_po_denominator"] == 36
    assert res["co_pso_denominator"] == 36

    expected_co_po = {
        "CO1": {"PO1": "5/36", "PO2": "1/36"},
        "CO2": {"PO2": "1/36", "PO5": "5/36"},
        "CO3": {"PO3": "5/36", "PO5": "1/36"},
        "CO4": {"PO1": "2/36", "PO2": "2/36", "PO4": "1/36", "PO5": "1/36"},
        "CO5": {"PO1": "1/36", "PO2": "1/36", "PO3": "1/36", "PO5": "3/36"},
        "CO6": {"PO3": "4/36", "PO4": "1/36", "PO5": "1/36"},
    }
    for co_id, exp_nonempty in expected_co_po.items():
        row = res["co_po"][co_id]
        for po_num in range(1, 13):
            po_key = f"PO{po_num}"
            assert row[po_key] == exp_nonempty.get(po_key, ""), f"Mismatch at {co_id} {po_key}: {row[po_key]}"

    # 3 PSOs only and blank empty cells
    assert res["pso_nums"] == [1, 2, 3]
    for co_id, pso_row in res["co_pso"].items():
        assert set(pso_row.keys()) == {"PSO1", "PSO2", "PSO3"}
        assert pso_row["PSO3"] == ""


def test_dynamic_denominator_equals_total_los_not_fixed_36():
    """Denominator N must equal TOTAL number of LOs in the course (e.g. 24 or 27, never hardcoded 36)."""
    cat = get_catalogue("B.Tech in Information Technology")
    ctx = _sample_course_context("OS003", "Operating Systems", num_modules=6, hours_each=6)
    res = compute_mappings(ctx, cat)
    assert res is not None
    n_los = len(res["LOs"])
    assert n_los == 24
    assert res["co_po_denominator"] == 24
    assert res["co_pso_denominator"] == 24

    for co_id, row in res["co_po"].items():
        for po_k, val in row.items():
            assert val != "-" and not val.startswith("0/"), f"Forbidden empty marker '{val}' at {co_id} {po_k}"
            if val:
                assert val.endswith("/24"), f"Expected /24 denominator, got {val}"

    for co_id, row in res["co_pso"].items():
        assert list(row.keys()) == ["PSO1", "PSO2", "PSO3"]
        for pso_k, val in row.items():
            assert val != "-" and not val.startswith("0/"), f"Forbidden empty marker '{val}' at {co_id} {pso_k}"
            if val:
                assert val.endswith("/24"), f"Expected /24 denominator, got {val}"


def test_lo_to_co_ownership_fixes_misassigned_los():
    """Every LO x.y must belong to exactly ONE CO derived from the CO-to-module mapping
    (automatically fixes LO 1.1->CO2 / LO 6.4->CO1 errors).
    """
    cat = get_catalogue("B.Tech in Information Technology")
    ctx = _sample_course_context("CS301", "Algorithms", num_modules=6, hours_each=6)
    # Inject a broken chain with LO 1.1 -> CO2 and LO 6.4 -> CO1 and multi-CO LO 2.1
    ctx["curriculum_mapping"] = {
        "status": "draft",
        "counting_rule": "all_tagged_pis",
        "denominator_basis": "total_los",
        "learning_outcomes": [
            {"id": "1.1", "module_num": 1, "text": "Explain complexity analysis.", "co_tags": ["CO2"], "pi_tags": ["1.4.1"], "pso_tags": ["PSO4"]},
            {"id": "2.1", "module_num": 2, "text": "Apply divide and conquer.", "co_tags": ["CO1", "CO2"], "pi_tags": ["2.1.2"], "pso_tags": ["PSO1"]},
            {"id": "3.1", "module_num": 3, "text": "Analyze greedy algorithms.", "co_tags": ["CO3"], "pi_tags": ["2.2.3"], "pso_tags": ["PSO1"]},
            {"id": "4.1", "module_num": 4, "text": "Evaluate dynamic programming.", "co_tags": ["CO4"], "pi_tags": ["3.1.1"], "pso_tags": ["PSO1"]},
            {"id": "5.1", "module_num": 5, "text": "Apply graph traversals.", "co_tags": ["CO5"], "pi_tags": ["2.1.2"], "pso_tags": ["PSO1"]},
            {"id": "6.4", "module_num": 6, "text": "Design approximation schemes.", "co_tags": ["CO1"], "pi_tags": ["3.2.2"], "pso_tags": ["PSO1"]},
        ],
    }
    res = compute_mappings(ctx, cat)
    assert res is not None
    for lo in res["LOs"]:
        m_num = int(lo["module_num"])
        assert lo["co_tags"] == [f"CO{m_num}"], f"LO {lo['id']} (M{m_num}) got wrong CO {lo['co_tags']}"
        assert all(p in ("PSO1", "PSO2", "PSO3") for p in lo["pso_tags"])


def test_aap_and_detailed_syllabus_matrices_are_identical(tmp_path: Path):
    """Generates both AAP and Detailed Syllabus DOCX from the same course context
    and FAILS if CO-LO, CO-PO, or CO-PSO matrices differ by even a single cell.
    """
    cat = get_catalogue("B.Tech in Information Technology")
    ctx = _sample_course_context("CS205", "Database Systems", num_modules=5, hours_each=6)
    res = compute_mappings(ctx, cat)
    assert res is not None

    aap_path = tmp_path / "test_aap.docx"
    ds_path = tmp_path / "test_ds.docx"
    fill_aap_template(ctx, aap_path)
    fill_detailed_syllabus_template(ctx, ds_path)

    aap_doc = docx.Document(str(aap_path))
    ds_doc = docx.Document(str(ds_path))

    # Compare CO-LO (AAP T7 vs DS T5)
    aap_co_lo = [[c.text.strip() for c in r.cells] for r in aap_doc.tables[7].rows[1:]]
    ds_co_lo = [[c.text.strip() for c in r.cells] for r in ds_doc.tables[5].rows[1:]]
    assert aap_co_lo == ds_co_lo, f"CO-LO mismatch:\nAAP={aap_co_lo}\nDS={ds_co_lo}"

    # Compare CO-PO (AAP T9 vs DS T6)
    aap_co_po = [[c.text.strip() for c in r.cells] for r in aap_doc.tables[9].rows[2:]]
    ds_co_po = [[c.text.strip() for c in r.cells] for r in ds_doc.tables[6].rows[2:]]
    assert aap_co_po == ds_co_po, f"CO-PO mismatch:\nAAP={aap_co_po}\nDS={ds_co_po}"
    for row in aap_co_po:
        for cell in row[1:]:
            assert cell != "-" and not cell.startswith("0/"), f"Non-blank empty cell in CO-PO: '{cell}'"

    # Compare CO-PSO (AAP T11 vs DS T7) — must have exactly 4 columns ('', PSO 1, PSO 2, PSO 3)
    assert len(aap_doc.tables[11].columns) == 4, f"AAP CO-PSO has {len(aap_doc.tables[11].columns)} cols, expected 4"
    assert len(ds_doc.tables[7].columns) == 4, f"DS CO-PSO has {len(ds_doc.tables[7].columns)} cols, expected 4"
    aap_pso_hdr = [c.text.strip() for c in aap_doc.tables[11].rows[0].cells]
    ds_pso_hdr = [c.text.strip() for c in ds_doc.tables[7].rows[0].cells]
    assert aap_pso_hdr == ds_pso_hdr == ["", "PSO 1", "PSO 2", "PSO 3"]

    aap_co_pso = [[c.text.strip() for c in r.cells] for r in aap_doc.tables[11].rows[1:]]
    ds_co_pso = [[c.text.strip() for c in r.cells] for r in ds_doc.tables[7].rows[1:]]
    assert aap_co_pso == ds_co_pso, f"CO-PSO mismatch:\nAAP={aap_co_pso}\nDS={ds_co_pso}"
    for row in aap_co_pso:
        for cell in row[1:]:
            assert cell != "-" and not cell.startswith("0/"), f"Non-blank empty cell in CO-PSO: '{cell}'"


def test_pi_leak_scanner_blocks_commentary_and_other_subject_text():
    """Official PI text ONLY: zero occurrences of banned commentary or other-subject
    fragments in the seeded catalogue or sanitized output, and polluted PIs substitute
    clean PIs from the SAME PO.
    """
    seed_default_catalogues()
    cat = get_catalogue("B.Tech in Information Technology")
    assert cat is not None
    assert len(cat["psos"]) == 3
    assert len(cat["pis"]) >= 40

    for pi in cat["pis"]:
        txt_low = str(pi.get("text") or "").lower()
        for bad in BANNED_PI_FRAGMENTS:
            assert bad not in txt_low, f"Leaked PI fragment '{bad}' in PI {pi['id']}: {pi['text']}"

    # Verify commentary sanitizer strips commentary sentence while keeping official PI sentence
    dirty = (
        "Perform calculations to solve engineering tasks. "
        "Base-conversion exercises fit this indicator exactly."
    )
    cleaned = sanitize_official_pi_text(dirty)
    assert cleaned == "Perform calculations to solve engineering tasks."
    assert is_other_subject_pi("Draw involute of a circle and cycloid using CAD software.")

    # Verify same-PO substitution when an LO references a removed CAD-only PI code (e.g. 3.1.2)
    ctx = _sample_course_context("CS401", "Compiler Design", num_modules=2, hours_each=6)
    ctx["curriculum_mapping"] = {
        "status": "draft",
        "faculty_edited": True,
        "counting_rule": "all_tagged_pis",
        "denominator_basis": "total_los",
        "learning_outcomes": [
            {"id": "1.1", "module_num": 1, "text": "Design lexical analyzers.", "co_tags": ["CO1"], "pi_tags": ["3.1.2"], "pso_tags": ["PSO1"]},
            {"id": "2.1", "module_num": 2, "text": "Analyze syntax trees.", "co_tags": ["CO2"], "pi_tags": ["2.1.2"], "pso_tags": ["PSO1"]},
        ],
    }
    res = compute_mappings(ctx, cat)
    assert res is not None
    lo1_pis = res["LOs"][0]["pi_tags"]
    assert len(lo1_pis) == 1
    assert lo1_pis[0].startswith("3."), f"Expected same-PO (PO3) substitute, got {lo1_pis}"
    assert lo1_pis[0] != "3.1.2"
