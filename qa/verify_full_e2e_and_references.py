"""
Full End-to-End Verification & VIT Reference Comparison Script.

Runs against the REAL INFT NEP R-2023 Programme Structure PDF (no mocks) for:
  - PCIT15T (Machine Learning)
  - PCIT03T (Computer Graphics)

Pipeline:
  upload/scan real INFT PDF -> confirm facts -> generate Detailed Syllabus (Studio)
  -> approve -> hydrate AAP context -> generate AAP, Handbook, Audit

Compares PCIT03T section-by-section against official VIT references:
  - R24NEP_PCIT03T_Computer Graphics_ST.docx
  - CG AAP odd 26-27_Final.docx

Saves all generated DOCX files to qa/e2e_outputs/ for Word COM -> PDF -> PNG rendering.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import docx

os.environ["TESTING"] = "1"

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.aap_deterministic_hydrator import hydrate_aap_context_deterministically
from app.services.detailed_syllabus_agents import run_detailed_syllabus_agents
from app.services.detailed_syllabus_parser import import_existing_detailed_syllabus_docx
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.audit_generator import fill_audit_template
from app.services.generators.detailed_syllabus_studio_docx import build_studio_detailed_syllabus_docx
from app.services.generators.handbook_generator import fill_handbook_template
from app.services.programme_structure_scanner import scan_structure

INFT_PDF = Path(r"C:\Users\Kirtana Singh\Downloads\courseinput\INFT_NEP_R2023_Programme-Structure_1-June-2026.pdf")
REF_ZIP = REPO_ROOT / "AAP_and_Detailed_Syllabus.zip"
OUT_DIR = REPO_ROOT / "qa" / "e2e_outputs"
REF_DIR = OUT_DIR / "references"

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

ML_CROSS_COURSE_LEAK_STRINGS = [
    "Machine Learning",
    "Naive Bayes",
    "Random Forest",
    "Decision Tree",
    "Support Vector Machine",
    "K-Means",
    "Gradient Descent",
]


def _extract_references() -> Tuple[Path, Path]:
    REF_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(REF_ZIP, "r") as zf:
        for name in ("R24NEP_PCIT03T_Computer Graphics_ST.docx", "CG AAP odd 26-27_Final.docx"):
            target = REF_DIR / name
            target.write_bytes(zf.read(name))
    return (
        REF_DIR / "R24NEP_PCIT03T_Computer Graphics_ST.docx",
        REF_DIR / "CG AAP odd 26-27_Final.docx",
    )


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _extract_all_text(path: Path) -> str:
    doc = docx.Document(str(path))
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for r in t.rows:
            for c in r.cells:
                parts.append(c.text)
    for sec in doc.sections:
        for hf in (sec.header, sec.footer):
            if hf:
                for p in hf.paragraphs:
                    parts.append(p.text)
                for t in hf.tables:
                    for r in t.rows:
                        for c in r.cells:
                            parts.append(c.text)
    return "\n".join(parts)


def _scan_leaks(path: Path, is_ml_course: bool) -> List[str]:
    text = _extract_all_text(path)
    low = text.lower()
    found: List[str] = []
    for term in TEMPLATE_LEAK_STRINGS:
        if term.lower() in low:
            found.append(f"TEMPLATE:{term}")
    if not is_ml_course:
        for term in ML_CROSS_COURSE_LEAK_STRINGS:
            if term.lower() in low:
                found.append(f"ML_LEAK:{term}")
    return found


def _extract_matrix_cells(table: docx.table.Table, start_row: int, cols: int) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for ri in range(start_row, len(table.rows)):
        co = table.rows[ri].cells[0].text.strip().replace(" ", "").upper()
        if not co.startswith("CO"):
            continue
        out[co] = [table.rows[ri].cells[ci].text.strip() for ci in range(1, cols)]
    return out


def _audit_aap_sections(aap_path: Path) -> Dict[str, Dict[str, Any]]:
    doc = docx.Document(str(aap_path))
    section_tables = {
        "Header / Title (T0)": [0],
        "1.a-1.e Objectives, COs, CO-LO, CO-PO, CO-PSO (T3,5,7,9,11)": [3, 5, 7, 9, 11],
        "1.f-1.h Scheme, Exam, Faculty, Office Hours (T14-22)": [14, 15, 16, 17, 18, 20, 22],
        "2.a-2.d Syllabus, Prereqs, Future, Scenarios (T24,26,28,30)": [24, 26, 28, 30],
        "3 Past Results (T32-34)": [32, 33, 34],
        "4.a-4.i Resources, Books, Papers, MOOCs (T36-52)": [36, 38, 40, 42, 44, 46, 48, 50, 52],
        "5 Lesson Plan (T68,69)": [68, 69],
        "6-10 Rubrics, ISE, Activities (T71-82)": [71, 72, 73, 78, 82],
        "Annexure (T88)": [88],
    }
    report: Dict[str, Dict[str, Any]] = {}
    for sec_name, idxs in section_tables.items():
        na_cnt = 0
        fte_cnt = 0
        ftc_cnt = 0
        fta_cnt = 0
        fte_items: List[str] = []
        seen_tcs = set()
        for ti in idxs:
            if ti >= len(doc.tables):
                continue
            for r in doc.tables[ti].rows:
                for c in r.cells:
                    if id(c._tc) in seen_tcs:
                        continue
                    seen_tcs.add(id(c._tc))
                    txt = _norm(c.text)
                    if re.fullmatch(r"N/?A", txt, re.IGNORECASE):
                        na_cnt += 1
                    fte_matches = re.findall(r"Faculty to enter[^|\n]*", txt, re.IGNORECASE)
                    if fte_matches:
                        fte_cnt += len(fte_matches)
                        for m in fte_matches:
                            if m not in fte_items:
                                fte_items.append(m[:90])
                    ftc_cnt += len(re.findall(r"Faculty to confirm", txt, re.IGNORECASE))
                    fta_cnt += len(re.findall(r"Faculty to add", txt, re.IGNORECASE))
        report[sec_name] = {
            "NA": na_cnt,
            "Faculty_to_enter": fte_cnt,
            "Faculty_to_confirm": ftc_cnt,
            "Faculty_to_add": fta_cnt,
            "fte_fields": fte_items,
        }
    return report


def _run_course(course_code: str, ref_ds_bytes: bytes) -> Dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    if course_code == "PCIT15T":
        sf = scan_structure(
            INFT_PDF,
            course_code="PCIT15T",
            prerequisite_codes=["VSEC01T", "PCIT01T"],
            prerequisite_for_codes=["PEIT21T"],
            allow_llm_fallback=False,
        )
        t_scan = time.perf_counter() - t0
        sf["confirmed"] = True
        modules = [
            {"module_no": 1, "title": "Introduction to Machine Learning", "content": "Supervised Learning, Unsupervised Learning, Bias-Variance Tradeoff, Feature Scaling", "topics": ["Supervised Learning", "Unsupervised Learning", "Bias-Variance Tradeoff", "Feature Scaling"], "hours": 4, "self_learning_topics": "Benchmark datasets"},
            {"module_no": 2, "title": "Regression Models", "content": "Linear Regression, Gradient Descent, Ridge and Lasso Regularization, Logistic Regression", "topics": ["Linear Regression", "Gradient Descent", "Ridge Regularization", "Logistic Regression"], "hours": 6, "self_learning_topics": "ElasticNet"},
            {"module_no": 3, "title": "Classification Algorithms", "content": "Decision Trees, Entropy, Naive Bayes, Support Vector Machines, Kernel Trick", "topics": ["Decision Trees", "Naive Bayes", "Support Vector Machines", "Kernel Trick"], "hours": 6, "self_learning_topics": "k-NN distance metrics"},
            {"module_no": 4, "title": "Ensemble Learning", "content": "Bagging, Random Forest, Boosting, AdaBoost, Gradient Boosting, XGBoost", "topics": ["Bagging", "Random Forest", "AdaBoost", "Gradient Boosting"], "hours": 5, "self_learning_topics": "Stacking"},
            {"module_no": 5, "title": "Unsupervised Learning", "content": "K-Means Clustering, Hierarchical Clustering, DBSCAN, PCA, SVD", "topics": ["K-Means Clustering", "Hierarchical Clustering", "DBSCAN", "PCA"], "hours": 5, "self_learning_topics": "t-SNE"},
            {"module_no": 6, "title": "Neural Networks & Evaluation", "content": "Perceptron, Backpropagation, Cross-Validation, ROC-AUC, Precision-Recall", "topics": ["Perceptron", "Backpropagation", "Cross-Validation", "ROC-AUC"], "hours": 4, "self_learning_topics": "Optuna tuning"},
        ]
        t1 = time.perf_counter()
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
        t_ds_gen = time.perf_counter() - t1
        faculty_details = {
            "faculty_names": "Dr. Meena Deshmukh",
            "divisions": ["A", "B"],
            "batches": ["A1", "A2", "B1", "B2"],
            "office_hours": [{"division": "A", "day": "Thursday", "time": "3:00-5:00 PM", "venue": "Room M-305"}],
            "semester_start_date": "2026-07-13",
            "semester_end_date": "2026-11-14",
            "cluster_mentor": "Dr. Rasika Ransing",
            "past_results": {"previous_year": "2025-26", "pass_percentage": "96.0%", "remarks": "Strong lab performance"},
        }
    else:
        cg_imp = import_existing_detailed_syllabus_docx(ref_ds_bytes)
        sf = scan_structure(
            INFT_PDF,
            course_code="PCIT03T",
            prerequisite_codes=["VSEC01T"],
            prerequisite_for_codes=["IT68T"],
            allow_llm_fallback=False,
        )
        t_scan = time.perf_counter() - t0
        sf["confirmed"] = True
        t1 = time.perf_counter()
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
        t_ds_gen = time.perf_counter() - t1
        faculty_details = {
            "faculty_names": "Prof. Amit Nerurkar",
            "divisions": ["A", "B"],
            "batches": ["A1", "A2", "B1", "B2"],
            "office_hours": [{"division": "A", "day": "Tuesday", "time": "2:00-4:00 PM", "venue": "Room M-411"}],
            "semester_start_date": "2026-07-13",
            "semester_end_date": "2026-11-14",
            "cluster_mentor": "Dr. Rasika Ransing",
            "past_results": {"previous_year": "2025-26", "pass_percentage": "94.2%", "remarks": "Consistent lab execution"},
        }

    # Build Approved Detailed Syllabus DOCX
    t2 = time.perf_counter()
    ds_path = OUT_DIR / f"{course_code}_3_Detailed_Syllabus.docx"
    build_studio_detailed_syllabus_docx(ds_content, ds_path)
    t_ds_docx = time.perf_counter() - t2

    # Hydrate AAP / Handbook / Audit context deterministically from confirmed facts + approved DS
    t3 = time.perf_counter()
    ctx = hydrate_aap_context_deterministically(
        confirmed_structure_facts=sf,
        approved_ds_content=ds_content,
        faculty_details=faculty_details,
        program="B.Tech in Information Technology",
        academic_year="2026-27",
    )
    t_hyd = time.perf_counter() - t3

    aap_path = OUT_DIR / f"{course_code}_1_AAP.docx"
    hb_path = OUT_DIR / f"{course_code}_2_Lecturer_Handbook.docx"
    aud_path = OUT_DIR / f"{course_code}_4_Question_Paper_Audit.docx"

    t4 = time.perf_counter()
    fill_aap_template(ctx, aap_path)
    t_aap = time.perf_counter() - t4

    t5 = time.perf_counter()
    fill_handbook_template(ctx, hb_path)
    t_hb = time.perf_counter() - t5

    t6 = time.perf_counter()
    fill_audit_template(ctx, aud_path)
    t_aud = time.perf_counter() - t6

    # Matrix parity check
    aap_doc = docx.Document(str(aap_path))
    ds_doc = docx.Document(str(ds_path))
    ds_copo_tbl = next(t for t in ds_doc.tables if len(t.columns) == 13 and "PO 1" in t.rows[0].cells[1].text)
    ds_copso_tbl = next(t for t in ds_doc.tables if len(t.columns) == 4 and "PSO 1" in t.rows[0].cells[1].text)
    aap_copo = _extract_matrix_cells(aap_doc.tables[9], start_row=2, cols=13)
    ds_copo = _extract_matrix_cells(ds_copo_tbl, start_row=2, cols=13)
    aap_copso = _extract_matrix_cells(aap_doc.tables[11], start_row=1, cols=4)
    ds_copso = _extract_matrix_cells(ds_copso_tbl, start_row=1, cols=4)
    po_match = (aap_copo == ds_copo) and len(aap_copo) > 0
    pso_match = (aap_copso == ds_copso) and len(aap_copso) > 0

    wp = ctx["weekly_plan"]
    is_ml = (course_code == "PCIT15T")
    leaks = {
        "AAP": _scan_leaks(aap_path, is_ml),
        "DetailedSyllabus": _scan_leaks(ds_path, is_ml),
        "Handbook": _scan_leaks(hb_path, is_ml),
        "Audit": _scan_leaks(aud_path, is_ml),
    }
    sec_audit = _audit_aap_sections(aap_path)

    print("\n" + "=" * 86)
    print(f"E2E RESULT: {course_code} — {sf['course']['title']}")
    print("=" * 86)
    print(f"Timings: scan_pdf={t_scan:.2f}s | ds_agents={t_ds_gen:.2f}s | ds_docx={t_ds_docx:.2f}s | hydrate={t_hyd:.2f}s | aap={t_aap:.2f}s | hb={t_hb:.2f}s | audit={t_aud:.2f}s")
    print(f"Structure: code={sf['course']['code']} | vertical={sf['course']['vertical']} | sem={sf['course']['preferred_semester']} | pages={sf['source_pages']} | confidence={sf['confidence']}")
    print(f"Credits & Hours: theory_hrs={sf['course']['theory_hours']}/wk ({wp['total_lecture_hours']} total == DS {ctx['total_hours']}) | tutorial_hrs={sf['course']['tutorial_hours']} | theory_credits={sf['course']['credits']}")
    lab = sf.get("paired_lab_course") or {}
    print(f"Paired Lab: code={lab.get('code')} | practical_hrs={lab.get('practical_hours')}/wk | credits={lab.get('credits')} | lab_rows={len(wp['weekly_labs'])}")
    print(f"Weekly Lecture Rows: {len(wp['weekly_lectures'])} (total={wp['total_lecture_hours']} hrs)")
    print(f"ISA/MSE/ESE Theory:    {sf['assessment'].get('theory')}")
    print(f"ISA/MSE/ESE Practical: {sf['assessment'].get('practical')}")
    print(f"Matrix Parity (AAP == Detailed Syllabus): CO-PO={'EXACT' if po_match else 'MISMATCH'} ({len(aap_copo)} COs) | CO-PSO={'EXACT' if pso_match else 'MISMATCH'} ({len(aap_copso)} COs)")
    print(f"Leak Scanner: " + " | ".join(f"{k}={len(v)}" for k, v in leaks.items()))
    for k, v in leaks.items():
        if v:
            print(f"  LEAK DETAILS ({k}): {v}")
    print("AAP Placeholder Counts by Section:")
    t_na = t_fte = t_ftc = t_fta = 0
    for sname, svals in sec_audit.items():
        t_na += svals["NA"]
        t_fte += svals["Faculty_to_enter"]
        t_ftc += svals["Faculty_to_confirm"]
        t_fta += svals["Faculty_to_add"]
        print(f"  {sname:58s} | NA={svals['NA']:2d} | FTE={svals['Faculty_to_enter']:2d} | FTC={svals['Faculty_to_confirm']:2d} | FTA={svals['Faculty_to_add']:2d}")
        if svals["fte_fields"]:
            print(f"    -> FTE fields: {svals['fte_fields']}")
    print(f"  {'TOTAL':58s} | NA={t_na:2d} | FTE={t_fte:2d} | FTC={t_ftc:2d} | FTA={t_fta:2d}")

    return {
        "course_code": course_code,
        "ds_path": ds_path,
        "aap_path": aap_path,
        "hb_path": hb_path,
        "aud_path": aud_path,
        "sf": sf,
        "wp": wp,
        "po_match": po_match,
        "pso_match": pso_match,
        "leaks": leaks,
        "sec_audit": sec_audit,
        "timings": {"scan": t_scan, "ds_agents": t_ds_gen, "ds_docx": t_ds_docx, "aap": t_aap, "hb": t_hb, "audit": t_aud},
    }


def _compare_ds(gen_path: Path, ref_path: Path) -> None:
    print("\n" + "=" * 86)
    print("SECTION-BY-SECTION COMPARISON: CG Detailed Syllabus vs R24NEP_PCIT03T_Computer Graphics_ST.docx")
    print("=" * 86)
    gdoc = docx.Document(str(gen_path))
    rdoc = docx.Document(str(ref_path))

    g_headings = [_norm(p.text) for p in gdoc.paragraphs if _norm(p.text) and (p.style.name.startswith("Heading") or len(_norm(p.text)) < 90)]
    r_headings = [_norm(p.text) for p in rdoc.paragraphs if _norm(p.text) and (p.style.name.startswith("Heading") or len(_norm(p.text)) < 90)]
    print(f"Tables: GEN={len(gdoc.tables)} | REF={len(rdoc.tables)}")
    print(f"Non-empty paragraphs: GEN={len([p for p in gdoc.paragraphs if _norm(p.text)])} | REF={len([p for p in rdoc.paragraphs if _norm(p.text)])}")

    print("\n--- Table Inventory (GEN vs REF) ---")
    for i in range(max(len(gdoc.tables), len(rdoc.tables))):
        g_s = f"{len(gdoc.tables[i].rows)}x{len(gdoc.tables[i].columns)} R0={[_norm(c.text)[:26] for c in gdoc.tables[i].rows[0].cells[:5]]}" if i < len(gdoc.tables) else "NONE"
        r_s = f"{len(rdoc.tables[i].rows)}x{len(rdoc.tables[i].columns)} R0={[_norm(c.text)[:26] for c in rdoc.tables[i].rows[0].cells[:5]]}" if i < len(rdoc.tables) else "NONE"
        print(f"  T{i:02d} GEN: {g_s}")
        print(f"  T{i:02d} REF: {r_s}")

    print("\n--- Table 0 (Course Metadata) Diff ---")
    for ri in range(max(len(gdoc.tables[0].rows), len(rdoc.tables[0].rows))):
        gv = [_norm(c.text) for c in gdoc.tables[0].rows[ri].cells] if ri < len(gdoc.tables[0].rows) else []
        rv = [_norm(c.text) for c in rdoc.tables[0].rows[ri].cells] if ri < len(rdoc.tables[0].rows) else []
        tag = "SAME" if gv == rv else "DIFF"
        print(f"  R{ri:02d} [{tag}] GEN={gv}")
        if tag == "DIFF":
            print(f"          REF={rv}")

    print("\n--- Table 1 (Contact Hours & Examination Scheme) Diff ---")
    for ri in range(max(len(gdoc.tables[1].rows), len(rdoc.tables[1].rows))):
        gv = [_norm(c.text) for c in gdoc.tables[1].rows[ri].cells] if ri < len(gdoc.tables[1].rows) else []
        rv = [_norm(c.text) for c in rdoc.tables[1].rows[ri].cells] if ri < len(rdoc.tables[1].rows) else []
        tag = "SAME" if gv == rv else "DIFF"
        print(f"  R{ri:02d} [{tag}] GEN={gv[:8]}")
        if tag == "DIFF":
            print(f"          REF={rv[:8]}")

    print("\n--- Table 2 (COs) Diff ---")
    for ri in range(max(len(gdoc.tables[2].rows), len(rdoc.tables[2].rows))):
        gv = [_norm(c.text)[:65] for c in gdoc.tables[2].rows[ri].cells] if ri < len(gdoc.tables[2].rows) else []
        rv = [_norm(c.text)[:65] for c in rdoc.tables[2].rows[ri].cells] if ri < len(rdoc.tables[2].rows) else []
        print(f"  R{ri:02d} GEN={gv}")
        print(f"  R{ri:02d} REF={rv}")

    # Compare CO-PO and CO-PSO
    g_copo_t = next(t for t in gdoc.tables if len(t.columns) == 13 and "PO 1" in t.rows[0].cells[1].text)
    r_copo_t = next(t for t in rdoc.tables if len(t.columns) == 13 and "PO" in t.rows[0].cells[1].text)
    g_copso_t = next(t for t in gdoc.tables if len(t.columns) == 4 and "PSO 1" in t.rows[0].cells[1].text)
    r_copso_t = next(t for t in rdoc.tables if len(t.columns) == 4 and "PSO" in t.rows[0].cells[1].text)
    print("\n--- CO-PO Matrix (GEN vs REF) ---")
    g_po = _extract_matrix_cells(g_copo_t, 2, 13)
    r_po = _extract_matrix_cells(r_copo_t, 2, 13)
    for co in sorted(set(g_po) | set(r_po)):
        print(f"  {co} GEN: {g_po.get(co)}")
        print(f"  {co} REF: {r_po.get(co)}")
    print("\n--- CO-PSO Matrix (GEN vs REF) ---")
    g_pso = _extract_matrix_cells(g_copso_t, 1, 4)
    r_pso = _extract_matrix_cells(r_copso_t, 1, 4)
    for co in sorted(set(g_pso) | set(r_pso)):
        print(f"  {co} GEN: {g_pso.get(co)}")
        print(f"  {co} REF: {r_pso.get(co)}")


def _compare_aap(gen_path: Path, ref_path: Path) -> None:
    print("\n" + "=" * 86)
    print("SECTION-BY-SECTION COMPARISON: CG AAP vs CG AAP odd 26-27_Final.docx")
    print("=" * 86)
    gdoc = docx.Document(str(gen_path))
    rdoc = docx.Document(str(ref_path))
    print(f"Tables: GEN={len(gdoc.tables)} | REF={len(rdoc.tables)}")
    print(f"Non-empty paragraphs: GEN={len([p for p in gdoc.paragraphs if _norm(p.text)])} | REF={len([p for p in rdoc.paragraphs if _norm(p.text)])}")

    def _find_table(doc_obj: docx.Document, predicate):
        for idx, t in enumerate(doc_obj.tables):
            if predicate(t):
                return idx, t
        return None, None

    sections_matchers = [
        ("0 Header / Title", lambda t: len(t.columns) == 2 and "consolidated academic administration plan" in _norm(t.rows[0].cells[1].text).lower()),
        ("1.a Course Objectives", lambda t: len(t.rows) >= 3 and "cognitive" in _norm(t.rows[0].cells[0].text).lower()),
        ("1.b Course Outcomes", lambda t: len(t.columns) == 3 and "co no" in _norm(t.rows[0].cells[0].text).lower()),
        ("1.c CO-LO-PI", lambda t: len(t.columns) == 2 and "mapped to learning" in _norm(t.rows[0].cells[1].text).lower()),
        ("1.d CO-PO Matrix", lambda t: len(t.columns) == 13 and "po 1" in _norm(t.rows[0].cells[1].text).lower()),
        ("1.e CO-PSO Matrix", lambda t: len(t.columns) == 4 and "pso 1" in _norm(t.rows[0].cells[1].text).lower()),
        ("1.f Course Scheme", lambda t: len(t.columns) == 9 and "teaching scheme" in _norm(t.rows[0].cells[2].text).lower()),
        ("1.f Exam Scheme", lambda t: len(t.rows) >= 4 and "subject code" in _norm(t.rows[0].cells[0].text).lower() and "isa" in " ".join(_norm(c.text).lower() for r in t.rows[:3] for c in r.cells)),
        ("1.f ESE Bloom Blueprint", lambda t: len(t.columns) == 5 and "ese" in _norm(t.rows[0].cells[2].text).lower()),
        ("2.a Syllabus Weightage", lambda t: len(t.columns) == 7 and "module no" in _norm(t.rows[0].cells[0].text).lower()),
        ("2.b Prerequisites", lambda t: len(t.columns) == 4 and "topic/s" in _norm(t.rows[0].cells[3].text).lower()),
        ("2.c Future Courses", lambda t: len(t.columns) == 3 and "name of the course" in _norm(t.rows[0].cells[2].text).lower() and "semester" in _norm(t.rows[0].cells[1].text).lower()),
        ("2.d Real-Life Scenarios", lambda t: len(t.columns) == 2 and "real life scenario" in _norm(t.rows[0].cells[0].text).lower()),
        ("3 Past Results (Divisions)", lambda t: len(t.columns) == 7 and len(t.rows) >= 2 and "division a" in _norm(t.rows[0].cells[1].text).lower()),
        ("4.a Textbooks", lambda t: len(t.columns) == 7 and "textbook" in _norm(t.rows[0].cells[1].text).lower()),
        ("4.b Reference Books", lambda t: len(t.columns) == 7 and "reference book" in _norm(t.rows[0].cells[1].text).lower()),
        ("4.c E-Books", lambda t: len(t.columns) == 7 and "e- book" in _norm(t.rows[0].cells[1].text).lower() or (len(t.columns) == 7 and "e-book" in _norm(t.rows[0].cells[1].text).lower())),
        ("4.d Research Papers", lambda t: len(t.columns) == 6 and "name of paper" in _norm(t.rows[0].cells[0].text).lower()),
        ("4.i MOOCs", lambda t: len(t.columns) == 5 and "mooc" in _norm(t.rows[0].cells[1].text).lower()),
        ("5 Lesson Plan (Weekly Lectures)", lambda t: len(t.columns) >= 8 and "lecture topics" in _norm(t.rows[0].cells[3].text).lower()),
        ("6 Rubrics (ISA Theory)", lambda t: len(t.columns) >= 6 and "class participation" in " ".join(_norm(c.text).lower() for r in t.rows[:2] for c in r.cells)),
        ("Annexure (LO & Assessment Criteria)", lambda t: len(t.columns) == 3 and "learning outcomes" in _norm(t.rows[0].cells[0].text).lower()),
    ]
    for label, pred in sections_matchers:
        gi, gt = _find_table(gdoc, pred)
        ri, rt = _find_table(rdoc, pred)
        print(f"\n--- {label} (GEN=T{gi} vs REF=T{ri}) ---")
        if not gt or not rt:
            print(f"  GEN={'T'+str(gi) if gt else 'MISSING'} | REF={'T'+str(ri) if rt else 'MISSING'}")
            continue
        print(f"  Dims: GEN={len(gt.rows)}x{len(gt.columns)} | REF={len(rt.rows)}x{len(rt.columns)}")
        for row_i in range(min(5, max(len(gt.rows), len(rt.rows)))):
            gv = [_norm(c.text)[:48] for c in gt.rows[row_i].cells[:6]] if row_i < len(gt.rows) else []
            rv = [_norm(c.text)[:48] for c in rt.rows[row_i].cells[:6]] if row_i < len(rt.rows) else []
            print(f"  R{row_i} GEN: {gv}")
            print(f"  R{row_i} REF: {rv}")


def main() -> None:
    ref_ds, ref_aap = _extract_references()
    ref_ds_bytes = ref_ds.read_bytes()

    ml = _run_course("PCIT15T", ref_ds_bytes)
    cg = _run_course("PCIT03T", ref_ds_bytes)

    _compare_ds(cg["ds_path"], ref_ds)
    _compare_aap(cg["aap_path"], ref_aap)

    (OUT_DIR / "e2e_summary.json").write_text(
        json.dumps(
            {
                "PCIT15T": {
                    "timings": ml["timings"],
                    "po_match": ml["po_match"],
                    "pso_match": ml["pso_match"],
                    "leaks": ml["leaks"],
                    "sec_audit": ml["sec_audit"],
                },
                "PCIT03T": {
                    "timings": cg["timings"],
                    "po_match": cg["po_match"],
                    "pso_match": cg["pso_match"],
                    "leaks": cg["leaks"],
                    "sec_audit": cg["sec_audit"],
                },
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    print(f"\nAll E2E DOCX files saved in: {OUT_DIR}")


if __name__ == "__main__":
    main()
