import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    add_hyperlink,
    clone_table_row,
    remove_row,
    trim_table_columns,
    append_table_column,
    unique_cells,
    replace_in_paragraph,
    insert_paragraph_after,
    scrub_template_residuals,
    get_canonical_modules,
    parse_textbook_citation,
    format_book_citation,
    is_uploaded_notes_or_test_file,
    deduplicate_course_code,
    get_shared_mapping_data,
    get_shared_co_matrices,
    sanitize_document_text,
    get_canonical_course_books,
    get_verified_online_references,
    generate_annexure_lo_data,
    resolve_course_assessment_scheme,
    classify_bloom_from_verb,
    normalize_vertical_subvertical,
    format_course_code_name_list,
    apply_standard_footer,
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
    raw_vertical = course.get("vertical") or course.get("sub_vertical") or ""
    raw_prereqs = course.get("prerequisites") or context.get("prerequisites") or ""
    raw_prereq_for = course.get("prerequisite_for") or course.get("future_courses") or context.get("future_courses") or ""
    faculty_name = _safe_str(course.get("faculty_list") or course.get("faculty_name"), "")

    if "course_info" in ds_secs and isinstance(ds_secs["course_info"], dict):
        ci = ds_secs["course_info"]
        course_name = _safe_str(ci.get("course_name"), course_name)
        course_code = deduplicate_course_code(_safe_str(ci.get("course_code"), course_code))
        semester = _safe_str(ci.get("recommended_semester"), semester)
        if ci.get("vertical"):
            raw_vertical = ci.get("vertical")
        if ci.get("prerequisites") and str(ci.get("prerequisites")).strip().lower() not in ("na", "none", ""):
            ci_pr = str(ci.get("prerequisites")).strip()
            # Prefer structured syllabus/form prerequisites with real course codes over generic legacy strings
            if not raw_prereqs or re.search(r"[A-Z]{2,6}\d{2,5}", ci_pr):
                raw_prereqs = ci_pr
        if ci.get("prerequisite_for") and str(ci.get("prerequisite_for")).strip().lower() not in ("na", "none", ""):
            raw_prereq_for = ci.get("prerequisite_for")

    vertical = normalize_vertical_subvertical(raw_vertical, course_code)
    scheme = resolve_course_assessment_scheme(context)
    has_theory = bool(scheme.get("has_theory"))
    has_practical = bool(scheme.get("has_practical"))
    canonical_modules = get_canonical_modules(context)
    tot_hours_plan = sum(int(m.get("hours") or 0) for m in canonical_modules)

    raw_ksa = str(course.get("ksa_mapping") or "").strip()
    if raw_ksa and raw_ksa.lower() not in ("na", "none"):
        ksa_mapping = raw_ksa
    elif has_theory and has_practical:
        ksa_mapping = "Knowledge & Skill"
    elif has_practical:
        ksa_mapping = "Skill"
    else:
        ksa_mapping = "Knowledge"

    prereqs_str = format_course_code_name_list(raw_prereqs, "Pre-requisite required (CODE (Course Name))")
    prereq_for_str = format_course_code_name_list(raw_prereq_for, "Pre-requisite for (CODE (Course Name))")

    # Update top paragraphs (matching R24NEP_PCIT03T header fields)
    if len(doc.paragraphs) > 0:
        doc.paragraphs[0].text = f"Course Name: {course_name}"
    if len(doc.paragraphs) > 1:
        doc.paragraphs[1].text = f"Course Code: {course_code}"
    if len(doc.paragraphs) > 2:
        doc.paragraphs[2].text = f"Vertical/ Sub-Vertical: {vertical}"
    if len(doc.paragraphs) > 3:
        doc.paragraphs[3].text = f"K-S-A Mapping: {ksa_mapping}"
    if len(doc.paragraphs) > 4:
        doc.paragraphs[4].text = f"Pre-requisite required: {prereqs_str}"
    if len(doc.paragraphs) > 5:
        doc.paragraphs[5].text = f"Pre-requisite for: {prereq_for_str}"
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
    if isinstance(objectives, dict):
        objectives = [
            objectives.get("cognitive") or f"To introduce the foundational concepts of {course_name}.",
            objectives.get("affective") or f"To appreciate the practical significance of {course_name}.",
            objectives.get("behavioural") or f"To apply {course_name} techniques to solve engineering problems.",
        ]
    if isinstance(objectives, list):
        if len(doc.paragraphs) > 13 and len(objectives) > 0:
            doc.paragraphs[13].text = str(objectives[0])
        if len(doc.paragraphs) > 14 and len(objectives) > 1:
            doc.paragraphs[14].text = str(objectives[1])
        if len(doc.paragraphs) > 15 and len(objectives) > 2:
            doc.paragraphs[15].text = str(objectives[2])

    # Table 0: Course Scheme (strictly from marking scheme & contact hours — never template sample numbers)
    t0 = doc.tables[0]
    lab_code = f"{course_code}P" if not course_code.endswith("P") else course_code
    theory_hrs_wk = (
        int(course.get("theory_hours_per_week"))
        if course.get("theory_hours_per_week")
        else (max(1, round(tot_hours_plan / 15)) if tot_hours_plan > 0 else 2)
    )
    theory_credits = (
        int(course.get("theory_credits") or course.get("credits"))
        if (course.get("theory_credits") or course.get("credits"))
        else theory_hrs_wk
    )
    prac_hrs_wk = int(course.get("practical_hours_per_week") or 2)
    prac_credits = int(course.get("practical_credits") or 1)

    if has_theory and has_practical:
        while len(t0.rows) < 4:
            clone_table_row(t0, len(t0.rows) - 1)
        set_cell_text(t0.rows[2].cells[0], course_code)
        set_cell_text(t0.rows[2].cells[1], str(theory_hrs_wk))
        set_cell_text(t0.rows[2].cells[2], "--")
        set_cell_text(t0.rows[2].cells[3], str(theory_credits))
        set_cell_text(t0.rows[2].cells[4], "--")
        set_cell_text(t0.rows[3].cells[0], lab_code)
        set_cell_text(t0.rows[3].cells[1], "--")
        set_cell_text(t0.rows[3].cells[2], str(prac_hrs_wk))
        set_cell_text(t0.rows[3].cells[3], "--")
        set_cell_text(t0.rows[3].cells[4], str(prac_credits))
    elif has_theory:
        while len(t0.rows) > 3:
            remove_row(t0, len(t0.rows) - 1)
        set_cell_text(t0.rows[2].cells[0], course_code)
        set_cell_text(t0.rows[2].cells[1], str(theory_hrs_wk))
        set_cell_text(t0.rows[2].cells[2], "--")
        set_cell_text(t0.rows[2].cells[3], str(theory_credits))
        set_cell_text(t0.rows[2].cells[4], "--")
    else:
        while len(t0.rows) > 3:
            remove_row(t0, len(t0.rows) - 1)
        set_cell_text(t0.rows[2].cells[0], lab_code)
        set_cell_text(t0.rows[2].cells[1], "--")
        set_cell_text(t0.rows[2].cells[2], str(prac_hrs_wk))
        set_cell_text(t0.rows[2].cells[3], "--")
        set_cell_text(t0.rows[2].cells[4], str(prac_credits))

    # Table 1: Assessment Guidelines (strictly from marking scheme — never template sample marks)
    t1 = doc.tables[1]

    def _fmt_mark_pct(m_val: Optional[int], tot: Optional[int]) -> str:
        if m_val is None or m_val <= 0:
            return "--"
        if tot and tot > 0:
            pct = round((m_val / tot) * 100)
            return f"{m_val} ({pct}%)"
        return str(m_val)

    t_isa = scheme.get("theory_isa_marks")
    t_mse = scheme.get("mse_effective_marks")
    t_ese = scheme.get("ese_marks")
    t_tot = scheme.get("theory_total_marks")
    p_isa = scheme.get("practical_isa_marks")
    p_ese = scheme.get("practical_oral_marks") or (scheme.get("ese_marks") if not has_theory else None)
    p_tot = scheme.get("practical_total_marks")

    if has_theory and has_practical:
        while len(t1.rows) < 3:
            clone_table_row(t1, len(t1.rows) - 1)
        set_cell_text(t1.rows[1].cells[0], f"Theory ({course_code})")
        set_cell_text(t1.rows[1].cells[1], _fmt_mark_pct(t_isa, t_tot))
        set_cell_text(t1.rows[1].cells[2], _fmt_mark_pct(t_mse, t_tot))
        set_cell_text(t1.rows[1].cells[3], _fmt_mark_pct(t_ese, t_tot))
        set_cell_text(t1.rows[1].cells[4], f"{t_tot} (100%)" if t_tot else "--")

        set_cell_text(t1.rows[2].cells[0], f"Practical ({lab_code})")
        set_cell_text(t1.rows[2].cells[1], _fmt_mark_pct(p_isa, p_tot))
        set_cell_text(t1.rows[2].cells[2], "--")
        set_cell_text(t1.rows[2].cells[3], _fmt_mark_pct(p_ese, p_tot))
        set_cell_text(t1.rows[2].cells[4], f"{p_tot} (100%)" if p_tot else "--")
    elif has_theory:
        while len(t1.rows) > 2:
            remove_row(t1, len(t1.rows) - 1)
        set_cell_text(t1.rows[1].cells[0], f"Theory ({course_code})")
        set_cell_text(t1.rows[1].cells[1], _fmt_mark_pct(t_isa, t_tot))
        set_cell_text(t1.rows[1].cells[2], _fmt_mark_pct(t_mse, t_tot))
        set_cell_text(t1.rows[1].cells[3], _fmt_mark_pct(t_ese, t_tot))
        set_cell_text(t1.rows[1].cells[4], f"{t_tot} (100%)" if t_tot else "--")
    else:
        while len(t1.rows) > 2:
            remove_row(t1, len(t1.rows) - 1)
        set_cell_text(t1.rows[1].cells[0], f"Practical ({lab_code})")
        set_cell_text(t1.rows[1].cells[1], _fmt_mark_pct(p_isa, p_tot))
        set_cell_text(t1.rows[1].cells[2], "--")
        set_cell_text(t1.rows[1].cells[3], _fmt_mark_pct(p_ese, p_tot))
        set_cell_text(t1.rows[1].cells[4], f"{p_tot} (100%)" if p_tot else "--")

    # Derived curriculum mappings — single source of truth shared with AAP
    derived = get_shared_mapping_data(context)

    # Table 2: Course Outcomes Table — Bloom's level chosen from CO action verb (NOT CO number!)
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
                stmt = str(co.get("statement") or co.get("text") or "").strip()
                bloom_verb = classify_bloom_from_verb(stmt, str(co.get("blooms_level") or co.get("bloom_level") or ""))
                set_cell_text(t2.rows[r_idx].cells[0], str(co.get("co_id") or co.get("code") or f"CO{idx+1}").strip().upper())
                set_cell_text(t2.rows[r_idx].cells[1], stmt or "--")
                set_cell_text(t2.rows[r_idx].cells[2], bloom_verb)
    else:
        set_cell_text(t2.rows[1].cells[0], "-")
        set_cell_text(t2.rows[1].cells[1], "--")
        set_cell_text(t2.rows[1].cells[2], "-")

    # Table 3: Detailed Syllabus Table — 5 columns including "CO's Mapped" (matching R24NEP_PCIT03T)
    t3 = doc.tables[3]
    if len(t3.columns) < 5:
        append_table_column(t3, "CO's Mapped", width_twips=1100)
    else:
        set_cell_text(t3.rows[0].cells[4], "CO's Mapped")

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

    # Build module_no -> mapped CO(s) from Phase A co_module_map
    mod_to_cos: Dict[int, List[str]] = {}
    co_mod_map = (derived.get("co_module_map") or {}) if derived else {}
    for cid, m_nums in co_mod_map.items():
        for mn in m_nums:
            mod_to_cos.setdefault(int(mn), [])
            if cid not in mod_to_cos[int(mn)]:
                mod_to_cos[int(mn)].append(cid)

    tot_hours = 0
    if canonical_modules:
        for idx, m in enumerate(canonical_modules):
            r_idx = idx + 1
            m_num = int(m.get("module_no") or (idx + 1))
            if r_idx < len(t3.rows) - 1:
                m_title = m.get("title") or f"Module {m_num}"
                m_hrs = int(m.get("hours") or 0)
                tot_hours += m_hrs
                topics_list = m.get("topics") or []
                content_desc = m.get("content") or (", ".join(topics_list) if topics_list else "--")
                self_learn = str(m.get("self_learning_topics") or "").strip()
                if self_learn and "self-learning" not in content_desc.lower():
                    content_full = f"{content_desc}\nSelf-Learning Topics: {self_learn}"
                else:
                    content_full = content_desc
                mapped_cos_str = ", ".join(mod_to_cos.get(m_num) or [f"CO{min(m_num, max(1, len(cos) or 6))}"])
                set_cell_text(t3.rows[r_idx].cells[0], str(m_num))
                set_cell_text(t3.rows[r_idx].cells[1], m_title)
                set_cell_text(t3.rows[r_idx].cells[2], content_full)
                set_cell_text(t3.rows[r_idx].cells[3], str(m_hrs))
                set_cell_text(t3.rows[r_idx].cells[4], mapped_cos_str)
    else:
        if len(t3.rows) > 2:
            set_cell_text(t3.rows[1].cells[0], "1")
            set_cell_text(t3.rows[1].cells[1], "--")
            set_cell_text(t3.rows[1].cells[2], "--")
            set_cell_text(t3.rows[1].cells[3], "0")
            set_cell_text(t3.rows[1].cells[4], "")

    if len(t3.rows) > 1:
        set_cell_text(t3.rows[-1].cells[3], str(tot_hours) if tot_hours > 0 else "0")
        if len(t3.rows[-1].cells) >= 5:
            set_cell_text(t3.rows[-1].cells[4], "")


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
    if len(t5.rows) > 0 and len(t5.rows[0].cells) >= 2:
        set_cell_text(t5.rows[0].cells[0], "CO")
        set_cell_text(t5.rows[0].cells[1], "Mapped to Learning Outcomes")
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

    # Textbooks, Reference Books & Online References (STRICT GROUNDING; NO interview-question pages!)
    canonical_books = get_canonical_course_books(context)
    clean_textbooks = canonical_books.get("textbooks") or []
    clean_references = canonical_books.get("reference_books") or []
    verified_online = get_verified_online_references(context, target_count=3)

    def _find_heading_idx(prefix: str, fallback_idx: int) -> int:
        p_low = prefix.lower()
        for i, para in enumerate(doc.paragraphs):
            if para.text.strip().lower().startswith(p_low):
                return i
        return fallback_idx

    tb_start = _find_heading_idx("textbooks", 40) + 1
    ref_start = _find_heading_idx("reference books", 47) + 1
    onl_start = _find_heading_idx("online reference", 51) + 1

    # Textbooks: up to 6 slots (identical to AAP 4.a, clickable hyperlink when URL verified)
    for idx in range(6):
        p_idx = tb_start + idx
        if p_idx < len(doc.paragraphs):
            p = doc.paragraphs[p_idx]
            if idx < len(clean_textbooks):
                b_title, b_cit, b_url = format_book_citation(clean_textbooks[idx])
                p.text = ""
                p.add_run(f"{idx+1}. ")
                if b_url:
                    add_hyperlink(p, b_url, b_title)
                    rest = b_cit.replace(b_title, "").strip(" ,-")
                    if rest:
                        p.add_run(f" — {rest}")
                else:
                    p.add_run(b_cit)
            elif idx == 0 and not clean_textbooks:
                p.text = "--"
            else:
                p.text = ""

    # Reference Books: target 3-4 real reference books (identical to AAP 4.b, clickable hyperlink when URL verified)
    ref_entries = clean_references[:4]
    for idx in range(3):
        p_idx = ref_start + idx
        if p_idx < len(doc.paragraphs):
            p = doc.paragraphs[p_idx]
            if idx < len(ref_entries):
                r_title, r_cit, r_url = format_book_citation(ref_entries[idx])
                p.text = ""
                p.add_run(f"{idx+1}. ")
                if r_url:
                    add_hyperlink(p, r_url, r_title)
                    rest = r_cit.replace(r_title, "").strip(" ,-")
                    if rest:
                        p.add_run(f" — {rest}")
                else:
                    p.add_run(r_cit)
            elif idx == 0 and not ref_entries:
                p.text = "--"
            else:
                p.text = ""
    if len(ref_entries) > 3 and ref_start + 2 < len(doc.paragraphs):
        _, r_cit4, _ = format_book_citation(ref_entries[3])
        insert_paragraph_after(doc.paragraphs[ref_start + 2], f"4. {r_cit4}")

    # Re-locate Online Reference heading in case a 4th reference book was inserted
    onl_start = _find_heading_idx("online reference", 51) + 1
    for idx in range(8):
        p_idx = onl_start + idx
        if p_idx < len(doc.paragraphs):
            p = doc.paragraphs[p_idx]
            if idx < len(verified_online):
                entry = verified_online[idx]
                p.text = ""
                p.add_run(f"{idx+1}. ")
                add_hyperlink(p, entry["url"], entry["title"])
            elif idx == 0 and not verified_online:
                p.text = "--"
            else:
                p.text = ""

    # Table 8: Annexure Assessment Criteria — ONE ROW PER MODULE, identical to AAP Table 88
    t8 = doc.tables[8]
    if len(t8.rows) > 0 and len(t8.rows[0].cells) >= 3:
        set_cell_text(t8.rows[0].cells[0], "Learning Outcomes:\nThe Learner will:")
        set_cell_text(t8.rows[0].cells[1], "Assessment Criteria:\nThe Learner can:")
        set_cell_text(t8.rows[0].cells[2], "Evaluated under ISA/MSE/ESE/LAB")
    annexure_data = generate_annexure_lo_data(context)
    needed_lo_rows = max(1, len(annexure_data)) + 1
    while len(t8.rows) < needed_lo_rows:
        clone_table_row(t8, t8.rows[-1])
    while len(t8.rows) > needed_lo_rows and len(t8.rows) > 2:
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

    apply_standard_footer(
        doc,
        f"Vidyalankar Institute of Technology – Detailed Syllabus ({course_code})",
        respect_template_first_page=True,
    )

    doc.save(str(output_path))
    return output_path
