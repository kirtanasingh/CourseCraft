import sys
import os
from pathlib import Path
import fitz  # PyMuPDF
import win32com.client

sys.path.insert(0, str(Path("backend")))
sys.stdout.reconfigure(encoding="utf-8")

ARTIFACT_DIR = Path(r"C:\Users\Kirtana Singh\.gemini\antigravity-ide\brain\c27551d9-eeb2-424b-9e63-7434b10165b9")
IMAGES_DIR = ARTIFACT_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

OUT_DIR = Path("tests/output_grounding")

def convert_docx_to_pdf(docx_path: Path, pdf_path: Path, word_app):
    print(f"Converting {docx_path.name} to PDF...")
    doc = word_app.Documents.Open(str(docx_path.resolve()))
    doc.SaveAs(str(pdf_path.resolve()), FileFormat=17)  # wdFormatPDF = 17
    doc.Close()

def render_page(pdf_path: Path, page_num: int, output_img_path: Path, zoom: float = 2.0):
    doc = fitz.open(str(pdf_path))
    if page_num < 0 or page_num >= len(doc):
        print(f"Page {page_num} out of range (total {len(doc)}) in {pdf_path.name}")
        return False
    page = doc[page_num]
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat)
    pix.save(str(output_img_path))
    print(f"Saved page {page_num+1} image to {output_img_path.name}")
    return True

def search_text_pages(pdf_path: Path, search_str: str) -> list[int]:
    doc = fitz.open(str(pdf_path))
    pages = []
    for i, page in enumerate(doc):
        text = page.get_text()
        if search_str.lower() in text.lower():
            pages.append(i)
    return pages

def main():
    word_app = win32com.client.Dispatch("Word.Application")
    word_app.Visible = False

    try:
        # Convert ML005, OS003, PE1011
        for code in ["ML005", "OS003", "PE1011"]:
            for doc_type in ["AAP", "Detailed_Syllabus", "Handbook"]:
                docx_file = OUT_DIR / f"{code}_{doc_type}.docx"
                pdf_file = OUT_DIR / f"{code}_{doc_type}.pdf"
                if docx_file.exists():
                    convert_docx_to_pdf(docx_file, pdf_file, word_app)

        print("\nAll PDFs generated successfully. Now rendering changed section images...")

        # 1. ML005 AAP: Section 2.a (Module details / Table 24)
        ml_aap_pdf = OUT_DIR / "ML005_AAP.pdf"
        p_sec2a = search_text_pages(ml_aap_pdf, "2.a Module Details") or search_text_pages(ml_aap_pdf, "Module Details and Learning Outcomes")
        if p_sec2a:
            render_page(ml_aap_pdf, p_sec2a[0], IMAGES_DIR / "ml005_aap_sec_2a_modules.png")

        # 2. ML005 AAP: Section 4.a (Textbooks & References)
        p_sec4a = search_text_pages(ml_aap_pdf, "4.a Text Books") or search_text_pages(ml_aap_pdf, "Text Books")
        if p_sec4a:
            render_page(ml_aap_pdf, p_sec4a[0], IMAGES_DIR / "ml005_aap_sec_4a_textbooks.png")

        # 3. ML005 AAP: Section 4.d (Research Papers)
        p_sec4d = search_text_pages(ml_aap_pdf, "4.d Research Papers") or search_text_pages(ml_aap_pdf, "Research Papers for Self-Study")
        if p_sec4d:
            render_page(ml_aap_pdf, p_sec4d[0], IMAGES_DIR / "ml005_aap_sec_4d_papers.png")

        # 4. ML005 AAP: Section 5 (Lesson Plan)
        p_sec5 = search_text_pages(ml_aap_pdf, "5 Consolidated Lesson Plan") or search_text_pages(ml_aap_pdf, "Consolidated Lesson Plan")
        if p_sec5:
            render_page(ml_aap_pdf, p_sec5[0], IMAGES_DIR / "ml005_aap_sec_5_lesson_plan.png")

        # 5. ML005 AAP: Section 7 (Assignments)
        p_sec7 = search_text_pages(ml_aap_pdf, "7 Details of Assignments") or search_text_pages(ml_aap_pdf, "Details of Assignments")
        if p_sec7:
            render_page(ml_aap_pdf, p_sec7[0], IMAGES_DIR / "ml005_aap_sec_7_assignments.png")

        # 6. ML005 Detailed Syllabus: Table 3 (Detailed Syllabus Table)
        ml_ds_pdf = OUT_DIR / "ML005_Detailed_Syllabus.pdf"
        p_ds_mod = search_text_pages(ml_ds_pdf, "Foundations and Model Evaluation")
        if p_ds_mod:
            render_page(ml_ds_pdf, p_ds_mod[0], IMAGES_DIR / "ml005_ds_table3_modules.png")

        # 7. ML005 Detailed Syllabus: References & Online Material
        p_ds_ref = search_text_pages(ml_ds_pdf, "Text Books") or search_text_pages(ml_ds_pdf, "Reference Books")
        if p_ds_ref:
            render_page(ml_ds_pdf, p_ds_ref[0], IMAGES_DIR / "ml005_ds_references.png")

        # 8. ML005 Handbook: Cover & TOC
        ml_hb_pdf = OUT_DIR / "ML005_Handbook.pdf"
        render_page(ml_hb_pdf, 0, IMAGES_DIR / "ml005_hb_cover.png")
        p_hb_toc = search_text_pages(ml_hb_pdf, "Table of Contents")
        if p_hb_toc:
            render_page(ml_hb_pdf, p_hb_toc[0], IMAGES_DIR / "ml005_hb_toc.png")

        # 9. ML005 Handbook: Syllabus Table (Table 2 & 3)
        p_hb_syl = search_text_pages(ml_hb_pdf, "Suggested Learning Hours") or search_text_pages(ml_hb_pdf, "45hrs")
        if p_hb_syl:
            render_page(ml_hb_pdf, p_hb_syl[0], IMAGES_DIR / "ml005_hb_hours.png")

    finally:
        word_app.Quit()

if __name__ == "__main__":
    main()
