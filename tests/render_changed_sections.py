import sys
from pathlib import Path
import fitz

sys.stdout.reconfigure(encoding="utf-8")

ARTIFACT_DIR = Path(r"C:\Users\Kirtana Singh\.gemini\antigravity-ide\brain\c27551d9-eeb2-424b-9e63-7434b10165b9")
IMAGES_DIR = ARTIFACT_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

OUT_DIR = Path("tests/output_grounding")

def inspect_and_render():
    # 1. ML005 AAP
    aap_pdf = OUT_DIR / "ML005_AAP.pdf"
    doc_aap = fitz.open(str(aap_pdf))
    print(f"ML005 AAP total pages: {len(doc_aap)}")
    for i, p in enumerate(doc_aap):
        txt = p.get_text()
        if "Module Details" in txt or "Foundations and Model Evaluation" in txt:
            print(f"AAP Sec 2.a on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_aap_sec_2a_p{i+1}.png"))
        if "4.a Text Books" in txt or "Text Books" in txt:
            print(f"AAP Sec 4.a on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_aap_sec_4a_p{i+1}.png"))
        if "4.d Research Papers" in txt or "Research Papers for Self-Study" in txt:
            print(f"AAP Sec 4.d on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_aap_sec_4d_p{i+1}.png"))
        if "Consolidated Lesson Plan" in txt or "Lecture Schedule" in txt:
            print(f"AAP Sec 5 on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_aap_sec_5_p{i+1}.png"))
        if "Details of Assignments" in txt or "Assignment 1" in txt and "Rubric" not in txt:
            print(f"AAP Sec 7 on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_aap_sec_7_p{i+1}.png"))

    # 2. ML005 Detailed Syllabus
    ds_pdf = OUT_DIR / "ML005_Detailed_Syllabus.pdf"
    doc_ds = fitz.open(str(ds_pdf))
    print(f"\nML005 DS total pages: {len(doc_ds)}")
    for i, p in enumerate(doc_ds):
        txt = p.get_text()
        if "Foundations and Model Evaluation" in txt:
            print(f"DS Table 3 on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_ds_table3_p{i+1}.png"))
        if "CO to PO" in txt or "CO to PSO" in txt:
            print(f"DS Matrices on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_ds_matrices_p{i+1}.png"))
        if "Reference Books" in txt or "Online Reference" in txt:
            print(f"DS References on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_ds_references_p{i+1}.png"))

    # 3. ML005 Handbook
    hb_pdf = OUT_DIR / "ML005_Handbook.pdf"
    doc_hb = fitz.open(str(hb_pdf))
    print(f"\nML005 HB total pages: {len(doc_hb)}")
    doc_hb[0].get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / "ml005_hb_p1_cover.png"))
    for i, p in enumerate(doc_hb):
        txt = p.get_text()
        if "Table of Contents" in txt or "Topic 1" in txt and i < 4:
            print(f"HB TOC on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_hb_toc_p{i+1}.png"))
        if "Suggested Learning Hours" in txt or "45hrs" in txt:
            print(f"HB Hours Table on page {i+1}")
            p.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(IMAGES_DIR / f"ml005_hb_hours_p{i+1}.png"))

if __name__ == "__main__":
    inspect_and_render()
