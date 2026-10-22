import copy
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx
from docx.table import Table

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


def fill_aap_template(context: Dict[str, Any], output_path: Path) -> Path:
    """Fills AAP template.docx in place with exact VIT styling and structure."""
    doc = prepare_document_from_template("aap", output_path)

    course = context.get("course", {}) or {}
    course_name = _safe_str(course.get("course_name"), "Course Name")
    course_code = _safe_str(course.get("course_code"), "CS101")
    semester = _safe_str(course.get("semester"), "V")
    program = _safe_str(course.get("program"), course.get("department") or "Engineering")
    academic_year = _safe_str(course.get("academic_year"), "2026-27")
    faculty_list = _safe_str(course.get("faculty_list") or course.get("faculty_name"), "Course Faculty")

    # Roman numeral semester if integer string
    roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
    sem_roman = roman_map.get(str(semester).strip(), str(semester))

    # Update footer
    for sec in doc.sections:
        for f in [sec.footer, getattr(sec, 'first_page_footer', None), getattr(sec, 'even_page_footer', None)]:
            if f:
                for p in f.paragraphs:
                    if p.text.strip():
                        p.text = f"Course Academic Administration Plan – Course {course_name} – Semester {sem_roman}- Program {program}\tPage | 3"

    # ==========================================
    # Table 0: Title Block (cell 0,1)
    # ==========================================
    t0 = doc.tables[0]
    title_cell = t0.rows[0].cells[1]
    title_text = (
        f"Consolidated Academic Administration Plan for the Course {course_name} "
        f"({course_code}) Sem. {sem_roman} - Program {program}  {academic_year} Odd Semester\n"
        f"Faculty - {faculty_list}"
    )
    set_cell_text(title_cell, title_text)

    # ==========================================
    # 1.a Course Objectives (Table 3)
    # ==========================================
    objectives = context.get("course_objectives", {}) or {}
    t3 = doc.tables[3]
    if isinstance(objectives, dict):
        set_cell_text(t3.rows[0].cells[2], objectives.get("cognitive", f"Basics and foundations of {course_name}"))
        set_cell_text(t3.rows[1].cells[2], objectives.get("affective", f"Appreciation and real-world significance of {course_name}"))
        set_cell_text(t3.rows[2].cells[2], objectives.get("behavioural", f"Application and problem-solving using {course_name} techniques"))
    elif isinstance(objectives, list):
        cog = objectives[0] if len(objectives) > 0 else f"Foundations of {course_name}"
        aff = objectives[1] if len(objectives) > 1 else f"Significance of {course_name}"
        beh = objectives[2] if len(objectives) > 2 else f"Applications of {course_name}"
        set_cell_text(t3.rows[0].cells[2], cog)
        set_cell_text(t3.rows[1].cells[2], aff)
        set_cell_text(t3.rows[2].cells[2], beh)

    # ==========================================
    # 1.b Course Outcomes Statements (Table 5)
    # ==========================================
    t5 = doc.tables[5]
    cos = context.get("course_outcomes", []) or []
    # Table 5 template has row 0 = header, rows 1..6 = sample CO1..CO6
    for i in range(1, 7):
        co_idx = i - 1
        if co_idx < len(cos):
            co = cos[co_idx]
            co_id = co.get("co_id") or co.get("no") or f"CO{i}"
            stmt = co.get("statement") or co.get("text") or ""
            mods = co.get("related_modules") or co.get("modules") or f"Module {i}"
            if isinstance(mods, list):
                mods = ", ".join(str(m) for m in mods)
            set_cell_text(t5.rows[i].cells[0], co_id)
            set_cell_text(t5.rows[i].cells[1], stmt)
            set_cell_text(t5.rows[i].cells[2], str(mods))

    # ==========================================
    # 1.c CO mapped to Learning Outcomes (Table 7)
    # ==========================================
    t7 = doc.tables[7]
    for i in range(1, 7):
        co_idx = i - 1
        if co_idx < len(cos):
            co = cos[co_idx]
            co_id = co.get("co_id") or f"CO{i}"
            los = co.get("mapped_los") or f"{i}.1, {i}.2, {i}.3"
            if isinstance(los, list):
                los = ", ".join(str(x) for x in los)
            set_cell_text(t7.rows[i].cells[0], co_id)
            set_cell_text(t7.rows[i].cells[1], str(los))

    # ==========================================
    # 1.d CO to PO Matrix (Table 9)
    # ==========================================
    t9 = doc.tables[9]
    co_po = context.get("co_po_mapping", []) or []
    po_map_dict = {item.get("co_id", f"CO{idx+1}"): item.get("mappings", {}) for idx, item in enumerate(co_po)}
    for r_idx in range(2, 8):  # rows 2..7 are CO1..CO6
        co_key = f"CO{r_idx - 1}"
        m = po_map_dict.get(co_key, {})
        for po_num in range(1, 13):
            val = m.get(f"PO{po_num}") or m.get(f"po{po_num}")
            if val is not None and str(val).strip() != "":
                val_str = f"{val}/45" if "/" not in str(val) and str(val) != "-" else str(val)
                set_cell_text(t9.rows[r_idx].cells[po_num], val_str)

    # ==========================================
    # 1.e CO to PSO Matrix (Table 11)
    # ==========================================
    t11 = doc.tables[11]
    co_pso = context.get("co_pso_mapping", []) or []
    pso_map_dict = {item.get("co_id", f"CO{idx+1}"): item.get("mappings", {}) for idx, item in enumerate(co_pso)}
    for r_idx in range(2, 7):  # rows 2..6 are CO1..CO5
        co_key = f"CO{r_idx - 1}"
        m = pso_map_dict.get(co_key, {})
        for pso_num in range(1, 5):
            val = m.get(f"PSO{pso_num}") or m.get(f"pso{pso_num}")
            if val is not None and str(val).strip() != "":
                val_str = f"{val}/45" if "/" not in str(val) and str(val) != "-" else str(val)
                set_cell_text(t11.rows[r_idx].cells[pso_num], val_str)

    # ==========================================
    # 1.f Teaching & Exam Schemes (Tables 14, 15, 16, 17, 18)
    # ==========================================
    t14 = doc.tables[14]
    set_cell_text(t14.rows[2].cells[0], course_code)
    set_cell_text(t14.rows[2].cells[1], course_name)
    set_cell_text(t14.rows[3].cells[0], f"{course_code}P" if not course_code.endswith("P") else course_code)
    set_cell_text(t14.rows[3].cells[1], f"{course_name} Laboratory")

    t15 = doc.tables[15]
    set_cell_text(t15.rows[3].cells[0], course_code)
    set_cell_text(t15.rows[3].cells[1], course_name)
    set_cell_text(t15.rows[4].cells[0], f"{course_code}P" if not course_code.endswith("P") else course_code)
    set_cell_text(t15.rows[4].cells[1], f"{course_name} Laboratory")

    for tbl in [doc.tables[16], doc.tables[17], doc.tables[18]]:
        for r in tbl.rows[2:]:
            cells = unique_cells(r)
            if len(cells) >= 2:
                set_cell_text(cells[0], course_code)
                set_cell_text(cells[1], course_name)

    # ==========================================
    # 1.g Faculty distribution (Table 20) & 1.h Office hours (Table 22)
    # ==========================================
    t20 = doc.tables[20]
    set_cell_text(t20.rows[2].cells[1], faculty_list)

    # ==========================================
    # 2.a Syllabus Module Wise (Table 24)
    # ==========================================
    modules = context.get("modules") or (context.get("parsed_syllabus") or {}).get("modules") or []
    t24 = doc.tables[24]
    if modules and len(modules) > 0:
        # Find module rows dynamically by checking if cell 0 is a digit (1..N)
        mod_row_indices = [idx for idx, r in enumerate(t24.rows) if r.cells[0].text.strip().isdigit()]
        for m_idx, m in enumerate(modules):
            if m_idx < len(mod_row_indices):
                r_num = mod_row_indices[m_idx]
                m_title = m.get("title") or m.get("module_name") or f"Module {m_idx+1}"
                m_hrs = str(m.get("hours") or m.get("teaching_hrs") or 6)
                set_cell_text(t24.rows[r_num].cells[1], f"Module {m_idx+1}: {m_title}")
                set_cell_text(t24.rows[r_num].cells[2], m_hrs)

    # ==========================================
    # 2.b Prerequisites (Table 26) & 2.c Future courses (Table 28) & 2.d Real-life (Table 30)
    # ==========================================
    prereqs = context.get("prerequisites", []) or []
    t26 = doc.tables[26]
    for p_idx, p in enumerate(prereqs[:3]):
        r = t26.rows[p_idx + 1]
        if isinstance(p, dict):
            set_cell_text(r.cells[1], _safe_str(p.get("semester"), "V"))
            set_cell_text(r.cells[2], _safe_str(p.get("course_name"), "Programming Foundations"))
            set_cell_text(r.cells[3], _safe_str(p.get("topics"), "Data Structures and Algorithms"))
        else:
            set_cell_text(r.cells[2], str(p))

    # ==========================================
    # 4.a Textbooks (Table 36) & 4.b References (Table 38)
    # ==========================================
    textbooks = context.get("textbooks") or (context.get("parsed_syllabus") or {}).get("textbooks") or []
    t36 = doc.tables[36]
    for b_idx, b in enumerate(textbooks[:4]):
        r = t36.rows[b_idx + 1]
        if isinstance(b, dict):
            set_cell_text(r.cells[1], _safe_str(b.get("title"), "Textbook Title"))
            set_cell_text(r.cells[2], _safe_str(b.get("authors") or b.get("author"), "Author Name"))
            set_cell_text(r.cells[3], _safe_str(b.get("publisher"), "Academic Press"))
            set_cell_text(r.cells[4], _safe_str(b.get("edition"), "Latest Edition"))
        else:
            set_cell_text(r.cells[1], str(b))

    references = context.get("reference_books") or context.get("references") or (context.get("parsed_syllabus") or {}).get("references") or []
    t38 = doc.tables[38]
    for b_idx, b in enumerate(references[:4]):
        r = t38.rows[b_idx + 1]
        if isinstance(b, dict):
            set_cell_text(r.cells[1], _safe_str(b.get("title"), "Reference Book Title"))
            set_cell_text(r.cells[2], _safe_str(b.get("authors") or b.get("author"), "Author Name"))
            set_cell_text(r.cells[3], _safe_str(b.get("publisher"), "University Press"))
            set_cell_text(r.cells[4], _safe_str(b.get("edition"), "2nd Edition"))
        else:
            set_cell_text(r.cells[1], str(b))

    # ==========================================
    # 4.d Research Papers (Table 42)
    # ==========================================
    papers = context.get("research_papers", []) or []
    t42 = doc.tables[42]
    # Keep at least 5 papers
    for p_idx, p in enumerate(papers[:10]):
        if p_idx + 2 < len(t42.rows):
            r = t42.rows[p_idx + 2]
            if isinstance(p, dict):
                set_cell_text(r.cells[0], _safe_str(p.get("paper_name") or p.get("title"), "Research Paper Title"))
                set_cell_text(r.cells[1], _safe_str(p.get("authors"), "Author et al."))
                set_cell_text(r.cells[2], _safe_str(p.get("journal") or p.get("published_in"), "IEEE / ACM"))
                set_cell_text(r.cells[3], _safe_str(p.get("problem_statement"), "Application in domain"))

    # ==========================================
    # 4.f Companies / Industries (Table 46)
    # ==========================================
    companies = context.get("companies") or context.get("industry_map") or []
    t46 = doc.tables[46]
    for c_idx, c in enumerate(companies[:4]):
        if c_idx + 2 < len(t46.rows):
            r = t46.rows[c_idx + 2]
            if isinstance(c, dict):
                set_cell_text(r.cells[0], _safe_str(c.get("name") or c.get("company"), "Leading Tech Firm"))
            else:
                set_cell_text(r.cells[0], str(c))

    # ==========================================
    # 4.p MOOC Courses (Table 66)
    # ==========================================
    moocs = context.get("mooc_courses") or context.get("mooc_recommendations") or []
    t66 = doc.tables[66]
    for m_idx, m in enumerate(moocs[:2]):
        if m_idx + 1 < len(t66.rows):
            r = t66.rows[m_idx + 1]
            if isinstance(m, dict):
                set_cell_text(r.cells[1], _safe_str(m.get("link") or m.get("url"), "https://coursera.org/learn/data-analytics"))
                set_cell_text(r.cells[2], _safe_str(m.get("conducted_by") or m.get("platform"), "Coursera / NPTEL"))
                set_cell_text(r.cells[3], _safe_str(m.get("duration"), "12 Weeks"))
                set_cell_text(r.cells[4], "Y")

    # ==========================================
    # 5 Consolidated Lesson Plan (Table 69)
    # ==========================================
    lesson_plan = context.get("lesson_plan", []) or []
    t69 = doc.tables[69]
    for l_idx, lp in enumerate(lesson_plan[:16]):
        if l_idx + 2 < len(t69.rows):
            r = t69.rows[l_idx + 2]
            if isinstance(lp, dict):
                set_cell_text(r.cells[0], _safe_str(lp.get("week"), str(l_idx + 1)))
                set_cell_text(r.cells[1], _safe_str(lp.get("lecture_no"), str(l_idx + 1)))
                set_cell_text(r.cells[2], _safe_str(lp.get("module_no"), f"M{(l_idx//3)+1}"))
                set_cell_text(r.cells[3], _safe_str(lp.get("topic") or lp.get("lecture_topic"), "Core topic lecture"))
                set_cell_text(r.cells[5], _safe_str(lp.get("co_mapped"), f"CO{(l_idx%6)+1}"))
                set_cell_text(r.cells[6], _safe_str(lp.get("bloom_level"), "Understand/Apply"))

    # ==========================================
    # 7 Assignments / Tutorials (Table 75)
    # ==========================================
    assignments = context.get("assignments", []) or []
    t75 = doc.tables[75]
    for a_idx, a in enumerate(assignments[:10]):
        if a_idx + 1 < len(t75.rows):
            r = t75.rows[a_idx + 1]
            if isinstance(a, dict):
                set_cell_text(r.cells[0], _safe_str(a.get("no") or a.get("assignment_no"), str(a_idx + 1)))
                set_cell_text(r.cells[1], _safe_str(a.get("title"), f"Assignment {a_idx+1}"))
                set_cell_text(r.cells[2], _safe_str(a.get("co_mapped") or a.get("co"), f"CO{(a_idx%6)+1}"))
                set_cell_text(r.cells[3], _safe_str(a.get("bloom_level"), "Apply"))

    # ==========================================
    # 9 Practical Activities (Table 80 - 14 experiments)
    # ==========================================
    practicals = context.get("lab_practicals") or context.get("practicals") or []
    t80 = doc.tables[80]
    for p_idx, p in enumerate(practicals[:12]):
        if p_idx + 2 < len(t80.rows):
            r = t80.rows[p_idx + 2]
            if isinstance(p, dict):
                set_cell_text(r.cells[0], _safe_str(p.get("no") or p.get("sr_no"), str(p_idx + 1)))
                set_cell_text(r.cells[2], _safe_str(p.get("title") or p.get("experiment_name"), f"Experiment {p_idx+1}"))

    # ==========================================
    # 11 & 12 Upload Records (Tables 83, 85) & Signatures (Tables 86, 87)
    # ==========================================
    t83 = doc.tables[83]
    for r in t83.rows[1:]:
        set_cell_text(r.cells[1], program)
        set_cell_text(r.cells[2], course_name)

    t85 = doc.tables[85]
    for r in t85.rows[1:]:
        set_cell_text(r.cells[1], program)
        set_cell_text(r.cells[2], course_name)

    t86 = doc.tables[86]
    set_cell_text(t86.rows[0].cells[0], f"Faculty: {faculty_list}")

    # ==========================================
    # 4.h Technical Competitions (Table 50)
    # ==========================================
    if len(doc.tables) > 50:
        t50 = doc.tables[50]
        competitions = context.get("technical_competitions") or [
            {"name": f"{course_name} Design Challenge", "organized_by": "VIT", "date": "March 2027"},
            {"name": f"National {course_name} Colloquium", "organized_by": "IEEE / CSI", "date": "April 2027"},
        ]
        for idx, comp in enumerate(competitions[:2]):
            r_idx = idx + 1
            if r_idx < len(t50.rows):
                set_cell_text(t50.rows[r_idx].cells[0], comp.get("name", ""))
                set_cell_text(t50.rows[r_idx].cells[1], comp.get("organized_by", "VIT"))
                set_cell_text(t50.rows[r_idx].cells[2], comp.get("date", "April 2027"))

    # ==========================================
    # Annexure: Assessment Criteria (Table 88)
    # ==========================================
    annexure_data = context.get("annexure") or context.get("learning_outcomes_criteria") or []
    t88 = doc.tables[88]
    for a_idx, item in enumerate(annexure_data[:6]):
        if a_idx + 1 < len(t88.rows):
            r = t88.rows[a_idx + 1]
            if isinstance(item, dict):
                set_cell_text(r.cells[0], _safe_str(item.get("lo"), f"LO {a_idx+1}"))
                set_cell_text(r.cells[1], _safe_str(item.get("criteria"), "Criteria details"))
                set_cell_text(r.cells[2], _safe_str(item.get("evaluated_in"), "ISA, MSE, ESE"))

    # Final scrubber pass to guarantee zero residual template strings
    scrub_template_residuals(doc, course_name, course_code, faculty_list)

    doc.save(str(output_path))
    return output_path
