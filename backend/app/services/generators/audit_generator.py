from pathlib import Path
from typing import Any, Dict, List, Optional
import docx

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    clone_table_row,
    remove_row,
    unique_cells,
)


def fill_audit_template(audit_data: Dict[str, Any], output_path: Path) -> Path:
    """Fills audit.docx in place with exact VIT styling and computed totals."""
    doc = prepare_document_from_template("audit", output_path)

    # ==========================================
    # Part A1: Module Weightage (Table 0)
    # ==========================================
    t0 = doc.tables[0]
    module_weights = audit_data.get("module_weights", [])
    total_paper_marks = float(audit_data.get("total_marks", 35))
    
    tot_aap_pct = 0.0
    tot_mse_pct = 0.0
    tot_equiv_marks = 0.0
    tot_actual_marks = 0.0

    # Rows 2..7 are Modules 1 to 6
    for m_num in range(1, 7):
        r_idx = m_num + 1
        # Find weight entry for module
        mw = next((item for item in module_weights if str(item.get("module_no")) == str(m_num)), None)
        if mw:
            aap_pct = float(mw.get("aap_pct", 0) or 0)
            mse_pct = float(mw.get("mse_pct", 0) or 0)
            equiv = round((mse_pct / 100.0) * total_paper_marks, 2) if mse_pct else 0.0
            actual = float(mw.get("actual_marks", 0) or 0)

            tot_aap_pct += aap_pct
            tot_mse_pct += mse_pct
            tot_equiv_marks += equiv
            tot_actual_marks += actual

            set_cell_text(t0.rows[r_idx].cells[1], f"{aap_pct:g}%" if aap_pct else "")
            set_cell_text(t0.rows[r_idx].cells[2], f"{mse_pct:g}%" if mse_pct else "")
            set_cell_text(t0.rows[r_idx].cells[3], f"{equiv:g}" if equiv else "")
            set_cell_text(t0.rows[r_idx].cells[4], f"{actual:g}" if actual else "")

    # Row 8 is Total row
    if len(t0.rows) > 8:
        set_cell_text(t0.rows[8].cells[1], f"{tot_aap_pct:g}%" if tot_aap_pct else "100%")
        set_cell_text(t0.rows[8].cells[2], f"{tot_mse_pct:g}%" if tot_mse_pct else "100%")
        set_cell_text(t0.rows[8].cells[3], f"{tot_equiv_marks:g}" if tot_equiv_marks else str(int(total_paper_marks)))
        set_cell_text(t0.rows[8].cells[4], f"{tot_actual_marks:g}" if tot_actual_marks else str(int(total_paper_marks)))

    # ==========================================
    # Part A2: Bloom's Taxonomy Weightage (Table 1)
    # ==========================================
    t1 = doc.tables[1]
    bloom_weights = audit_data.get("bloom_weights", {})
    # Cols: 1 Remember, 2 Understand, 3 Apply, 4 Analyze, 5 Evaluate, 6 Create
    bloom_keys = ["remember", "understand", "apply", "analyze", "evaluate", "create"]
    tot_bloom_pct = 0.0
    tot_bloom_actual = 0.0

    for col_idx, b_key in enumerate(bloom_keys, start=1):
        if col_idx < len(t1.rows[1].cells):
            bw = bloom_weights.get(b_key, {})
            pct = float(bw.get("pct", 0) or 0)
            actual = float(bw.get("marks", 0) or 0)
            equiv = round((pct / 100.0) * total_paper_marks, 2) if pct else 0.0
            
            tot_bloom_pct += pct
            tot_bloom_actual += actual

            set_cell_text(t1.rows[1].cells[col_idx], f"{pct:g}%" if pct else "")
            set_cell_text(t1.rows[2].cells[col_idx], f"{equiv:g}" if equiv else "")
            set_cell_text(t1.rows[3].cells[col_idx], f"{actual:g}" if actual else "")

    # ==========================================
    # Solution Timing (Table 2)
    # ==========================================
    t2 = doc.tables[2]
    time_info = audit_data.get("model_solution_timing", {})
    if time_info:
        set_cell_text(t2.rows[2].cells[0], time_info.get("from_time", "9:45am"))
        set_cell_text(t2.rows[2].cells[1], time_info.get("to_time", "10:45am"))
        set_cell_text(t2.rows[2].cells[2], time_info.get("total_time", "01:00"))

    # ==========================================
    # Part B: Question Paper Audit (Table 3)
    # ==========================================
    t3 = doc.tables[3]
    question_rows = audit_data.get("question_rows", [])
    if question_rows:
        # Populate up to template row capacity or clone
        # Template sample:
        # row 4: Q1 header
        # row 5, 6, 7: Q1 sub-questions A, B, C
        # row 8: spacer
        # row 9: Q2 header
        # row 10, 11: Q2 sub-questions A, B
        q1_items = [q for q in question_rows if q.get("question_number", 1) == 1]
        for s_idx, q in enumerate(q1_items[:3]):
            r_idx = 5 + s_idx
            if r_idx < len(t3.rows):
                r = t3.rows[r_idx]
                set_cell_text(r.cells[0], chr(65 + s_idx))
                set_cell_text(r.cells[1], str(q.get("module_no") or q.get("unit") or "1"))
                set_cell_text(r.cells[2], q.get("question_text", ""))
                set_cell_text(r.cells[3], q.get("co_mapped", "CO1"))
                set_cell_text(r.cells[4], q.get("bloom_level", "Understand"))
                # category checkmark
                cat = str(q.get("category", "")).lower()
                set_cell_text(r.cells[5], "✔" if "assign" in cat else "")
                set_cell_text(r.cells[6], "✔" if "other" in cat or "advanced" in cat else "")
                set_cell_text(r.cells[7], "✔" if "gate" in cat or "thought" in cat else "")
                set_cell_text(r.cells[8], str(q.get("marks", 5)))
                set_cell_text(r.cells[9], str(q.get("auditor_marks", q.get("marks", 5))))

        q2_items = [q for q in question_rows if q.get("question_number", 1) == 2]
        for s_idx, q in enumerate(q2_items[:2]):
            r_idx = 10 + s_idx
            if r_idx < len(t3.rows):
                r = t3.rows[r_idx]
                set_cell_text(r.cells[0], chr(65 + s_idx))
                set_cell_text(r.cells[1], str(q.get("module_no") or q.get("unit") or "2"))
                set_cell_text(r.cells[2], q.get("question_text", ""))
                set_cell_text(r.cells[3], q.get("co_mapped", "CO2"))
                set_cell_text(r.cells[4], q.get("bloom_level", "Apply"))
                cat = str(q.get("category", "")).lower()
                set_cell_text(r.cells[5], "✔" if "assign" in cat else "")
                set_cell_text(r.cells[6], "✔" if "other" in cat or "advanced" in cat else "")
                set_cell_text(r.cells[7], "✔" if "gate" in cat or "thought" in cat else "")
                set_cell_text(r.cells[8], str(q.get("marks", 10)))
                set_cell_text(r.cells[9], str(q.get("auditor_marks", q.get("marks", 10))))

    # ==========================================
    # Part C: Compliance Remarks (Table 4)
    # ==========================================
    t4 = doc.tables[4]
    compliance_remarks = audit_data.get("compliance_remarks", [])
    # 9 compliance rows from row 2 to 10
    for idx, c in enumerate(compliance_remarks[:9]):
        r_idx = idx + 2
        if r_idx < len(t4.rows):
            is_yes = c.get("compliant", True)
            set_cell_text(t4.rows[r_idx].cells[1], "✔" if is_yes else "")
            set_cell_text(t4.rows[r_idx].cells[2], "✔" if not is_yes else "")
            set_cell_text(t4.rows[r_idx].cells[3], c.get("remarks", ""))

    # ==========================================
    # Signatures (Table 6)
    # ==========================================
    t6 = doc.tables[6]
    setter_name = audit_data.get("paper_setter", "Faculty Member")
    mentor_name = audit_data.get("cluster_mentor", "Cluster Mentor")
    set_cell_text(t6.rows[0].cells[1], setter_name)
    set_cell_text(t6.rows[1].cells[1], mentor_name)

    # ==========================================
    # Course Outcomes (Table 7)
    # ==========================================
    t7 = doc.tables[7]
    cos = audit_data.get("course_outcomes", [])
    for idx, co in enumerate(cos[:len(t7.rows)]):
        set_cell_text(t7.rows[idx].cells[0], co.get("co_id", f"CO{idx+1}"))
        set_cell_text(t7.rows[idx].cells[1], co.get("statement", ""))

    doc.save(str(output_path))
    return output_path
