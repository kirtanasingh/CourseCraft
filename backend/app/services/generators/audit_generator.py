import copy
import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
import docx
from docx.shared import Pt, RGBColor

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    clone_table_row,
    remove_row,
    unique_cells,
    scrub_template_residuals,
    sanitize_document_text,
    apply_standard_footer,
    to_roman_semester,
)



def _safe_str(val: Any, default: str = "NA") -> str:
    if val is None:
        return default
    s = str(val).strip()
    return s if s else default


def fill_audit_template(audit_data: Dict[str, Any], output_path: Union[Path, io.BytesIO, str]) -> Union[Path, io.BytesIO]:
    """Fills audit.docx in place with exact VIT styling and dynamic question/outcome structures."""
    doc = prepare_document_from_template("audit", output_path)

    aud_secs = audit_data.get("audit_sections") or {}

    course = audit_data.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name") or audit_data.get("course_name"), "Course Name")
    course_code = _safe_str(course.get("course_code") or audit_data.get("course_code"), "")
    semester = _safe_str(course.get("semester") or audit_data.get("semester"), "")
    department = _safe_str(
        course.get("department")
        or course.get("program")
        or course.get("branch")
        or audit_data.get("department")
        or audit_data.get("program")
        or audit_data.get("branch"),
        "",
    )
    exam_name = _safe_str(audit_data.get("exam_name"), "Mid Semester Assessment – 2")
    paper_title = str(audit_data.get("paper_title") or "").strip()
    paper_version = audit_data.get("paper_version")
    generated_at = str(audit_data.get("generated_at") or "").strip()
    exam_date = str(audit_data.get("exam_date") or "").strip()
    duration = str(audit_data.get("duration") or "").strip()

    # Determine whether an approved paper is feeding this audit
    has_approved_paper = bool(audit_data.get("has_approved_paper") or audit_data.get("is_approved"))
    question_rows = aud_secs.get("part_b_question_rows") or audit_data.get("question_rows", [])
    if question_rows:
        has_approved_paper = True

    # Signatures stay blank unless explicitly entered by faculty
    setter_name = ""
    mentor_name = ""
    dated_setter = ""
    dated_mentor = ""

    if has_approved_paper:
        if "signatures" in aud_secs and isinstance(aud_secs["signatures"], dict):
            s_val = aud_secs["signatures"].get("paper_setter_name")
            if s_val and s_val not in ("Paper Setter", "Course Faculty", "Faculty Member", "NA", "Prapti"):
                setter_name = str(s_val).strip()
            m_val = aud_secs["signatures"].get("cluster_mentor_name")
            if m_val and m_val not in ("Cluster Mentor", "NA"):
                mentor_name = str(m_val).strip()
            d_s = aud_secs["signatures"].get("dated_signature_setter") or aud_secs["signatures"].get("dated_signature_date")
            if d_s:
                dated_setter = str(d_s).strip()
            d_m = aud_secs["signatures"].get("dated_signature_mentor")
            if d_m:
                dated_mentor = str(d_m).strip()

    total_paper_marks = float(audit_data.get("total_marks") or 0.0) if audit_data.get("total_marks") else 0.0

    # ==========================================
    # Part A1: Module Weightage (Table 0)
    # ==========================================
    t0 = doc.tables[0]
    live_mw = audit_data.get("module_weights") or []
    sec_mw = aud_secs.get("part_a1_weightage_table") or []
    sec_mw_equiv = sum(float(item.get("equiv_marks", 0) or 0) for item in sec_mw) if isinstance(sec_mw, list) else 0.0
    use_live_mw = bool(
        has_approved_paper
        and live_mw
        and (
            not sec_mw
            or (total_paper_marks and abs(sec_mw_equiv - total_paper_marks) > 1.5)
            or all(float(item.get("actual_marks", 0) or 0) == 0 for item in sec_mw)
        )
    )
    module_weights = live_mw if use_live_mw else (sec_mw or live_mw)
    if has_approved_paper and not module_weights and question_rows:
        mod_actual = {}
        for q in question_rows:
            m = str(q.get("module_no") or q.get("unit") or "1")
            mod_actual[m] = mod_actual.get(m, 0.0) + float(q.get("marks") or 0.0)
        sum_actual = sum(mod_actual.values()) or float(total_paper_marks or 20)
        module_weights = []
        for m_num in range(1, 7):
            m_str = str(m_num)
            actual = mod_actual.get(m_str, 0.0)
            mse_pct = round((actual / sum_actual) * 100.0, 1) if actual > 0 else 0.0
            module_weights.append({
                "module_no": m_num,
                "aap_pct": 0.0,
                "mse_pct": mse_pct,
                "equiv_marks": 0.0,
                "actual_marks": actual,
            })

    tot_aap_pct = 0.0
    tot_mse_pct = 0.0
    tot_equiv_marks = 0.0
    tot_actual_marks = 0.0

    # Rows 2..7 are Modules 1 to 6 (always explicitly overwrite to avoid residual template numbers)
    for m_num in range(1, 7):
        r_idx = m_num + 1
        if r_idx < len(t0.rows):
            if has_approved_paper and module_weights:
                mw = next((item for item in module_weights if str(item.get("module_no")) == str(m_num)), None)
                if mw:
                    aap_pct = float(mw.get("aap_pct", 0) or 0)
                    mse_pct = float(mw.get("mse_pct", 0) or 0)
                    actual = float(mw.get("actual_marks", 0) or 0)
                    equiv = float(mw.get("equiv_marks", 0) or 0)
                    if not equiv and mse_pct and total_paper_marks:
                        equiv = round((mse_pct / 100.0) * total_paper_marks, 2)

                    tot_aap_pct += aap_pct
                    tot_mse_pct += mse_pct
                    tot_equiv_marks += equiv
                    tot_actual_marks += actual

                    set_cell_text(t0.rows[r_idx].cells[1], f"{aap_pct:g}%" if aap_pct else "")
                    set_cell_text(t0.rows[r_idx].cells[2], f"{mse_pct:g}%" if mse_pct else "")
                    set_cell_text(t0.rows[r_idx].cells[3], f"{equiv:g}" if equiv else "")
                    set_cell_text(t0.rows[r_idx].cells[4], f"{actual:g}" if actual else "")
                else:
                    set_cell_text(t0.rows[r_idx].cells[1], "")
                    set_cell_text(t0.rows[r_idx].cells[2], "")
                    set_cell_text(t0.rows[r_idx].cells[3], "")
                    set_cell_text(t0.rows[r_idx].cells[4], "")
            else:
                set_cell_text(t0.rows[r_idx].cells[1], "")
                set_cell_text(t0.rows[r_idx].cells[2], "")
                set_cell_text(t0.rows[r_idx].cells[3], "")
                set_cell_text(t0.rows[r_idx].cells[4], "")

    # Row 8 is Total row (always explicitly overwrite)
    if len(t0.rows) > 8:
        if has_approved_paper and (tot_aap_pct or tot_mse_pct or tot_actual_marks):
            disp_mod_equiv = round(tot_equiv_marks, 2)
            if total_paper_marks and abs(disp_mod_equiv - total_paper_marks) <= 0.1:
                disp_mod_equiv = total_paper_marks
            mse_pct_disp = f"{round(tot_mse_pct, 1):g}%" if tot_mse_pct else ""
            equiv_disp = f"{disp_mod_equiv:g}" if disp_mod_equiv else ""
            set_cell_text(t0.rows[8].cells[1], f"{round(tot_aap_pct, 1):g}%" if tot_aap_pct else "")
            if t0.rows[8].cells[2]._tc is t0.rows[8].cells[3]._tc:
                merged_val = f"{mse_pct_disp} / {equiv_disp} Marks" if (mse_pct_disp and equiv_disp) else (equiv_disp or mse_pct_disp)
                set_cell_text(t0.rows[8].cells[2], merged_val)
            else:
                set_cell_text(t0.rows[8].cells[2], mse_pct_disp)
                set_cell_text(t0.rows[8].cells[3], equiv_disp)
            set_cell_text(t0.rows[8].cells[4], f"{round(tot_actual_marks, 2):g}" if tot_actual_marks else "")
        else:
            set_cell_text(t0.rows[8].cells[1], "")
            set_cell_text(t0.rows[8].cells[2], "")
            set_cell_text(t0.rows[8].cells[3], "")
            set_cell_text(t0.rows[8].cells[4], "")

    # ==========================================
    # Part A2: Bloom's Taxonomy Weightage (Table 1)
    # ==========================================
    t1 = doc.tables[1]
    bloom_weights = audit_data.get("bloom_weights", {})
    bloom_keys = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

    if has_approved_paper and not bloom_weights and question_rows:
        bloom_actual = {}
        for q in question_rows:
            bl = str(q.get("blooms_level") or q.get("bloom_level") or q.get("level") or "understand").lower()
            if "rem" in bl:
                b_key = "remember"
            elif "und" in bl:
                b_key = "understand"
            elif "app" in bl:
                b_key = "apply"
            elif "ana" in bl:
                b_key = "analyze"
            elif "eva" in bl:
                b_key = "evaluate"
            elif "cre" in bl:
                b_key = "create"
            else:
                b_key = "understand"
            bloom_actual[b_key] = bloom_actual.get(b_key, 0.0) + float(q.get("marks") or 0.0)
        sum_bloom = sum(bloom_actual.values()) or float(total_paper_marks or 20)
        bloom_weights = {}
        for b_key in bloom_keys:
            act = bloom_actual.get(b_key, 0.0)
            pct = round((act / sum_bloom) * 100.0, 1) if act > 0 else 0.0
            bloom_weights[b_key] = {
                "marks": act,
                "pct": pct,
                "equiv_marks": 0.0,
            }


    tot_bloom_pct = 0.0
    tot_bloom_equiv = 0.0
    tot_bloom_actual = 0.0

    sec_bw = aud_secs.get("part_a2_blooms_table") if isinstance(aud_secs.get("part_a2_blooms_table"), list) else []
    sec_bw_equiv = sum(float(item.get("equiv_marks", 0) or 0) for item in sec_bw) if sec_bw else 0.0
    use_sec_bw = bool(
        has_approved_paper
        and sec_bw
        and not (
            bloom_weights
            and (
                not total_paper_marks
                or abs(sec_bw_equiv - total_paper_marks) > 1.5
                or any(float(v.get("marks", 0) or 0) > 0 for v in bloom_weights.values() if isinstance(v, dict))
            )
        )
    )

    if use_sec_bw:
        for col_idx, item in enumerate(aud_secs["part_a2_blooms_table"][:6], start=1):
            if col_idx < len(t1.rows[1].cells):
                pct = float(item.get("target_pct", 0) or 0)
                actual = float(item.get("actual_marks", 0) or 0)
                equiv = float(item.get("equiv_marks", round((pct / 100.0) * total_paper_marks, 2))) if pct and total_paper_marks else 0.0

                tot_bloom_pct += pct
                tot_bloom_equiv += equiv
                tot_bloom_actual += actual

                set_cell_text(t1.rows[1].cells[col_idx], f"{pct:g}%" if pct else "")
                set_cell_text(t1.rows[2].cells[col_idx], f"{equiv:g}" if equiv else "")
                set_cell_text(t1.rows[3].cells[col_idx], f"{actual:g}" if actual else "")
    else:
        for col_idx, b_key in enumerate(bloom_keys, start=1):
            if col_idx < len(t1.rows[1].cells):
                if has_approved_paper and bloom_weights:
                    bw = bloom_weights.get(b_key, {})
                    pct = float(bw.get("pct", 0) or 0)
                    actual = float(bw.get("marks", 0) or 0)
                    equiv = float(bw.get("equiv_marks", 0) or 0)
                    if not equiv and pct and total_paper_marks:
                        equiv = round((pct / 100.0) * total_paper_marks, 2)

                    tot_bloom_pct += pct
                    tot_bloom_equiv += equiv
                    tot_bloom_actual += actual

                    set_cell_text(t1.rows[1].cells[col_idx], f"{pct:g}%" if pct else "")
                    set_cell_text(t1.rows[2].cells[col_idx], f"{equiv:g}" if equiv else "")
                    set_cell_text(t1.rows[3].cells[col_idx], f"{actual:g}" if actual else "")
                else:
                    set_cell_text(t1.rows[1].cells[col_idx], "")
                    set_cell_text(t1.rows[2].cells[col_idx], "")
                    set_cell_text(t1.rows[3].cells[col_idx], "")

    # Col 7 is Total column (always explicitly overwrite so 100 / 100 / 35 never remains)
    tot_col = 7
    if tot_col < len(t1.rows[1].cells):
        if has_approved_paper and (tot_bloom_pct or tot_bloom_actual):
            disp_equiv = round(tot_bloom_equiv, 2)
            if total_paper_marks and abs(disp_equiv - total_paper_marks) <= 0.1:
                disp_equiv = total_paper_marks
            set_cell_text(t1.rows[1].cells[tot_col], f"{round(tot_bloom_pct, 1):g}%" if tot_bloom_pct else "")
            set_cell_text(t1.rows[2].cells[tot_col], f"{disp_equiv:g}" if disp_equiv else "")
            set_cell_text(t1.rows[3].cells[tot_col], f"{round(tot_bloom_actual, 2):g}" if tot_bloom_actual else "")
        else:
            set_cell_text(t1.rows[1].cells[tot_col], "")
            set_cell_text(t1.rows[2].cells[tot_col], "")
            set_cell_text(t1.rows[3].cells[tot_col], "")

    # ==========================================
    # Solution Timing (Table 2) - Blank unless faculty entered
    # ==========================================
    t2 = doc.tables[2]
    time_info = aud_secs.get("time_required") or audit_data.get("model_solution_timing", {})
    f_time = time_info.get("from_time", "").strip() if isinstance(time_info, dict) else ""
    t_time = time_info.get("to_time", "").strip() if isinstance(time_info, dict) else ""
    tot_time = time_info.get("total_time", "").strip() if isinstance(time_info, dict) else ""

    # Discard sample template mock times
    if f_time in ("9:45am", "9:45 AM", "9:45"):
        f_time = ""
    if t_time in ("10:45am", "10:45 AM", "10:45"):
        t_time = ""
    if not f_time and not t_time:
        tot_time = ""

    set_cell_text(t2.rows[2].cells[0], f_time)
    set_cell_text(t2.rows[2].cells[1], t_time)
    set_cell_text(t2.rows[2].cells[2], tot_time)

    # ==========================================
    # Part B: Question Paper Audit (Table 3) - Dynamic Row Generation
    # ==========================================
    t3 = doc.tables[3]

    # Row 3 contains category totals for 30% From Assignments (col 5), 40% Other (col 6), 30% GATE (col 7)
    if len(t3.rows) > 3:
        cat_counts = {"assign": 0.0, "other": 0.0, "gate": 0.0}
        has_any_cat = False
        if has_approved_paper and question_rows:
            for q in question_rows:
                cat = str(q.get("category", "")).lower()
                m = float(q.get("marks", 5))
                if "assign" in cat:
                    cat_counts["assign"] += m
                    has_any_cat = True
                elif "other" in cat or "advanced" in cat:
                    cat_counts["other"] += m
                    has_any_cat = True
                elif "gate" in cat or "thought" in cat:
                    cat_counts["gate"] += m
                    has_any_cat = True

        if has_any_cat:
            set_cell_text(t3.rows[3].cells[5], f"{cat_counts['assign']:g}" if cat_counts["assign"] else "")
            set_cell_text(t3.rows[3].cells[6], f"{cat_counts['other']:g}" if cat_counts["other"] else "")
            set_cell_text(t3.rows[3].cells[7], f"{cat_counts['gate']:g}" if cat_counts["gate"] else "")
        else:
            set_cell_text(t3.rows[3].cells[5], "")
            set_cell_text(t3.rows[3].cells[6], "")
            set_cell_text(t3.rows[3].cells[7], "")

    # Clear archetypes and rows from 4 onwards
    tr_header = copy.deepcopy(t3.rows[4]._tr)
    tr_subq = copy.deepcopy(t3.rows[5]._tr)
    tr_spacer = copy.deepcopy(t3.rows[8]._tr)

    while len(t3.rows) > 4:
        remove_row(t3, len(t3.rows) - 1)

    if has_approved_paper and question_rows:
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
    else:
        # If no approved paper, remove row 4 as well so Part B is completely blank
        if len(t3.rows) > 4:
            remove_row(t3, 4)

    # ==========================================
    # Part C: Compliance Remarks (Table 4)
    # ==========================================
    t4 = doc.tables[4]
    compliance_remarks = aud_secs.get("part_c_remarks_checklist") or audit_data.get("compliance_remarks", [])
    for idx in range(9):
        r_idx = idx + 2
        if r_idx < len(t4.rows):
            if has_approved_paper and idx < len(compliance_remarks):
                c = compliance_remarks[idx]
                is_yes = c.get("compliant", True)
                set_cell_text(t4.rows[r_idx].cells[1], "✔" if is_yes else "")
                set_cell_text(t4.rows[r_idx].cells[2], "✔" if not is_yes else "")
                set_cell_text(t4.rows[r_idx].cells[3], c.get("remarks", ""))
            else:
                set_cell_text(t4.rows[r_idx].cells[1], "")
                set_cell_text(t4.rows[r_idx].cells[2], "")
                set_cell_text(t4.rows[r_idx].cells[3], "")

    # ==========================================
    # Modification Table (Table 5)
    # ==========================================
    t5 = doc.tables[5]
    mod_rows = aud_secs.get("modification_table") or audit_data.get("modification_table", [])
    if has_approved_paper and mod_rows:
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
    else:
        # Clear modification table rows
        while len(t5.rows) > 2:
            remove_row(t5, len(t5.rows) - 1)
        if len(t5.rows) > 1:
            set_cell_text(t5.rows[1].cells[0], "")
            set_cell_text(t5.rows[1].cells[1], "")
            set_cell_text(t5.rows[1].cells[2], "")

    # Final Remarks Paragraph - blank unless faculty entered, no pre-written conclusion
    remarks_txt = ""
    if "final_remarks" in aud_secs:
        fr = aud_secs["final_remarks"]
        if isinstance(fr, dict):
            remarks_txt = str(fr.get("general_remarks") or fr.get("compliance_summary") or fr.get("remarks") or "").strip()
        else:
            remarks_txt = str(fr).strip()
    elif audit_data.get("final_remarks"):
        remarks_txt = str(audit_data.get("final_remarks")).strip()

    if "satisfies all academic rigor" in remarks_txt.lower():
        remarks_txt = ""


    found_fr = False
    for p in doc.paragraphs:
        if "Final Remarks" in p.text:
            p.text = f"Final Remarks: {remarks_txt}" if remarks_txt else "Final Remarks: "
            found_fr = True
    if not found_fr and len(doc.paragraphs) > 19:
        doc.paragraphs[19].text = f"Final Remarks: {remarks_txt}" if remarks_txt else "Final Remarks: "

    # ==========================================
    # Signatures (Table 6) - Blank unless faculty entered
    # ==========================================
    t6 = doc.tables[6]
    set_cell_text(t6.rows[0].cells[1], setter_name)
    set_cell_text(t6.rows[0].cells[3], dated_setter)
    set_cell_text(t6.rows[1].cells[1], mentor_name)
    set_cell_text(t6.rows[1].cells[3], dated_mentor)

    # ==========================================
    # Course Outcomes (Table 7) - Dynamic All Rows Overwrite
    # ==========================================
    target_cos = []
    if has_approved_paper and (question_rows or audit_data.get("include_all_cos_in_table")):
        used_cos = sorted(list({
            part.strip().upper()
            for q in question_rows
            for part in str(q.get("co_mapped") or "").replace(";", ",").split(",")
            if part.strip()
        }))
        cos_map = {}
        ordered_cids = []
        for co in audit_data.get("course_outcomes", []):
            cid = str(co.get("co_id") or co.get("code") or co.get("no") or "").strip().upper()
            if cid:
                stmt = co.get("statement") or co.get("description") or co.get("text") or ""
                cos_map[cid] = (stmt, co.get("assessed"))
                if cid not in ordered_cids:
                    ordered_cids.append(cid)

        if audit_data.get("include_all_cos_in_table") and ordered_cids:
            for cid in ordered_cids:
                stmt, assessed = cos_map[cid]
                clean_stmt = str(stmt or "").strip()
                if not clean_stmt or clean_stmt.lower().startswith("course outcome co"):
                    clean_stmt = "--"
                display_stmt = clean_stmt
                if assessed is False:
                    display_stmt = f"{clean_stmt} [Not assessed in this paper]" if clean_stmt != "--" else "-- [Not assessed in this paper]"
                target_cos.append({"co_id": cid, "statement": display_stmt})
        else:
            for cid in used_cos:
                stmt = str(cos_map.get(cid, ("", None))[0] or "").strip()
                if not stmt or stmt.lower().startswith("course outcome co"):
                    stmt = "--"
                target_cos.append({"co_id": cid, "statement": stmt})

    if not target_cos:
        target_cos = [{"co_id": "", "statement": ""}]

    t7 = doc.tables[7]
    while len(t7.rows) < len(target_cos):
        clone_table_row(t7, len(t7.rows) - 1)
    while len(t7.rows) > len(target_cos) and len(t7.rows) > 1:
        remove_row(t7, len(t7.rows) - 1)

    for idx, co in enumerate(target_cos):
        set_cell_text(t7.rows[idx].cells[0], co.get("co_id", ""))
        set_cell_text(t7.rows[idx].cells[1], co.get("statement", ""))

    # Scrub residual template strings before injecting live Studio header/findings
    scrub_template_residuals(doc, course_name, course_code, setter_name, semester=semester, department=department)

    # Update Section Header + First-Page Audit Source Banner when Studio metadata is present
    if paper_title or paper_version is not None or generated_at:
        roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
        sem_str = str(semester or "").strip()
        sem_roman = roman_map.get(sem_str, sem_str)
        hdr_parts = []
        if sem_roman:
            hdr_parts.append(f"Semester {sem_roman}")
        if department:
            hdr_parts.append(department)
        hdr_parts.append(exam_name)
        hdr_line = " – ".join(hdr_parts)
        for sec in doc.sections:
            if len(sec.header.paragraphs) > 1:
                sec.header.paragraphs[1].text = hdr_line
            if sec.header.tables:
                ht0 = sec.header.tables[0]
                if len(ht0.rows) > 0 and len(ht0.rows[0].cells) >= 3:
                    set_cell_text(ht0.rows[0].cells[0], f"Date: {exam_date or generated_at}")
                    course_lbl = f"{course_code}: {course_name}" if course_code else course_name
                    set_cell_text(ht0.rows[0].cells[1], course_lbl)
                    marks_part = f"{total_paper_marks:g} Marks" if total_paper_marks else ""
                    dur_part = duration
                    right_lbl = " / ".join(x for x in [marks_part, dur_part] if x)
                    if right_lbl:
                        set_cell_text(ht0.rows[0].cells[2], right_lbl)

        # Top-of-first-page metadata banner before Part A1
        if doc.paragraphs:
            v_str = f"v{paper_version}" if paper_version is not None else "v1"
            ts_str = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            banner_text = (
                f"Paper: {paper_title or exam_name} | Version: {v_str} | "
                f"Course: {course_code + ' - ' if course_code else ''}{course_name} | Built: {ts_str}"
            )
            p_banner = doc.paragraphs[0].insert_paragraph_before("")
            run_b = p_banner.add_run(banner_text)
            run_b.bold = True
            run_b.font.size = Pt(9.5)
            run_b.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    # Render Automated Findings, Marks Summary, & CO Coverage on Audit when provided
    audit_findings = audit_data.get("audit_findings") or []
    co_coverage = audit_data.get("co_coverage") or []
    marks_summary = audit_data.get("marks_summary") or {}
    if audit_findings or co_coverage or marks_summary:
        anchor_para = next((p for p in doc.paragraphs if "Mention all Course Outcomes" in p.text), None)
        def _add_line(text: str, bold: bool = False, color: Optional[RGBColor] = None, size: float = 9.5) -> None:
            p_new = anchor_para.insert_paragraph_before("") if anchor_para else doc.add_paragraph("")
            r_new = p_new.add_run(text)
            r_new.bold = bold
            r_new.font.size = Pt(size)
            if color:
                r_new.font.color.rgb = color

        _add_line("Automated Audit Findings & Distribution Summary:", bold=True, color=RGBColor(0x1E, 0x3A, 0x8A), size=10.5)
        if marks_summary:
            _add_line(
                f"Marks Distribution: Scheme Total = {marks_summary.get('scheme_total_marks', total_paper_marks):g} | "
                f"Attemptable = {marks_summary.get('attemptable_marks', 0):g} | "
                f"Total Offered = {marks_summary.get('total_offered_marks', 0):g} | "
                f"Questions = {len(question_rows)}",
                bold=True,
            )
        if co_coverage:
            co_bits = [
                f"{item['co_id']}: {item['marks']:g} marks ({item['pct']:g}%, {item['question_count']} Q)"
                for item in co_coverage
            ]
            _add_line("CO Coverage: " + " | ".join(co_bits))
        for finding in audit_findings:
            sev = str(finding.get("severity") or "info").upper()
            tag = "[FINDING]" if sev == "WARNING" else "[PASS]"
            col = RGBColor(0x99, 0x1B, 0x1B) if sev == "WARNING" else RGBColor(0x06, 0x5F, 0x46)
            _add_line(f"{tag} {finding.get('title', '')}: {finding.get('detail', '')}", color=col)

    # Universal anti-leak sanitizer
    sanitize_document_text(doc)

    sem_roman = to_roman_semester(semester) if semester else ""
    code_prefix = f"{course_code} – " if course_code else ""
    sem_suffix = f" – Sem {sem_roman}" if sem_roman else ""
    apply_standard_footer(
        doc,
        f"Question Paper Audit – {code_prefix}{course_name}{sem_suffix}",
        respect_template_first_page=False,
    )

    if isinstance(output_path, io.BytesIO):
        output_path.seek(0)
        output_path.truncate()
        doc.save(output_path)
        output_path.seek(0)
        return output_path
    doc.save(str(output_path))
    return Path(output_path)

