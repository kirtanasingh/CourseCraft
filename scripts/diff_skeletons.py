import json
import sys
from pathlib import Path
import docx

TEMPLATES_DIR = Path("templates")
EXPORTS_DIR = Path("storage") / "exports"

DOCUMENTS = [
    ("AAP template.docx", "IT41T_AAP.docx", "AAP"),
    ("hand book.docx", "IT41T_Handbook.docx", "Handbook"),
    ("detailed syllabus.docx", "IT41T_Detailed_Syllabus.docx", "Detailed Syllabus"),
    ("audit.docx", "IT41T_Question_Paper_Audit.docx", "Audit"),
    ("question paper format.docx", "IT41T_Question_Paper.docx", "Question Paper"),
]


def extract_skeleton(doc_path: Path):
    doc = docx.Document(str(doc_path))
    tables_skeleton = []
    for idx, t in enumerate(doc.tables):
        r_count = len(t.rows)
        c_count = len(t.columns) if r_count > 0 else 0
        tables_skeleton.append({
            "table_index": idx,
            "rows": r_count,
            "cols": c_count,
        })
    
    # Headings
    headings = []
    for p in doc.paragraphs:
        txt = p.text.strip()
        if txt and (p.style.name.startswith("Heading") or any(txt.startswith(prefix) for prefix in ["1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9.", "10.", "11.", "12.", "Annexure", "Part A", "Part B", "Part C"])):
            headings.append(txt[:70])

    return {
        "sections": len(doc.sections),
        "tables_count": len(doc.tables),
        "tables": tables_skeleton,
        "headings": headings,
    }


def diff_documents():
    print("===============================================================")
    print("SKELETON DIFF: REFERENCE TEMPLATES VS GENERATED OUTPUTS")
    print("===============================================================\n")

    all_passed = True
    results = {}

    for t_name, out_name, label in DOCUMENTS:
        t_path = TEMPLATES_DIR / t_name
        out_path = EXPORTS_DIR / out_name

        if not t_path.exists():
            print(f"[FAIL] Template not found: {t_path}")
            all_passed = False
            continue
        if not out_path.exists():
            print(f"[FAIL] Output not found: {out_path}")
            all_passed = False
            continue

        t_skel = extract_skeleton(t_path)
        out_skel = extract_skeleton(out_path)

        mismatches = []

        # Check section count
        if t_skel["sections"] != out_skel["sections"]:
            mismatches.append(f"Section count mismatch: template={t_skel['sections']} vs output={out_skel['sections']}")

        # Check table count
        if t_skel["tables_count"] != out_skel["tables_count"]:
            mismatches.append(f"Table count mismatch: template={t_skel['tables_count']} vs output={out_skel['tables_count']}")
        else:
            # Check column counts per table
            for t_idx in range(len(t_skel["tables"])):
                t_t = t_skel["tables"][t_idx]
                o_t = out_skel["tables"][t_idx]
                if t_t["cols"] != o_t["cols"]:
                    mismatches.append(f"Table {t_idx} column mismatch: template={t_t['cols']} cols vs output={o_t['cols']} cols")

        # Headings check
        t_headings = set(t_skel["headings"])
        o_headings = set(out_skel["headings"])
        common = len(t_headings.intersection(o_headings))

        status = "PASS" if len(mismatches) == 0 else "MISMATCH"
        if len(mismatches) > 0:
            all_passed = False

        results[label] = {
            "status": status,
            "template_tables": t_skel["tables_count"],
            "output_tables": out_skel["tables_count"],
            "mismatches": mismatches,
            "headings_overlap": f"{common}/{len(t_headings)}",
        }

        print(f"[{status}] {label}:")
        print(f"  - Sections: {out_skel['sections']} (template: {t_skel['sections']})")
        print(f"  - Tables: {out_skel['tables_count']} (template: {t_skel['tables_count']})")
        print(f"  - Headings overlap: {common}/{len(t_headings)}")
        if mismatches:
            for m in mismatches:
                print(f"    * {m}")
        print()

    summary_file = EXPORTS_DIR / "skeleton_diff_report.json"
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"Overall Result: {'ALL SKELETON CHECKS PASSED' if all_passed else 'SOME SKELETONS HAD MISMATCHES'}")
    return all_passed


if __name__ == "__main__":
    success = diff_documents()
    sys.exit(0 if success else 1)
