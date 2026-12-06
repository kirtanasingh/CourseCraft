"""
Detailed Syllabus Studio comprehensive test suite (Phase 2).

Covers and prints real results for:
1. Module hours validation (2 credit = 30, 3 credit = 45, mismatch -> error + proportional fix,
   missing hours -> distributed by topic count "proposed - please confirm").
2. Confirmed structure facts integrity: vertical, credits, hours, marks equal confirmed
   structure facts for PCIT15T and PCIT03T (never from LLM).
3. DOCX structure check against R24NEP_PCIT03T_Computer Graphics_ST.docx (section-by-section diff)
   plus real Word tables and clickable hyperlinks check.
4. Import of BOTH reference DOCX files:
   - R24NEP_PCIT03T_Computer Graphics_ST.docx (36 LOs, recomputed vs document matrices diff).
   - R23_IT34T_ BDA_Data Analytics_ST.docx (header, modules, books, denominator audit warnings).
5. End-to-end Detailed Syllabus generation for PCIT15T and PCIT03T, printing real output
   paragraphs and tables.
6. Versioned storage freeze-on-approve (editing Approved v1 creates Draft v2 without mutating v1)
   and HTTP validation gates (blocks unconfirmed structure facts and mismatched hours).
"""

from __future__ import annotations

import io
import json
import os
import sys
import uuid
import zipfile
from pathlib import Path

import docx
import pytest
from docx.oxml.ns import qn

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.detailed_syllabus_agents import run_detailed_syllabus_agents
from app.services.detailed_syllabus_parser import (
    import_existing_detailed_syllabus_docx,
    parse_syllabus_input,
    validate_and_propose_module_hours,
)
from app.services.generators.detailed_syllabus_studio_docx import (
    build_studio_detailed_syllabus_docx,
)
from app.services.programme_structure_scanner import scan_structure

INFT_PDF = Path(
    os.getenv(
        "INFT_STRUCTURE_PDF",
        r"C:\Users\Kirtana Singh\Downloads\courseinput\INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf",
    )
)
REF_ZIP = REPO_ROOT / "AAP_and_Detailed_Syllabus.zip"
ML_SYLLABUS_PDF = Path(r"C:\Users\Kirtana Singh\Downloads\courseinput\machine_learning_syllabus.pdf")


def _extract_docx_section_headings(doc: docx.Document) -> list[str]:
    """Extract normalized section heading sequence from a Detailed Syllabus DOCX."""
    headings: list[str] = []
    known = [
        "course name",
        "course code",
        "vertical",
        "k-s-a mapping",
        "pre-requisite required",
        "pre-requisite for",
        "recommended semester",
        "course scheme",
        "assessment guidelines",
        "preamble",
        "course objectives",
        "course outcomes",
        "detailed syllabus",
        "textbooks",
        "reference books",
        "references books",
        "online reference material",
        "suggested list of practicals",
        "co to lo mapping",
        "co to po mapping",
        "co to pso mapping",
        "annexure",
        "assessment criteria of learning outcomes",
    ]
    for p in doc.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        low = txt.lower()
        for k in known:
            if low.startswith(k):
                canonical = "reference books" if k == "references books" else k
                headings.append(canonical)
                break
    return headings


def _print_docx_summary(label: str, path: Path) -> None:
    doc = docx.Document(str(path))
    print(f"\n==================== {label} ({path.name}) ====================")
    print(f"Paragraphs: {len(doc.paragraphs)} | Tables: {len(doc.tables)}")
    print("--- Key Paragraphs ---")
    for i, p in enumerate(doc.paragraphs):
        if p.text.strip():
            print(f"  P{i:02d}: {p.text.strip()[:120]}")
    print("--- Tables ---")
    for ti, t in enumerate(doc.tables):
        print(f"  T{ti:02d} ({len(t.rows)}x{len(t.columns)}):")
        for ri, row in enumerate(t.rows[:4]):
            print(f"    R{ri}: {[c.text.replace(chr(10), ' | ').strip()[:45] for c in row.cells[:6]]}")
        if len(t.rows) > 4:
            last = [c.text.replace("\n", " | ").strip()[:45] for c in t.rows[-1].cells[:6]]
            print(f"    ... R{len(t.rows)-1}: {last}")


# ---------------------------------------------------------------------------
# 1. Hours Validation Tests (2 credit = 30, 3 credit = 45, mismatch -> error, missing -> proposed)
# ---------------------------------------------------------------------------


def test_hours_validation_rules():
    mods_30 = [
        {"module_no": 1, "title": "Intro", "topics": ["a", "b"], "hours": 4},
        {"module_no": 2, "title": "Core", "topics": ["c", "d", "e"], "hours": 6},
        {"module_no": 3, "title": "Models", "topics": ["f", "g", "h"], "hours": 6},
        {"module_no": 4, "title": "Evaluation", "topics": ["i", "j"], "hours": 4},
        {"module_no": 5, "title": "Advanced", "topics": ["k", "l"], "hours": 5},
        {"module_no": 6, "title": "Applications", "topics": ["m", "n"], "hours": 5},
    ]
    res_2cr = validate_and_propose_module_hours(mods_30, theory_hours_per_week=2)
    print("\n[HOURS TEST 2cr=30]", json.dumps({k: v for k, v in res_2cr.items() if k != "proposed_modules"}, indent=2))
    assert res_2cr["valid"] is True
    assert res_2cr["target_hours"] == 30
    assert res_2cr["current_hours"] == 30

    # 3 credit = 45 hrs -> mismatch on 30 hrs returns error + exact proportional fix summing to 45
    res_3cr_mismatch = validate_and_propose_module_hours(mods_30, theory_hours_per_week=3)
    print("\n[HOURS TEST 3cr mismatch 30 vs 45]", json.dumps({
        "status": res_3cr_mismatch["status"],
        "valid": res_3cr_mismatch["valid"],
        "error": res_3cr_mismatch["error"],
        "proposed_hours": [m["hours"] for m in res_3cr_mismatch["proposed_modules"]],
        "proposed_sum": sum(m["hours"] for m in res_3cr_mismatch["proposed_modules"]),
    }, indent=2))
    assert res_3cr_mismatch["valid"] is False
    assert res_3cr_mismatch["status"] == "mismatch"
    assert res_3cr_mismatch["requires_confirmation"] is True
    assert "45" in (res_3cr_mismatch["error"] or "")
    assert sum(m["hours"] for m in res_3cr_mismatch["proposed_modules"]) == 45

    # Confirming the proportional fix passes 3-credit = 45 validation
    res_3cr_ok = validate_and_propose_module_hours(res_3cr_mismatch["proposed_modules"], theory_hours_per_week=3)
    assert res_3cr_ok["valid"] is True
    assert res_3cr_ok["target_hours"] == 45
    assert res_3cr_ok["current_hours"] == 45

    # Missing hours -> distributed by topic count, marked "proposed - please confirm"
    mods_no_hours = [{**m, "hours": None} for m in mods_30]
    res_missing = validate_and_propose_module_hours(mods_no_hours, theory_hours_per_week=2)
    print("\n[HOURS TEST missing hours]", json.dumps({
        "status": res_missing["status"],
        "requires_confirmation": res_missing["requires_confirmation"],
        "message": res_missing["message"],
        "proposed_hours": [(m["module_no"], m["hours"], m["hours_status"]) for m in res_missing["proposed_modules"]],
    }, indent=2))
    assert res_missing["status"] == "proposed"
    assert res_missing["requires_confirmation"] is True
    assert sum(m["hours"] for m in res_missing["proposed_modules"]) == 30
    assert all("proposed - please confirm" in m["hours_status"] for m in res_missing["proposed_modules"])


# ---------------------------------------------------------------------------
# 2. Import of BOTH reference DOCX files (CG -> 36 LOs + matrix check; BDA)
# ---------------------------------------------------------------------------


def test_import_both_reference_docx_files():
    if not REF_ZIP.is_file():
        pytest.skip("AAP_and_Detailed_Syllabus.zip not present")

    with zipfile.ZipFile(REF_ZIP) as zf:
        cg_bytes = zf.read("R24NEP_PCIT03T_Computer Graphics_ST.docx")
        bda_bytes = zf.read("R23_IT34T_ BDA_Data Analytics_ST.docx")

    cg = import_existing_detailed_syllabus_docx(cg_bytes, filename="R24NEP_PCIT03T_Computer Graphics_ST.docx")
    cg_audit = cg["import_audit"]
    print("\n[IMPORT CG REFERENCE]", json.dumps({
        "header": cg["header"],
        "lo_count": cg_audit["lo_count"],
        "module_count": cg_audit["module_count"],
        "total_module_hours": cg_audit["total_module_hours"],
        "denominator": cg["matrices"]["denominator"],
        "annexure_rows": len(cg["assessment_criteria"]),
        "textbooks": len(cg["textbooks"]),
        "reference_books": len(cg["reference_books"]),
        "online_references": cg["online_references"],
        "recomputed_co_po": cg_audit["recomputed_co_po"],
        "document_co_po": cg_audit["document_co_po"],
        "matrix_diff_count": len(cg_audit["matrix_diffs"]),
        "sample_warnings": cg_audit["warnings"][:6],
    }, indent=2))

    assert cg["header"]["course_code"] == "PCIT03T"
    assert cg["header"]["course_name"] == "Computer Graphics"
    assert cg["header"]["vertical"] == "PC_PCC"
    assert cg["header"]["recommended_semester"] == "5"
    assert cg_audit["lo_count"] == 36
    assert cg["matrices"]["denominator"] == 36
    assert cg_audit["total_module_hours"] == 30
    assert len(cg["course_outcomes"]) == 6
    assert len(cg["assessment_criteria"]) == 6
    # Verify core primary cells derived from CG's T04 PI tags match CG's own T05 cells
    assert cg_audit["recomputed_co_po"]["CO1"]["PO1"] == cg_audit["document_co_po"]["CO1"]["PO1"] == "5/36"
    assert cg_audit["recomputed_co_po"]["CO1"]["PO2"] == cg_audit["document_co_po"]["CO1"]["PO2"] == "1/36"
    assert cg_audit["recomputed_co_po"]["CO2"]["PO5"] == cg_audit["document_co_po"]["CO2"]["PO5"] == "5/36"
    assert cg_audit["recomputed_co_po"]["CO4"]["PO1"] == cg_audit["document_co_po"]["CO4"]["PO1"] == "2/36"
    assert cg_audit["recomputed_co_po"]["CO6"]["PO3"] == cg_audit["document_co_po"]["CO6"]["PO3"] == "4/36"
    # Verify our importer genuinely detects the document's extra un-tagged hand-entered cells as warnings!
    assert len(cg_audit["matrix_diffs"]) > 0
    assert len(cg_audit["warnings"]) > 0

    bda = import_existing_detailed_syllabus_docx(bda_bytes, filename="R23_IT34T_ BDA_Data Analytics_ST.docx")
    bda_audit = bda["import_audit"]
    print("\n[IMPORT BDA REFERENCE]", json.dumps({
        "header": bda["header"],
        "co_count": len(bda["course_outcomes"]),
        "module_count": bda_audit["module_count"],
        "total_module_hours": bda_audit["total_module_hours"],
        "lo_count": bda_audit["lo_count"],
        "textbooks": len(bda["textbooks"]),
        "reference_books": len(bda["reference_books"]),
        "online_references": bda["online_references"],
        "warnings": bda_audit["warnings"],
    }, indent=2))
    assert bda["header"]["course_code"] == "PEIT34T"
    assert bda["header"]["course_name"] == "Big Data Analytics"
    assert bda_audit["total_module_hours"] == 30
    assert len(bda["course_outcomes"]) == 6
    assert any("26" in w for w in bda_audit["warnings"])  # Catches BDA's real 2/26 typo!


# ---------------------------------------------------------------------------
# 3 & 4. End-to-end generation for PCIT15T and PCIT03T + Structure Diff vs CG Reference
# ---------------------------------------------------------------------------


def test_end_to_end_pcit15t_and_pcit03t_and_cg_structure_diff(tmp_path: Path):
    if not INFT_PDF.is_file():
        pytest.skip("INFT Programme Structure PDF not found")
    if not REF_ZIP.is_file():
        pytest.skip("AAP_and_Detailed_Syllabus.zip not found")

    with zipfile.ZipFile(REF_ZIP) as zf:
        cg_ref_bytes = zf.read("R24NEP_PCIT03T_Computer Graphics_ST.docx")
    cg_imported = import_existing_detailed_syllabus_docx(cg_ref_bytes)
    cg_ref_doc = docx.Document(io.BytesIO(cg_ref_bytes))

    # --- A. PCIT03T (Computer Graphics) end-to-end from INFT PDF confirmed structure facts ---
    sf_03 = scan_structure(
        INFT_PDF,
        course_code="PCIT03T",
        prerequisite_codes=["VSEC01T"],
        allow_llm_fallback=False,
    )
    sf_03["confirmed"] = True

    pcit03_content = run_detailed_syllabus_agents(
        confirmed_structure_facts=sf_03,
        modules=cg_imported["modules"],
        program="B.Tech in Information Technology",
        textbooks=cg_imported["textbooks"],
        reference_books=cg_imported["reference_books"],
        online_references=cg_imported["online_references"],
        allow_llm=False,
        allow_network=False,
    )
    out_03 = tmp_path / "PCIT03T_Studio_Detailed_Syllabus.docx"
    build_studio_detailed_syllabus_docx(pcit03_content, out_03)
    _print_docx_summary("GENERATED PCIT03T", out_03)

    # Verify vertical, credits, hours, marks strictly equal confirmed structure facts
    doc_03 = docx.Document(str(out_03))
    all_p_03 = "\n".join(p.text for p in doc_03.paragraphs)
    assert "Course Code: PCIT03T" in all_p_03
    assert "Vertical/ Sub-Vertical: PC_PCC" in all_p_03
    assert "Recommended Semester: 5" in all_p_03
    assert "VSEC01T (Structured Programming, Sem 1)" in all_p_03
    # T00 Course Scheme: PCIT03T (2 theory, 2 cr) + paired lab PCIT03P (2 practical, 1 cr)
    assert doc_03.tables[0].cell(2, 0).text.strip() == "PCIT03T"
    assert doc_03.tables[0].cell(2, 1).text.strip() == "2"
    assert doc_03.tables[0].cell(2, 3).text.strip() == "2"
    assert doc_03.tables[0].cell(3, 0).text.strip() == "PCIT03P"
    assert doc_03.tables[0].cell(3, 2).text.strip() == "2"
    assert doc_03.tables[0].cell(3, 4).text.strip() == "1"
    # T01 Assessment Guidelines: Theory 15/20/40/75, Practical 25/--/25/50
    assert [doc_03.tables[1].cell(1, ci).text.strip() for ci in range(5)] == ["Theory", "15", "20", "40", "75"]
    assert [doc_03.tables[1].cell(2, ci).text.strip() for ci in range(5)] == ["Practical", "25", "--", "25", "50"]
    # T03 Detailed Syllabus table has Self-Learning Topics and Total = 30
    assert "Self-Learning Topics:" in doc_03.tables[3].cell(1, 2).text
    assert doc_03.tables[3].cell(len(doc_03.tables[3].rows) - 1, 3).text.strip() == "30"
    # Verify real clickable Word hyperlinks exist in Online Reference Material
    hyperlinks_03 = doc_03.element.findall(".//" + qn("w:hyperlink"))
    assert len(hyperlinks_03) == len(cg_imported["online_references"])
    # Verify 36 LOs and 3 PSO columns
    assert len(pcit03_content["learning_outcomes"]) == 36
    assert pcit03_content["matrices"]["denominator"] == 36
    assert len(doc_03.tables[7].columns) == 4  # CO + PSO 1..3 (T04 Practicals added after T03)

    # Section-by-section structure diff against CG Reference
    ref_headings = _extract_docx_section_headings(cg_ref_doc)
    gen_headings = _extract_docx_section_headings(doc_03)
    print("\n[SECTION-BY-SECTION DIFF: GENERATED PCIT03T vs CG REFERENCE]")
    print(f"  CG Reference ({len(ref_headings)} headings, {len(cg_ref_doc.tables)} tables): {ref_headings}")
    print(f"  Generated    ({len(gen_headings)} headings, {len(doc_03.tables)} tables): {gen_headings}")
    assert "suggested list of practicals" in gen_headings
    assert [h for h in gen_headings if h != "suggested list of practicals"] == ref_headings, f"Heading mismatch:\nREF={ref_headings}\nGEN={gen_headings}"
    assert len(doc_03.tables) == 9 and len(cg_ref_doc.tables) == 8

    # --- B. PCIT15T (Machine Learning) end-to-end from INFT PDF confirmed structure facts ---
    sf_15 = scan_structure(
        INFT_PDF,
        course_code="PCIT15T",
        prerequisite_codes=["VSEC01T", "PCIT01T"],
        prerequisite_for_codes=["PEIT21T"],
        allow_llm_fallback=False,
    )
    sf_15["confirmed"] = True

    ml_modules = [
        {"module_no": 1, "title": "Introduction to Machine Learning", "content": "Supervised, Unsupervised, Reinforcement Learning, Bias-Variance Tradeoff, Feature Scaling", "topics": ["Supervised Learning", "Unsupervised Learning", "Bias-Variance Tradeoff", "Feature Scaling"], "hours": 4, "self_learning_topics": "History of ML benchmarks"},
        {"module_no": 2, "title": "Regression Models", "content": "Linear Regression, Gradient Descent, Ridge and Lasso Regularization, Logistic Regression", "topics": ["Linear Regression", "Gradient Descent", "Ridge and Lasso Regularization", "Logistic Regression"], "hours": 6, "self_learning_topics": "ElasticNet regularization"},
        {"module_no": 3, "title": "Classification Algorithms", "content": "Decision Trees, Entropy and Gini Index, Naive Bayes, Support Vector Machines, Kernel Trick", "topics": ["Decision Trees", "Naive Bayes", "Support Vector Machines", "Kernel Trick"], "hours": 6, "self_learning_topics": "k-NN distance metrics"},
        {"module_no": 4, "title": "Ensemble Learning", "content": "Bagging, Random Forest, Boosting, AdaBoost, Gradient Boosting, XGBoost", "topics": ["Bagging", "Random Forest", "AdaBoost", "Gradient Boosting"], "hours": 5, "self_learning_topics": "Stacking ensembles"},
        {"module_no": 5, "title": "Unsupervised Learning & Dimensionality Reduction", "content": "K-Means Clustering, Hierarchical Clustering, DBSCAN, PCA, SVD", "topics": ["K-Means Clustering", "Hierarchical Clustering", "DBSCAN", "PCA"], "hours": 5, "self_learning_topics": "t-SNE visualization"},
        {"module_no": 6, "title": "Neural Networks & Model Evaluation", "content": "Perceptron, Backpropagation, Cross-Validation, ROC-AUC, Precision-Recall Metrics", "topics": ["Perceptron", "Backpropagation", "Cross-Validation", "ROC-AUC"], "hours": 4, "self_learning_topics": "Hyperparameter tuning with Optuna"},
    ]
    hv_15 = validate_and_propose_module_hours(ml_modules, sf_15["course"]["theory_hours"])
    assert hv_15["valid"] is True and hv_15["target_hours"] == 30

    pcit15_content = run_detailed_syllabus_agents(
        confirmed_structure_facts=sf_15,
        modules=ml_modules,
        program="B.Tech in Information Technology",
        textbooks=["Tom M. Mitchell, Machine Learning, McGraw-Hill, 1997."],
        reference_books=["Christopher M. Bishop, Pattern Recognition and Machine Learning, Springer, 2006."],
        online_references=[{"title": "Scikit-Learn User Guide", "url": "https://scikit-learn.org/stable/user_guide.html"}],
        practicals=[
            {"sr_no": 1, "title": "Implement Linear and Logistic Regression using scikit-learn"},
            {"sr_no": 2, "title": "Build Decision Tree and Random Forest classifiers with cross-validation"},
        ],
        allow_llm=False,
        allow_network=False,
    )
    out_15 = tmp_path / "PCIT15T_Studio_Detailed_Syllabus.docx"
    build_studio_detailed_syllabus_docx(pcit15_content, out_15)
    _print_docx_summary("GENERATED PCIT15T", out_15)

    doc_15 = docx.Document(str(out_15))
    all_p_15 = "\n".join(p.text for p in doc_15.paragraphs)
    assert "Course Name: Machine Learning" in all_p_15
    assert "Course Code: PCIT15T" in all_p_15
    assert "Vertical/ Sub-Vertical: PC_PCC" in all_p_15
    assert "Recommended Semester: 5" in all_p_15
    assert "VSEC01T (Structured Programming, Sem 1)" in all_p_15
    assert "PEIT21T (Artificial Intelligence, Sem 5)" in all_p_15
    assert [doc_15.tables[1].cell(1, ci).text.strip() for ci in range(5)] == ["Theory", "15", "20", "40", "75"]
    assert [doc_15.tables[1].cell(2, ci).text.strip() for ci in range(5)] == ["Practical", "25", "--", "25", "50"]
    assert len(pcit15_content["learning_outcomes"]) == 36
    assert pcit15_content["matrices"]["denominator"] == 36
    assert len(doc_15.element.findall(".//" + qn("w:hyperlink"))) == 1


# ---------------------------------------------------------------------------
# 5. Versioned Storage Freeze-on-Approve + HTTP Validation Gates
# ---------------------------------------------------------------------------


def test_freeze_on_approve_and_http_gates():
    import fastapi
    from fastapi.testclient import TestClient
    from app.api.routes import detailed_syllabus as ds_routes
    from app.core.dependencies import get_current_user
    from app.models.detailed_syllabus import DetailedSyllabus

    app = fastapi.FastAPI()
    app.include_router(ds_routes.router, prefix="/api")
    uid = uuid.uuid4()
    app.dependency_overrides[get_current_user] = lambda: type(
        "U", (), {"id": uid, "email": "fac@vit.edu.in", "full_name": "Prof Test"}
    )()

    # In-memory fake DB session to verify freeze-on-approve versioning cleanly without PostgreSQL
    store: dict[uuid.UUID, DetailedSyllabus] = {}

    class _FakeQ:
        def __init__(self, rows):
            self._rows = rows

        def filter(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

        def all(self):
            return sorted(self._rows, key=lambda r: r.version, reverse=True)

        def first(self):
            all_r = self.all()
            return all_r[0] if all_r else None

    class _FakeDB:
        def get(self, model, pk):
            return store.get(pk)

        def query(self, model):
            return _FakeQ(list(store.values()))

        def add(self, obj):
            if not obj.id:
                obj.id = uuid.uuid4()
            store[obj.id] = obj

        def flush(self):
            pass

        def commit(self):
            pass

        def refresh(self, obj):
            pass

    app.dependency_overrides[ds_routes.get_db] = lambda: _FakeDB()
    client = TestClient(app)

    # 1. Generate job blocked if structure facts are NOT confirmed
    r_block_sf = client.post(
        "/api/detailed-syllabus/generate-job",
        json={
            "confirmed_structure_facts": {"confirmed": False, "course": {"code": "PCIT15T", "theory_hours": 2}},
            "modules": [{"module_no": 1, "title": "M1", "content": "A", "topics": ["A"], "hours": 30}],
        },
    )
    assert r_block_sf.status_code == 400
    assert "confirmed" in r_block_sf.text.lower()

    # 2. Generate job blocked if module hours mismatch theory_hours * 15
    r_block_hrs = client.post(
        "/api/detailed-syllabus/generate-job",
        json={
            "confirmed_structure_facts": {"confirmed": True, "course": {"code": "PCIT15T", "theory_hours": 2}},
            "modules": [{"module_no": 1, "title": "M1", "content": "A", "topics": ["A"], "hours": 20}],
        },
    )
    assert r_block_hrs.status_code == 400
    assert "30" in r_block_hrs.text

    # 3. Approve freezes v1; editing v1 creates Draft v2 without mutating v1
    v1_id = uuid.uuid4()
    store[v1_id] = DetailedSyllabus(
        id=v1_id,
        user_id=uid,
        title="PCIT15T — Machine Learning",
        course_code="PCIT15T",
        version=1,
        status="Draft",
        source_type="generated",
        content={"preamble": "Original v1 preamble", "section_approvals": {}},
    )

    r_appr = client.post(f"/api/detailed-syllabus/{v1_id}/approve")
    assert r_appr.status_code == 200
    assert r_appr.json()["status"] == "Approved"
    assert r_appr.json()["version"] == 1

    r_edit = client.put(
        f"/api/detailed-syllabus/{v1_id}/sections/preamble",
        json={"value": "Edited preamble for v2"},
    )
    assert r_edit.status_code == 200
    body = r_edit.json()
    assert body["forked_new_version"] is True
    assert body["version"] == 2
    assert body["status"] == "Draft"
    assert body["parent_version_id"] == str(v1_id)
    assert body["content"]["preamble"] == "Edited preamble for v2"
    # Verify v1 remained completely frozen and untouched!
    assert store[v1_id].status == "Approved"
    assert store[v1_id].content["preamble"] == "Original v1 preamble"
