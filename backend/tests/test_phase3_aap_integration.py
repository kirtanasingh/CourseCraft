"""
Phase 3 Integration Tests: AAP, Handbook, and Audit consuming confirmed Programme
Structure facts and Approved Detailed Syllabus.

Verifies and prints real evidence for:
1. Matrix parity AAP vs Detailed Syllabus (exact cell-for-cell match on PCIT15T & PCIT03T).
2. Hours totals: total lecture hours == Detailed Syllabus module hours total == L * 15
   (15 weekly rows, 2 -> 30 hrs, 3 -> 45 hrs), paired lab rows (PCIT15P / PCIT03P), tutorial hours.
3. No `credits` input field in AAP form or CourseCreateRequest payload; backend gate blocks
   unconfirmed structure facts or unapproved Detailed Syllabus.
4. End-to-end AAP, Detailed Syllabus, Handbook, and Audit generation for PCIT15T and PCIT03T
   (including FE/SE/TE/BE header, 2.b/2.c resolved & unresolved "Faculty to confirm title/semester",
   verbatim Annexure, and topic-to-module/CO mapping).
5. Leak scanner across all generated DOCX files (zero sample/ML leaks in PCIT03T).
6. NA count and "Faculty to enter" count per section printed for both PCIT15T and PCIT03T AAPs.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import uuid
import zipfile
from pathlib import Path

import docx
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.aap_deterministic_hydrator import (
    build_weekly_lecture_and_lab_plan,
    hydrate_aap_context_deterministically,
    map_item_to_module_and_co,
    semester_to_engineering_year,
)
from app.services.detailed_syllabus_agents import run_detailed_syllabus_agents
from app.services.detailed_syllabus_parser import import_existing_detailed_syllabus_docx
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.audit_generator import fill_audit_template
from app.services.generators.detailed_syllabus_studio_docx import build_studio_detailed_syllabus_docx
from app.services.generators.handbook_generator import fill_handbook_template
from app.services.programme_structure_scanner import scan_structure

INFT_PDF = Path(
    os.getenv(
        "INFT_STRUCTURE_PDF",
        r"C:\Users\Kirtana Singh\Downloads\courseinput\INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf",
    )
)
REF_ZIP = REPO_ROOT / "AAP_and_Detailed_Syllabus.zip"

TEMPLATE_LEAK_STRINGS = [
    "Dr. Santosh Tamboli",
    "Prof. Neha Kudu",
    "Santosh Tamboli",
    "Neha Kudu",
    "Text, Web & Social Media Analytics",
    "Text, Web and Social Media Analytics",
    "IT41T",
    "IT41P",
    "Probabilistic Graphical Models",
    "Engineering Chemistry Laboratory",
    "Markov random fields",
    "Factor graphs",
]


def _extract_doc_all_text(path: Path) -> str:
    doc = docx.Document(str(path))
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for r in t.rows:
            for c in r.cells:
                parts.append(c.text)
    return "\n".join(parts)


def _extract_matrix_cells(table: docx.table.Table, start_row: int, cols: int) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for ri in range(start_row, len(table.rows)):
        co = table.rows[ri].cells[0].text.strip().replace(" ", "").upper()
        if not co.startswith("CO"):
            continue
        out[co] = [table.rows[ri].cells[ci].text.strip() for ci in range(1, cols)]
    return out


def _audit_na_and_faculty_placeholders(aap_path: Path) -> dict[str, dict[str, int]]:
    """Count exact standalone 'NA' and 'Faculty to enter' / 'Faculty to confirm' occurrences per AAP table group."""
    doc = docx.Document(str(aap_path))
    section_tables = {
        "Header / Title (T0)": [0],
        "1.a-1.e Objectives, COs, CO-LO, CO-PO, CO-PSO (T3,5,7,9,11)": [3, 5, 7, 9, 11],
        "1.f-1.h Scheme, Exam, Faculty, Office Hours (T14-22)": [14, 15, 16, 17, 18, 20, 22],
        "2.a-2.d Syllabus, Prereqs, Future, Scenarios (T24,26,28,30)": [24, 26, 28, 30],
        "4.a-4.i Resources, Books, Papers, MOOCs (T36-52)": [36, 38, 40, 42, 44, 46, 48, 50, 52],
        "5 Lesson Plan (T68,69)": [68, 69],
        "6-10 Rubrics, ISE, Activities (T71-82)": [71, 72, 73, 78, 82],
        "Annexure (T88)": [88],
    }
    report: dict[str, dict[str, int]] = {}
    for sec_name, idxs in section_tables.items():
        na_cnt = 0
        fte_cnt = 0
        ftc_cnt = 0
        for ti in idxs:
            if ti >= len(doc.tables):
                continue
            for r in doc.tables[ti].rows:
                for c in r.cells:
                    txt = c.text.strip()
                    if re.fullmatch(r"N/?A", txt, re.IGNORECASE):
                        na_cnt += 1
                    fte_cnt += len(re.findall(r"Faculty to enter", txt, re.IGNORECASE))
                    ftc_cnt += len(re.findall(r"Faculty to confirm", txt, re.IGNORECASE))
        report[sec_name] = {
            "NA": na_cnt,
            "Faculty_to_enter": fte_cnt,
            "Faculty_to_confirm": ftc_cnt,
        }
    return report


def _build_pcit15t_approved_ds_and_facts():
    sf = scan_structure(
        INFT_PDF,
        course_code="PCIT15T",
        prerequisite_codes=["VSEC01T", "PCIT01T", "ZZZ99T"],
        prerequisite_for_codes=["PEIT21T"],
        allow_llm_fallback=False,
    )
    sf["confirmed"] = True
    modules = [
        {"module_no": 1, "title": "Introduction to Machine Learning", "content": "Supervised Learning, Unsupervised Learning, Bias-Variance Tradeoff, Feature Scaling", "topics": ["Supervised Learning", "Unsupervised Learning", "Bias-Variance Tradeoff", "Feature Scaling"], "hours": 4, "self_learning_topics": "Benchmark datasets"},
        {"module_no": 2, "title": "Regression Models", "content": "Linear Regression, Gradient Descent, Ridge and Lasso Regularization, Logistic Regression", "topics": ["Linear Regression", "Gradient Descent", "Ridge Regularization", "Logistic Regression"], "hours": 6, "self_learning_topics": "ElasticNet"},
        {"module_no": 3, "title": "Classification Algorithms", "content": "Decision Trees, Entropy, Naive Bayes, Support Vector Machines, Kernel Trick", "topics": ["Decision Trees", "Naive Bayes", "Support Vector Machines", "Kernel Trick"], "hours": 6, "self_learning_topics": "k-NN distance metrics"},
        {"module_no": 4, "title": "Ensemble Learning", "content": "Bagging, Random Forest, Boosting, AdaBoost, Gradient Boosting, XGBoost", "topics": ["Bagging", "Random Forest", "AdaBoost", "Gradient Boosting"], "hours": 5, "self_learning_topics": "Stacking"},
        {"module_no": 5, "title": "Unsupervised Learning", "content": "K-Means Clustering, Hierarchical Clustering, DBSCAN, PCA, SVD", "topics": ["K-Means Clustering", "Hierarchical Clustering", "DBSCAN", "PCA"], "hours": 5, "self_learning_topics": "t-SNE"},
        {"module_no": 6, "title": "Neural Networks & Evaluation", "content": "Perceptron, Backpropagation, Cross-Validation, ROC-AUC, Precision-Recall", "topics": ["Perceptron", "Backpropagation", "Cross-Validation", "ROC-AUC"], "hours": 4, "self_learning_topics": "Optuna tuning"},
    ]
    ds_content = run_detailed_syllabus_agents(
        confirmed_structure_facts=sf,
        modules=modules,
        program="B.Tech in Information Technology",
        textbooks=["Tom M. Mitchell, Machine Learning, McGraw-Hill, 1997."],
        reference_books=["Christopher M. Bishop, Pattern Recognition and Machine Learning, Springer, 2006."],
        online_references=[{"title": "Scikit-Learn Guide", "url": "https://scikit-learn.org/stable/user_guide.html"}],
        practicals=[
            {"sr_no": 1, "title": "Implement Linear Regression and Gradient Descent"},
            {"sr_no": 2, "title": "Build Decision Trees and Support Vector Machines classifier"},
            {"sr_no": 3, "title": "Evaluate K-Means Clustering and PCA dimensionality reduction"},
        ],
        allow_llm=False,
        allow_network=False,
    )
    return sf, ds_content


def _build_pcit03t_approved_ds_and_facts():
    with zipfile.ZipFile(REF_ZIP) as zf:
        cg_imp = import_existing_detailed_syllabus_docx(zf.read("R24NEP_PCIT03T_Computer Graphics_ST.docx"))
    sf = scan_structure(
        INFT_PDF,
        course_code="PCIT03T",
        prerequisite_codes=["VSEC01T"],
        prerequisite_for_codes=["IT68T"],  # intentionally unresolved in INFT PDF -> Faculty to confirm title/semester
        allow_llm_fallback=False,
    )
    sf["confirmed"] = True
    ds_content = run_detailed_syllabus_agents(
        confirmed_structure_facts=sf,
        modules=cg_imp["modules"],
        program="B.Tech in Information Technology",
        textbooks=cg_imp["textbooks"],
        reference_books=cg_imp["reference_books"],
        online_references=cg_imp["online_references"],
        practicals=[
            {"sr_no": 1, "title": "Implement DDA and Bresenham line drawing algorithms"},
            {"sr_no": 2, "title": "Apply 2D Translation, Scaling, and Rotation transformations"},
            {"sr_no": 3, "title": "Construct Bezier Curve and B-Spline Curve models"},
        ],
        allow_llm=False,
        allow_network=False,
    )
    return sf, ds_content


# ---------------------------------------------------------------------------
# 1. Engineering Year, Hours Totals (2->30, 3->45), Tutorial & Topic Mapping
# ---------------------------------------------------------------------------


def test_engineering_year_and_weekly_hours_and_topic_mapping():
    assert semester_to_engineering_year(1) == "FE"
    assert semester_to_engineering_year(2) == "FE"
    assert semester_to_engineering_year(3) == "SE"
    assert semester_to_engineering_year(4) == "SE"
    assert semester_to_engineering_year(5) == "TE"
    assert semester_to_engineering_year(6) == "TE"
    assert semester_to_engineering_year(7) == "BE"
    assert semester_to_engineering_year(8) == "BE"

    # 3-credit (3 theory hrs/wk) -> 15 weekly rows * 3 hrs = 45 hrs == DS total
    sf_3cr = {
        "confirmed": True,
        "course": {"code": "CS301T", "title": "Algorithms", "theory_hours": 3, "practical_hours": 0, "tutorial_hours": 1, "credits": 4, "preferred_semester": 5},
        "paired_lab_course": None,
        "assessment": {"theory": {"isa": 20, "mse": 30, "ese": 50, "total": 100}, "practical": None},
    }
    ds_45 = {
        "modules": [
            {"module_no": 1, "title": "Asymptotics", "topics": ["Big-O", "Recurrences"], "hours": 7, "mapped_cos": ["CO1"]},
            {"module_no": 2, "title": "Divide and Conquer", "topics": ["Merge Sort", "Quick Sort"], "hours": 8, "mapped_cos": ["CO2"]},
            {"module_no": 3, "title": "Greedy", "topics": ["Huffman", "MST"], "hours": 8, "mapped_cos": ["CO3"]},
            {"module_no": 4, "title": "Dynamic Programming", "topics": ["Knapsack", "LCS"], "hours": 8, "mapped_cos": ["CO4"]},
            {"module_no": 5, "title": "Graph Algorithms", "topics": ["Dijkstra", "Bellman-Ford"], "hours": 7, "mapped_cos": ["CO5"]},
            {"module_no": 6, "title": "NP Completeness", "topics": ["SAT", "Reductions"], "hours": 7, "mapped_cos": ["CO6"]},
        ],
        "course_outcomes": [{"co_id": f"CO{i}", "statement": f"Apply module {i}", "blooms_level": "Applying"} for i in range(1, 7)],
        "module_co_map": {str(i): [f"CO{i}"] for i in range(1, 7)},
    }
    wp_45 = build_weekly_lecture_and_lab_plan(sf_3cr, ds_45)
    print("\n[3-CREDIT WEEKLY HOURS CHECK]", {
        "weekly_rows": len(wp_45["weekly_lectures"]),
        "hours_per_week": wp_45["theory_hours_per_week"],
        "total_lecture_hours": wp_45["total_lecture_hours"],
        "ds_module_hours_total": sum(m["hours"] for m in ds_45["modules"]),
        "tutorial_hours_per_week": wp_45["tutorial_hours_per_week"],
        "total_tutorial_hours": wp_45["total_tutorial_hours"],
    })
    assert len(wp_45["weekly_lectures"]) == 15
    assert wp_45["total_lecture_hours"] == sum(m["hours"] for m in ds_45["modules"]) == 3 * 15 == 45
    assert wp_45["total_tutorial_hours"] == 15

    # Topic-based mapping (never row index!): Dijkstra maps to Module 5 / CO5 even as row 0
    m_no, co_id = map_item_to_module_and_co("Implement Dijkstra shortest path algorithm", ds_45["modules"], ds_45["module_co_map"])
    assert (m_no, co_id) == (5, "CO5")


# ---------------------------------------------------------------------------
# 2. No credit field in AAP form/payload + Backend HTTP Gate Enforcement
# ---------------------------------------------------------------------------


def test_no_credit_field_in_aap_form_and_backend_gate():
    # Verify UploadScreen.tsx has NO credits input field and CourseCreateRequest has NO credits key
    upload_src = (REPO_ROOT / "frontend" / "src" / "app" / "screens" / "UploadScreen.tsx").read_text(encoding="utf-8")
    api_src = (REPO_ROOT / "frontend" / "src" / "app" / "lib" / "api.ts").read_text(encoding="utf-8")

    assert 'id="credits"' not in upload_src
    assert "setCredits" not in upload_src
    assert "VITE_ENABLE_LEGACY_AAP_UPLOAD" in upload_src

    m_ccr = re.search(r"export type CourseCreateRequest = \{(.+?)\};", api_src, re.S)
    assert m_ccr is not None
    assert "credits" not in m_ccr.group(1)
    print("\n[NO CREDIT FIELD CHECK] Passed: UploadScreen.tsx & CourseCreateRequest contain zero credit input fields.")

    # Verify backend POST /api/generate/{course_id} blocks unconfirmed facts or unapproved Detailed Syllabus
    import fastapi
    from fastapi.testclient import TestClient
    from app.api.routes import generate as gen_routes
    from app.core.dependencies import get_current_user
    from app.models.course import Course
    from app.models.detailed_syllabus import DetailedSyllabus

    app = fastapi.FastAPI()
    app.include_router(gen_routes.router, prefix="/api")
    uid = uuid.uuid4()
    app.dependency_overrides[get_current_user] = lambda: type("U", (), {"id": uid, "email": "f@vit.edu.in"})()

    cid_no_sf = uuid.uuid4()
    cid_draft_ds = uuid.uuid4()
    ds_draft_id = uuid.uuid4()

    fake_courses = {
        cid_no_sf: Course(id=cid_no_sf, user_id=uid, course_name="ML", course_code="PCIT15T", context_snapshot={}),
        cid_draft_ds: Course(
            id=cid_draft_ds,
            user_id=uid,
            course_name="ML",
            course_code="PCIT15T",
            context_snapshot={
                "confirmed_structure_facts": {"confirmed": True, "course": {"code": "PCIT15T"}},
                "approved_detailed_syllabus_id": str(ds_draft_id),
            },
        ),
    }
    fake_ds = {
        ds_draft_id: DetailedSyllabus(id=ds_draft_id, user_id=uid, title="ML", status="Draft", version=1, content={}),
    }

    class _FakeQ:
        def filter(self, *a, **k): return self
        def order_by(self, *a, **k): return self
        def first(self): return None

    class _FakeDB:
        def get(self, model, pk):
            if model is Course: return fake_courses.get(pk)
            if model is DetailedSyllabus: return fake_ds.get(pk)
            return None
        def query(self, model): return _FakeQ()

    app.dependency_overrides[gen_routes.get_db] = lambda: _FakeDB()
    client = TestClient(app)

    r1 = client.post(f"/api/generate/{cid_no_sf}")
    assert r1.status_code == 400
    assert "confirmed" in r1.json()["detail"].lower()

    r2 = client.post(f"/api/generate/{cid_draft_ds}")
    assert r2.status_code == 400
    assert "approved detailed syllabus" in r2.json()["detail"].lower()
    print("[BACKEND GATE CHECK] Passed: unconfirmed facts -> 400; Draft Detailed Syllabus -> 400.")


# ---------------------------------------------------------------------------
# 3. End-to-End PCIT15T & PCIT03T: AAP + DS + Handbook + Audit, Parity, Leaks, NA/FTE counts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("course_tag", ["PCIT15T", "PCIT03T"])
def test_end_to_end_aap_ds_handbook_audit_parity_and_leaks(course_tag: str, tmp_path: Path):
    if not INFT_PDF.is_file() or not REF_ZIP.is_file():
        pytest.skip("INFT PDF or Reference ZIP missing")

    if course_tag == "PCIT15T":
        sf, ds_content = _build_pcit15t_approved_ds_and_facts()
    else:
        sf, ds_content = _build_pcit03t_approved_ds_and_facts()

    faculty_details = {
        "faculty_names": "Prof. K. Sharma",
        "divisions": ["A", "B"],
        "batches": ["A1", "A2", "B1", "B2"],
        "office_hours": [{"division": "A", "day": "Friday", "time": "4:00-5:00 PM", "venue": "Room M-302"}],
        "semester_start_date": "2026-07-15",
        "semester_end_date": "2026-11-10",
        "cluster_mentor": "Dr. R. Deshmukh",
        "past_results": {"previous_year": "2025-26", "pass_percentage": "95.2%", "remarks": "Strong lab performance"},
    }

    ctx = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=ds_content,
        faculty_details=faculty_details,
        program="B.Tech in Information Technology",
        academic_year="2026-27",
    )

    # Generate all 4 DOCX files from the single hydrated context
    ds_path = tmp_path / f"{course_tag}_Detailed_Syllabus.docx"
    aap_path = tmp_path / f"{course_tag}_AAP.docx"
    hb_path = tmp_path / f"{course_tag}_Handbook.docx"
    aud_path = tmp_path / f"{course_tag}_Audit.docx"

    build_studio_detailed_syllabus_docx(ds_content, ds_path)
    fill_aap_template(ctx, aap_path)
    fill_handbook_template(ctx, hb_path)
    fill_audit_template(ctx, aud_path)

    # 1. Exact CO-PO & CO-PSO Matrix Parity: AAP vs Detailed Syllabus
    aap_doc = docx.Document(str(aap_path))
    ds_doc = docx.Document(str(ds_path))

    # Locate CO-PO and CO-PSO tables in Studio DS DOCX (handles optional Practicals table shift)
    ds_copo_tbl = next(t for t in ds_doc.tables if len(t.columns) == 13 and "PO 1" in t.rows[0].cells[1].text)
    ds_copso_tbl = next(t for t in ds_doc.tables if len(t.columns) == 4 and "PSO 1" in t.rows[0].cells[1].text)

    aap_copo = _extract_matrix_cells(aap_doc.tables[9], start_row=2, cols=13)
    ds_copo = _extract_matrix_cells(ds_copo_tbl, start_row=2, cols=13)
    aap_copso = _extract_matrix_cells(aap_doc.tables[11], start_row=1, cols=4)
    ds_copso = _extract_matrix_cells(ds_copso_tbl, start_row=1, cols=4)

    assert aap_copo == ds_copo, f"CO-PO mismatch for {course_tag}!\nAAP={aap_copo}\nDS={ds_copo}"
    assert aap_copso == ds_copso, f"CO-PSO mismatch for {course_tag}!\nAAP={aap_copso}\nDS={ds_copso}"

    # 2. Verify hours totals: weekly lecture rows = 15, total lecture hours = DS total = L * 15 = 30
    wp = ctx["weekly_plan"]
    assert len(wp["weekly_lectures"]) == 15
    assert wp["total_lecture_hours"] == ctx["total_hours"] == sf["course"]["theory_hours"] * 15 == 30
    assert len(wp["weekly_labs"]) >= 3

    # 3. Verify AAP Header (TE for Sem 5), Scheme (PCIT15P / PCIT03P, never TP!), Marks (15/20/40/75 & 25/-/25/50)
    title_txt = aap_doc.tables[0].rows[0].cells[1].text
    assert "TE Sem. V" in title_txt
    assert course_tag in title_txt
    assert "Prof. K. Sharma" in title_txt
    assert "Dr. R. Deshmukh" in title_txt

    expected_lab_code = sf["paired_lab_course"]["code"]
    assert aap_doc.tables[14].rows[2].cells[0].text.strip() == course_tag
    assert aap_doc.tables[14].rows[3].cells[0].text.strip() == expected_lab_code
    assert f"{course_tag}P" not in aap_doc.tables[14].rows[3].cells[0].text  # NEVER PCIT15TP / PCIT03TP!
    assert aap_doc.tables[15].rows[3].cells[2].text.strip() == "15"
    assert aap_doc.tables[15].rows[3].cells[3].text.strip() == "20"
    assert aap_doc.tables[15].rows[3].cells[4].text.strip() == "40"
    assert aap_doc.tables[15].rows[3].cells[5].text.strip() == "75"
    assert aap_doc.tables[15].rows[4].cells[6].text.strip() == "25"
    assert aap_doc.tables[15].rows[4].cells[8].text.strip() == "25"
    assert aap_doc.tables[15].rows[4].cells[9].text.strip() == "50"

    # 4. Verify 2.b Prerequisites / 2.c Future Courses ("--" for unresolved fields, never "Faculty to")
    t26_txt = "\n".join(c.text for r in aap_doc.tables[26].rows for c in r.cells)
    t28_txt = "\n".join(c.text for r in aap_doc.tables[28].rows for c in r.cells)
    assert "VSEC01T" in t26_txt and "Structured Programming" in t26_txt
    assert "faculty to" not in t26_txt.lower()
    assert "faculty to" not in t28_txt.lower()
    if course_tag == "PCIT15T":
        assert "ZZZ99T" in t26_txt and "--" in t26_txt  # unresolved code shows '--'
        assert "PEIT21T" in t28_txt and "Artificial Intelligence" in t28_txt
    else:
        assert "IT68T" in t28_txt and "--" in t28_txt  # unresolved code shows '--'

    # 5. Leak scanner across ALL 4 generated documents
    leaks_found: list[str] = []
    for lbl, p in [("AAP", aap_path), ("DS", ds_path), ("Handbook", hb_path), ("Audit", aud_path)]:
        full_txt = _extract_doc_all_text(p)
        for bad in TEMPLATE_LEAK_STRINGS:
            if bad.lower() in full_txt.lower():
                leaks_found.append(f"{lbl}: {bad}")
        if course_tag == "PCIT03T":
            for ml_tok in ("Machine Learning", "ML005", "Random Forest", "Backpropagation"):
                if ml_tok.lower() in full_txt.lower():
                    leaks_found.append(f"{lbl} ML-leak: {ml_tok}")
    assert leaks_found == [], f"Template/ML leaks found for {course_tag}: {leaks_found}"

    # 6. Print NA count and "Faculty to enter" count per section
    na_report = _audit_na_and_faculty_placeholders(aap_path)
    print(f"\n================ PHASE 3 VERIFICATION: {course_tag} ================")
    print(f"Matrix Parity (AAP == Detailed Syllabus): CO-PO=EXACT ({len(aap_copo)} COs), CO-PSO=EXACT ({len(aap_copso)} COs)")
    print(f"Weekly Hours: 15 lecture rows × {wp['theory_hours_per_week']} hrs = {wp['total_lecture_hours']} hrs == DS total {ctx['total_hours']} hrs | Labs={len(wp['weekly_labs'])} ({expected_lab_code})")
    print(f"Leak Scanner (AAP, DS, Handbook, Audit): 0 leaks")
    print("NA & 'Faculty to enter' counts per AAP section:")
    for sec, counts in na_report.items():
        print(f"  {sec:60s} | NA={counts['NA']:2d} | Faculty_to_enter={counts['Faculty_to_enter']:2d} | Faculty_to_confirm={counts['Faculty_to_confirm']:2d}")
