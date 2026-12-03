import sys, os, uuid
from pathlib import Path
import docx

# Add backend directory
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db
from app.services.generators.aap_generator import fill_aap_template

COURSES_TO_TEST = [
    {"code": "PE1011", "id": "3ff5308f-98b8-44ea-a2ad-8b216c163973"},
    {"code": "OS003", "id": "dccc2081-6861-4cb1-bbd3-ef3dcadcb658"},
    {"code": "ML005", "id": "51886c53-f2ef-4a18-9a0d-1e41f2ce6a18"},
]

OUTPUT_DIR = Path(__file__).resolve().parent / "test_exports"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

FORBIDDEN_LEAKS_GLOBAL = [
    "TWSMA",
    "Colgate",
    "Kharagpur",
    "INFT",
    "sample course",
    "dummy",
]

FORBIDDEN_LEAKS_NON_ML = [
    "Machine Learning",
    "Support Vector",
    "Supervised Learning",
    "Neural Network",
    "Tom Mitchell",
    "Christopher Bishop",
]

def inspect_docx(docx_path: Path, expected_code: str, is_ml: bool):
    doc = docx.Document(str(docx_path))
    print(f"\n=======================================================")
    print(f"INSPECTING: {docx_path.name}")
    print(f"=======================================================")
    
    # 1. Collect all text from paragraphs and table cells
    all_text = []
    for p in doc.paragraphs:
        if p.text.strip():
            all_text.append(p.text.strip())
            
    table_cell_texts = []
    for t_idx, table in enumerate(doc.tables):
        for r_idx, row in enumerate(table.rows):
            for c_idx, cell in enumerate(row.cells):
                txt = cell.text.strip()
                if txt:
                    table_cell_texts.append(txt)

    combined_text = "\n".join(all_text + table_cell_texts)

    # 2. Check for leaks
    print("\n--- LEAK SCAN ---")
    leaks_found = []
    for leak in FORBIDDEN_LEAKS_GLOBAL:
        if leak.lower() in combined_text.lower():
            leaks_found.append(f"Global leak '{leak}' found in document!")
            
    if not is_ml:
        for leak in FORBIDDEN_LEAKS_NON_ML:
            if leak.lower() in combined_text.lower():
                leaks_found.append(f"Cross-course ML leak '{leak}' found in non-ML course document!")

    if leaks_found:
        print("FAIL: Leaks detected:")
        for lf in leaks_found:
            print(f"  - {lf}")
    else:
        print("PASS: Zero template or cross-course leaks found.")

    # 3. Course info check
    print("\n--- COURSE METADATA IN DOCUMENT ---")
    print(f"Expected code: {expected_code}")
    print(f"Paragraphs count: {len(doc.paragraphs)}, Tables count: {len(doc.tables)}")

    # Check first 5 paragraphs
    for i, p in enumerate(doc.paragraphs[:10]):
        if p.text.strip():
            print(f"  P[{i}]: {p.text.strip()}")

    # 4. Check Key Tables
    print("\n--- KEY TABLES INSPECTION ---")
    for t_idx in [0, 1, 2, 22, 54, 62, 75, 80, 82]:
        if t_idx < len(doc.tables):
            t = doc.tables[t_idx]
            print(f"\nTable {t_idx} (Rows: {len(t.rows)}, Cols: {len(t.columns) if t.rows else 0}):")
            # print up to first 3 rows
            for r_idx in range(min(4, len(t.rows))):
                row_vals = [cell.text.strip().replace("\n", " ") for cell in t.rows[r_idx].cells]
                # de-duplicate adjacent merged cells for display
                dedup = []
                for v in row_vals:
                    if not dedup or dedup[-1] != v:
                        dedup.append(v)
                print(f"  R{r_idx}: {' | '.join(dedup[:6])}")
                
    return len(leaks_found) == 0

def main():
    db = SessionLocal()
    all_passed = True
    
    for item in COURSES_TO_TEST:
        code = item["code"]
        cid = uuid.UUID(item["id"])
        course = db.get(Course, cid)
        if not course:
            print(f"Course {code} ({cid}) NOT FOUND in DB!")
            all_passed = False
            continue
            
        sections = db.query(AAPSection).filter(AAPSection.course_id == cid).all()
        print(f"\nProcessing {code}: Course '{course.course_name}' ({len(sections)} AAPSection records in DB)")
        
        context = build_context_from_db(course, sections)
        out_file = OUTPUT_DIR / f"{code}_AAP_Verification.docx"
        
        # Generate fresh document
        fill_aap_template(context, out_file)
        print(f"Generated fresh AAP document at: {out_file} (Size: {out_file.stat().st_size} bytes)")
        
        # Deep inspection
        is_ml = (code == "ML005")
        passed = inspect_docx(out_file, expected_code=code, is_ml=is_ml)
        if not passed:
            all_passed = False

    db.close()
    
    if all_passed:
        print("\n>>> ALL 3 AAP DOCUMENTS GENERATED AND VERIFIED SUCCESSFULLY! <<<")
    else:
        print("\n>>> VERIFICATION FAILED FOR ONE OR MORE AAP DOCUMENTS! <<<")

if __name__ == "__main__":
    main()
