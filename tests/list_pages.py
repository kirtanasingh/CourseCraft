import sys
import fitz

sys.stdout.reconfigure(encoding="utf-8")

def list_pages(path):
    doc = fitz.open(path)
    print(f"\n--- {path} ({len(doc)} pages) ---")
    for i, p in enumerate(doc):
        txt = p.get_text().replace("\n", " ")
        txt_body = txt[150:400].strip()
        print(f"P{i+1}: {txt_body[:120]}")

list_pages("tests/output_grounding/ML005_AAP.pdf")
list_pages("tests/output_grounding/ML005_Detailed_Syllabus.pdf")
