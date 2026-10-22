import sys, docx
from pathlib import Path

def inspect_doc(p, out_f):
    doc = docx.Document(p)
    out_f.write(f"\n=======================================================\n")
    out_f.write(f"*** {p.name}: {len(doc.tables)} tables, {len(doc.paragraphs)} paragraphs ***\n")
    out_f.write(f"=======================================================\n")
    for idx, t in enumerate(doc.tables):
        r_count = len(t.rows)
        c_count = len(t.columns) if r_count > 0 else 0
        first_row_txt = []
        if r_count > 0:
            for cell in t.rows[0].cells[:6]:
                txt = " ".join(cell.text.split())[:35]
                if txt not in first_row_txt:
                    first_row_txt.append(txt)
        out_f.write(f"  Table {idx:02d}: rows={r_count:2d}, cols={c_count:2d} | {' | '.join(first_row_txt)}\n")

with open("inspected_templates/all_tables_breakdown.txt", "w", encoding="utf-8") as out_f:
    for fn in ['AAP template.docx', 'audit.docx', 'detailed syllabus.docx', 'hand book.docx', 'question paper format.docx']:
        inspect_doc(Path('templates') / fn, out_f)
print("Saved breakdown to inspected_templates/all_tables_breakdown.txt")
