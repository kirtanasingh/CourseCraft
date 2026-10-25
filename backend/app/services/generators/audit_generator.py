import copy
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    clone_table_row,
    remove_row,
    unique_cells,
    scrub_template_residuals,
)


def _safe_str(val: Any, default: str = "NA") -> str:
    if val is None:
        return default
    s = str(val).strip()
    return s if s else default


def fill_audit_template(audit_data: Dict[str, Any], output_path: Path) -> Path:
    """Fills audit.docx in place with exact VIT styling and dynamic question/outcome structures."""
    doc = prepare_document_from_template("audit", output_path)

    aud_secs = audit_data.get("audit_sections") or {}

    course = audit_data.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name") or audit_data.get("course_name"), "Course Name")
    course_code = _safe_str(course.get("course_code") or audit_data.get("course_code"), "CS101")
    semester = _safe_str(course.get("semester") or audit_data.get("semester"), "VII")
    department = _safe_str(course.get("department") or audit_data.get("department"), "Engineering")
    exam_name = _safe_str(audit_data.get("exam_name"), "Mid Semester Examination – 2")
    setter_name = _safe_str(audit_data.get("paper_setter") or course.get("faculty_name"), "Paper Setter")
    mentor_name = _safe_str(audit_data.get("cluster_mentor"), "Cluster Mentor")

    if "signatures" in aud_secs and isinstance(aud_secs["signatures"], dict):
        setter_name = _safe_str(aud_secs["signatures"].get("paper_setter_name"), setter_name)
        mentor_name = _safe_str(aud_secs["signatures"].get("cluster_mentor_name"), mentor_name)

    # Update section headers
    roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
    sem_roman = roman_map.get(str(semester).strip(), str(semester))
    for sec in doc.sections:
        if len(sec.header.paragraphs) > 1:
            sec.header.paragraphs[1].text = f"Semester {sem_roman} – {department} - {exam_name}"

    # ==========================================
    # Part A1: Module Weightage (Table 0)
    # ==========================================
    t0 = doc.tables[0]
    module_weights = aud_secs.get("part_a1_weightage_table") or audit_data.get("module_weights", [])
    total_paper_marks = float(audit_data.get("total_marks", 35))
    
    tot_aap_pct = 0.0
    tot_mse_pct = 0.0
    tot_equiv_marks = 0.0
    tot_actual_marks = 0.0

    # Rows 2..7 are Modules 1 to 6
    for m_num in range(1, 7):
        r_idx = m_num + 1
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
    bloom_keys = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

    if "part_a2_blooms_table" in aud_secs and isinstance(aud_secs["part_a2_blooms_table"], list):
        for col_idx, item in enumerate(aud_secs["part_a2_blooms_table"][:6], start=1):
            if col_idx < len(t1.rows[1].cells):
                pct = float(item.get("target_pct", 0) or 0)
                actual = float(item.get("actual_marks", 0) or 0)
                equiv = float(item.get("equiv_marks", round((pct / 100.0) * total_paper_marks, 2)))
                set_cell_text(t1.rows[1].cells[col_idx], f"{pct:g}%" if pct else "")
                set_cell_text(t1.rows[2].cells[col_idx], f"{equiv:g}" if equiv else "")
                set_cell_text(t1.rows[3].cells[col_idx], f"{actual:g}" if actual else "")
    else:
        tot_bloom_pct = 0.0
        tot_bloom_actual = 0.0
        for col_idx, b_key in enumerate(bloom_keys, start=1):
            if col_idx < len(t1.rows[1].cells):
                bw = bloom_weights.get(b_key, {})
                pct = float(bw.get("pct", 0) or 0)
                actual = float(bw.get("marks", 0) or 0)
                equiv = round((pct / 100.0) * total_paper_marks, 2) if pct else 0.0
                set_cell_text(t1.rows[1].cells[col_idx], f"{pct:g}%" if pct else "")
                set_cell_text(t1.rows[2].cells[col_idx], f"{equiv:g}" if equiv else "")
                set_cell_text(t1.rows[3].cells[col_idx], f"{actual:g}" if actual else "")

    # ==========================================
    # Solution Timing (Table 2)
    # ==========================================
    t2 = doc.tables[2]
    time_info = aud_secs.get("time_required") or audit_data.get("model_solution_timing", {})
    if time_info:
        set_cell_text(t2.rows[2].cells[0], time_info.get("from_time", "9:45am"))
        set_cell_text(t2.rows[2].cells[1], time_info.get("to_time", "10:45am"))
        set_cell_text(t2.rows[2].cells[2], time_info.get("total_time", "01:00"))

    # ==========================================
    # Part B: Question Paper Audit (Table 3) - Dynamic Row Generation
    # ==========================================
    t3 = doc.tables[3]
    question_rows = aud_secs.get("part_b_question_rows") or audit_data.get("question_rows", [])

    if not question_rows:
        question_rows = [
            {"question_number": 1, "sub_letter": "A", "unit": "1", "question_text": f"Explain the fundamental principles and architectural components of {course_name}.", "co_mapped": "CO1", "bloom_level": "Understand", "category": "30% From Assignments", "marks": 5, "auditor_marks": 5, "choice_rule": "Attempt any Two (5 Marks Each)"},
            {"question_number": 1, "sub_letter": "B", "unit": "1", "question_text": f"Analyze the core algorithms and data representation paradigms utilized in {course_name}.", "co_mapped": "CO2", "bloom_level": "Apply", "category": "40% Other than Assignments & Advanced", "marks": 5, "auditor_marks": 5, "choice_rule": "Attempt any Two (5 Marks Each)"},
            {"question_number": 1, "sub_letter": "C", "unit": "2", "question_text": f"Evaluate the performance characteristics and scalability trade-offs in {course_name} implementations.", "co_mapped": "CO3", "bloom_level": "Analyze", "category": "30% GATE / Thought Provoking", "marks": 5, "auditor_marks": 5, "choice_rule": "Attempt any Two (5 Marks Each)"},
            {"question_number": 2, "sub_letter": "A", "unit": "2", "question_text": f"Design a comprehensive system workflow applying {course_name} methodologies to solve an enterprise problem.", "co_mapped": "CO4", "bloom_level": "Create", "category": "40% Other than Assignments & Advanced", "marks": 10, "auditor_marks": 10, "choice_rule": "Attempt any One (10 Marks Each)"},
            {"question_number": 2, "sub_letter": "B", "unit": "3", "question_text": f"Investigate critical failure modes, security considerations, and edge cases encountered in {course_name}.", "co_mapped": "CO5", "bloom_level": "Evaluate", "category": "30% GATE / Thought Provoking", "marks": 10, "auditor_marks": 10, "choice_rule": "Attempt any One (10 Marks Each)"},
        ]

    # Capture archetypes
    tr_header = copy.deepcopy(t3.rows[4]._tr)
    tr_subq = copy.deepcopy(t3.rows[5]._tr)
    tr_spacer = copy.deepcopy(t3.rows[8]._tr)

    # Clear rows from 4 onwards
    while len(t3.rows) > 4:
        remove_row(t3, len(t3.rows) - 1)

    grouped: Dict[int, List[Dict[str, Any]]] = {}
    for q in question_rows:
        qn = q.get("question_number", 1)
        if qn not in grouped:
            grouped[qn] = []
        grouped[qn].append(q)

    for q_idx, q_num in enumerate(sorted(grouped.keys())):
        sub_qs = grouped[q_num]
        choice_rule = sub_qs[0].get("choice_rule", f"Attempt any sub-questions ({sub_qs[0].get('marks', 5)} Marks Each)")
        if q_idx > 0:
            t3._tbl.append(copy.deepcopy(tr_spacer))
        t3._tbl.append(copy.deepcopy(tr_header))
        u_h = unique_cells(t3.rows[-1])
        set_cell_text(u_h[0], f"Q. {q_num})")
        set_cell_text(u_h[1], choice_rule)

        for s_idx, q in enumerate(sub_qs):
            t3._tbl.append(copy.deepcopy(tr_subq))
            u_s = unique_cells(t3.rows[-1])
            sub_letter = q.get("sub_letter") or chr(65 + s_idx)
            set_cell_text(u_s[0], sub_letter)
            set_cell_text(u_s[1], str(q.get("unit") or q.get("module_no") or "1"))
            set_cell_text(u_s[2], q.get("question_text", ""))
            set_cell_text(u_s[3], q.get("co_mapped", "CO1"))
            set_cell_text(u_s[4], q.get("bloom_level", "Understand"))
            cat = str(q.get("category", "")).lower()
            set_cell_text(u_s[5], "✔" if "assign" in cat else "")
            set_cell_text(u_s[6], "✔" if "other" in cat or "advanced" in cat else "")
            set_cell_text(u_s[7], "✔" if "gate" in cat or "thought" in cat else "")
            set_cell_text(u_s[8], str(q.get("marks", 5)))
            set_cell_text(u_s[9], str(q.get("auditor_marks", q.get("marks", 5))))

    # ==========================================
    # Part C: Compliance Remarks (Table 4)
    # ==========================================
    t4 = doc.tables[4]
    compliance_remarks = aud_secs.get("part_c_remarks_checklist") or audit_data.get("compliance_remarks", [])
    for idx, c in enumerate(compliance_remarks[:9]):
        r_idx = idx + 2
        if r_idx < len(t4.rows):
            is_yes = c.get("compliant", True)
            set_cell_text(t4.rows[r_idx].cells[1], "✔" if is_yes else "")
            set_cell_text(t4.rows[r_idx].cells[2], "✔" if not is_yes else "")
            set_cell_text(t4.rows[r_idx].cells[3], c.get("remarks", ""))

    # ==========================================
    # Modification Table (Table 5)
    # ==========================================
    t5 = doc.tables[5]
    mod_rows = aud_secs.get("modification_table") or audit_data.get("modification_table", [])
    if mod_rows:
        target_mod = len(mod_rows)
        while (len(t5.rows) - 1) < target_mod:
            clone_table_row(t5, len(t5.rows) - 1)
        while (len(t5.rows) - 1) > target_mod and len(t5.rows) > 2:
            remove_row(t5, len(t5.rows) - 1)
        for idx, m in enumerate(mod_rows):
            r_idx = idx + 1
            if r_idx < len(t5.rows):
                set_cell_text(t5.rows[r_idx].cells[0], str(m.get("question_number", "")))
                set_cell_text(t5.rows[r_idx].cells[1], str(m.get("reason", "")))
                set_cell_text(t5.rows[r_idx].cells[2], str(m.get("modified_question", "")))

    # Final Remarks Paragraph
    if "final_remarks" in aud_secs and isinstance(aud_secs["final_remarks"], dict):
        fr = aud_secs["final_remarks"]
        remarks_txt = fr.get("general_remarks") or fr.get("compliance_summary") or ""
        if remarks_txt and len(doc.paragraphs) > 19:
            doc.paragraphs[19].text = f"Final Remarks: {remarks_txt}"

    # ==========================================
    # Signatures (Table 6)
    # ==========================================
    t6 = doc.tables[6]
    set_cell_text(t6.rows[0].cells[1], setter_name)
    set_cell_text(t6.rows[1].cells[1], mentor_name)

    # ==========================================
    # Course Outcomes (Table 7) - Dynamic All Rows Overwrite
    # ==========================================
    t7 = doc.tables[7]
    cos = audit_data.get("course_outcomes", [])
    if not cos:
        cos = [
            {"co_id": f"CO{i}", "statement": f"Demonstrate mastery of core theoretical concepts and applied methods for {course_name}."}
            for i in range(1, 4)
        ]
    target_count = len(cos)
    while len(t7.rows) < target_count:
        clone_table_row(t7, len(t7.rows) - 1)
    while len(t7.rows) > target_count and len(t7.rows) > 1:
        remove_row(t7, len(t7.rows) - 1)
    for idx, co in enumerate(cos):
        set_cell_text(t7.rows[idx].cells[0], co.get("co_id", f"CO{idx+1}"))
        set_cell_text(t7.rows[idx].cells[1], co.get("statement", f"Course Outcome {idx+1} for {course_name}"))

    # Scrub residual template strings
    scrub_template_residuals(doc, course_name, course_code, setter_name)

    doc.save(str(output_path))
    return output_path
