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
)


def _safe_str(val: Any, default: str = "NA") -> str:
    if val is None:
        return default
    s = str(val).strip()
    return s if s else default


def fill_handbook_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills hand book.docx in place with exact VIT styling and dynamic module structures."""
    doc = prepare_document_from_template("handbook", output_path)

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Course Name")
    course_code = _safe_str(course.get("course_code"), "CS101")
    faculty_name = _safe_str(course.get("faculty_list") or course.get("faculty_name"), "Course Faculty")

    # Cover page course name and codes
    if len(doc.paragraphs) > 3:
        doc.paragraphs[3].text = course_name
    if len(doc.paragraphs) > 4:
        doc.paragraphs[4].text = f"Course Code : {course_code} and {course_code}P"

    # Table 1: Learning Outcomes & Assessment Criteria
    t1 = doc.tables[1]
    annexure_data = context.get("annexure") or context.get("learning_outcomes_criteria") or [
        {"lo": f"1.1 Explain foundational concepts, models, and architectures of {course_name}.", "criteria": f"Demonstrate clear comprehension of key definitions, workflows, and theoretical bases of {course_name}.", "evaluated_in": "ISA, MSE"},
        {"lo": f"2.1 Apply algorithmic techniques and structured methods to solve problems in {course_name}.", "criteria": f"Design and implement appropriate data handling and computation routines for {course_name}.", "evaluated_in": "ISA, MSE"},
        {"lo": f"3.1 Analyze subsystem performance, resource allocation, and trade-offs in {course_name}.", "criteria": f"Evaluate comparative execution characteristics, latency, and scalability bottlenecks.", "evaluated_in": "ISA, MSE, ESE"},
        {"lo": f"4.1 Synthesize and design integrated architectures conforming to {course_name} standards.", "criteria": f"Formulate and develop modular, robust system components for complex specifications.", "evaluated_in": "ISA, MSE, ESE"},
        {"lo": f"5.1 Evaluate verification strategies, reliability metrics, and security mechanisms.", "criteria": f"Formulate assessment criteria, risk mitigations, and optimization protocols.", "evaluated_in": "ISA, MSE, ESE"},
        {"lo": f"6.1 Investigate contemporary tools, industry frameworks, and advanced trends in {course_name}.", "criteria": f"Review state-of-the-art implementations, literature, and deployment paradigms.", "evaluated_in": "ISA, ESE"},
    ]
    for idx, item in enumerate(annexure_data[:6]):
        r_idx = idx + 1
        if r_idx < len(t1.rows):
            if isinstance(item, dict):
                set_cell_text(t1.rows[r_idx].cells[0], _safe_str(item.get("lo"), f"LO {idx+1}"))
                set_cell_text(t1.rows[r_idx].cells[1], _safe_str(item.get("criteria"), "Criteria details"))

    # Table 2: Syllabus Table (Dynamic module rows)
    t2 = doc.tables[2]
    modules = context.get("modules") or (context.get("parsed_syllabus") or {}).get("modules") or [
        {"title": f"Fundamentals of {course_name}", "hours": 6, "content": f"Foundational concepts, models, and core algorithms of {course_name}"},
        {"title": f"Architectures and Subsystems of {course_name}", "hours": 6, "content": f"Subsystem design, execution pipelines, and management routines"},
        {"title": f"Algorithmic Problem Solving in {course_name}", "hours": 6, "content": f"Optimization techniques, computational paradigms, and performance bounds"},
        {"title": f"Concurrency, Reliability and Scalability", "hours": 6, "content": f"High availability, distributed coordination, and trade-off analysis"},
        {"title": f"Security and Protection in {course_name}", "hours": 6, "content": f"Protection domains, security policies, and fault isolation mechanisms"},
        {"title": f"Advanced Trends and Case Studies", "hours": 6, "content": f"Modern enterprise deployments, state-of-the-art architectures, and research frontiers"},
    ]
    if modules:
        target_count = len(modules)
        current_rows = len(t2.rows) - 1  # excluding header
        while current_rows < target_count:
            clone_table_row(t2, len(t2.rows) - 1)
            current_rows += 1
        while current_rows > target_count and len(t2.rows) > 2:
            remove_row(t2, len(t2.rows) - 1)
            current_rows -= 1

        for idx, m in enumerate(modules):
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
    set_cell_text(t4.rows[1].cells[3], "15")
    set_cell_text(t4.rows[2].cells[3], "20")
    set_cell_text(t4.rows[3].cells[3], "40")

    # Scrub residual template strings
    scrub_template_residuals(doc, course_name, course_code, faculty_name)

    doc.save(str(output_path))
    return output_path
