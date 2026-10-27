import sys
import os
import re
from pathlib import Path
import docx

sys.path.insert(0, str(Path("backend")))
sys.stdout.reconfigure(encoding="utf-8")

from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db, build_bundle_inputs
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.generators.handbook_generator import fill_handbook_template
from app.services.generators.base_generator import get_canonical_modules

def extract_all_text(doc: docx.Document) -> str:
    lines = []
    for p in doc.paragraphs:
        if p.text:
            lines.append(p.text)
    for tbl in doc.tables:
        for r in tbl.rows:
            for c in r.cells:
                if c.text:
                    lines.append(c.text)
    for sec in doc.sections:
        for p in sec.header.paragraphs:
            if p.text: lines.append(p.text)
        for tbl in sec.header.tables:
            for r in tbl.rows:
                for c in r.cells:
                    if c.text: lines.append(c.text)
        for p in sec.footer.paragraphs:
            if p.text: lines.append(p.text)
        for tbl in sec.footer.tables:
            for r in tbl.rows:
                for c in r.cells:
                    if c.text: lines.append(c.text)
    return "\n".join(lines)

def run_verification():
    db = SessionLocal()
    out_dir = Path("tests/output_grounding")
    out_dir.mkdir(parents=True, exist_ok=True)

    test_course_ids = [
        ("ML005", "06a01f26-de0c-48a7-814e-e4358c6d4b86"),
        ("OS003", "dccc2081-6861-4cb1-bbd3-ef3dcadcb658"),
        ("PE1011", "f8f5715e-46ae-42f0-9312-6617c7594509"),
    ]

    results = []

    for label, c_id in test_course_ids:
        course = db.query(Course).filter(Course.id == c_id).first()
        if not course:
            print(f"Course {label} ({c_id}) not found!")
            continue

        print(f"\n==========================================")
        print(f"Testing {label}: {course.course_name} (Code: {course.course_code})")
        print(f"==========================================")

        context, paper_dict, audit_dict = build_bundle_inputs(db, course)
        can_mods = get_canonical_modules(context)
        print(f"Canonical modules count: {len(can_mods)}")
        for idx, cm in enumerate(can_mods, 1):
            print(f"  Mod {idx}: {cm['title']} ({cm['hours']} hrs)")

        aap_path = out_dir / f"{label}_AAP.docx"
        ds_path = out_dir / f"{label}_Detailed_Syllabus.docx"
        hb_path = out_dir / f"{label}_Handbook.docx"

        fill_aap_template(context, aap_path)
        fill_detailed_syllabus_template(context, ds_path)
        fill_handbook_template(context, hb_path)

        # Inspect generated documents
        doc_aap = docx.Document(str(aap_path))
        doc_ds = docx.Document(str(ds_path))
        doc_hb = docx.Document(str(hb_path))

        # 1. AAP Module titles & hours from Table 24
        t24 = doc_aap.tables[24]
        aap_mods = []
        aap_hours = 0
        aap_total_row_hrs = None
        aap_isa_sum = 0
        aap_mse_sum = 0
        aap_ese_sum = 0
        for r in t24.rows[2:]:
            c0 = r.cells[0].text.strip()
            if c0.isdigit():
                t_str = r.cells[1].text.strip()
                h_str = r.cells[2].text.strip()
                aap_mods.append((c0, t_str, h_str))
                try: aap_hours += int(h_str)
                except: pass
                # Percentages
                try: aap_isa_sum += int(r.cells[3].text.replace("%", "").strip())
                except: pass
                try:
                    if r.cells[4].text.strip() != "-":
                        aap_mse_sum += int(r.cells[4].text.replace("%", "").strip())
                except: pass
                try: aap_ese_sum += int(r.cells[5].text.replace("%", "").strip())
                except: pass
            elif "total" in c0.lower() or (len(r.cells) > 1 and "total" in r.cells[1].text.lower()):
                aap_total_row_hrs = r.cells[2].text.strip()

        # 2. Detailed Syllabus Module titles & hours from Table 3
        t3 = doc_ds.tables[3]
        ds_mods = []
        ds_hours = 0
        ds_total_row_hrs = None
        for r in t3.rows[1:-1]:
            c0 = r.cells[0].text.strip()
            t_str = r.cells[1].text.strip()
            h_str = r.cells[3].text.strip()
            ds_mods.append((c0, t_str, h_str))
            try: ds_hours += int(h_str)
            except: pass
        if len(t3.rows) > 1:
            ds_total_row_hrs = t3.rows[-1].cells[3].text.strip()

        # 3. Handbook Topic titles from Table 0 (TOC) and Table 2
        t0 = doc_hb.tables[0]
        hb_toc_mods = []
        for r_i, r in enumerate(t0.rows):
            c0 = r.cells[0].text.strip()
            if c0.startswith("Topic") and len(r.cells) > 2 and r.cells[2].text.strip():
                hb_toc_mods.append((c0, r.cells[2].text.strip()))

        t2_hb = doc_hb.tables[2]
        hb_table_mods = []
        for r in t2_hb.rows[1:]:
            c0 = r.cells[0].text.strip()
            t_str = r.cells[1].text.strip()
            prop = r.cells[2].text.strip()
            hb_table_mods.append((c0, t_str, prop))

        # Check Sanitization
        txt_aap = extract_all_text(doc_aap)
        txt_ds = extract_all_text(doc_ds)
        txt_hb = extract_all_text(doc_hb)

        leak_aap = [k for k in ("{'", "[{", "None") if k in txt_aap]
        leak_ds = [k for k in ("{'", "[{", "None") if k in txt_ds]
        leak_hb = [k for k in ("{'", "[{", "None") if k in txt_hb]

        # CO-PO and CO-PSO check between AAP and DS
        t9_aap = doc_aap.tables[9]
        t11_aap = doc_aap.tables[11]
        t6_ds = doc_ds.tables[6]
        t7_ds = doc_ds.tables[7]

        # Check CO1-PSO values
        aap_co1_pso1 = t11_aap.rows[1].cells[1].text.strip()
        ds_co1_pso1 = t7_ds.rows[1].cells[1].text.strip()

        print(f"--- Side-by-Side Comparison for {label} ---")
        print(f"AAP Modules ({len(aap_mods)}): {[m[1].split(' - ')[0] for m in aap_mods]}")
        print(f"Detailed Syllabus Modules ({len(ds_mods)}): {[m[1] for m in ds_mods]}")
        print(f"Handbook TOC Topics ({len(hb_toc_mods)}): {[m[1] for m in hb_toc_mods]}")
        print(f"Hours Check:")
        print(f"  AAP calculated sum: {aap_hours}, Total row cell: {aap_total_row_hrs}")
        print(f"  DS calculated sum: {ds_hours}, Total row cell: {ds_total_row_hrs}")
        print(f"  AAP ISA % sum: {aap_isa_sum}%, MSE % sum: {aap_mse_sum}%, ESE % sum: {aap_ese_sum}%")
        print(f"  CO1-PSO1 match: AAP='{aap_co1_pso1}', DS='{ds_co1_pso1}'")
        print(f"Sanitizer Leaks:")
        print(f"  AAP: {leak_aap}")
        print(f"  DS:  {leak_ds}")
        print(f"  HB:  {leak_hb}")

        results.append({
            "course": label,
            "aap_mods": aap_mods,
            "ds_mods": ds_mods,
            "hb_toc_mods": hb_toc_mods,
            "aap_hours": aap_hours,
            "ds_hours": ds_hours,
            "aap_total_row_hrs": aap_total_row_hrs,
            "ds_total_row_hrs": ds_total_row_hrs,
            "aap_isa_sum": aap_isa_sum,
            "aap_mse_sum": aap_mse_sum,
            "aap_ese_sum": aap_ese_sum,
            "aap_co1_pso1": aap_co1_pso1,
            "ds_co1_pso1": ds_co1_pso1,
            "leak_aap": leak_aap,
            "leak_ds": leak_ds,
            "leak_hb": leak_hb,
        })

    db.close()
    return results

if __name__ == "__main__":
    run_verification()
