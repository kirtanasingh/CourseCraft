import os
import sys
import subprocess
import json
import re
import importlib.util
from pathlib import Path
from typing import Any, Dict, List, Tuple

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["TESTING"] = "1"
os.environ["SKIP_LLM_HANDBOOK"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import docx
import pymupdf  # PyMuPDF
import win32com.client
from pythoncom import CoInitialize, CoUninitialize

ARTIFACTS_DIR = Path(r"C:\Users\Kirtana Singh\.gemini\antigravity-ide\brain\c27551d9-eeb2-424b-9e63-7434b10165b9")
IMAGES_DIR = ARTIFACTS_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INVENTORY_PATH = PROJECT_ROOT / "tests" / "template_sample_inventory.json"
BEFORE_DIR = PROJECT_ROOT / "tests" / "before_ml"
AFTER_DIR = PROJECT_ROOT / "tests" / "after_ml"
BASELINE_GEN_DIR = PROJECT_ROOT / "tests" / "baseline_generators"

BEFORE_DIR.mkdir(exist_ok=True)
AFTER_DIR.mkdir(exist_ok=True)
BASELINE_GEN_DIR.mkdir(exist_ok=True)


def load_inventory() -> Tuple[List[str], Dict[str, Any]]:
    with open(INVENTORY_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    banned = [s.strip().lower() for s in data.get("banned_sample_strings", []) if s.strip()]
    return banned, data


def extract_git_baseline():
    """Extracts baseline generator files from commit 2b7bf529b into tests/baseline_generators/."""
    files_to_extract = [
        ("backend/app/services/generators/base_generator.py", BASELINE_GEN_DIR / "base_generator.py"),
        ("backend/app/services/generators/aap_generator.py", BASELINE_GEN_DIR / "aap_generator.py"),
        ("backend/app/services/generators/handbook_generator.py", BASELINE_GEN_DIR / "handbook_generator.py"),
        ("backend/app/services/generators/detailed_syllabus_generator.py", BASELINE_GEN_DIR / "detailed_syllabus_generator.py"),
        ("backend/app/services/generators/audit_generator.py", BASELINE_GEN_DIR / "audit_generator.py"),
        ("backend/app/services/generators/question_paper_generator.py", BASELINE_GEN_DIR / "question_paper_generator.py"),
    ]
    for git_path, local_dest in files_to_extract:
        cmd = ["git", "show", f"2b7bf529b:{git_path}"]
        res = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, encoding="utf-8")
        if res.returncode == 0:
            local_dest.write_text(res.stdout, encoding="utf-8")
        else:
            print(f"Failed to extract {git_path}: {res.stderr}")


def load_module_from_file(module_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def get_ml_course_inputs():
    from app.core.database import SessionLocal
    from app.models.course import Course
    from app.services.assembly_service import build_bundle_inputs

    db = SessionLocal()
    # Find ML005 course
    c = db.query(Course).filter(Course.course_code == "ML005").first()
    if not c:
        c = db.query(Course).filter(Course.id == "74026f46-2492-4c27-82fc-638b9d32d58d").first()
    context, paper_dict, audit_dict = build_bundle_inputs(db, c)
    db.close()
    return context, paper_dict, audit_dict


def generate_before_documents(context, paper_dict, audit_dict):
    """Generates documents using baseline generators in a cleanly isolated subprocess."""
    script_path = PROJECT_ROOT / "tests" / "generate_baseline_docs.py"
    res = subprocess.run([sys.executable, str(script_path)], cwd=str(PROJECT_ROOT), capture_output=True, text=True, encoding="utf-8")
    if res.returncode == 0:
        print("[Before Docs] Generated via isolated subprocess:", res.stdout.strip())
    else:
        print(f"[Before Docs Error] {res.stderr}")
        raise RuntimeError(f"Failed to generate baseline documents: {res.stderr}")


def generate_after_documents(context, paper_dict, audit_dict):
    """Generates documents using current patched generators."""
    from app.services.generators.aap_generator import fill_aap_template
    from app.services.generators.handbook_generator import fill_handbook_template
    from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
    from app.services.generators.audit_generator import fill_audit_template
    from app.services.generators.question_paper_generator import fill_question_paper_template

    p_aap = fill_aap_template(context, AFTER_DIR / "aap.docx")
    p_hb = fill_handbook_template(context, AFTER_DIR / "handbook.docx")
    p_ds = fill_detailed_syllabus_template(context, AFTER_DIR / "detailed_syllabus.docx")
    p_aud = fill_audit_template(audit_dict, AFTER_DIR / "audit.docx")
    p_qp = fill_question_paper_template(paper_dict, AFTER_DIR / "question_paper.docx")
    print("[After Docs] Generated:", p_aap.name, p_hb.name, p_ds.name, p_aud.name, p_qp.name)


def extract_all_text(doc_path: Path) -> List[str]:
    doc = docx.Document(str(doc_path))
    texts = []
    for p in doc.paragraphs:
        if p.text:
            texts.append(p.text)
    for t in doc.tables:
        for r in t.rows:
            for c in r.cells:
                if c.text:
                    texts.append(c.text)
    for sec in doc.sections:
        for p in sec.header.paragraphs:
            if p.text:
                texts.append(p.text)
        for t in sec.header.tables:
            for r in t.rows:
                for c in r.cells:
                    if c.text:
                        texts.append(c.text)
        for p in sec.footer.paragraphs:
            if p.text:
                texts.append(p.text)
        for t in sec.footer.tables:
            for r in t.rows:
                for c in r.cells:
                    if c.text:
                        texts.append(c.text)
    return texts


def count_sample_leaks(doc_path: Path, banned_strings: List[str], course_sem: str = "5") -> Dict[str, Any]:
    texts = extract_all_text(doc_path)
    combined = " \n ".join(texts)
    combined_lower = combined.lower()

    # Leaks against banned strings from inventory
    banned_matches = []
    for s in banned_strings:
        if len(s) < 3:
            continue
        if s in combined_lower:
            banned_matches.append(s)

    # Specific problem keywords from user prompt
    specific_keywords = [
        "twsma",
        "text, web",
        "social media",
        "prasad shetty",
        "santosh tamboli",
        "neha kudu",
        "it41t",
        "it41p",
        "nkr",
        "e 105",
        "inft staffroom (e 105)",
        "kharagpur",
        "university of munich",
        "iit madras",
        "homophily",
        "session and visitor",
        "document sentiment",
        "colgate-palmolive",
        "sem vii division a and b (33 students)",
        "33 students",
        "may 2025",
        "prapti",
        "satisfies all academic rigor",
    ]
    specific_matches = [k for k in specific_keywords if k in combined_lower]

    # Semester leak check
    if course_sem not in ("7", "VII"):
        if "sem vii" in combined_lower or "semester vii" in combined_lower:
            specific_matches.append("sem vii / semester vii")

    # Sample number sequence check (matrix fractions like 3/45, 7/45, 11/45...)
    matrix_matches = re.findall(r"\b(1/45|2/45|3/45|4/45|5/45|7/45|10/45|11/45|12/45)\b", combined)

    all_leaks = sorted(list(set(banned_matches + specific_matches + matrix_matches)))
    return {
        "total_leaks": len(all_leaks),
        "leak_items": all_leaks,
        "sample_matrix_matches": matrix_matches,
    }


def convert_docx_to_pdf_word(docx_path: Path, pdf_path: Path):
    """Converts a DOCX file to PDF using Microsoft Word COM automation."""
    CoInitialize()
    try:
        word = win32com.client.Dispatch("Word.Application")
        try:
            word.Visible = False
        except Exception:
            pass
        doc = word.Documents.Open(str(docx_path.resolve()))
        # 17 = wdFormatPDF
        doc.SaveAs(str(pdf_path.resolve()), FileFormat=17)
        doc.Close()
        word.Quit()
        print(f"[Word COM] Converted {docx_path.name} -> {pdf_path.name}")
    finally:
        CoUninitialize()


def find_section_pages_in_pdf(pdf_path: Path) -> Dict[str, int]:
    """Finds the 0-indexed page number in the PDF for each target AAP section."""
    doc = pymupdf.open(str(pdf_path))
    section_pages: Dict[str, int] = {}

    patterns = {
        "1.a": [re.compile(r"1\.a\b", re.IGNORECASE), re.compile(r"Course Details", re.IGNORECASE), re.compile(r"v-Refer", re.IGNORECASE)],
        "1.h": [re.compile(r"1\.h\b", re.IGNORECASE), re.compile(r"Office hours", re.IGNORECASE), re.compile(r"Counseling", re.IGNORECASE)],
        "3": [re.compile(r"Past Results", re.IGNORECASE), re.compile(r"Target for this", re.IGNORECASE)],
        "4.n": [re.compile(r"4\.n\b", re.IGNORECASE), re.compile(r"premier institutions", re.IGNORECASE), re.compile(r"Best Practices", re.IGNORECASE)],
        "9": [re.compile(r"Title of the Experiments", re.IGNORECASE), re.compile(r"Practical No\.", re.IGNORECASE), re.compile(r"List of Practical", re.IGNORECASE)],
        "10": [re.compile(r"Uncovering syllabus with different Activities", re.IGNORECASE), re.compile(r"Type of the Activity", re.IGNORECASE), re.compile(r"Pedagogical Activities", re.IGNORECASE)],
    }

    for page_idx, page in enumerate(doc):
        text = page.get_text()
        for sec_name, regex_list in patterns.items():
            if sec_name not in section_pages:
                if any(rx.search(text) for rx in regex_list):
                    section_pages[sec_name] = page_idx

    doc.close()
    return section_pages


def render_pdf_page_to_png(pdf_path: Path, page_num: int, output_png_path: Path):
    """Renders a PDF page to a crisp PNG image using pymupdf."""
    doc = pymupdf.open(str(pdf_path))
    if page_num < len(doc):
        page = doc[page_num]
        pix = page.get_pixmap(dpi=150)
        pix.save(str(output_png_path))
        print(f"[Rendered] {output_png_path.name} (page {page_num + 1})")
    doc.close()


def main():
    print("=== STEP 1: Extract baseline generators from git commit 2b7bf529b ===")
    extract_git_baseline()

    print("\n=== STEP 2: Fetch Machine Learning (ML005) Inputs ===")
    context, paper_dict, audit_dict = get_ml_course_inputs()

    print("\n=== STEP 3: Generate Before & After Documents ===")
    generate_before_documents(context, paper_dict, audit_dict)
    generate_after_documents(context, paper_dict, audit_dict)

    print("\n=== STEP 4: Before vs After Sample Leak Counts ===")
    banned_strings, _ = load_inventory()
    doc_names = ["aap.docx", "handbook.docx", "detailed_syllabus.docx", "audit.docx", "question_paper.docx"]
    
    counts_table = []
    for dname in doc_names:
        p_before = BEFORE_DIR / dname
        p_after = AFTER_DIR / dname
        c_before = count_sample_leaks(p_before, banned_strings)
        c_after = count_sample_leaks(p_after, banned_strings)
        counts_table.append({
            "document": dname,
            "before_leaks": c_before["total_leaks"],
            "after_leaks": c_after["total_leaks"],
            "before_items": c_before["leak_items"][:8],
            "after_items": c_after["leak_items"],
        })
        print(f"\n{dname.upper()}:")
        print(f"  Before: {c_before['total_leaks']} leaks -> {c_before['leak_items'][:10]}")
        print(f"  After : {c_after['total_leaks']} leaks -> {c_after['leak_items']}")

    # Save counts to JSON
    counts_json = PROJECT_ROOT / "tests" / "before_after_counts.json"
    counts_json.write_text(json.dumps(counts_table, indent=2), encoding="utf-8")
    print(f"\nSaved comparison counts to {counts_json}")

    print("\n=== STEP 5: Convert AAP DOCX to PDF via Word COM ===")
    p_aap_before_docx = BEFORE_DIR / "aap.docx"
    p_aap_before_pdf = BEFORE_DIR / "aap.pdf"
    p_aap_after_docx = AFTER_DIR / "aap.docx"
    p_aap_after_pdf = AFTER_DIR / "aap.pdf"

    convert_docx_to_pdf_word(p_aap_before_docx, p_aap_before_pdf)
    convert_docx_to_pdf_word(p_aap_after_docx, p_aap_after_pdf)

    print("\n=== STEP 6: Locate AAP Sections & Render Images (1.a, 1.h, 3, 4.n, 9, 10) ===")
    before_pages = find_section_pages_in_pdf(p_aap_before_pdf)
    after_pages = find_section_pages_in_pdf(p_aap_after_pdf)

    print("Before AAP Section Pages:", before_pages)
    print("After AAP Section Pages:", after_pages)

    target_sections = ["1.a", "1.h", "3", "4.n", "9", "10"]
    rendered_images = {}

    for sec in target_sections:
        b_page = before_pages.get(sec, 0)
        a_page = after_pages.get(sec, 0)

        clean_sec_name = sec.replace(".", "_")
        b_png = IMAGES_DIR / f"aap_sec_{clean_sec_name}_before.png"
        a_png = IMAGES_DIR / f"aap_sec_{clean_sec_name}_after.png"

        render_pdf_page_to_png(p_aap_before_pdf, b_page, b_png)
        render_pdf_page_to_png(p_aap_after_pdf, a_page, a_png)

        rendered_images[sec] = {
            "before_page": b_page + 1,
            "after_page": a_page + 1,
            "before_png": str(b_png),
            "after_png": str(a_png),
        }

    summary_file = PROJECT_ROOT / "tests" / "rendered_images_summary.json"
    summary_file.write_text(json.dumps(rendered_images, indent=2), encoding="utf-8")
    print("\nRendered image summary saved to:", summary_file)


if __name__ == "__main__":
    main()
