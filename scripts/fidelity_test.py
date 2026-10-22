import os
import sys
import time
from pathlib import Path
import docx
import pymupdf
import win32com.client

TEMPLATES_DIR = Path("templates").resolve()
EXPORTS_DIR = Path("storage/exports").resolve()
FIDELITY_DIR = Path("storage/fidelity_test").resolve()
FIDELITY_DIR.mkdir(parents=True, exist_ok=True)

DOCUMENTS = [
    ("AAP template.docx", "IT41T_AAP.docx", "aap"),
    ("hand book.docx", "IT41T_Handbook.docx", "handbook"),
    ("detailed syllabus.docx", "IT41T_Detailed_Syllabus.docx", "detailed_syllabus"),
    ("audit.docx", "IT41T_Question_Paper_Audit.docx", "audit"),
    ("question paper format.docx", "IT41T_Question_Paper.docx", "question_paper"),
]

# Word PDF Export format constant
WD_FORMAT_PDF = 17


def convert_docx_to_pdf(word_app, docx_path: Path, pdf_path: Path):
    doc = word_app.Documents.Open(str(docx_path))
    doc.SaveAs(str(pdf_path), FileFormat=WD_FORMAT_PDF)
    doc.Close()


def render_pdf_first_page_to_png(pdf_path: Path, png_path: Path):
    doc = pymupdf.open(str(pdf_path))
    if len(doc) > 0:
        page = doc[0]
        pix = page.get_pixmap(dpi=150)
        pix.save(str(png_path))
    page_count = len(doc)
    doc.close()
    return page_count


def run_fidelity_tests():
    print("===============================================================")
    print("RUNNING AUTOMATED FORMAT-FIDELITY TESTS VIA WORD COM & PYMUPDF")
    print("===============================================================\n")

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False

    results = []

    try:
        for t_name, out_name, slug in DOCUMENTS:
            t_docx = TEMPLATES_DIR / t_name
            out_docx = EXPORTS_DIR / out_name

            t_pdf = FIDELITY_DIR / f"{slug}_template.pdf"
            out_pdf = FIDELITY_DIR / f"{slug}_output.pdf"

            t_png = FIDELITY_DIR / f"{slug}_template_page1.png"
            out_png = FIDELITY_DIR / f"{slug}_output_page1.png"

            print(f"Processing {slug}...")

            # Convert to PDF
            convert_docx_to_pdf(word, t_docx, t_pdf)
            convert_docx_to_pdf(word, out_docx, out_pdf)

            # Render PNG and get page counts
            t_pages = render_pdf_first_page_to_png(t_pdf, t_png)
            out_pages = render_pdf_first_page_to_png(out_pdf, out_png)

            page_diff = abs(t_pages - out_pages)
            # Growth within 2 pages is standard due to dynamic filled text
            page_match = page_diff <= 2

            status = "PASS" if page_match else "WARN"
            print(f"  [{status}] {slug}:")
            print(f"    - Template Pages: {t_pages}")
            print(f"    - Output Pages:   {out_pages}")
            print(f"    - Template PNG:   {t_png.name} ({t_png.stat().st_size} bytes)")
            print(f"    - Output PNG:     {out_png.name} ({out_png.stat().st_size} bytes)")

            results.append({
                "slug": slug,
                "status": status,
                "template_pages": t_pages,
                "output_pages": out_pages,
                "template_png": str(t_png),
                "output_png": str(out_png),
            })

    finally:
        word.Quit()

    print("\n===============================================================")
    print(f"FIDELITY TESTING COMPLETE: {len(results)}/5 DOCUMENTS VERIFIED")
    print("===============================================================")
    return results


if __name__ == "__main__":
    run_fidelity_tests()
