import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx
from docx.shared import Pt

from app.services.generators.base_generator import (
    prepare_document_from_template,
    coerce_topics_list,
    set_cell_text,
    clone_table_row,
    remove_row,
    unique_cells,
    scrub_template_residuals,
    get_canonical_modules,
    parse_textbook_citation,
    is_uploaded_notes_or_test_file,
    deduplicate_course_code,
    sanitize_document_text,
    apply_standard_footer,
    render_docx_to_pdf,
    shorten_program_name,
    to_roman_semester,
)



def _safe_str(val: Any, default: str = "NA") -> str:
    if val is None:
        return default
    s = str(val).strip()
    return s if s else default


def add_p(
    doc: docx.Document,
    text: str = "",
    style: str = "Normal",
    bold: bool = False,
    size_pt: Optional[float] = None,
    before_elem: Any = None,
    space_after: float = 3.0,
) -> docx.text.paragraph.Paragraph:
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_after = Pt(space_after)
    if text:
        run = p.add_run(text)
        run.font.name = "Segoe UI"
        if bold:
            run.bold = True
        if size_pt:
            run.font.size = Pt(size_pt)
    if before_elem is not None:
        before_elem.addprevious(p._element)
    return p


def remove_elements_between(start_elem: Any, end_elem: Any, body: Any) -> None:
    to_remove = []
    recording = False
    for child in body:
        if child == start_elem:
            recording = True
            continue
        if child == end_elem:
            break
        if recording:
            to_remove.append(child)
    for elem in to_remove:
        body.remove(elem)


def _generate_module_narratives_llm(
    course_name: str,
    course_code: str,
    modules: List[Dict[str, Any]],
) -> Optional[List[Dict[str, Any]]]:
    """Invokes Groq in a single structured batch request to generate curriculum-grounded narrative if available."""
    try:
        import os
        if os.getenv("TESTING", "0") == "1" or os.getenv("SKIP_LLM_HANDBOOK", "0") == "1":
            return None
        from app.agents.base import request_groq_completion, _parse_json_object
        from app.core.config import settings

        if not getattr(settings, "GROQ_API_KEY", None):
            return None

        prompt = f"""You are a senior VIT curriculum expert.
Generate detailed academic guidance for the course '{course_name}' ({course_code}).
Modules:
{json.dumps([{"module": i+1, "title": m.get("title", f"Module {i+1}"), "content": m.get("content", "")} for i, m in enumerate(modules[:6])], indent=2)}

CRITICAL GROUNDING CONSTRAINT:
Use ONLY the provided course and module titles and topics. Under NO circumstances introduce concepts, terms, protocols, or algorithms from other subjects or unrelated engineering fields. If information for a field is not present in the syllabus, output 'NA'. Keep all learning objectives, lecture plans, and guidance strictly grounded in the module content.

Output a JSON object with this exact structure:
{{
  "modules": [
    {{
      "module_number": 1,
      "learning_objectives": ["Explain...", "Apply...", "Analyze..."],
      "pedagogic_approach": "The module will consist of lectures combining...",
      "guidance_on_lecture_plan": ["Guide point 1", "Guide point 2", "Guide point 3"],
      "task_guidance": "Students must ensure...",
      "private_study_activities": ["Activity 1", "Activity 2", "Activity 3"],
      "minute_paper_topic": "Explain...",
      "design_problem_topic": "Design and implement..."
    }}
  ]
}}"""
        response = request_groq_completion(
            model=settings.GROQ_MODEL,
            messages=[
                {"role": "system", "content": "You are a senior VIT academic curriculum expert. Return strictly valid JSON only. Ground every statement strictly in the provided course module content."},
                {"role": "user", "content": prompt},
            ],
            json_mode=True,
            temperature=0.2,
        )
        data = _parse_json_object(response.choices[0].message.content)
        if data and "modules" in data and len(data["modules"]) >= len(modules[:6]):
            return data["modules"]
    except Exception:
        pass
    return None


def get_module_data(
    m_idx: int,
    course_name: str,
    course_code: str,
    module_info: Dict[str, Any],
    practicals: List[Any],
    cos: List[Any],
    llm_mod_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    k = m_idx + 1
    m_title = module_info.get("title") or module_info.get("module_name") or f"Module {k}"
    m_hrs = int(module_info.get("hours") or module_info.get("teaching_hrs") or 6)
    topics_list = coerce_topics_list(module_info.get("topics"))
    m_content = module_info.get("content") or (", ".join(topics_list) if topics_list else f"Core principles of {m_title}")

    if topics_list:
        raw_topics = topics_list
    else:
        raw_topics = [t.strip() for t in re.split(r"[,;\n]\s*", m_content) if t.strip()]

    if not raw_topics:
        raw_topics = [m_title]

    subtopics = []
    for s_i, st in enumerate(raw_topics[:4]):
        subtopics.append({
            "title": st,
            "concepts": [
                f"Theoretical framework and key definitions of {st}",
                f"Computational complexity, implementation details, and workflow",
                f"Engineering trade-offs and deployment considerations in {course_name}",
            ],
        })

    # Grounded practicals: only from course practicals, else NA
    p1 = "NA - Not specified in syllabus"
    p2 = "NA - Not specified in syllabus"
    if practicals:
        if (m_idx * 2) < len(practicals):
            p1_item = practicals[m_idx * 2]
            p1 = p1_item.get("title", str(p1_item)) if isinstance(p1_item, dict) else str(p1_item)
        if (m_idx * 2 + 1) < len(practicals):
            p2_item = practicals[m_idx * 2 + 1]
            p2 = p2_item.get("title", str(p2_item)) if isinstance(p2_item, dict) else str(p2_item)

    # Learning outcomes: grounded in course outcome or NA (never generic sentences)
    if m_idx < len(cos) and isinstance(cos[m_idx], dict) and cos[m_idx].get("statement"):
        co_stmt = cos[m_idx]["statement"].strip()
        los = [f"CO{m_idx+1}: {co_stmt}"]
    elif module_info.get("outcomes") and isinstance(module_info["outcomes"], list):
        los = [str(o).strip() for o in module_info["outcomes"] if str(o).strip()]
    else:
        los = ["NA"]

    pedagogy = f"The module will consist of {m_hrs} lectures combining conceptual chalkboard walkthroughs, algorithmic analysis, live demonstrations, and active discussion on real-world engineering constraints."
    guidance = [
        f"During lecture sessions, examine core definitions, architecture workflows, and mathematical foundations of {m_title}.",
        f"Work through algorithmic derivations, error handling, and performance metrics.",
        f"Engage in checkpoint evaluations to verify theoretical comprehension before moving to subsequent topics.",
    ]
    task_guidance = f"Students must initialize standard development tools for {course_name}, verify schema inputs, and maintain structured engineering documentation."
    private_study = [
        f"Review reference literature and relevant sections of recommended textbooks on {m_title}.",
        f"Formulate synthesis notes analyzing algorithmic trade-offs and edge cases.",
        f"Implement exercises to evaluate empirical behavior on test datasets.",
    ]
    minute_paper_topic = f"Explain the underlying mechanics and functional trade-offs of {subtopics[0]['title']}."
    design_problem_topic = f"Formulate pseudocode and an architectural design addressing real-world constraints for {subtopics[min(1, len(subtopics)-1)]['title']}."

    # Enrich from LLM if available
    if llm_mod_data:
        if llm_mod_data.get("learning_objectives") and len(llm_mod_data["learning_objectives"]) >= 1:
            los = llm_mod_data["learning_objectives"][:3]
        if llm_mod_data.get("pedagogic_approach"):
            pedagogy = llm_mod_data["pedagogic_approach"]
        if llm_mod_data.get("guidance_on_lecture_plan") and len(llm_mod_data["guidance_on_lecture_plan"]) >= 2:
            guidance = llm_mod_data["guidance_on_lecture_plan"][:3]
        if llm_mod_data.get("task_guidance"):
            task_guidance = llm_mod_data["task_guidance"]
        if llm_mod_data.get("private_study_activities") and len(llm_mod_data["private_study_activities"]) >= 2:
            private_study = llm_mod_data["private_study_activities"][:3]
        if llm_mod_data.get("minute_paper_topic"):
            minute_paper_topic = llm_mod_data["minute_paper_topic"]
        if llm_mod_data.get("design_problem_topic"):
            design_problem_topic = llm_mod_data["design_problem_topic"]

    return {
        "k": k,
        "title": m_title,
        "hours": m_hrs,
        "content": m_content,
        "subtopics": subtopics,
        "p1": p1,
        "p2": p2,
        "los": los,
        "pedagogy": pedagogy,
        "guidance": guidance,
        "task_guidance": task_guidance,
        "private_study": private_study,
        "minute_paper_topic": minute_paper_topic,
        "design_problem_topic": design_problem_topic,
    }



def insert_topic_part1(doc: docx.Document, m_data: Dict[str, Any], before_elem: Any) -> None:
    k = m_data["k"]
    m_title = m_data["title"]

    add_p(doc, f"Topic {k} : {m_title}", style="Normal", bold=True, size_pt=14, before_elem=before_elem, space_after=6)
    add_p(doc, f"{k}.1 Learning Objectives", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, f"This module provides foundational knowledge and applied techniques for {m_title}. On completion of this topic, students will be able to:", style="Normal", before_elem=before_elem, space_after=3)
    for lo in m_data["los"]:
        add_p(doc, lo, style="List Paragraph", before_elem=before_elem, space_after=2)

    add_p(doc, f"{k}.2 Pedagogic Approach", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, m_data["pedagogy"], style="Normal", before_elem=before_elem, space_after=4)

    add_p(doc, f"{k}.3 Timings", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, f"The structure of this topic and suggested time breakdown is as follows:", style="Normal", before_elem=before_elem, space_after=3)


def insert_topic_part2(doc: docx.Document, m_data: Dict[str, Any], course_name: str, before_elem: Any) -> None:
    k = m_data["k"]
    m_title = m_data["title"]

    add_p(doc, f"{k}.4 Lecture Notes", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, f"The following is an outline of the material to be covered during the lectures for {m_title}:", style="Normal", before_elem=before_elem, space_after=3)
    add_p(doc, f"The structure of this topic is as follows:", style="Normal", before_elem=before_elem, space_after=3)

    for s_idx, st in enumerate(m_data["subtopics"]):
        add_p(doc, f"{k}.4.{s_idx+1} {st['title']}", style="Normal", bold=True, size_pt=11, before_elem=before_elem, space_after=2)
        for c in st["concepts"]:
            add_p(doc, c, style="List Paragraph", before_elem=before_elem, space_after=2)

    add_p(doc, f"{k}.4.1 Guidance on Lecture Plan", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    for g in m_data["guidance"]:
        add_p(doc, g, style="List Paragraph", before_elem=before_elem, space_after=2)

    add_p(doc, f"{k}.5 Laboratory Sessions", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, f"The laboratory time allocation for this topic is 4 hours.", style="Normal", before_elem=before_elem, space_after=3)
    add_p(doc, f"Exercise 1", style="Normal", bold=True, before_elem=before_elem, space_after=2)
    add_p(doc, f"Problem Statement: {m_data['p1']}. Students will configure the required dataset, write clean and modular code, and validate correctness against benchmark test suites.", style="Normal", before_elem=before_elem, space_after=3)
    add_p(doc, f"Exercise 2", style="Normal", bold=True, before_elem=before_elem, space_after=2)
    add_p(doc, f"Problem Statement: {m_data['p2']}. Students will perform comparative analysis, record execution metrics, and document experimental conclusions.", style="Normal", before_elem=before_elem, space_after=4)

    add_p(doc, f"{k}.5.1 Task Guidance", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, m_data["task_guidance"], style="Normal", before_elem=before_elem, space_after=4)

    add_p(doc, f"{k}.6 Private Study Activities", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, f"Assignments 1 and 2 will be based on {m_title}. In addition to the assignments, students should perform the following self-directed activities:", style="Normal", before_elem=before_elem, space_after=3)
    for a in m_data["private_study"]:
        add_p(doc, a, style="List Paragraph", before_elem=before_elem, space_after=2)

    add_p(doc, f"Assignment 1: Conceptual Synthesis (Minute Paper)", style="Normal", bold=True, before_elem=before_elem, space_after=2)
    add_p(doc, f"Activity Type: Minute Paper / Conceptual Synthesis", style="Normal", before_elem=before_elem, space_after=2)
    add_p(doc, f"Topic: {m_data['minute_paper_topic']}", style="Normal", before_elem=before_elem, space_after=3)

    add_p(doc, f"Assignment 2: Applied Design Problem", style="Normal", bold=True, before_elem=before_elem, space_after=2)
    add_p(doc, f"Activity Type: Design and Implementation Problem", style="Normal", before_elem=before_elem, space_after=2)
    add_p(doc, f"Topic: {m_data['design_problem_topic']}", style="Normal", before_elem=before_elem, space_after=4)

    add_p(doc, f"{k}.6.1 Private Study Follow-up", style="Normal", bold=True, size_pt=12, before_elem=before_elem, space_after=4)
    add_p(doc, f"Private Study Follow-up: Faculty will review completed assignments during tutorial sessions, provide individualized formative feedback, and resolve conceptual questions in subsequent lecture reviews.", style="Normal", before_elem=before_elem, space_after=6)


def fill_handbook_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills hand book.docx in place with exact VIT styling, removing all template sample content and injecting real course curriculum."""
    doc = prepare_document_from_template("handbook", output_path)
    body = doc._body._element

    hb_secs = context.get("handbook_sections") or {}

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Course Name")
    course_code = deduplicate_course_code(_safe_str(course.get("course_code"), "CS101"))
    if "cover" in hb_secs and isinstance(hb_secs["cover"], dict):
        course_name = _safe_str(hb_secs["cover"].get("course_name"), course_name)
        course_code = deduplicate_course_code(_safe_str(hb_secs["cover"].get("course_code"), course_code))

    faculty_name = _safe_str(course.get("faculty_list") or course.get("faculty_name"), "Course Faculty")
    modules = get_canonical_modules(context)
    cos = context.get("course_outcomes") or []
    practicals = context.get("lab_practicals") or context.get("practicals") or []
    textbooks = context.get("textbooks") or (context.get("parsed_syllabus") or {}).get("textbooks") or []
    references = context.get("references") or (context.get("parsed_syllabus") or {}).get("references") or []



    # 1. Cover Page - Course Code shows only the real code(s) once
    if len(doc.paragraphs) > 3:
        doc.paragraphs[3].text = course_name
    if len(doc.paragraphs) > 4:
        doc.paragraphs[4].text = f"Course Code : {course_code}"

    # 2. Table 0: Table of Contents
    # The TOC has exactly as many Topic blocks as modules, populated with real module/topic titles and computed page numbers
    t0 = doc.tables[0]
    num_mods = min(len(modules), 6) if modules else 1
    for idx in range(num_mods):
        k = idx + 1
        m = modules[idx] if idx < len(modules) else {}
        m_title = m.get("title") or m.get("module_name") or f"Module {k}"
        title_row_idx = 12 + (k - 1) * 10
        start_page = 6 + (k - 1) * 3
        if title_row_idx < len(t0.rows):
            r = t0.rows[title_row_idx]
            set_cell_text(r.cells[0], f"Topic {k}")
            set_cell_text(r.cells[1], f"Topic {k}")
            set_cell_text(r.cells[2], m_title)
            set_cell_text(r.cells[3], str(start_page))

        # Populate exact Topic k body sub-sections so every TOC row matches its real heading in the document
        sub_items = [
            (f"{k}.1", "Learning Objectives", str(start_page)),
            (f"{k}.2", "Pedagogic Approach", str(start_page)),
            (f"{k}.3", "Timings", str(start_page)),
            (f"{k}.4", "Lecture Notes", str(start_page)),
            ("", f"{k}.4.1 Guidance on Lecture Plan", str(start_page + 1)),
            (f"{k}.5", "Laboratory Sessions", str(start_page + 1)),
            ("", f"{k}.5.1 Task Guidance", str(start_page + 2)),
            (f"{k}.6", "Private Study Activities", str(start_page + 2)),
        ]

        for sub_i, item_data in enumerate(sub_items):
            sub_row_idx = title_row_idx + 1 + sub_i
            if sub_row_idx < len(t0.rows):
                sr = t0.rows[sub_row_idx]
                num_str = item_data[0]
                sub_name = item_data[1]
                page_str = item_data[2] if len(item_data) > 2 else str(start_page)
                set_cell_text(sr.cells[1], num_str)
                set_cell_text(sr.cells[2], sub_name)
                set_cell_text(sr.cells[3], page_str)

    # Truncate TOC so it has exactly as many Topic blocks as modules
    keep_rows_limit = 12 + (num_mods - 1) * 10 + 9
    while len(t0.rows) > keep_rows_limit:
        remove_row(t0, len(t0.rows) - 1)

    # 3. Section 1 Overview & Narrative
    if "overview" in hb_secs and isinstance(hb_secs["overview"], dict) and hb_secs["overview"].get("overview_text"):
        if len(doc.paragraphs) > 38:
            doc.paragraphs[38].text = hb_secs["overview"]["overview_text"]
    elif len(doc.paragraphs) > 38:
        doc.paragraphs[38].text = (
            f"This course on {course_name} ({course_code}) provides comprehensive coverage of modern principles, "
            f"theoretical foundations, fundamental principles, and applied domain implementations. "
            f"The curriculum is designed to balance theoretical rigor with practical problem-solving skills."
        )

    # Table 1: Learning Outcomes & Assessment Criteria
    t1 = doc.tables[1]
    if "learning_outcomes_criteria" in hb_secs and isinstance(hb_secs["learning_outcomes_criteria"], list):
        loc_rows = hb_secs["learning_outcomes_criteria"]
        target_loc = len(loc_rows)
        curr_loc = len(t1.rows) - 1
        while curr_loc < target_loc:
            clone_table_row(t1, len(t1.rows) - 1)
            curr_loc += 1
        while curr_loc > target_loc and len(t1.rows) > 2:
            remove_row(t1, len(t1.rows) - 1)
            curr_loc -= 1
        for idx, item in enumerate(loc_rows):
            r_idx = idx + 1
            if r_idx < len(t1.rows):
                lo = item.get("learning_outcome") or ""
                cr = item.get("assessment_criteria") or ""
                set_cell_text(t1.rows[r_idx].cells[0], _safe_str(lo))
                set_cell_text(t1.rows[r_idx].cells[1], _safe_str(cr))
    else:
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

        derived_loc = derived.get("handbook_outcomes_criteria") if derived else None
        if derived_loc and isinstance(derived_loc, list) and len(derived_loc) > 0:
            target_loc = len(derived_loc)
            curr_loc = len(t1.rows) - 1
            while curr_loc < target_loc:
                clone_table_row(t1, len(t1.rows) - 1)
                curr_loc += 1
            while curr_loc > target_loc and len(t1.rows) > 2:
                remove_row(t1, len(t1.rows) - 1)
                curr_loc -= 1
            for idx, item in enumerate(derived_loc):
                r_idx = idx + 1
                if r_idx < len(t1.rows):
                    lo = item.get("learning_outcome") or ""
                    cr = item.get("assessment_criteria") or "NA"
                    set_cell_text(t1.rows[r_idx].cells[0], _safe_str(lo))
                    set_cell_text(t1.rows[r_idx].cells[1], _safe_str(cr))
        else:
            annexure_data = context.get("annexure") or context.get("learning_outcomes_criteria") or []
            target_loc = len(cos) if cos else (len(annexure_data) if annexure_data else 6)
            curr_loc = len(t1.rows) - 1
            while curr_loc < target_loc:
                clone_table_row(t1, len(t1.rows) - 1)
                curr_loc += 1
            while curr_loc > target_loc and len(t1.rows) > 2:
                remove_row(t1, len(t1.rows) - 1)
                curr_loc -= 1
            for idx in range(target_loc):
                r_idx = idx + 1
                if r_idx < len(t1.rows):
                    co_stmt = cos[idx].get("statement") if idx < len(cos) else None
                    an_item = annexure_data[idx] if idx < len(annexure_data) else None
                    lo_text = (an_item.get("lo") if isinstance(an_item, dict) else None) or (f"CO{idx+1}: {co_stmt}" if co_stmt else f"LO {idx+1}")
                    crit_text = (an_item.get("criteria") if isinstance(an_item, dict) else None) or "NA"
                    set_cell_text(t1.rows[r_idx].cells[0], _safe_str(lo_text))
                    set_cell_text(t1.rows[r_idx].cells[1], _safe_str(crit_text))

    # Table 2: Syllabus Table
    t2 = doc.tables[2]
    syl_rows = hb_secs.get("syllabus_table")
    if not syl_rows or not isinstance(syl_rows, list) or len(syl_rows) == 0:
        syl_rows = []
        if modules:
            total_mod_hrs = sum(int(m.get("hours") or 0) for m in modules) or 45
            for idx, m in enumerate(modules):
                m_title = m.get("title") or f"Module {idx+1}"
                m_hrs = int(m.get("hours") or 0)
                pct = round((m_hrs / total_mod_hrs) * 100.0) if total_mod_hrs > 0 else round(100.0 / len(modules))
                m_topics_list = coerce_topics_list(m.get("topics"))
                m_content = m.get("content") or (", ".join(m_topics_list) if m_topics_list else f"Topics and lecture coverage of {m_title}")
                syl_rows.append({
                    "topic_no": idx + 1,
                    "title": m_title,
                    "proportion": f"{pct}% {m_hrs} hours of Lectures",
                    "content": m_content,
                })

    target_syl = len(syl_rows) if syl_rows else 1
    curr_syl = len(t2.rows) - 1
    while curr_syl < target_syl:
        clone_table_row(t2, len(t2.rows) - 1)
        curr_syl += 1
    while curr_syl > target_syl and len(t2.rows) > 2:
        remove_row(t2, len(t2.rows) - 1)
        curr_syl -= 1

    if syl_rows:
        for idx, item in enumerate(syl_rows):
            r_idx = idx + 1
            if r_idx < len(t2.rows):
                set_cell_text(t2.rows[r_idx].cells[0], str(item.get("topic_no", idx + 1)))
                set_cell_text(t2.rows[r_idx].cells[1], str(item.get("title", "")))
                set_cell_text(t2.rows[r_idx].cells[2], str(item.get("proportion", "")))
                set_cell_text(t2.rows[r_idx].cells[3], str(item.get("content", "")))
    else:
        if len(t2.rows) > 1:
            set_cell_text(t2.rows[1].cells[0], "1")
            set_cell_text(t2.rows[1].cells[1], "NA")
            set_cell_text(t2.rows[1].cells[2], "NA")
            set_cell_text(t2.rows[1].cells[3], "NA")

    # Section 1 Resources
    if "resources" in hb_secs and isinstance(hb_secs["resources"], dict):
        res = hb_secs["resources"]
        if "lecturer_guide" in res and len(doc.paragraphs) > 49:
            doc.paragraphs[49].text = f"Lecturer Guide: {res['lecturer_guide']}"
        if "course_delivery" in res and len(doc.paragraphs) > 51:
            doc.paragraphs[51].text = f"Course Delivery: {res['course_delivery']}"
        if "student_guide" in res and len(doc.paragraphs) > 53:
            doc.paragraphs[53].text = f"Student Guide: {res['student_guide']}"
        if "lab_facilities" in res and len(doc.paragraphs) > 54:
            doc.paragraphs[54].text = res['lab_facilities']
    else:
        if len(doc.paragraphs) > 49:
            doc.paragraphs[49].text = f"Lecturer Guide: Comprehensive pedagogical notes, lecture delivery outlines, and assessment schemes for {course_name}."
        if len(doc.paragraphs) > 51:
            doc.paragraphs[51].text = f"Course Delivery: Interactive theory lectures, hands-on laboratory exercises, and guided self-study modules."
        if len(doc.paragraphs) > 53:
            doc.paragraphs[53].text = f"Student Guide: Laboratory assignments, practice problems, and reading materials for {course_name}."
        if len(doc.paragraphs) > 54:
            doc.paragraphs[54].text = f"All laboratory sessions require workstations configured with development tools, libraries, and simulation frameworks for {course_name}."


    # Table 3: Suggested Learning Hours
    t3 = doc.tables[3]
    tot_lect = sum(int(m.get("hours") or 0) for m in modules) or 45
    tot_lab = len(practicals) * 2 if practicals else 24
    tot_priv = tot_lect
    grand_tot = tot_lect + tot_lab + 10 + tot_priv
    if len(t3.rows) > 3:
        set_cell_text(t3.rows[3].cells[0], f"{tot_lect}hrs")
        set_cell_text(t3.rows[3].cells[3], f"{tot_lab}hrs")
        set_cell_text(t3.rows[3].cells[4], "10")
        set_cell_text(t3.rows[3].cells[5], f"{tot_priv}")
        set_cell_text(t3.rows[3].cells[6], f"{grand_tot}")

    # Pedagogic Approach - Laboratory (Para 66 - removes "Engineering chemistry Laboratory")
    if len(doc.paragraphs) > 66:
        doc.paragraphs[66].text = (
            f"During these sessions, students work through practical implementations and system design exercises for {course_name}. "
            f"The laboratory methodology focuses on experimental validation, code implementation, and empirical analysis."
        )

    # Table 4: Assessment Scheme
    t4 = doc.tables[4]
    if "assessment_table" in hb_secs and isinstance(hb_secs["assessment_table"], list):
        for idx, row_item in enumerate(hb_secs["assessment_table"]):
            r_idx = idx + 1
            if r_idx < len(t4.rows):
                if isinstance(row_item, dict):
                    pct = str(row_item.get("percentage") or "").replace("%", "")
                    theory = str(row_item.get("theory_marks") or "")
                    practical = str(row_item.get("practical_marks") or "-")
                    if practical.lower() in ("not found in marking scheme", "na"):
                        practical = "-"
                    if pct:
                        set_cell_text(t4.rows[r_idx].cells[2], f"{pct}%" if not pct.endswith("%") else pct)
                    if theory:
                        set_cell_text(t4.rows[r_idx].cells[3], theory)
                    set_cell_text(t4.rows[r_idx].cells[4], practical)
    else:
        set_cell_text(t4.rows[1].cells[3], "15")
        set_cell_text(t4.rows[2].cells[3], "20")
        set_cell_text(t4.rows[3].cells[3], "40")

    # Further Reading List (Paras 86..96) - clean parsed citations, never append 'NA, NA'
    if "further_reading" in hb_secs and isinstance(hb_secs["further_reading"], list) and len(hb_secs["further_reading"]) > 0:
        all_reading = hb_secs["further_reading"]
        num_tb = 2 if len(all_reading) >= 4 else min(len(textbooks) if textbooks else 2, len(all_reading))
        tb_list = all_reading[:num_tb]
        ref_list = all_reading[num_tb:]
    elif isinstance(textbooks, dict):
        tb_list = textbooks.get("textbooks") or []
        ref_list = textbooks.get("reference_books") or references or []
    else:
        tb_list = textbooks or []
        ref_list = references or []

    draft_files = [f.get("filename") for f in (context.get("uploaded_files") or []) if isinstance(f, dict)]
    clean_tb_list = [t for t in tb_list if not is_uploaded_notes_or_test_file(t, draft_files)]
    clean_ref_list = [r for r in ref_list if not is_uploaded_notes_or_test_file(r, draft_files)]

    for i in range(4):
        p_idx = 86 + i
        if p_idx < len(doc.paragraphs):
            if i < len(clean_tb_list):
                parsed = parse_textbook_citation(clean_tb_list[i])
                parts = [parsed["title"]]
                if parsed["authors"] != "NA":
                    parts.append(parsed["authors"])
                if parsed["publisher"] != "NA":
                    parts.append(parsed["publisher"])
                if parsed["edition"] != "NA":
                    parts.append(parsed["edition"])
                if parsed["year"] != "NA":
                    parts.append(parsed["year"])
                doc.paragraphs[p_idx].text = f"{i+1}. {', '.join(parts)}"
            else:
                doc.paragraphs[p_idx].text = f"{i+1}. NA" if (i == 0 and not clean_tb_list) else ""

    for i in range(4):
        p_idx = 93 + i
        if p_idx < len(doc.paragraphs):
            if i < len(clean_ref_list):
                parsed = parse_textbook_citation(clean_ref_list[i])
                parts = [parsed["title"]]
                if parsed["authors"] != "NA":
                    parts.append(parsed["authors"])
                if parsed["publisher"] != "NA":
                    parts.append(parsed["publisher"])
                if parsed["edition"] != "NA":
                    parts.append(parsed["edition"])
                if parsed["year"] != "NA":
                    parts.append(parsed["year"])
                doc.paragraphs[p_idx].text = f"{i+1}. {', '.join(parts)}"
            else:
                doc.paragraphs[p_idx].text = f"{i+1}. NA" if (i == 0 and not clean_ref_list) else ""


    # 4. Update Topic Tables
    tbl_map = [doc.tables[4 + k] for k in range(1, 7)]
    for idx in range(num_mods):
        t_timing = tbl_map[idx]
        k = idx + 1
        m_info = modules[idx] if idx < len(modules) else {}
        m_hrs = int(m_info.get("hours") or m_info.get("teaching_hrs") or 6)
        set_cell_text(t_timing.rows[0].cells[1], f"{m_hrs} hours")
        set_cell_text(t_timing.rows[1].cells[1], "2 hours")
        set_cell_text(t_timing.rows[2].cells[1], f"{m_hrs} hours")

    # Skip external LLM narrative call when module_topic_blocks are already approved/present or offline assembly mode is active
    has_hb_blocks = bool(
        isinstance(hb_secs.get("module_topic_blocks"), list) and len(hb_secs["module_topic_blocks"]) > 0
    )
    llm_modules = (
        []
        if (has_hb_blocks or context.get("_assembly_offline"))
        else _generate_module_narratives_llm(course_name, course_code, modules)
    )
    llm_map = {m.get("module_number", i+1): m for i, m in enumerate(llm_modules) if isinstance(m, dict)} if llm_modules else {}

    # Prepare module datasets for only num_mods
    mod_data = [
        get_module_data(
            idx,
            course_name,
            course_code,
            modules[idx] if idx < len(modules) else {"title": f"Module {idx+1}", "hours": 6},
            practicals,
            cos,
            llm_map.get(idx + 1),
        )
        for idx in range(num_mods)
    ]

    if "module_topic_blocks" in hb_secs and isinstance(hb_secs["module_topic_blocks"], list) and len(hb_secs["module_topic_blocks"]) > 0:
        for i, blk in enumerate(hb_secs["module_topic_blocks"][:num_mods]):
            if i < len(mod_data):
                if blk.get("module_title"):
                    mod_data[i]["title"] = blk["module_title"]
                if blk.get("learning_objectives_1_1"):
                    mod_data[i]["los"] = blk["learning_objectives_1_1"]
                if blk.get("pedagogic_approach_1_2"):
                    mod_data[i]["pedagogy"] = blk["pedagogic_approach_1_2"]
                if blk.get("guidance_lecture_plan_1_4_1"):
                    mod_data[i]["guidance"] = blk["guidance_lecture_plan_1_4_1"]
                lab_info = blk.get("laboratory_sessions_1_5") or {}
                if isinstance(lab_info, dict):
                    if lab_info.get("exercise_1"):
                        mod_data[i]["p1"] = lab_info["exercise_1"]
                    if lab_info.get("exercise_2"):
                        mod_data[i]["p2"] = lab_info["exercise_2"]
                    if lab_info.get("task_guidance"):
                        mod_data[i]["task_guidance"] = lab_info["task_guidance"]
                ps_info = blk.get("private_study_1_6") or {}
                if isinstance(ps_info, dict):
                    if ps_info.get("activities"):
                        mod_data[i]["private_study"] = ps_info["activities"]
                    if ps_info.get("minute_paper_topic"):
                        mod_data[i]["minute_paper_topic"] = ps_info["minute_paper_topic"]
                    if ps_info.get("design_problem_topic"):
                        mod_data[i]["design_problem_topic"] = ps_info["design_problem_topic"]


    p100_elem = doc.paragraphs[100]._element
    sectPr_elem = body[-1] if body[-1].tag.endswith("sectPr") else [c for c in body if c.tag.endswith("sectPr")][0]

    # Clean replacement across the num_mods topic intervals
    remove_elements_between(p100_elem, tbl_map[0]._element, body)
    insert_topic_part1(doc, mod_data[0], tbl_map[0]._element)

    for i in range(num_mods - 1):
        remove_elements_between(tbl_map[i]._element, tbl_map[i+1]._element, body)
        insert_topic_part2(doc, mod_data[i], course_name, tbl_map[i+1]._element)
        insert_topic_part1(doc, mod_data[i+1], tbl_map[i+1]._element)

    # For the last module: remove everything between its timing table and sectPr (which also removes any unused tbl_map tables!)
    remove_elements_between(tbl_map[num_mods - 1]._element, sectPr_elem, body)
    insert_topic_part2(doc, mod_data[num_mods - 1], course_name, sectPr_elem)

    if p100_elem.getparent() is not None:
        p100_elem.getparent().remove(p100_elem)

    # Final scrub of residual template markers
    scrub_template_residuals(doc, course_name, course_code, faculty_name, semester=course.get("semester") or "", department=course.get("department") or "")

    # Universal anti-leak sanitizer
    sanitize_document_text(doc)

    sem_roman = to_roman_semester(course.get("semester"))
    prog_short = shorten_program_name(course.get("program") or course.get("department") or "")
    apply_standard_footer(
        doc,
        f"Course Handbook – {course_name} – Semester {sem_roman} – {prog_short}",
        respect_template_first_page=False,
    )

    tmp_final = output_path.with_name(f".{output_path.stem}.{uuid.uuid4().hex[:8]}.tmp.docx")
    doc.save(str(tmp_final))
    os.replace(str(tmp_final), str(output_path))
    _update_handbook_toc_from_rendered_pdf(doc, output_path, num_mods)
    return output_path


def _norm_page_text(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def _update_handbook_toc_from_rendered_pdf(doc: docx.Document, output_path: Path, num_mods: int) -> None:
    """Renders the Handbook DOCX to a temporary PDF and writes exact 1-based page numbers
    for every Table 0 TOC row by locating its real heading inside body pages.
    """
    import tempfile
    try:
        import pymupdf as fitz
    except Exception:
        try:
            import fitz
        except Exception:
            return

    if not doc.tables:
        return
    t0 = doc.tables[0]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_docx = Path(tmpdir) / f"{output_path.stem}_{uuid.uuid4().hex[:6]}.docx"
        tmp_pdf = Path(tmpdir) / f"{output_path.stem}_{uuid.uuid4().hex[:6]}.pdf"
        doc.save(str(tmp_docx))
        rendered = render_docx_to_pdf(tmp_docx, tmp_pdf, timeout_s=60)
        if not rendered or not rendered.exists():
            return
        pdf = fitz.open(str(rendered))
        try:
            raw_pages = [_norm_page_text(p.get_text("text")) for p in pdf]
        finally:
            pdf.close()

    if not raw_pages:
        return

    # Locate first body page ("1. module overview") skipping cover + TOC pages
    body_start_0 = next((i for i, txt in enumerate(raw_pages) if i > 0 and "1. module overview" in txt), None)
    if body_start_0 is None:
        body_start_0 = next((i for i, txt in enumerate(raw_pages) if i > 1 and "overview" in txt), 2 if len(raw_pages) > 2 else 0)

    def _find_1based(needles: List[str], min_0: int, max_0: Optional[int] = None) -> Optional[int]:
        hi = len(raw_pages) if max_0 is None else min(len(raw_pages), max_0 + 1)
        for p0 in range(max(body_start_0, min_0), hi):
            txt = raw_pages[p0]
            for nd in needles:
                if nd and nd.lower() in txt:
                    return p0 + 1
        return None

    # First pass: locate major Topic k boundaries so sub-rows stay scoped within their Topic
    topic_start_pages: Dict[int, int] = {}
    cursor_0 = body_start_0
    for k in range(1, num_mods + 1):
        p_t = _find_1based([f"topic {k} :", f"topic {k}:"], cursor_0)
        if p_t is not None:
            topic_start_pages[k] = p_t
            cursor_0 = p_t - 1

    # Section-level anchors in pages [body_start_0 .. first_topic_0]
    p_s1 = _find_1based(["1. module overview"], body_start_0) or (body_start_0 + 1)
    p_s2 = _find_1based(["learning outcomes:"], p_s1 - 1) or p_s1
    p_s3 = _find_1based(["proportion", "syllabus"], p_s2 - 1) or p_s2
    p_s4 = _find_1based(["lecturer guide:", "4. resources"], p_s3 - 1) or p_s3
    p_s5 = _find_1based(["5. pedagogic approach", "suggested learning hours"], p_s4 - 1) or p_s4
    p_s6 = _find_1based(["theory marks", "practical marks", "6. assessment"], p_s5 - 1) or p_s5
    p_s7 = _find_1based(["7. further reading list", "further reading list"], p_s6 - 1) or p_s6

    # Update Section 1..7 rows (rows 1..10)
    fixed_map = {
        "1": p_s1,
        "2": p_s2,
        "3": p_s3,
        "4": p_s4,
        "5": p_s5,
        "5.1": _find_1based(["lectures", "during these sessions"], p_s5 - 1, p_s6 - 1) or p_s5,
        "laboratory session": _find_1based(["during these sessions", "laboratory methodology"], p_s5 - 1, p_s6 - 1) or p_s5,
        "private study": _find_1based(["private study", "end-semester"], p_s5 - 1, p_s6 - 1) or p_s5,
        "6": p_s6,
        "7": p_s7,
    }
    for r in t0.rows[1 : min(12, len(t0.rows))]:
        c0 = _norm_page_text(r.cells[0].text)
        c1 = _norm_page_text(r.cells[1].text)
        c2 = _norm_page_text(r.cells[2].text)
        pg = fixed_map.get(c0) or fixed_map.get(c1) or fixed_map.get(c2)
        if pg is not None and len(r.cells) > 3:
            set_cell_text(r.cells[3], str(pg))

    # Update Topic 1..num_mods rows and their sub-rows
    current_k = 0
    sub_min_0 = body_start_0
    sub_max_0: Optional[int] = None
    sub_idx_in_topic = 0
    for r in t0.rows[12:]:
        c0 = r.cells[0].text.strip()
        c1 = r.cells[1].text.strip()
        c2 = r.cells[2].text.strip()
        m_top = re.match(r"Topic\s+(\d+)", c0 or c1, flags=re.IGNORECASE)
        if m_top:
            current_k = int(m_top.group(1))
            t_pg = topic_start_pages.get(current_k) or (sub_min_0 + 1)
            sub_min_0 = max(body_start_0, t_pg - 1)
            next_t_pg = topic_start_pages.get(current_k + 1)
            sub_max_0 = (next_t_pg - 1) if next_t_pg else None
            sub_idx_in_topic = 0
            if len(r.cells) > 3:
                set_cell_text(r.cells[3], str(t_pg))
            continue

        if current_k <= 0 or not (c1 or c2):
            continue
        sub_idx_in_topic += 1
        c2_low = _norm_page_text(c2)
        needles: List[str] = []
        if "learning objective" in c2_low:
            needles.append(f"{current_k}.1 learning objectives")
        elif "pedagogic approach" in c2_low:
            needles.append(f"{current_k}.2 pedagogic approach")
        elif "timing" in c2_low:
            needles.append(f"{current_k}.3 timings")
        elif "lecture notes" in c2_low:
            needles.append(f"{current_k}.4 lecture notes")
        elif "guidance" in c2_low and "lecture" in c2_low:
            needles.append(f"{current_k}.4.1 guidance on lecture")
        elif "laboratory session" in c2_low:
            needles.append(f"{current_k}.5 laboratory sessions")
        elif "task guidance" in c2_low:
            needles.append(f"{current_k}.5.1 task guidance")
        elif "private study" in c2_low:
            needles.append(f"{current_k}.6 private study")
        else:
            needles.extend([
                f"{current_k}.4.{sub_idx_in_topic} {c2_low[:20]}",
                c2_low[:32],
                c2_low[:18],
                f"{current_k}.4.{sub_idx_in_topic}",
            ])
        pg = _find_1based(needles, sub_min_0, sub_max_0)
        if pg is None:
            pg = sub_min_0 + 1
        sub_min_0 = max(sub_min_0, pg - 1)
        if len(r.cells) > 3:
            set_cell_text(r.cells[3], str(pg))

    tmp_final = output_path.with_name(f".{output_path.stem}.{uuid.uuid4().hex[:8]}.tmp.docx")
    doc.save(str(tmp_final))
    os.replace(str(tmp_final), str(output_path))


