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


def fill_detailed_syllabus_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills detailed syllabus.docx in place with exact VIT styling and layout."""
    doc = prepare_document_from_template("detailed_syllabus", output_path)

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Course Name")
    course_code = _safe_str(course.get("course_code"), "CS101")
    semester = _safe_str(course.get("semester"), "V")
    vertical = _safe_str(course.get("vertical"), "Program Core")
    prereqs = _safe_str(course.get("prerequisites"), "Basic Programming, Data Structures and Algorithms")
    faculty_name = _safe_str(course.get("faculty_list") or course.get("faculty_name"), "Course Faculty")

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
    if len(doc.paragraphs) > 11:
        doc.paragraphs[11].text = f"This course on {course_name} ({course_code}) provides comprehensive coverage of modern principles, architectural paradigms, and real-world applied problem-solving."
    objectives = context.get("course_objectives") or [
        f"To introduce the foundational concepts, theoretical models, and practical paradigms of {course_name}.",
        f"To develop analytical skills for designing, implementing, and optimizing algorithmic solutions in {course_name}.",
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

    # Table 2: Course Outcomes Table
    t2 = doc.tables[2]
    cos = context.get("course_outcomes", []) or [
        {"co_id": f"CO{i}", "statement": f"Master core principles and applied methods of {course_name} Module {i}.", "blooms_level": "Apply"}
        for i in range(1, 7)
    ]
    for idx, co in enumerate(cos[:6]):
        r_idx = idx + 1
        if r_idx < len(t2.rows):
            set_cell_text(t2.rows[r_idx].cells[0], co.get("co_id", f"CO{idx+1}"))
            set_cell_text(t2.rows[r_idx].cells[1], co.get("statement", f"Course Outcome {idx+1} for {course_name}"))
            set_cell_text(t2.rows[r_idx].cells[2], co.get("blooms_level") or co.get("bloom_level", "Understand"))

    # Table 3: Detailed Syllabus Table (Dynamic module rows before Total row)
    t3 = doc.tables[3]
    modules = context.get("modules") or (context.get("parsed_syllabus") or {}).get("modules") or [
        {"title": f"Fundamentals of {course_name}", "hours": 6, "content": f"Foundational concepts, models, and core algorithms of {course_name}"},
        {"title": f"Architectures and Subsystems of {course_name}", "hours": 6, "content": f"Subsystem design, execution pipelines, and management routines"},
        {"title": f"Algorithmic Problem Solving in {course_name}", "hours": 6, "content": f"Optimization techniques, computational paradigms, and performance bounds"},
        {"title": f"Concurrency, Reliability and Scalability", "hours": 6, "content": f"High availability, distributed coordination, and trade-off analysis"},
        {"title": f"Security and Protection in {course_name}", "hours": 6, "content": f"Protection domains, security policies, and fault isolation mechanisms"},
        {"title": f"Advanced Trends and Case Studies", "hours": 6, "content": f"Modern enterprise deployments, state-of-the-art architectures, and research frontiers"},
    ]
    tot_hours = 0
    for idx, m in enumerate(modules):
        r_idx = idx + 1
        if r_idx < len(t3.rows) - 1:
            m_title = m.get("title") or m.get("module_name") or f"Module {idx+1}"
            try:
                m_hrs = int(m.get("hours") or m.get("teaching_hrs") or 5)
            except Exception:
                m_hrs = 5
            tot_hours += m_hrs
            content_desc = m.get("content") or m.get("topics") or f"Topics and practical techniques of {m_title}"
            set_cell_text(t3.rows[r_idx].cells[0], str(idx + 1))
            set_cell_text(t3.rows[r_idx].cells[1], m_title)
            set_cell_text(t3.rows[r_idx].cells[2], content_desc)
            set_cell_text(t3.rows[r_idx].cells[3], str(m_hrs))
    if len(t3.rows) > 1:
        set_cell_text(t3.rows[-1].cells[3], str(tot_hours or 36))

    # Table 4: Suggested List of Practicals (overwrite all 12 rows)
    t4 = doc.tables[4]
    practicals = context.get("lab_practicals") or context.get("practicals") or [
        f"Implementation and environment setup for {course_name} workflows",
        f"Core data structures and algorithmic implementations in {course_name}",
        f"Process lifecycle and execution control simulation in {course_name}",
        f"Inter-process communication and synchronization primitives in {course_name}",
        f"Memory management schemes and virtual memory simulation",
        f"File system design, directory structures, and disk scheduling",
        f"Deadlock detection, prevention, and resource allocation graphs",
        f"Benchmarking performance, throughput, and latency in {course_name}",
        f"Concurrency control, multithreading, and race condition resolution",
        f"Security policies, access control lists, and protection models",
        f"Device management and I/O subsystem simulation in {course_name}",
        f"Comprehensive capstone project integrating {course_name} system modules",
    ]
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

    # Textbooks & References in body paragraphs (STRICT GROUNDING: only from uploaded syllabus)
    textbooks = context.get("textbooks") or []
    for idx in range(6):
        p_idx = 41 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(textbooks):
                tb = textbooks[idx]
                tb_title = tb.get("title", str(tb)) if isinstance(tb, dict) else str(tb)
                doc.paragraphs[p_idx].text = f"{idx+1}. {tb_title}"
            elif idx == 0 and not textbooks:
                doc.paragraphs[p_idx].text = "1. NA - Not specified in uploaded syllabus"
            else:
                doc.paragraphs[p_idx].text = ""

    references = context.get("references") or []
    for idx in range(3):
        p_idx = 48 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(references):
                ref = references[idx]
                ref_title = ref.get("title", str(ref)) if isinstance(ref, dict) else str(ref)
                doc.paragraphs[p_idx].text = f"{idx+1}. {ref_title}"
            elif idx == 0 and not references:
                doc.paragraphs[p_idx].text = "1. NA - Not specified in uploaded syllabus"
            else:
                doc.paragraphs[p_idx].text = ""

    # Online references: only if present in uploaded references (e.g. RFC, geeksforgeeks) or context
    online_candidates = [
        str(r) for r in references
        if any(kw in str(r).lower() for kw in ("http", "www", ".org", ".com", ".in", ".edu", "rfc", "ietf", "geeksforgeeks"))
    ]
    for idx in range(8):
        p_idx = 52 + idx
        if p_idx < len(doc.paragraphs):
            if idx < len(online_candidates):
                doc.paragraphs[p_idx].text = f"{idx+1}. {online_candidates[idx]}"
            elif idx == 0 and not online_candidates:
                doc.paragraphs[p_idx].text = "1. NA - Not specified in uploaded syllabus"
            else:
                doc.paragraphs[p_idx].text = ""

    # Table 8: Annexure Assessment Criteria
    t8 = doc.tables[8]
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
        if r_idx < len(t8.rows):
            if isinstance(item, dict):
                set_cell_text(t8.rows[r_idx].cells[0], _safe_str(item.get("lo"), f"LO {idx+1}"))
                set_cell_text(t8.rows[r_idx].cells[1], _safe_str(item.get("criteria"), "Criteria details"))
                set_cell_text(t8.rows[r_idx].cells[2], _safe_str(item.get("evaluated_in"), "ISA, MSE, ESE"))

    # Scrub residual template strings
    scrub_template_residuals(doc, course_name, course_code, faculty_name)

    doc.save(str(output_path))
    return output_path
