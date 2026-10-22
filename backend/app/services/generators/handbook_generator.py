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


def fill_handbook_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills hand book.docx in place with exact VIT styling and module structures."""
    doc = prepare_document_from_template("handbook", output_path)

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Text, Web and Social Media Analytics")
    course_code = _safe_str(course.get("course_code"), "IT41T")

    # Cover page course name and codes
    if len(doc.paragraphs) > 3:
        doc.paragraphs[3].text = course_name
    if len(doc.paragraphs) > 4:
        doc.paragraphs[4].text = f"Course Code : {course_code} and {course_code}P"

    # Table 1: Learning Outcomes & Assessment Criteria
    t1 = doc.tables[1]
    annexure_data = context.get("annexure") or context.get("learning_outcomes_criteria") or []
    for idx, item in enumerate(annexure_data[:6]):
        r_idx = idx + 1
        if r_idx < len(t1.rows):
            if isinstance(item, dict):
                set_cell_text(t1.rows[r_idx].cells[0], _safe_str(item.get("lo"), f"LO {idx+1}"))
                set_cell_text(t1.rows[r_idx].cells[1], _safe_str(item.get("criteria"), "Criteria details"))

    # Table 2: Syllabus Table (Proportions & Content)
    t2 = doc.tables[2]
    modules = context.get("modules") or (context.get("parsed_syllabus") or {}).get("modules") or []
    for idx, m in enumerate(modules[:6]):
        r_idx = idx + 1
        if r_idx < len(t2.rows):
            m_title = m.get("title") or m.get("module_name") or f"Module {idx+1}"
            m_hrs = str(m.get("hours") or m.get("teaching_hrs") or 6)
            pct = round(100.0 / max(len(modules), 1))
            m_content = m.get("content") or m.get("topics") or f"Topics and lecture coverage of {m_title}"
            set_cell_text(t2.rows[r_idx].cells[0], str(idx + 1))
            set_cell_text(t2.rows[r_idx].cells[1], m_title)
            set_cell_text(t2.rows[r_idx].cells[2], f"{pct}% {m_hrs} hours of Lectures")
            set_cell_text(t2.rows[r_idx].cells[3], m_content)

    # Table 4: Assessment Scheme
    t4 = doc.tables[4]
    # Keep standard proportions or update
    set_cell_text(t4.rows[1].cells[3], "15")
    set_cell_text(t4.rows[2].cells[3], "20")
    set_cell_text(t4.rows[3].cells[3], "40")

    doc.save(str(output_path))
    return output_path
