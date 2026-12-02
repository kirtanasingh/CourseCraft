"""
Comprehensive tests for the unified CO-LO, LO-PO, LO-PSO, CO-PO, CO-PSO, and PI mapping engine
and its integration into both AAP and Detailed Syllabus DOCX generators.

Covers all 6 mandatory scenarios:
1. ML005 using its actual extracted course data from the database.
2. Computer Graphics (PCIT03T) extracted directly from AAP_and_Detailed_Syllabus.zip.
3. Big Data Analytics (PEIT34T) extracted directly from AAP_and_Detailed_Syllabus.zip.
4. A course with a different number of COs and LOs (e.g., 4 COs across 5 modules).
5. A course with incomplete PI information (missing POs in catalogue + invalid PI tags).
6. A course with missing mapping evidence (missing COs/modules/catalogue -> zero fabrication).
Plus explicit aggregation_mode dispatch verification (n_over_N, option_b, binary, hours_based).
"""

import io
import re
import uuid
import zipfile
from pathlib import Path

import docx
import pytest

from app.core.database import SessionLocal
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.services.assembly_service import build_context_from_db
from app.services.catalogue_service import get_catalogue
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.base_generator import get_shared_co_matrices, get_shared_mapping_data
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.mapping_engine import (
    build_catalogue_pi_index,
    calculate_matrices,
    derive_curriculum_mappings,
    draft_evidence_chain,
    is_non_core_pi_text,
    validate_mapping_chain,
    validate_matrix_consistency,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REF_ZIP = REPO_ROOT / "AAP_and_Detailed_Syllabus.zip"
ML005_COURSE_ID = uuid.UUID("d3e8ae3a-7f50-42fa-bb29-e7206a8f0ab7")


def _extract_doc_tables_mapping(aap_path: Path, ds_path: Path):
    """Reads CO-LO, CO-PO, and CO-PSO tables directly from generated AAP and Detailed Syllabus DOCX files."""
    aap_doc = docx.Document(str(aap_path))
    ds_doc = docx.Document(str(ds_path))

    def _read_table(tbl, start_row):
        rows = {}
        for r in tbl.rows[start_row:]:
            k = r.cells[0].text.strip().upper().replace(" ", "")
            vals = [c.text.strip() for c in r.cells[1:]]
            rows[k] = vals
        return rows

    aap_co_lo = _read_table(aap_doc.tables[7], 1)
    aap_co_po = _read_table(aap_doc.tables[9], 2)
    aap_co_pso = _read_table(aap_doc.tables[11], 1)

    ds_co_lo = _read_table(ds_doc.tables[5], 1)
    ds_co_po = _read_table(ds_doc.tables[6], 2)
    ds_co_pso = _read_table(ds_doc.tables[7], 1)

    return (aap_co_lo, aap_co_po, aap_co_pso), (ds_co_lo, ds_co_po, ds_co_pso), aap_doc, ds_doc


def _parse_reference_cg_from_zip():
    """Parses real Computer Graphics COs, modules, and 36 LOs + PI codes from the uploaded reference ZIP."""
    with zipfile.ZipFile(REF_ZIP) as z:
        cg_doc = docx.Document(io.BytesIO(z.read("R24NEP_PCIT03T_Computer Graphics_ST.docx")))

    cos = []
    for r in cg_doc.tables[2].rows[1:]:
        cos.append({
            "co_id": r.cells[0].text.strip(),
            "statement": r.cells[1].text.strip(),
            "blooms_level": r.cells[2].text.strip().lower(),
        })

    modules = []
    for r in cg_doc.tables[3].rows[1:-1]:
        m_no = int(r.cells[0].text.strip())
        m_title = r.cells[1].text.strip()
        m_content = r.cells[2].text.strip().split("Learning Outcomes:")[0].strip()
        m_hrs = int(re.search(r"\d+", r.cells[3].text.strip()).group(0))
        modules.append({
            "module_no": m_no,
            "title": m_title,
            "content": m_content,
            "hours": m_hrs,
            "topics": [t.strip() for t in re.split(r"[,;\n]", m_content) if t.strip()][:8],
        })

    # Extract all 36 real LOs + PI codes from Table 4 (CO-to-LO Mapping)
    los = []
    for r in cg_doc.tables[4].rows[1:]:
        co_id = r.cells[0].text.strip().upper()
        m_num = int(re.search(r"(\d+)", co_id).group(1))
        for line in r.cells[1].text.splitlines():
            line = line.strip()
            m = re.match(r"LO\s*(\d+\.\d+)\s+(.*?)\s+(\d+\.\d+\.\d+)\s*$", line)
            if m:
                lo_id, stmt, pi_code = m.group(1), m.group(2).strip(), m.group(3).strip()
                los.append({
                    "id": lo_id,
                    "lo_id": f"LO {lo_id}",
                    "module_num": m_num,
                    "text": stmt,
                    "co_tags": [co_id],
                    "pi_tags": [pi_code],
                    "pso_tags": ["PSO1" if pi_code.startswith(("1.", "2.")) else "PSO2"],
                })
    return cos, modules, los


def _parse_reference_bda_from_zip():
    """Parses real Big Data Analytics COs and modules from the uploaded reference ZIP."""
    with zipfile.ZipFile(REF_ZIP) as z:
        bda_doc = docx.Document(io.BytesIO(z.read("R23_IT34T_ BDA_Data Analytics_ST.docx")))

    cos = []
    for r in bda_doc.tables[2].rows[1:]:
        cos.append({
            "co_id": r.cells[0].text.strip(),
            "statement": r.cells[1].text.strip(),
            "blooms_level": r.cells[2].text.strip().lower(),
        })

    modules = []
    for r in bda_doc.tables[3].rows[1:-1]:
        m_no = int(r.cells[0].text.strip())
        m_title = r.cells[1].text.strip().replace("\n", " ")
        m_content = r.cells[2].text.strip().replace("\n", ", ")
        m_hrs = int(re.search(r"\d+", r.cells[3].text.strip()).group(0))
        modules.append({
            "module_no": m_no,
            "title": m_title,
            "content": m_content,
            "hours": m_hrs,
            "topics": [t.strip() for t in re.split(r"[,;]", m_content) if len(t.strip()) > 2],
        })
    return cos, modules


# =========================================================================
# 1. ML005 using actual extracted DB data + generated DOCX parity
# =========================================================================

def test_ml005_actual_course_mapping_and_docx_parity(tmp_path):
    db = SessionLocal()
    try:
        course = db.get(Course, ML005_COURSE_ID)
        assert course is not None, "ML005 course must exist in database"
        sections = db.query(AAPSection).filter(AAPSection.course_id == ML005_COURSE_ID).all()
        # Exclude stale saved hours_based mapping section so fresh chain/derivation is tested cleanly
        non_map_secs = [s for s in sections if (s.document_type or "aap") != "mapping"]
        context = build_context_from_db(course, non_map_secs, allow_external_network=False)
    finally:
        db.close()

    derived = get_shared_mapping_data(context)
    assert derived is not None
    assert derived["aggregation_mode"] == "n_over_N"
    assert derived["co_keys"] == ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]

    # Every LO in chain must be accounted for in CO-LO, LO-PO, LO-PSO;
    # Denominator N = TOTAL LOs in the course (27 for ML005) for BOTH CO-PO and CO-PSO;
    # CO-PSO has 3 PSOs only; empty cells are blank "".
    los = context["curriculum_mapping"]["learning_outcomes"]
    assert len(los) == 27
    assert derived["denominator"] == 27
    assert derived["co_po_denominator"] == 27
    assert derived["co_pso_denominator"] == len(los)
    assert derived["total_po_points"] >= len(los)
    assert derived["total_pso_points"] == len(los)
    assert len(derived["lo_po_mapping"]) == len(los)
    assert len(derived["lo_pso_mapping"]) == len(los)
    assert derived["invalid_pis"] == []

    # Every non-zero CO-PO and CO-PSO cell must end with '/27', and empty cells stay blank ''
    for co_row in derived["co_po_matrix"].values():
        for cell in co_row.values():
            assert cell != "-" and not cell.startswith("0/")
            if cell:
                assert cell.endswith("/27"), f"Expected /27 CO-PO cell, got {cell}"
    for co_row in derived["co_pso_matrix"].values():
        assert list(co_row.keys()) == ["PSO1", "PSO2", "PSO3"]
        for cell in co_row.values():
            assert cell != "-" and not cell.startswith("0/")
            if cell:
                assert cell.endswith(f"/{len(los)}"), f"Expected CO-PSO denominator /{len(los)}, got {cell}"

    # Verify zero soft-skill / campus-placement PI leakage in active_pis
    for pi in derived["active_pis"]:
        assert not is_non_core_pi_text(pi["text"]), f"Polluted PI leaked: {pi}"

    # Verify strict mathematical validation passes
    cat = context["catalogue"]
    val = validate_mapping_chain(context["curriculum_mapping"], context, cat)
    assert val["is_valid"], f"ML005 mapping failed validation: {val['errors']}"

    # Generate both AAP and Detailed Syllabus DOCX and verify 100% table parity
    aap_out = tmp_path / "ML005_1_AAP.docx"
    ds_out = tmp_path / "ML005_3_Detailed_Syllabus.docx"
    fill_aap_template(context, aap_out)
    fill_detailed_syllabus_template(context, ds_out)

    (aap_co_lo, aap_co_po, aap_co_pso), (ds_co_lo, ds_co_po, ds_co_pso), aap_doc, ds_doc = (
        _extract_doc_tables_mapping(aap_out, ds_out)
    )

    assert aap_co_lo == ds_co_lo
    assert aap_co_po == ds_co_po
    assert aap_co_pso == ds_co_pso
    # Confirm every non-zero CO-PO cell in BOTH DOCX files uses /27 and empty cells are blank ''
    doc_po_num_sum = 0
    for co_k, vals in aap_co_po.items():
        for cell in vals:
            assert cell != "-" and not cell.startswith("0/")
            if cell:
                assert cell.endswith("/27"), f"DOCX CO-PO cell {co_k} must use /27, got {cell}"
                doc_po_num_sum += int(cell.split("/")[0])
    assert doc_po_num_sum >= 27
    # Confirm CO1 PSO row is NOT blank and has 3 PSO columns only
    assert len(aap_co_pso["CO1"]) == 3
    assert any(v != "" for v in aap_co_pso["CO1"]), f"CO1 PSO row was wiped: {aap_co_pso}"

    # Confirm ALL LOs appear in AAP Table 24 (regression test for previously dropped LO 1.4/1.5/6.4)
    t24_lo_ids = []
    for r in aap_doc.tables[24].rows:
        m = re.match(r"Learning Outcome-(\d+\.\d+)", r.cells[0].text.strip(), re.I)
        if m:
            t24_lo_ids.append(m.group(1))
    assert len(t24_lo_ids) == len(los), f"Expected {len(los)} LOs in Table 24, got {len(t24_lo_ids)}"

    # Confirm zero campus placement / soft-skill text in Detailed Syllabus PI paragraphs
    ds_full_text = "\n".join(p.text for p in ds_doc.paragraphs)
    assert "campus placement" not in ds_full_text.lower()


# =========================================================================
# 2. Computer Graphics (PCIT03T) directly from uploaded reference ZIP
# =========================================================================

def test_computer_graphics_from_reference_zip(tmp_path):
    assert REF_ZIP.exists(), "AAP_and_Detailed_Syllabus.zip must exist"
    cos, modules, los = _parse_reference_cg_from_zip()
    assert len(cos) == 6
    assert len(modules) == 6
    assert len(los) == 36  # 6 COs x 6 LOs

    # Build a CG-compatible catalogue containing the exact PIs referenced by CG (including 3.4.6, 4.3.5, 5.2.3)
    # plus standard IT PIs so all 36 CG LOs have valid catalogue PI backing
    base_cat = get_catalogue("B.Tech in Information Technology")
    cg_pis = list(base_cat["pis"])
    existing_ids = {p["id"] for p in cg_pis}
    for lo in los:
        for pid in lo["pi_tags"]:
            if pid not in existing_ids:
                po_num = int(pid.split(".")[0])
                cg_pis.append({
                    "id": pid,
                    "code": pid,
                    "po_num": po_num,
                    "blooms_level": "Apply",
                    "text": f"Official R24NEP Computer Graphics reference PI {pid}",
                })
                existing_ids.add(pid)
    cg_catalogue = {
        "program_name": "B.Tech in Information Technology (R24NEP)",
        "pos": base_cat["pos"],
        "psos": base_cat["psos"][:3],  # CG uses PSO1..PSO3
        "pis": cg_pis,
    }

    context = {
        "course": {"course_name": "Computer Graphics", "course_code": "PCIT03T", "semester": "5", "program": "B.Tech in Information Technology"},
        "course_outcomes": cos,
        "modules": modules,
        "catalogue": cg_catalogue,
        "curriculum_mapping": {
            "aggregation_mode": "n_over_N",
            "counting_rule": "primary_po",
            "denominator_basis": "total_points",
            "learning_outcomes": los,
        },
    }

    derived = get_shared_mapping_data(context)
    # Fixed CO-PO denominator is /36; CG also has 36 LOs so total_po_points == 36 and co_pso_denominator == 36
    assert derived["denominator"] == 36
    assert derived["co_po_denominator"] == 36
    assert derived["co_pso_denominator"] == 36
    assert derived["total_po_points"] == 36
    assert derived["total_pso_points"] == 36
    assert derived["pso_nums"] == [1, 2, 3]
    # Check exact CG CO1 PO counts derived from CG Table 4 PIs (5 x PO1 + 1 x PO2)
    assert derived["co_po_matrix"]["CO1"]["PO1"] == "5/36"
    assert derived["co_po_matrix"]["CO1"]["PO2"] == "1/36"
    # Check exact CG CO2 PO counts derived from CG Table 4 PIs (5 x PO5 + 1 x PO2)
    assert derived["co_po_matrix"]["CO2"]["PO5"] == "5/36"
    assert derived["co_po_matrix"]["CO2"]["PO2"] == "1/36"

    val = validate_mapping_chain(context["curriculum_mapping"], context, cg_catalogue)
    assert val["is_valid"], f"CG validation errors: {val['errors']}"

    aap_out = tmp_path / "CG_AAP.docx"
    ds_out = tmp_path / "CG_DS.docx"
    fill_aap_template(context, aap_out)
    fill_detailed_syllabus_template(context, ds_out)
    (aap_co_lo, aap_co_po, aap_co_pso), (ds_co_lo, ds_co_po, ds_co_pso), _, _ = _extract_doc_tables_mapping(aap_out, ds_out)
    assert aap_co_lo == ds_co_lo
    assert aap_co_po == ds_co_po
    assert aap_co_pso == ds_co_pso
    # CO-PSO table has strictly 3 PSO columns (PSO 1, PSO 2, PSO 3) — PSO4 removed!
    for co_k in ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]:
        assert len(aap_co_pso[co_k]) == 3


# =========================================================================
# 3. Big Data Analytics (PEIT34T) directly from uploaded reference ZIP
# =========================================================================

def test_big_data_analytics_from_reference_zip(tmp_path):
    assert REF_ZIP.exists(), "AAP_and_Detailed_Syllabus.zip must exist"
    cos, modules = _parse_reference_bda_from_zip()
    assert len(cos) == 6
    assert len(modules) == 6

    cat = get_catalogue("B.Tech in Information Technology")
    context = {
        "course": {"course_name": "Big Data Analytics", "course_code": "PEIT34T", "semester": "7", "program": "B.Tech in Information Technology"},
        "course_outcomes": cos,
        "modules": modules,
        "catalogue": cat,
    }
    derived = get_shared_mapping_data(context)
    assert derived is not None
    assert derived["aggregation_mode"] == "n_over_N"
    n_los = len(context["curriculum_mapping"]["learning_outcomes"])
    assert n_los > 0 and n_los != 36
    # Denominator N equals total LOs in the course (24 for BDA) for both CO-PO and CO-PSO
    assert derived["denominator"] == n_los
    assert derived["co_po_denominator"] == n_los
    assert derived["co_pso_denominator"] == n_los
    assert derived["total_po_points"] >= n_los and derived["total_pso_points"] == n_los
    for co_row in derived["co_po_matrix"].values():
        for cell in co_row.values():
            assert cell != "-"
            if cell:
                assert cell.endswith(f"/{n_los}"), f"BDA CO-PO cell must use /{n_los}, got {cell}"

    # Ensure zero ML005 / Computer Graphics sample leakage in drafted BDA LOs
    all_lo_txt = " ".join(lo["text"] for lo in context["curriculum_mapping"]["learning_outcomes"]).lower()
    assert "bresenham" not in all_lo_txt
    assert "reinforcement learning" not in all_lo_txt

    aap_out = tmp_path / "BDA_AAP.docx"
    ds_out = tmp_path / "BDA_DS.docx"
    fill_aap_template(context, aap_out)
    fill_detailed_syllabus_template(context, ds_out)
    (aap_co_lo, aap_co_po, aap_co_pso), (ds_co_lo, ds_co_po, ds_co_pso), _, _ = _extract_doc_tables_mapping(aap_out, ds_out)
    assert aap_co_lo == ds_co_lo
    assert aap_co_po == ds_co_po
    assert aap_co_pso == ds_co_pso


# =========================================================================
# 4. Different number of COs and LOs (4 COs across 5 modules)
# =========================================================================

def test_non_standard_co_and_lo_counts(tmp_path):
    cat = get_catalogue("B.Tech in Computer Engineering")
    cos = [
        {"co_id": "CO1", "statement": "Explain relational data models and ER schemas.", "blooms_level": "understand"},
        {"co_id": "CO2", "statement": "Apply SQL queries and relational algebra for data retrieval.", "blooms_level": "apply"},
        {"co_id": "CO3", "statement": "Analyze normalization forms to remove database anomalies.", "blooms_level": "analyze"},
        {"co_id": "CO4", "statement": "Design transaction concurrency and recovery protocols.", "blooms_level": "create"},
    ]
    modules = [
        {"module_no": 1, "title": "ER Modeling", "hours": 6, "topics": ["ER diagrams", "Entities", "Relationships", "Keys"]},
        {"module_no": 2, "title": "Relational Algebra", "hours": 6, "topics": ["Selection", "Projection", "Joins", "Division"]},
        {"module_no": 3, "title": "SQL Programming", "hours": 8, "topics": ["DDL", "DML", "Nested Queries", "Views", "Triggers"]},
        {"module_no": 4, "title": "Normalization", "hours": 6, "topics": ["Functional Dependencies", "1NF/2NF/3NF", "BCNF", "Lossless Join"]},
        {"module_no": 5, "title": "Transactions", "hours": 6, "topics": ["ACID", "Serializability", "Two-Phase Locking", "ARIES Recovery"]},
    ]
    context = {
        "course": {"course_name": "Database Systems", "course_code": "DB401", "semester": "4", "program": "B.Tech in Computer Engineering"},
        "course_outcomes": cos,
        "modules": modules,
        "catalogue": cat,
    }
    derived = get_shared_mapping_data(context)
    assert derived["co_keys"] == ["CO1", "CO2", "CO3", "CO4"]
    los = context["curriculum_mapping"]["learning_outcomes"]
    n_los = len(los)
    assert n_los != 36
    assert derived["denominator"] == n_los
    assert derived["co_po_denominator"] == n_los
    assert derived["co_pso_denominator"] == n_los
    assert derived["total_po_points"] >= n_los
    for co_row in derived["co_po_matrix"].values():
        for cell in co_row.values():
            assert cell != "-"
            if cell:
                assert cell.endswith(f"/{n_los}"), f"4-CO course CO-PO cell must use /{n_los}, got {cell}"
    # Every CO1..CO4 must have >=1 LO mapped
    for co_k in ["CO1", "CO2", "CO3", "CO4"]:
        assert derived["co_to_los"][co_k] != ""

    val = validate_mapping_chain(context["curriculum_mapping"], context, cat)
    assert val["is_valid"], f"4-CO course validation failed: {val['errors']}"

    aap_out = tmp_path / "DB401_AAP.docx"
    ds_out = tmp_path / "DB401_DS.docx"
    fill_aap_template(context, aap_out)
    fill_detailed_syllabus_template(context, ds_out)
    (aap_co_lo, aap_co_po, aap_co_pso), (ds_co_lo, ds_co_po, ds_co_pso), _, _ = _extract_doc_tables_mapping(aap_out, ds_out)
    assert list(aap_co_po.keys()) == ["CO1", "CO2", "CO3", "CO4"]
    assert aap_co_lo == ds_co_lo
    assert aap_co_po == ds_co_po
    assert aap_co_pso == ds_co_pso


# =========================================================================
# 5. Incomplete PI catalogue & invalid PI references (zero fabrication)
# =========================================================================

def test_incomplete_pi_catalogue_no_silent_substitution(tmp_path):
    incomplete_cat = {
        "program_name": "Minimal Test Programme",
        "pos": [{"id": f"PO{i}", "po_num": i, "name": f"PO{i}"} for i in range(1, 13)],
        "psos": [{"id": "PSO1", "pso_num": 1, "name": "Core Engineering", "description": "Core software"}],
        "pis": [
            {"id": "1.1.1", "po_num": 1, "blooms_level": "Applying", "text": "Apply mathematical fundamentals to engineering tasks."},
        ],
    }
    cos = [
        {"co_id": "CO1", "statement": "Apply mathematical models.", "blooms_level": "apply"},
        {"co_id": "CO2", "statement": "Evaluate societal impact.", "blooms_level": "evaluate"},
    ]
    modules = [
        {"module_no": 1, "title": "Math Foundations", "hours": 6, "topics": ["Linear Algebra", "Calculus"]},
        {"module_no": 2, "title": "Societal Impact", "hours": 4, "topics": ["Policy", "Impact"]},
    ]
    chain = {
        "aggregation_mode": "n_over_N",
        "learning_outcomes": [
            {"id": "1.1", "module_num": 1, "text": "Apply matrix algebra.", "co_tags": ["CO1"], "pi_tags": ["1.1.1"], "pso_tags": ["PSO1"]},
            # References non-existent PI 6.1.1 (not in incomplete_cat!) -> must NOT silently map to PO6!
            {"id": "2.1", "module_num": 2, "text": "Assess societal impact.", "co_tags": ["CO2"], "pi_tags": ["6.1.1"], "pso_tags": ["PSO1"]},
        ],
    }
    context = {
        "course": {"course_name": "Ethics & Math", "course_code": "EM101", "semester": "3", "program": "Minimal Test Programme"},
        "course_outcomes": cos,
        "modules": modules,
        "catalogue": incomplete_cat,
        "curriculum_mapping": chain,
    }

    derived = get_shared_mapping_data(context)
    # Invalid PI 6.1.1 must be flagged and excluded from PO6 & active_pis
    assert len(derived["invalid_pis"]) == 1
    assert derived["invalid_pis"][0]["pi_id"] == "6.1.1"
    assert [p["id"] for p in derived["active_pis"]] == ["1.1.1"]
    assert derived["co_po_matrix"]["CO1"]["PO1"] == "1/2"
    assert derived["co_pso_matrix"]["CO1"]["PSO1"] == "1/2"
    assert derived["co_po_matrix"]["CO2"]["PO6"] == ""
    assert derived["approved"] is False

    val = validate_mapping_chain(chain, context, incomplete_cat)
    assert val["is_valid"] is False
    assert any("6.1.1" in e and "does NOT exist" in e for e in val["errors"])

    # Detailed Syllabus MUST NOT inject default_ml_pis fallback when <5 active PIs exist!
    ds_out = tmp_path / "EM101_DS.docx"
    fill_detailed_syllabus_template(context, ds_out)
    ds_doc = docx.Document(str(ds_out))
    pi_block = "\n".join(p.text for p in ds_doc.paragraphs[21:33])
    assert "PI 1.1.1" in pi_block
    assert "machine learning" not in pi_block.lower()
    assert "PI 5.3.1" not in pi_block


# =========================================================================
# 6. Missing mapping evidence (zero invented COs, LOs, PIs, or strengths)
# =========================================================================

def test_missing_mapping_evidence_produces_clean_blanks_and_warnings(tmp_path):
    cat = get_catalogue("B.Tech in Information Technology")
    context = {
        "course": {"course_name": "Special Topics Seminar", "course_code": "ST999", "semester": "8", "program": "B.Tech in Information Technology"},
        "course_outcomes": [],
        "modules": [],
        "catalogue": cat,
    }
    chain = draft_evidence_chain(context, cat)
    assert chain["learning_outcomes"] == []
    assert chain["status"] == "incomplete"
    assert len(chain["missing_data_warnings"]) >= 2

    derived = derive_curriculum_mappings(chain, context, cat)
    assert derived["co_po_matrix"] == {}
    assert derived["co_pso_matrix"] == {}
    assert derived["denominator"] == 0
    assert derived["approved"] is False
    assert len(derived["missing_data_warnings"]) >= 2

    # Missing programme catalogue case -> get_shared_co_matrices returns empty dicts (all blank '')
    no_cat_ctx = {
        "course": {"course_name": "Unknown Prog Course", "course_code": "UP101", "semester": "1", "program": "NonExistentProg"},
        "course_outcomes": [{"co_id": "CO1", "statement": "Understand basics.", "blooms_level": "understand"}],
        "modules": [{"module_no": 1, "title": "Intro", "hours": 4, "topics": ["Basics"]}],
        "catalogue": None,
        "catalogue_missing": True,
    }
    po_m, pso_m = get_shared_co_matrices(no_cat_ctx)
    assert po_m == {}
    assert pso_m == {}

    aap_out = tmp_path / "UP101_AAP.docx"
    ds_out = tmp_path / "UP101_DS.docx"
    fill_aap_template(no_cat_ctx, aap_out)
    fill_detailed_syllabus_template(no_cat_ctx, ds_out)
    (_, aap_po, aap_pso), (_, ds_po, ds_pso), _, _ = _extract_doc_tables_mapping(aap_out, ds_out)
    assert aap_po == ds_po
    assert aap_pso == ds_pso
    assert all(v == "" for row in aap_po.values() for v in row)
    assert all(v == "" for row in aap_pso.values() for v in row)


# =========================================================================
# 7. Explicit aggregation_mode & counting_rule dispatch verification
# =========================================================================

def test_aggregation_mode_and_counting_rule_dispatch():
    cat = get_catalogue("B.Tech in Information Technology")
    pi_index = build_catalogue_pi_index(cat)
    # Pick 2 real PIs from PO1 & PO2
    assert "1.1.1" in pi_index and "2.1.2" in pi_index
    cos = [
        {"co_id": "CO1", "statement": "Apply math and analyze algorithms.", "blooms_level": "analyze"},
        {"co_id": "CO2", "statement": "Apply engineering models.", "blooms_level": "apply"},
    ]
    modules = [
        {"module_no": 1, "title": "Algorithms", "hours": 10, "topics": ["Math", "Analysis"]},
        {"module_no": 2, "title": "Modeling", "hours": 10, "topics": ["Models"]},
    ]
    chain = {
        "learning_outcomes": [
            {"id": "1.1", "module_num": 1, "text": "Apply math and analyze algorithms.", "co_tags": ["CO1"], "pi_tags": ["1.1.1", "2.1.2"], "pso_tags": ["PSO1"]},
            {"id": "1.2", "module_num": 1, "text": "Analyze complexity.", "co_tags": ["CO1"], "pi_tags": ["2.1.2"], "pso_tags": ["PSO1"]},
            {"id": "2.1", "module_num": 2, "text": "Apply models.", "co_tags": ["CO2"], "pi_tags": ["1.1.1"], "pso_tags": ["PSO2"]},
        ]
    }
    ctx = {"course_outcomes": cos, "modules": modules}

    # Mode 1: default n_over_N (all_tagged_pis, denominator = total LOs = 3)
    d_frac = derive_curriculum_mappings(chain, ctx, cat, aggregation_mode="n_over_N")
    assert d_frac["aggregation_mode"] == "n_over_N"
    assert d_frac["denominator"] == 3
    assert d_frac["co_po_denominator"] == 3
    assert d_frac["co_pso_denominator"] == 3
    assert d_frac["total_po_points"] == 4
    assert d_frac["co_po_matrix"]["CO1"]["PO1"] == "1/3"
    assert d_frac["co_po_matrix"]["CO1"]["PO2"] == "2/3"
    assert d_frac["co_po_matrix"]["CO2"]["PO1"] == "1/3"
    assert d_frac["co_po_matrix"]["CO2"]["PO2"] == ""
    assert d_frac["co_pso_matrix"]["CO1"]["PSO1"] == "2/3"
    assert d_frac["co_pso_matrix"]["CO2"]["PSO2"] == "1/3"

    # Mode 2: primary_po explicit override
    d_prim = derive_curriculum_mappings(
        chain, ctx, cat, aggregation_mode="n_over_N", counting_rule="primary_po", denominator_basis="total_los"
    )
    assert d_prim["co_po_denominator"] == 3
    assert d_prim["total_po_points"] == 3
    assert d_prim["co_po_matrix"]["CO1"]["PO1"] == "1/3"
    assert d_prim["co_po_matrix"]["CO1"]["PO2"] == "1/3"

    # Mode 3: binary
    d_bin = derive_curriculum_mappings(chain, ctx, cat, aggregation_mode="binary")
    assert d_bin["co_po_matrix"]["CO1"]["PO1"] == "1"
    assert d_bin["co_po_matrix"]["CO2"]["PO2"] == ""

    # Mode 4: option_b (discrete 1/2/3 from LO share)
    d_optb = derive_curriculum_mappings(chain, ctx, cat, aggregation_mode="option_b")
    assert d_optb["co_po_matrix"]["CO1"]["PO1"] == 3  # 1/2 = 0.50 -> 3
    assert d_optb["co_po_matrix"]["CO2"]["PO1"] == 3  # 1/1 = 1.00 -> 3

    # Mode 5: hours_based (explicitly requested)
    d_hrs = derive_curriculum_mappings(chain, ctx, cat, aggregation_mode="hours_based")
    assert d_hrs["aggregation_mode"] == "hours_based"
    assert d_hrs["co_po_matrix"]["CO1"]["PO1"] == 3  # (10+10)/20 = 100% > 40% -> 3
