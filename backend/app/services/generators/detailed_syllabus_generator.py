from pathlib import Path
from typing import Any, Dict, List, Optional
import docx

from app.services.generators.base_generator import (
    prepare_document_from_template,
    set_cell_text,
    clone_table_row,
    remove_row,
    unique_cells,
    replace_in_paragraph,
    scrub_template_residuals,
    get_canonical_modules,
    parse_textbook_citation,
    is_uploaded_notes_or_test_file,
    deduplicate_course_code,
    get_shared_co_matrices,
    sanitize_document_text,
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

    # Table 2: Course Outcomes Table (Dynamic rows)
    t2 = doc.tables[2]
    cos = ds_secs.get("outcomes_with_blooms") or context.get("course_outcomes", []) or [
        {"co_id": f"CO{i}", "statement": f"Master core principles and applied methods of {course_name} Module {i}.", "blooms_level": "Apply"}
        for i in range(1, 7)
    ]
    target_co = len(cos)
    current_co = len(t2.rows) - 1
    while current_co < target_co:
        clone_table_row(t2, len(t2.rows) - 1)
        current_co += 1
    while current_co > target_co and len(t2.rows) > 2:
        remove_row(t2, len(t2.rows) - 1)
        current_co -= 1

    for idx, co in enumerate(cos):
        r_idx = idx + 1
        if r_idx < len(t2.rows):
            set_cell_text(t2.rows[r_idx].cells[0], co.get("co_id", f"CO{idx+1}"))
            set_cell_text(t2.rows[r_idx].cells[1], co.get("statement", f"Course Outcome {idx+1} for {course_name}"))
            set_cell_text(t2.rows[r_idx].cells[2], co.get("blooms_level") or co.get("bloom_level", "Understand"))

    # Table 3: Detailed Syllabus Table (Dynamic module rows before Total row)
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

    tot_hours = 0
    if canonical_modules:
        for idx, m in enumerate(canonical_modules):
            r_idx = idx + 1
            if r_idx < len(t3.rows) - 1:
                m_title = m.get("title") or f"Module {idx+1}"
                m_hrs = int(m.get("hours") or 0)
                tot_hours += m_hrs
                topics_list = m.get("topics") or []
                content_desc = m.get("content") or (", ".join(topics_list) if topics_list else "NA")
                set_cell_text(t3.rows[r_idx].cells[0], str(idx + 1))
                set_cell_text(t3.rows[r_idx].cells[1], m_title)
                set_cell_text(t3.rows[r_idx].cells[2], content_desc)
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

    # Derived curriculum mappings single source of truth
    derived = context.get("derived_mappings")
    if not derived:
        from app.services.catalogue_service import get_catalogue
        from app.services.mapping_engine import draft_evidence_chain, derive_curriculum_mappings
        prog = (context.get("course") or {}).get("program") or context.get("program")
        cat = get_catalogue(prog)
        if cat:
            chain = context.get("curriculum_mapping") or draft_evidence_chain(context, cat)
            derived = derive_curriculum_mappings(chain, context, cat)
            context["derived_mappings"] = derived

    # Performance Indicators: paragraphs 22-32 (only PIs actually used in this course from catalogue)
    active_pis = derived.get("active_pis", []) if derived else []
    for idx in range(11):
        p_idx = 22 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(active_pis):
                pi_item = active_pis[idx]
                bl = str(pi_item.get("blooms_level") or "Apply").title()
                doc.paragraphs[p_idx].text = f"PI {pi_item['id']} {bl}: {pi_item.get('text', '')}"
            else:
                doc.paragraphs[p_idx].text = "" if active_pis else ("-" if idx == 0 else "")

    # Table 5: CO to LO mapping (identical to AAP Table 7)
    co_to_los = derived.get("co_to_los", {}) if derived else {}
    t5 = doc.tables[5]
    for idx in range(6):
        r_idx = idx + 1
        if r_idx < len(t5.rows):
            co_id = f"CO{idx+1}"
            if idx < len(cos):
                co = cos[idx]
                co_id = co.get("co_id", f"CO{idx+1}")
            los_str = co_to_los.get(co_id, "-")
            set_cell_text(t5.rows[r_idx].cells[0], co_id)
            set_cell_text(t5.rows[r_idx].cells[1], los_str)

    # Table 6: CO to PO Matrix - single shared function with AAP (identical values)
    t6 = doc.tables[6]
    po_dict, pso_dict = get_shared_co_matrices(context)
    for r_idx in range(2, 8):
        co_key = f"CO{r_idx - 1}"
        m = po_dict.get(co_key, {})
        for po_num in range(1, 13):
            val = m.get(f"PO{po_num}")
            if val is not None and str(val).strip() not in ("", "None", "-", "NA", "0"):
                val_str = str(val).strip()
                set_cell_text(t6.rows[r_idx].cells[po_num], val_str)
            else:
                set_cell_text(t6.rows[r_idx].cells[po_num], "-")

    # Table 7: CO to PSO Matrix - single shared function with AAP (identical values)
    t7 = doc.tables[7]
    for r_idx in range(1, 7):
        co_key = f"CO{r_idx}"
        m = pso_dict.get(co_key, {})
        for pso_num in range(1, 5):
            val = m.get(f"PSO{pso_num}")
            if val is not None and str(val).strip() not in ("", "None", "-", "NA", "0"):
                val_str = str(val).strip()
                set_cell_text(t7.rows[r_idx].cells[pso_num], val_str)
            else:
                set_cell_text(t7.rows[r_idx].cells[pso_num], "-")

    # Textbooks & References in body paragraphs (STRICT GROUNDING: only from uploaded syllabus)
    tb_data = ds_secs.get("textbooks")
    raw_tb = tb_data if tb_data is not None else context.get("textbooks")
    raw_ref = context.get("references")

    if isinstance(raw_tb, dict):
        textbooks = raw_tb.get("textbooks") or []
        references = raw_tb.get("reference_books") or raw_ref or []
    elif isinstance(raw_tb, list):
        textbooks = raw_tb
        references = raw_ref or []
    else:
        textbooks = []
        references = raw_ref or []

    if isinstance(references, dict):
        references = references.get("reference_books") or references.get("references") or []
    if not isinstance(textbooks, list):
        textbooks = []
    if not isinstance(references, list):
        references = []

    # Clean & filter notes/test files
    draft_files = [f.get("filename") for f in (context.get("uploaded_files") or []) if isinstance(f, dict)]
    clean_textbooks = [t for t in textbooks if not is_uploaded_notes_or_test_file(t, draft_files)]
    clean_references = [r for r in references if not is_uploaded_notes_or_test_file(r, draft_files)]

    for idx in range(6):
        p_idx = 41 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(clean_textbooks):
                parsed = parse_textbook_citation(clean_textbooks[idx])
                parts = [parsed["title"]]
                if parsed["authors"] != "NA":
                    parts.append(parsed["authors"])
                if parsed["publisher"] != "NA":
                    parts.append(parsed["publisher"])
                if parsed["edition"] != "NA":
                    parts.append(parsed["edition"])
                if parsed["year"] != "NA":
                    parts.append(parsed["year"])
                doc.paragraphs[p_idx].text = f"{idx+1}. {', '.join(parts)}"
            elif idx == 0 and not clean_textbooks:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    for idx in range(3):
        p_idx = 48 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(clean_references):
                parsed = parse_textbook_citation(clean_references[idx])
                parts = [parsed["title"]]
                if parsed["authors"] != "NA":
                    parts.append(parsed["authors"])
                if parsed["publisher"] != "NA":
                    parts.append(parsed["publisher"])
                if parsed["edition"] != "NA":
                    parts.append(parsed["edition"])
                if parsed["year"] != "NA":
                    parts.append(parsed["year"])
                doc.paragraphs[p_idx].text = f"{idx+1}. {', '.join(parts)}"
            elif idx == 0 and not clean_references:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    # Online references: strictly legitimate links or explicit online resources (never raw dicts or uploaded notes!)
    raw_online = ds_secs.get("online_resources") or context.get("online_references") or []
    online_candidates = []
    if isinstance(raw_online, list):
        for r in raw_online:
            if isinstance(r, dict):
                r_title = r.get("title") or r.get("url") or ""
                r_url = r.get("url") or ""
                r_disp = f"{r_title} - {r_url}".strip(" -")
            else:
                r_disp = str(r).strip()
            if r_disp and not is_uploaded_notes_or_test_file(r_disp, draft_files):
                online_candidates.append(r_disp)

    for r in clean_references:
        r_str = r.get("title", "") if isinstance(r, dict) else str(r)
        if any(kw in r_str.lower() for kw in ("http://", "https://", "www.", "nptel", "coursera")):
            if not is_uploaded_notes_or_test_file(r_str, draft_files) and r_str not in online_candidates:
                online_candidates.append(r_str)

    for idx in range(8):
        p_idx = 52 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(online_candidates):
                doc.paragraphs[p_idx].text = f"{idx+1}. {online_candidates[idx]}"
            elif idx == 0 and not online_candidates:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    # Table 8: Annexure Assessment Criteria
    t8 = doc.tables[8]
    annexure_data = ds_secs.get("annexure") or context.get("annexure") or context.get("learning_outcomes_criteria") or []
    for idx in range(6):
        r_idx = idx + 1
        if r_idx < len(t8.rows):
            if idx < len(annexure_data):
                item = annexure_data[idx]
                if isinstance(item, dict):
                    set_cell_text(t8.rows[r_idx].cells[0], _safe_str(item.get("lo"), f"LO {idx+1}"))
                    set_cell_text(t8.rows[r_idx].cells[1], _safe_str(item.get("criteria"), "NA"))
                    set_cell_text(t8.rows[r_idx].cells[2], _safe_str(item.get("evaluated_in"), "ISA, MSE, ESE"))
                else:
                    set_cell_text(t8.rows[r_idx].cells[0], f"LO {idx+1}")
                    set_cell_text(t8.rows[r_idx].cells[1], str(item))
                    set_cell_text(t8.rows[r_idx].cells[2], "ISA, MSE, ESE")
            else:
                set_cell_text(t8.rows[r_idx].cells[0], "NA")
                set_cell_text(t8.rows[r_idx].cells[1], "NA")
                set_cell_text(t8.rows[r_idx].cells[2], "NA")

    # Scrub residual template strings
    dept = course.get("department") or course.get("program") or course.get("branch") or ""
    scrub_template_residuals(doc, course_name, course_code, faculty_name, semester=semester, department=dept)

    # Universal anti-leak sanitizer
    sanitize_document_text(doc)

    doc.save(str(output_path))
    return output_path
