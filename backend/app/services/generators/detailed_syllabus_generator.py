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
)


def _safe_str(val: Any, default: str = "NA") -> str:
    if val is None:
        return default
    s = str(val).strip()
    return s if s else default


def fill_detailed_syllabus_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills detailed syllabus.docx in place with exact VIT styling and layout."""
    doc = prepare_document_from_template("detailed_syllabus", output_path)

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Text, Web & Social Media Analytics")
    course_code = _safe_str(course.get("course_code"), "IT41T")
    semester = _safe_str(course.get("semester"), "7")
    vertical = _safe_str(course.get("vertical"), "Program Elective")
    prereqs = _safe_str(course.get("prerequisites"), "Basic Programming, Data Structures and Algorithms")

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

    # Table 0: Course Scheme
    t0 = doc.tables[0]
    set_cell_text(t0.rows[2].cells[0], course_code)
    set_cell_text(t0.rows[3].cells[0], f"{course_code}P" if not course_code.endswith("P") else course_code)

    # Table 1: Assessment Guidelines
    t1 = doc.tables[1]
    set_cell_text(t1.rows[1].cells[0], f"Theory ({course_code})")
    set_cell_text(t1.rows[2].cells[0], f"Practical ({course_code}P)")

    # Table 2: Course Outcomes Table
    t2 = doc.tables[2]
    cos = context.get("course_outcomes", []) or []
    for idx, co in enumerate(cos[:6]):
        r_idx = idx + 1
        if r_idx < len(t2.rows):
            set_cell_text(t2.rows[r_idx].cells[0], co.get("co_id", f"CO{idx+1}"))
            set_cell_text(t2.rows[r_idx].cells[1], co.get("statement", ""))
            set_cell_text(t2.rows[r_idx].cells[2], co.get("blooms_level") or co.get("bloom_level", "Understand"))

    # Table 3: Detailed Syllabus Table
    t3 = doc.tables[3]
    modules = context.get("modules") or (context.get("parsed_syllabus") or {}).get("modules") or []
    for idx, m in enumerate(modules[:6]):
        r_idx = idx + 1
        if r_idx < len(t3.rows):
            m_title = m.get("title") or m.get("module_name") or f"Module {idx+1}"
            m_hrs = str(m.get("hours") or m.get("teaching_hrs") or 5)
            content_desc = m.get("content") or m.get("topics") or f"Topics and practical techniques of {m_title}"
            set_cell_text(t3.rows[r_idx].cells[0], str(idx + 1))
            set_cell_text(t3.rows[r_idx].cells[1], m_title)
            set_cell_text(t3.rows[r_idx].cells[2], content_desc)
            set_cell_text(t3.rows[r_idx].cells[3], m_hrs)

    # Table 4: Suggested List of Practicals
    t4 = doc.tables[4]
    practicals = context.get("lab_practicals") or context.get("practicals") or []
    for idx, p in enumerate(practicals[:12]):
        r_idx = idx + 1
        if r_idx < len(t4.rows):
            p_title = p.get("title") or p.get("experiment_name") if isinstance(p, dict) else str(p)
            set_cell_text(t4.rows[r_idx].cells[0], f"{idx+1}.")
            set_cell_text(t4.rows[r_idx].cells[1], p_title)

    # Table 5: CO to LO mapping
    t5 = doc.tables[5]
    for idx, co in enumerate(cos[:6]):
        r_idx = idx + 1
        if r_idx < len(t5.rows):
            set_cell_text(t5.rows[r_idx].cells[0], co.get("co_id", f"CO{idx+1}"))
            los = co.get("mapped_los") or f"{idx+1}.1, {idx+1}.2, {idx+1}.3"
            if isinstance(los, list):
                los = ", ".join(str(x) for x in los)
            set_cell_text(t5.rows[r_idx].cells[1], str(los))

    # Table 6: CO to PO Matrix
    t6 = doc.tables[6]
    co_po = context.get("co_po_mapping", []) or []
    po_map_dict = {item.get("co_id", f"CO{idx+1}"): item.get("mappings", {}) for idx, item in enumerate(co_po)}
    for r_idx in range(2, 8):
        co_key = f"CO{r_idx - 1}"
        m = po_map_dict.get(co_key, {})
        for po_num in range(1, 13):
            val = m.get(f"PO{po_num}") or m.get(f"po{po_num}")
            if val is not None and str(val).strip() != "":
                val_str = f"{val}/45" if "/" not in str(val) and str(val) != "-" else str(val)
                set_cell_text(t6.rows[r_idx].cells[po_num], val_str)

    # Table 7: CO to PSO Matrix
    t7 = doc.tables[7]
    co_pso = context.get("co_pso_mapping", []) or []
    pso_map_dict = {item.get("co_id", f"CO{idx+1}"): item.get("mappings", {}) for idx, item in enumerate(co_pso)}
    for r_idx in range(1, 7):
        co_key = f"CO{r_idx}"
        m = pso_map_dict.get(co_key, {})
        for pso_num in range(1, 5):
            val = m.get(f"PSO{pso_num}") or m.get(f"pso{pso_num}")
            if val is not None and str(val).strip() != "":
                val_str = f"{val}/45" if "/" not in str(val) and str(val) != "-" else str(val)
                set_cell_text(t7.rows[r_idx].cells[pso_num], val_str)

    # Table 8: Annexure
    t8 = doc.tables[8]
    annexure_data = context.get("annexure") or context.get("learning_outcomes_criteria") or []
    for idx, item in enumerate(annexure_data[:6]):
        r_idx = idx + 1
        if r_idx < len(t8.rows):
            if isinstance(item, dict):
                set_cell_text(t8.rows[r_idx].cells[0], _safe_str(item.get("lo"), f"LO {idx+1}"))
                set_cell_text(t8.rows[r_idx].cells[1], _safe_str(item.get("criteria"), "Criteria details"))
                set_cell_text(t8.rows[r_idx].cells[2], _safe_str(item.get("evaluated_in"), "ISA, MSE, ESE"))

    doc.save(str(output_path))
    return output_path
