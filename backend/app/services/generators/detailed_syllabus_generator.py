import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    clone_table_row,
    remove_row,
    trim_table_columns,
    unique_cells,
    replace_in_paragraph,
    insert_paragraph_after,
    scrub_template_residuals,
    get_canonical_modules,
    parse_textbook_citation,
    is_uploaded_notes_or_test_file,
    deduplicate_course_code,
    get_shared_mapping_data,
    get_shared_co_matrices,
    sanitize_document_text,
    get_canonical_course_books,
    generate_annexure_lo_data,
)



def _safe_str(val: Any, default: str = "NA") -> str:
    if val is None:
        return default
    s = str(val).strip()
    return s if s else default


def fill_detailed_syllabus_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills detailed syllabus.docx in place with exact VIT styling and layout."""
    doc = prepare_document_from_template("detailed_syllabus", output_path)

    ds_secs = context.get("detailed_syllabus_sections") or {}

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Course Name")
    course_code = deduplicate_course_code(_safe_str(course.get("course_code"), "CS101"))
    semester = _safe_str(course.get("semester"), "V")
    vertical = _safe_str(course.get("vertical"), "Program Core")
    prereqs = _safe_str(course.get("prerequisites"), "Basic Programming, Data Structures and Algorithms")
    faculty_name = _safe_str(course.get("faculty_list") or course.get("faculty_name"), "Course Faculty")

    if "course_info" in ds_secs and isinstance(ds_secs["course_info"], dict):
        ci = ds_secs["course_info"]
        course_name = _safe_str(ci.get("course_name"), course_name)
        course_code = deduplicate_course_code(_safe_str(ci.get("course_code"), course_code))
        semester = _safe_str(ci.get("recommended_semester"), semester)
        vertical = _safe_str(ci.get("vertical"), vertical)
        prereqs = _safe_str(ci.get("prerequisites"), prereqs)

    # Update top paragraphs
    if len(doc.paragraphs) > 0:
        doc.paragraphs[0].text = f"Course Name: {course_name}"
    if len(doc.paragraphs) > 1:
        doc.paragraphs[1].text = f"Course Code: {course_code}"
    if len(doc.paragraphs) > 2:
        doc.paragraphs[2].text = f"Vertical/ Sub-Vertical: {vertical}"
    if len(doc.paragraphs) > 4:
        doc.paragraphs[4].text = f"Pre-requisite required: {prereqs}"
    if len(doc.paragraphs) > 5:
        doc.paragraphs[5].text = "Pre-requisite for: NA"
    if len(doc.paragraphs) > 6:
        doc.paragraphs[6].text = f"Recommended Semester: {semester}"

    # Preamble and Objectives paragraphs
    if "preamble" in ds_secs and isinstance(ds_secs["preamble"], dict) and ds_secs["preamble"].get("preamble_text"):
        if len(doc.paragraphs) > 11:
            doc.paragraphs[11].text = ds_secs["preamble"]["preamble_text"]
    elif len(doc.paragraphs) > 11:
        doc.paragraphs[11].text = f"This course on {course_name} ({course_code}) provides comprehensive coverage of modern principles, foundational theories, and real-world applied problem-solving."

    objectives = ds_secs.get("objectives") or context.get("course_objectives") or [
        f"To introduce the foundational concepts, theoretical models, and practical applications of {course_name}.",
        f"To develop analytical skills for designing, implementing, and optimizing solutions in {course_name}.",
        f"To enable students to evaluate complex trade-offs, architecture patterns, and real-world system deployments in {course_name}."
    ]
    if isinstance(objectives, list):
        if len(doc.paragraphs) > 13 and len(objectives) > 0:
            doc.paragraphs[13].text = str(objectives[0])
        if len(doc.paragraphs) > 14 and len(objectives) > 1:
            doc.paragraphs[14].text = str(objectives[1])
        if len(doc.paragraphs) > 15 and len(objectives) > 2:
            doc.paragraphs[15].text = str(objectives[2])

    # Table 0: Course Scheme
    t0 = doc.tables[0]
    set_cell_text(t0.rows[2].cells[0], course_code)
    set_cell_text(t0.rows[3].cells[0], f"{course_code}P" if not course_code.endswith("P") else course_code)

    # Table 1: Assessment Guidelines
    t1 = doc.tables[1]
    set_cell_text(t1.rows[1].cells[0], f"Theory ({course_code})")
    set_cell_text(t1.rows[2].cells[0], f"Practical ({course_code}P)")

    # Derived curriculum mappings — single source of truth shared with AAP
    derived = get_shared_mapping_data(context)

    # Table 2: Course Outcomes Table (Dynamic rows — never fabricates COs when missing)
    t2 = doc.tables[2]
    cos = ds_secs.get("outcomes_with_blooms") or context.get("course_outcomes", []) or []
    cos = [c for c in cos if isinstance(c, dict)]
    target_co = max(1, len(cos))
    current_co = len(t2.rows) - 1
    while current_co < target_co:
        clone_table_row(t2, len(t2.rows) - 1)
        current_co += 1
    while current_co > target_co and len(t2.rows) > 2:
        remove_row(t2, len(t2.rows) - 1)
        current_co -= 1

    if cos:
        for idx, co in enumerate(cos):
            r_idx = idx + 1
            if r_idx < len(t2.rows):
                set_cell_text(t2.rows[r_idx].cells[0], co.get("co_id", f"CO{idx+1}"))
                set_cell_text(t2.rows[r_idx].cells[1], co.get("statement") or "NA")
                set_cell_text(t2.rows[r_idx].cells[2], co.get("blooms_level") or co.get("bloom_level") or "-")
    else:
        set_cell_text(t2.rows[1].cells[0], "-")
        set_cell_text(t2.rows[1].cells[1], "NA")
        set_cell_text(t2.rows[1].cells[2], "-")

    # Table 3: Detailed Syllabus Table (Dynamic module rows before Total row)
    # Includes inline Learning Outcomes + valid PI/CO tags from the shared evidence chain
    t3 = doc.tables[3]
    canonical_modules = get_canonical_modules(context)
    if not canonical_modules:
        import logging
        logging.getLogger(__name__).warning("Missing data: no modules found for %s (%s)", course_name, course_code)
        canonical_modules = []

    target_mod = len(canonical_modules) if canonical_modules else 1
    current_mod = len(t3.rows) - 2  # excludes header (0) and total row (-1)
    while current_mod < target_mod:
        clone_table_row(t3, len(t3.rows) - 2)
        current_mod += 1
    while current_mod > target_mod and len(t3.rows) > 3:
        remove_row(t3, len(t3.rows) - 2)
        current_mod -= 1

    derived_mod_los = (derived.get("module_los") or {}) if derived else {}
    tot_hours = 0
    if canonical_modules:
        for idx, m in enumerate(canonical_modules):
            r_idx = idx + 1
            m_num = idx + 1
            if r_idx < len(t3.rows) - 1:
                m_title = m.get("title") or f"Module {m_num}"
                m_hrs = int(m.get("hours") or 0)
                tot_hours += m_hrs
                topics_list = m.get("topics") or []
                content_desc = m.get("content") or (", ".join(topics_list) if topics_list else "NA")
                mod_los = derived_mod_los.get(m_num) or derived_mod_los.get(str(m_num)) or []
                if mod_los:
                    lo_lines = [
                        f"LO {entry.get('lo_id')}: {entry.get('formatted') or entry.get('statement')}"
                        for entry in mod_los
                    ]
                    content_full = f"Contents:\n{content_desc}\nLearning Outcomes:\n" + "\n".join(lo_lines)
                else:
                    content_full = content_desc
                set_cell_text(t3.rows[r_idx].cells[0], str(m_num))
                set_cell_text(t3.rows[r_idx].cells[1], m_title)
                set_cell_text(t3.rows[r_idx].cells[2], content_full)
                set_cell_text(t3.rows[r_idx].cells[3], str(m_hrs))
    else:
        if len(t3.rows) > 2:
            set_cell_text(t3.rows[1].cells[0], "1")
            set_cell_text(t3.rows[1].cells[1], "NA")
            set_cell_text(t3.rows[1].cells[2], "NA")
            set_cell_text(t3.rows[1].cells[3], "NA")

    if len(t3.rows) > 1:
        set_cell_text(t3.rows[-1].cells[3], str(tot_hours) if tot_hours > 0 else "NA")


    # Table 4: Suggested List of Practicals (Dynamic rows)
    t4 = doc.tables[4]
    practicals = ds_secs.get("practicals") or context.get("lab_practicals") or context.get("practicals")
    if practicals and isinstance(practicals, list):
        target_p = len(practicals)
        current_p = len(t4.rows) - 1
        while current_p < target_p:
            clone_table_row(t4, len(t4.rows) - 1)
            current_p += 1
        while current_p > target_p and len(t4.rows) > 2:
            remove_row(t4, len(t4.rows) - 1)
            current_p -= 1

        for idx, p in enumerate(practicals):
            r_idx = idx + 1
            if r_idx < len(t4.rows):
                p_title = p.get("title") or p.get("topic") or p.get("experiment_name") if isinstance(p, dict) else str(p)
                set_cell_text(t4.rows[r_idx].cells[0], f"{idx+1}.")
                set_cell_text(t4.rows[r_idx].cells[1], p_title)
    else:
        # Clear unused practical rows; keep single row as NA
        while len(t4.rows) > 2:
            remove_row(t4, len(t4.rows) - 1)
        if len(t4.rows) > 1:
            set_cell_text(t4.rows[1].cells[0], "1.")
            set_cell_text(t4.rows[1].cells[1], "NA - Not specified in uploaded syllabus")

    # Performance Indicators: paragraphs 22-32 (STRICTLY verified catalogue PIs from shared derived_mappings;
    # zero hardcoded ML fallback PIs; preserves all active PIs without truncating at 11)
    active_pis = derived.get("active_pis", []) if derived else []
    clean_active_pis: List[Dict[str, Any]] = []
    seen_pi_ids = set()
    for pi_item in active_pis:
        p_id = str(pi_item.get("id") or pi_item.get("pi_code", "").replace("PI ", "")).strip()
        if p_id and p_id not in seen_pi_ids:
            seen_pi_ids.add(p_id)
            clean_active_pis.append(pi_item)

    if clean_active_pis:
        for idx in range(11):
            p_idx = 22 + idx
            if p_idx < len(doc.paragraphs):
                if idx < len(clean_active_pis):
                    pi_item = clean_active_pis[idx]
                    bl = str(pi_item.get("blooms_level") or "").strip().title()
                    prefix = f"PI {pi_item['id']} {bl}:" if bl else f"PI {pi_item['id']}:"
                    doc.paragraphs[p_idx].text = f"{prefix} {pi_item.get('text', '')}"
                else:
                    doc.paragraphs[p_idx].text = ""
        if len(clean_active_pis) > 11 and len(doc.paragraphs) > 32:
            anchor_p = doc.paragraphs[32]
            for extra_pi in clean_active_pis[11:]:
                bl = str(extra_pi.get("blooms_level") or "").strip().title()
                prefix = f"PI {extra_pi['id']} {bl}:" if bl else f"PI {extra_pi['id']}:"
                anchor_p = insert_paragraph_after(anchor_p, f"{prefix} {extra_pi.get('text', '')}")
    else:
        if len(doc.paragraphs) > 22:
            doc.paragraphs[22].text = "NA — No Performance Indicators mapped in programme catalogue."
        for idx in range(1, 11):
            if 22 + idx < len(doc.paragraphs):
                doc.paragraphs[22 + idx].text = ""

    # Determine canonical CO keys shared with AAP (dynamic count, never hardcoded to 6)
    co_to_los = derived.get("co_to_los", {}) if derived else {}
    co_lo_pi_text = derived.get("co_lo_pi_text", {}) if derived else {}
    co_keys = (derived.get("co_keys") if derived else None) or [
        str(c.get("co_id") or f"CO{idx+1}").strip().upper() for idx, c in enumerate(cos)
    ]
    target_map_rows = max(1, len(co_keys))

    # Table 5: CO to LO mapping (identical to AAP Table 7 — "LOx.y <statement> <PI code>" one per line)
    t5 = doc.tables[5]
    while len(t5.rows) - 1 < target_map_rows:
        clone_table_row(t5, len(t5.rows) - 1)
    while len(t5.rows) - 1 > target_map_rows and len(t5.rows) > 2:
        remove_row(t5, len(t5.rows) - 1)

    if co_keys:
        for idx, co_id in enumerate(co_keys):
            r_idx = idx + 1
            set_cell_text(t5.rows[r_idx].cells[0], co_id)
            set_cell_text(t5.rows[r_idx].cells[1], co_lo_pi_text.get(co_id) or co_to_los.get(co_id, ""))
    else:
        set_cell_text(t5.rows[1].cells[0], "")
        set_cell_text(t5.rows[1].cells[1], "")

    # Table 6: CO to PO Matrix - single shared function with AAP (identical values; empty cells blank "")
    t6 = doc.tables[6]
    po_dict, pso_dict = get_shared_co_matrices(context)
    while len(t6.rows) - 2 < target_map_rows:
        clone_table_row(t6, len(t6.rows) - 1)
    while len(t6.rows) - 2 > target_map_rows and len(t6.rows) > 3:
        remove_row(t6, len(t6.rows) - 1)

    if co_keys:
        for idx, co_key in enumerate(co_keys):
            r_idx = idx + 2
            set_cell_text(t6.rows[r_idx].cells[0], co_key)
            m = po_dict.get(co_key, {})
            for po_num in range(1, 13):
                val = m.get(f"PO{po_num}")
                s_val = "" if val is None else str(val).strip()
                if s_val not in ("", "None", "-", "NA", "0") and not s_val.startswith("0/"):
                    set_cell_text(t6.rows[r_idx].cells[po_num], s_val)
                else:
                    set_cell_text(t6.rows[r_idx].cells[po_num], "")
    else:
        set_cell_text(t6.rows[2].cells[0], "")
        for po_num in range(1, 13):
            set_cell_text(t6.rows[2].cells[po_num], "")

    # Table 7: CO to PSO Matrix - 3 PSO columns only (identical to AAP Table 11; empty cells blank "")
    t7 = doc.tables[7]
    trim_table_columns(t7, 4)
    if len(t7.rows) > 0 and len(t7.rows[0].cells) >= 4:
        set_cell_text(t7.rows[0].cells[0], "")
        set_cell_text(t7.rows[0].cells[1], "PSO 1")
        set_cell_text(t7.rows[0].cells[2], "PSO 2")
        set_cell_text(t7.rows[0].cells[3], "PSO 3")
    while len(t7.rows) - 1 < target_map_rows:
        clone_table_row(t7, len(t7.rows) - 1)
    while len(t7.rows) - 1 > target_map_rows and len(t7.rows) > 2:
        remove_row(t7, len(t7.rows) - 1)

    t7_pso_cols = min(3, max(0, len(t7.rows[0].cells) - 1))
    if co_keys:
        for idx, co_key in enumerate(co_keys):
            r_idx = idx + 1
            set_cell_text(t7.rows[r_idx].cells[0], co_key)
            m = pso_dict.get(co_key, {})
            for pso_num in range(1, t7_pso_cols + 1):
                val = m.get(f"PSO{pso_num}")
                s_val = "" if val is None else str(val).strip()
                if s_val not in ("", "None", "-", "NA", "0") and not s_val.startswith("0/"):
                    set_cell_text(t7.rows[r_idx].cells[pso_num], s_val)
                else:
                    set_cell_text(t7.rows[r_idx].cells[pso_num], "")
    else:
        set_cell_text(t7.rows[1].cells[0], "")
        for pso_num in range(1, t7_pso_cols + 1):
            set_cell_text(t7.rows[1].cells[pso_num], "")

    # Textbooks & References in body paragraphs (STRICT GROUNDING: only from uploaded syllabus)
    # Locate headings dynamically so inserting extra PI paragraphs above never shifts indices
    canonical_books = get_canonical_course_books(context)
    clean_textbooks = canonical_books.get("textbooks") or []
    clean_references = canonical_books.get("reference_books") or []
    online_candidates = canonical_books.get("online_references") or []

    def _find_heading_idx(prefix: str, fallback_idx: int) -> int:
        p_low = prefix.lower()
        for i, para in enumerate(doc.paragraphs):
            if para.text.strip().lower().startswith(p_low):
                return i
        return fallback_idx

    tb_start = _find_heading_idx("textbooks", 40) + 1
    ref_start = _find_heading_idx("reference books", 47) + 1
    onl_start = _find_heading_idx("online reference", 51) + 1

    # Textbooks: 6 slots after "Textbooks:" heading
    for idx in range(6):
        p_idx = tb_start + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(clean_textbooks):
                raw_tb = clean_textbooks[idx]
                clean_tb = re.sub(r"^[•\-\*\s\d\.]+", "", raw_tb).strip()
                doc.paragraphs[p_idx].text = f"{idx+1}. {clean_tb}"
            elif idx == 0 and not clean_textbooks:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    # Reference Books: 3 slots after "Reference Books:" heading
    for idx in range(3):
        p_idx = ref_start + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(clean_references):
                raw_ref = clean_references[idx]
                clean_ref = re.sub(r"^[•\-\*\s\d\.]+", "", raw_ref).strip()
                doc.paragraphs[p_idx].text = f"{idx+1}. {clean_ref}"
            elif idx == 0 and not clean_references:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    # Online References: 8 slots after "Online Reference Material:" heading
    for idx in range(8):
        p_idx = onl_start + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(online_candidates):
                raw_onl = online_candidates[idx]
                clean_onl = re.sub(r"^[•\-\*\s\d\.]+", "", raw_onl).strip()
                doc.paragraphs[p_idx].text = f"{idx+1}. {clean_onl}"
            elif idx == 0 and not online_candidates:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    # Table 8: Annexure Assessment Criteria - shared single function with AAP
    t8 = doc.tables[8]
    annexure_data = generate_annexure_lo_data(context)
    needed_lo_rows = len(annexure_data) + 1
    while len(t8.rows) < needed_lo_rows:
        clone_table_row(t8, t8.rows[-1])
    while len(t8.rows) > needed_lo_rows:
        remove_row(t8, t8.rows[-1])

    for a_idx, item in enumerate(annexure_data):
        r = t8.rows[a_idx + 1]
        set_cell_text(r.cells[0], item["lo"])
        set_cell_text(r.cells[1], item["criteria"])
        set_cell_text(r.cells[2], item["evaluated_in"])

    # Scrub residual template strings
    dept = course.get("department") or course.get("program") or course.get("branch") or ""
    scrub_template_residuals(doc, course_name, course_code, faculty_name, semester=semester, department=dept)

    # Universal anti-leak sanitizer
    sanitize_document_text(doc)

    doc.save(str(output_path))
    return output_path
