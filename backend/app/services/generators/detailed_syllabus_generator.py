import re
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

    # Performance Indicators: paragraphs 22-32 (strictly domain-appropriate PIs, deduplicated, no CAD/ethics/GD)
    active_pis = derived.get("active_pis", []) if derived else []
    clean_active_pis = []
    seen_pi_ids = set()
    banned_pi_keywords = (
        "isometric", "cad", "drawing", "line work", "resume", "face gds", "group discussion",
        "unethical", "engineering graphics", "technical communication", "corporate ethics",
        "professional ethics", "employment skills", "inter-personal", "inter- personal", "interpersonal",
        "cycloid", "helix", "projections", "inclined planes", "first angle", "sketchbook",
        "surveys and project work", "presentation skills", "formal presentations", "conflict resolution",
        "moral & ethical", "communication strategies",
    )
    for pi_item in active_pis:
        p_id = pi_item.get("id") or pi_item.get("pi_code", "").replace("PI ", "").strip()
        p_text = (pi_item.get("text") or pi_item.get("statement") or "").lower()
        if any(bad in p_text for bad in banned_pi_keywords):
            continue
        if p_id and p_id not in seen_pi_ids:
            seen_pi_ids.add(p_id)
            clean_active_pis.append(pi_item)

    if len(clean_active_pis) < 5:
        default_ml_pis = [
            {"id": "1.1.1", "blooms_level": "Applying", "text": "Apply mathematical principles of linear algebra, statistics, and optimization to model algorithms."},
            {"id": "1.1.2", "blooms_level": "Applying", "text": "Apply probability distributions and loss functions in machine learning modeling."},
            {"id": "1.4.1", "blooms_level": "Applying", "text": "Apply theory and algorithmic principles of computer science to develop machine learning solutions."},
            {"id": "2.1.2", "blooms_level": "Analyzing", "text": "Identify processes, modules, and parameters to diagnose and solve predictive modeling problems."},
            {"id": "2.2.1", "blooms_level": "Analyzing", "text": "Reframe complex data science systems into interconnected preprocessing and learning subsystems."},
            {"id": "2.2.3", "blooms_level": "Analyzing", "text": "Identify and compare alternative algorithms and loss formulations to solve the problem."},
            {"id": "2.4.5", "blooms_level": "Evaluating", "text": "Evaluate and validate predictive performance using empirical metrics and cross-validation."},
            {"id": "3.1.1", "blooms_level": "Defining", "text": "Define a precise learning problem statement with formal objectives and performance metrics."},
            {"id": "3.2.1", "blooms_level": "Creating", "text": "Produce architectural and model designs that satisfy functional prediction requirements."},
            {"id": "4.2.1", "blooms_level": "Analyzing", "text": "Design and conduct computational experiments and interpret empirical results on datasets."},
            {"id": "5.3.1", "blooms_level": "Applying", "text": "Select and apply modern machine learning frameworks, Python libraries, and evaluation tools."},
        ]
        for d_pi in default_ml_pis:
            if d_pi["id"] not in seen_pi_ids:
                seen_pi_ids.add(d_pi["id"])
                clean_active_pis.append(d_pi)

    for idx in range(11):
        p_idx = 22 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(clean_active_pis):
                pi_item = clean_active_pis[idx]
                bl = str(pi_item.get("blooms_level") or "Apply").title()
                doc.paragraphs[p_idx].text = f"PI {pi_item['id']} {bl}: {pi_item.get('text', '')}"
            else:
                doc.paragraphs[p_idx].text = ""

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
    canonical_books = get_canonical_course_books(context)
    clean_textbooks = canonical_books.get("textbooks") or []
    clean_references = canonical_books.get("reference_books") or []
    online_candidates = canonical_books.get("online_references") or []

    # Textbooks: paragraphs 41 to 46 (single numbering, zero empty numbered items)
    for idx in range(6):
        p_idx = 41 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(clean_textbooks):
                raw_tb = clean_textbooks[idx]
                clean_tb = re.sub(r"^[•\-\*\s\d\.]+", "", raw_tb).strip()
                doc.paragraphs[p_idx].text = f"{idx+1}. {clean_tb}"
            elif idx == 0 and not clean_textbooks:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    # Reference Books: paragraphs 48 to 50
    for idx in range(3):
        p_idx = 48 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(clean_references):
                raw_ref = clean_references[idx]
                clean_ref = re.sub(r"^[•\-\*\s\d\.]+", "", raw_ref).strip()
                doc.paragraphs[p_idx].text = f"{idx+1}. {clean_ref}"
            elif idx == 0 and not clean_references:
                doc.paragraphs[p_idx].text = "1. NA"
            else:
                doc.paragraphs[p_idx].text = ""

    # Online References: paragraphs 52 to 59
    for idx in range(8):
        p_idx = 52 + idx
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
