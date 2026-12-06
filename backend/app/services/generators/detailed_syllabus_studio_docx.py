"""
Detailed Syllabus Studio DOCX Generator — matches R24NEP_PCIT03T_Computer Graphics_ST.docx
section by section using real Word tables, VIT styling, and clickable hyperlinks.

Exact section order (matching CG reference):
  1. Header fields (Course Name, Course Code, Vertical/ Sub-Vertical, K-S-A Mapping,
     Pre-requisite required, Pre-requisite for, Recommended Semester)
  2. Course Scheme (real Word table — strictly from confirmed_structure_facts)
  3. Assessment guidelines (real Word table + VIT guideline paragraph — strictly from confirmed_structure_facts)
  4. Preamble
  5. Course Objectives (3 bulleted items)
  6. Course Outcomes ("Learner will be able to:" + real Word table with verb-based Bloom's level)
  7. Detailed Syllabus (real 5-col Word table: Module No., Module name, Content with
     "Self-Learning Topics:" & LOs, No. of Hours, CO's Mapped + Total row)
  8. Textbooks (verified books or "Faculty to add: Textbooks")
  9. Reference Books (verified books or "Faculty to add: Reference Books")
 10. Online Reference Material (clickable Word hyperlinks or "Faculty to add: Online Reference Material")
 11. (Optional when paired lab practicals exist) Suggested List of Practicals (real Word table)
 12. CO to LO Mapping (real 2-col Word table: CO | Mapped to Learning Outcomes)
 13. CO to PO Mapping (real 13-col Word table: PO 1..PO 12, n/N from compute_mappings)
 14. CO to PSO Mapping (real 4-col Word table: PSO 1..PSO 3, n/N from compute_mappings)
 15. Annexure -> Assessment Criteria of Learning Outcomes (real 3-col Word table:
     Learning Outcomes | Assessment Criteria | Evaluated under ISA/MSE/ESE/LAB)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from app.services.generators.base_generator import add_hyperlink, apply_standard_footer, classify_bloom_from_verb, format_book_citation, strip_tracking_params

VIT_NAVY = RGBColor(0x1B, 0x36, 0x5D)
HEADER_FILL_HEX = "D9E2F3"
TOTAL_FILL_HEX = "F2F4F8"

PO_SUBTITLES = [
    "Knowledge A",
    "Analysis",
    "Design",
    "Investigation",
    "Modern Tools",
    "Society",
    "Environment & sustainability",
    "Ethics",
    "Teamwork",
    "Communication",
    "Project Mgt",
    "Life long learning",
]

VIT_ASSESSMENT_GUIDELINES_TEXT = (
    "The assessment/evaluation guidelines for the courses of different credits are mentioned in the above table. "
    "Notwithstanding the above, each course faculty shall have the choice to decide her/his assessment methodology "
    "based on the nature of the course. Faculty may propose the revised assessment methodology for his/her course. "
    "However, the revised assessment methodology shall be approved by a panel constituted at institute level and "
    "published to the learners before the commencement of the semester."
)


def _set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)


def _set_table_borders(table) -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:left w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:right w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="777777"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="777777"/>'
        "</w:tblBorders>"
    )
    tblPr.append(borders)


def _set_cell_margins(cell, top: int = 60, bottom: int = 60, left: int = 90, right: int = 90) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _write_cell(
    cell,
    text: str,
    *,
    bold: bool = False,
    font_size: float = 9.5,
    align: Optional[WD_ALIGN_PARAGRAPH] = None,
    fill_hex: Optional[str] = None,
) -> None:
    cell.text = ""
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_margins(cell)
    if fill_hex:
        _set_cell_shading(cell, fill_hex)

    lines = str(text or "").split("\n")
    for idx, ln in enumerate(lines):
        p = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        if align is not None:
            p.alignment = align
        run = p.add_run(ln)
        run.font.name = "Calibri"
        run.font.size = Pt(font_size)
        run.bold = bold


def _add_section_heading(doc: docx.Document, title: str) -> docx.text.paragraph.Paragraph:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(title)
    run.font.name = "Calibri"
    run.font.size = Pt(11.5)
    run.bold = True
    run.font.color.rgb = VIT_NAVY
    return p


def _add_label_value_line(doc: docx.Document, label: str, value: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(1.5)
    p.paragraph_format.space_after = Pt(1.5)
    r_lbl = p.add_run(f"{label}: ")
    r_lbl.font.name = "Calibri"
    r_lbl.font.size = Pt(10.5)
    r_lbl.bold = True
    r_val = p.add_run(str(value or "--"))
    r_val.font.name = "Calibri"
    r_val.font.size = Pt(10.5)


def _fmt_num(val: Any) -> str:
    if val is None or val == "" or val == 0:
        return "--"
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val)


def build_studio_detailed_syllabus_docx(
    content: Dict[str, Any],
    output_path: Path | str,
    confirmed_structure_facts: Optional[Dict[str, Any]] = None,
) -> Path:
    """Build a CG-aligned Detailed Syllabus DOCX from the canonical Studio JSON."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    doc = docx.Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.65)
        sec.bottom_margin = Inches(0.65)
        sec.left_margin = Inches(0.65)
        sec.right_margin = Inches(0.65)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10)

    sf = confirmed_structure_facts or content.get("confirmed_structure_facts") or {}
    sf_course = sf.get("course") or {}
    sf_lab = sf.get("paired_lab_course")
    sf_assess = sf.get("assessment") or {}
    header = content.get("header") or {}

    # 1. Header fields (strictly from confirmed_structure_facts for code, title, vertical, semester)
    course_name = sf_course.get("title") or header.get("course_name") or "--"
    course_code = sf_course.get("code") or header.get("course_code") or "--"
    vertical = sf_course.get("vertical") or header.get("vertical") or "--"
    ksa = header.get("ksa_mapping") or "Knowledge & Skill"
    sem_val = sf_course.get("preferred_semester")
    rec_sem = str(sem_val) if sem_val is not None else (header.get("recommended_semester") or "--")
    prereqs = header.get("prerequisites") or ""
    prereq_for = header.get("prerequisite_for") or ""
    if (not prereqs or str(prereqs).lower().startswith("faculty to") or not prereq_for or str(prereq_for).lower().startswith("faculty to")) and sf:
        from app.services.aap_deterministic_hydrator import derive_header_prerequisites

        derived_req, derived_for = derive_header_prerequisites(sf, modules=content.get("modules") or [])
        if not prereqs or str(prereqs).lower().startswith("faculty to"):
            prereqs = derived_req
        if not prereq_for or str(prereq_for).lower().startswith("faculty to"):
            prereq_for = derived_for
    prereqs = prereqs or ("None" if str(rec_sem).strip() == "1" else "None")
    prereq_for = prereq_for or "None"

    _add_label_value_line(doc, "Course Name", str(course_name))
    _add_label_value_line(doc, "Course Code", str(course_code))
    _add_label_value_line(doc, "Vertical/ Sub-Vertical", str(vertical))
    _add_label_value_line(doc, "K-S-A Mapping", str(ksa))
    _add_label_value_line(doc, "Pre-requisite required", str(prereqs))
    _add_label_value_line(doc, "Pre-requisite for", str(prereq_for))
    _add_label_value_line(doc, "Recommended Semester", str(rec_sem))

    # 2. Course Scheme Table (T00) — strictly from confirmed_structure_facts
    _add_section_heading(doc, "Course Scheme:")
    has_tutorial = bool((sf_course.get("tutorial_hours") or 0) > 0)
    scheme_rows = 3 + (1 if sf_lab else 0)
    if has_tutorial:
        t0 = doc.add_table(rows=scheme_rows, cols=6)
        t0.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(t0)
        t0.cell(0, 0).merge(t0.cell(1, 0))
        t0.cell(0, 1).merge(t0.cell(0, 3))
        t0.cell(0, 4).merge(t0.cell(0, 5))
        _write_cell(t0.cell(0, 0), "Course Code", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(t0.cell(0, 1), "Contact Hours", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(t0.cell(0, 4), "Credits Assigned", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        for ci, lbl in enumerate(["Theory", "Practical", "Tutorial", "Theory", "Practical"], start=1):
            _write_cell(t0.cell(1, ci), lbl, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(t0.cell(2, 0), str(course_code), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 1), _fmt_num(sf_course.get("theory_hours")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 2), _fmt_num(sf_course.get("practical_hours")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 3), _fmt_num(sf_course.get("tutorial_hours")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 4), _fmt_num(sf_course.get("credits")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 5), "--", align=WD_ALIGN_PARAGRAPH.CENTER)
        if sf_lab:
            _write_cell(t0.cell(3, 0), str(sf_lab.get("code") or ""), align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 1), "--", align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 2), _fmt_num(sf_lab.get("practical_hours")), align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 3), "--", align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 4), "--", align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 5), _fmt_num(sf_lab.get("credits")), align=WD_ALIGN_PARAGRAPH.CENTER)
    else:
        t0 = doc.add_table(rows=scheme_rows, cols=5)
        t0.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(t0)
        t0.cell(0, 0).merge(t0.cell(1, 0))
        t0.cell(0, 1).merge(t0.cell(0, 2))
        t0.cell(0, 3).merge(t0.cell(0, 4))
        _write_cell(t0.cell(0, 0), "Course Code", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(t0.cell(0, 1), "Contact Hours", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(t0.cell(0, 3), "Credits Assigned", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        for ci, lbl in enumerate(["Theory", "Practical", "Theory", "Practical"], start=1):
            _write_cell(t0.cell(1, ci), lbl, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(t0.cell(2, 0), str(course_code), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 1), _fmt_num(sf_course.get("theory_hours")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 2), _fmt_num(sf_course.get("practical_hours")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 3), _fmt_num(sf_course.get("credits")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t0.cell(2, 4), "--", align=WD_ALIGN_PARAGRAPH.CENTER)
        if sf_lab:
            _write_cell(t0.cell(3, 0), str(sf_lab.get("code") or ""), align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 1), "--", align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 2), _fmt_num(sf_lab.get("practical_hours")), align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 3), "--", align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t0.cell(3, 4), _fmt_num(sf_lab.get("credits")), align=WD_ALIGN_PARAGRAPH.CENTER)

    # 3. Assessment Guidelines Table (T01) — strictly from confirmed_structure_facts
    _add_section_heading(doc, "Assessment guidelines:")
    th_a = sf_assess.get("theory") or {}
    pr_a = sf_assess.get("practical")
    assess_rows = 2 + (1 if pr_a else 0)
    t1 = doc.add_table(rows=assess_rows, cols=5)
    t1.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t1)
    for ci, lbl in enumerate(["Head of Learning", "ISA", "MSE", "ESE", "Total"]):
        _write_cell(t1.cell(0, ci), lbl, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
    _write_cell(t1.cell(1, 0), "Theory", align=WD_ALIGN_PARAGRAPH.CENTER)
    _write_cell(t1.cell(1, 1), _fmt_num(th_a.get("isa")), align=WD_ALIGN_PARAGRAPH.CENTER)
    _write_cell(t1.cell(1, 2), _fmt_num(th_a.get("mse")), align=WD_ALIGN_PARAGRAPH.CENTER)
    _write_cell(t1.cell(1, 3), _fmt_num(th_a.get("ese")), align=WD_ALIGN_PARAGRAPH.CENTER)
    _write_cell(t1.cell(1, 4), _fmt_num(th_a.get("total")), align=WD_ALIGN_PARAGRAPH.CENTER)
    if pr_a:
        _write_cell(t1.cell(2, 0), "Practical", align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t1.cell(2, 1), _fmt_num(pr_a.get("isa")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t1.cell(2, 2), _fmt_num(pr_a.get("mse")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t1.cell(2, 3), _fmt_num(pr_a.get("ese")), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t1.cell(2, 4), _fmt_num(pr_a.get("total")), align=WD_ALIGN_PARAGRAPH.CENTER)

    p_guide = doc.add_paragraph(VIT_ASSESSMENT_GUIDELINES_TEXT)
    p_guide.paragraph_format.space_before = Pt(4)
    p_guide.paragraph_format.space_after = Pt(4)

    # 4. Preamble
    _add_section_heading(doc, "Preamble:")
    preamble_text = str(content.get("preamble") or "").strip() or "--"
    p_pre = doc.add_paragraph(preamble_text)
    p_pre.paragraph_format.space_after = Pt(4)

    # 5. Course Objectives (3 objectives)
    _add_section_heading(doc, "Course Objectives:")
    objectives = [str(o).strip() for o in (content.get("objectives") or []) if str(o).strip()]
    if not objectives:
        objectives = ["--"]
    for obj in objectives:
        p_obj = doc.add_paragraph(f"• {obj}")
        p_obj.paragraph_format.left_indent = Inches(0.25)
        p_obj.paragraph_format.space_before = Pt(1)
        p_obj.paragraph_format.space_after = Pt(2)

    # 6. Course Outcomes Table (T02)
    _add_section_heading(doc, "Course Outcomes:")
    p_co_lead = doc.add_paragraph("Learner will be able to:")
    p_co_lead.paragraph_format.space_after = Pt(3)

    cos = [c for c in (content.get("course_outcomes") or []) if isinstance(c, dict)]
    t2 = doc.add_table(rows=max(1, len(cos)) + 1, cols=3)
    t2.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t2)
    for ci, lbl in enumerate(["Course Outcome", "Course Outcome Statement", "Bloom’s Level"]):
        _write_cell(t2.cell(0, ci), lbl, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
    if cos:
        for idx, co in enumerate(cos, start=1):
            stmt = str(co.get("statement") or "").strip() or "--"
            bloom = classify_bloom_from_verb(stmt, str(co.get("blooms_level") or ""))
            _write_cell(t2.cell(idx, 0), str(co.get("co_id") or f"CO{idx}").upper(), bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t2.cell(idx, 1), stmt)
            _write_cell(t2.cell(idx, 2), bloom, align=WD_ALIGN_PARAGRAPH.CENTER)
    else:
        _write_cell(t2.cell(1, 0), "CO1", align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t2.cell(1, 1), "--")
        _write_cell(t2.cell(1, 2), "--", align=WD_ALIGN_PARAGRAPH.CENTER)

    # 7. Detailed Syllabus Table (T03) — 5 columns + Total row
    _add_section_heading(doc, "Detailed Syllabus:")
    modules = [m for m in (content.get("modules") or []) if isinstance(m, dict)]
    learning_outcomes = [lo for lo in (content.get("learning_outcomes") or []) if isinstance(lo, dict)]
    mod_co_map = content.get("module_co_map") or {}

    t3 = doc.add_table(rows=max(1, len(modules)) + 2, cols=5)
    t3.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t3)
    for ci, lbl in enumerate(["Module No.", "Module name", "Content", "No. of Hours", "CO’s Mapped"]):
        _write_cell(t3.cell(0, ci), lbl, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)

    total_hours = 0
    if modules:
        for idx, m in enumerate(modules, start=1):
            m_no = int(m.get("module_no") or idx)
            m_title = str(m.get("title") or f"Module {m_no}").strip()
            m_hrs = int(m.get("hours") or 0)
            total_hours += m_hrs
            topics_text = str(m.get("content") or "").strip()
            if not topics_text:
                from app.services.generators.base_generator import coerce_topics_list
                topics_text = ", ".join(coerce_topics_list(m.get("topics"))) or "--"
            self_learn = str(m.get("self_learning_topics") or "").strip() or "--"

            # Module LOs formatted as "LOx.y\t<statement>\t<PI code>"
            mod_los = [lo for lo in learning_outcomes if int(lo.get("module_num") or 0) == m_no]
            lo_lines = [
                f"{lo['id']}\t{lo['text']}\t{', '.join(lo.get('pi_ids') or lo.get('pi_tags') or [])}".rstrip()
                for lo in mod_los
            ]
            content_parts = [topics_text, f"Self-Learning Topics: {self_learn}"]
            if lo_lines:
                content_parts.append("Learning Outcomes:\n" + "\n".join(lo_lines))
            full_content = "\n\n".join(content_parts)

            mapped = m.get("mapped_cos") or mod_co_map.get(str(m_no)) or [f"CO{min(m_no, max(1, len(cos) or 6))}"]
            mapped_str = ", ".join(str(c).upper() for c in mapped)

            _write_cell(t3.cell(idx, 0), str(m_no), align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t3.cell(idx, 1), m_title, bold=True)
            _write_cell(t3.cell(idx, 2), full_content, font_size=9.0)
            _write_cell(t3.cell(idx, 3), str(m_hrs), align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(t3.cell(idx, 4), mapped_str, align=WD_ALIGN_PARAGRAPH.CENTER)
    else:
        _write_cell(t3.cell(1, 0), "1", align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t3.cell(1, 1), "--")
        _write_cell(t3.cell(1, 2), "--")
        _write_cell(t3.cell(1, 3), "0", align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t3.cell(1, 4), "CO1", align=WD_ALIGN_PARAGRAPH.CENTER)

    # Total row
    last_r = len(t3.rows) - 1
    t3.cell(last_r, 0).merge(t3.cell(last_r, 2))
    _write_cell(t3.cell(last_r, 0), "Total", bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT, fill_hex=TOTAL_FILL_HEX)
    _write_cell(t3.cell(last_r, 3), str(total_hours), bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=TOTAL_FILL_HEX)
    _write_cell(t3.cell(last_r, 4), "", bold=True, fill_hex=TOTAL_FILL_HEX)

    # 8. Textbooks
    _add_section_heading(doc, "Textbooks:")
    textbooks = [b for b in (content.get("textbooks") or []) if (isinstance(b, dict) and str(b.get("title") or "").strip()) or (isinstance(b, str) and b.strip())]
    if textbooks:
        for idx, tb in enumerate(textbooks, start=1):
            b_title, b_cit, b_url = format_book_citation(tb)
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.25)
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            r_num = p.add_run(f"{idx}. ")
            r_num.font.name = "Calibri"
            r_num.font.size = Pt(10)
            if b_url:
                add_hyperlink(p, b_url, b_title)
                rest = b_cit.replace(b_title, "").strip(" ,-")
                if rest:
                    r_rest = p.add_run(f" — {rest}")
                    r_rest.font.name = "Calibri"
                    r_rest.font.size = Pt(10)
            else:
                r_txt = p.add_run(b_cit)
                r_txt.font.name = "Calibri"
                r_txt.font.size = Pt(10)
    else:
        p = doc.add_paragraph("--")
        p.paragraph_format.left_indent = Inches(0.25)

    # 9. Reference Books
    _add_section_heading(doc, "Reference Books:")
    ref_books = [b for b in (content.get("reference_books") or []) if (isinstance(b, dict) and str(b.get("title") or "").strip()) or (isinstance(b, str) and b.strip())]
    if ref_books:
        for idx, rb in enumerate(ref_books, start=1):
            r_title, r_cit, r_url = format_book_citation(rb)
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.25)
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            r_num = p.add_run(f"{idx}. ")
            r_num.font.name = "Calibri"
            r_num.font.size = Pt(10)
            if r_url:
                add_hyperlink(p, r_url, r_title)
                rest = r_cit.replace(r_title, "").strip(" ,-")
                if rest:
                    r_rest = p.add_run(f" — {rest}")
                    r_rest.font.name = "Calibri"
                    r_rest.font.size = Pt(10)
            else:
                r_txt = p.add_run(r_cit)
                r_txt.font.name = "Calibri"
                r_txt.font.size = Pt(10)
    else:
        p = doc.add_paragraph("--")
        p.paragraph_format.left_indent = Inches(0.25)

    # 10. Online Reference Material (real clickable hyperlinks!)
    _add_section_heading(doc, "Online Reference Material:")
    online_refs = [r for r in (content.get("online_references") or []) if isinstance(r, dict) and r.get("url")]
    if online_refs:
        for idx, item in enumerate(online_refs, start=1):
            clean_u = strip_tracking_params(str(item["url"]))
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.25)
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            r_title = p.add_run(f"{idx}. {item.get('title') or clean_u} — ")
            r_title.font.name = "Calibri"
            r_title.font.size = Pt(10)
            add_hyperlink(p, clean_u, clean_u)
    else:
        p = doc.add_paragraph("--")
        p.paragraph_format.left_indent = Inches(0.25)

    # Optional: Suggested List of Practicals (only when paired lab exists and practicals are provided)
    practicals = [p for p in (content.get("practicals") or []) if (isinstance(p, dict) and p.get("title")) or (isinstance(p, str) and p.strip())]
    if sf_lab and practicals:
        _add_section_heading(doc, "Suggested List of Practicals:")
        tp = doc.add_table(rows=len(practicals) + 1, cols=2)
        tp.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(tp)
        _write_cell(tp.cell(0, 0), "Sr. No.", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(tp.cell(0, 1), "Suggested Practical / Experiment", bold=True, fill_hex=HEADER_FILL_HEX)
        for idx, pr in enumerate(practicals, start=1):
            ptitle = pr.get("title") if isinstance(pr, dict) else str(pr)
            _write_cell(tp.cell(idx, 0), f"{idx}.", align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(tp.cell(idx, 1), str(ptitle).strip())

    # 12. CO to LO Mapping Table (T04)
    matrices = content.get("matrices") or {}
    co_keys = matrices.get("co_keys") or [str(c.get("co_id") or f"CO{i+1}").upper() for i, c in enumerate(cos)]
    co_lo_pi_text = matrices.get("co_lo_pi_text") or {}
    co_po = matrices.get("co_po") or {}
    co_pso = matrices.get("co_pso") or {}

    _add_section_heading(doc, "CO to LO Mapping:")
    t4 = doc.add_table(rows=max(1, len(co_keys)) + 1, cols=2)
    t4.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t4)
    _write_cell(t4.cell(0, 0), "CO", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
    _write_cell(t4.cell(0, 1), "Mapped to Learning Outcomes", bold=True, fill_hex=HEADER_FILL_HEX)
    for idx, co_id in enumerate(co_keys, start=1):
        _write_cell(t4.cell(idx, 0), co_id, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(t4.cell(idx, 1), co_lo_pi_text.get(co_id, ""), font_size=9.0)

    # 13. CO to PO Mapping Table (T05) — 13 columns (CO + PO 1..PO 12), n/N from compute_mappings
    _add_section_heading(doc, "CO to PO Mapping:")
    t5 = doc.add_table(rows=max(1, len(co_keys)) + 2, cols=13)
    t5.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t5)
    _write_cell(t5.cell(0, 0), "", bold=True, fill_hex=HEADER_FILL_HEX)
    _write_cell(t5.cell(1, 0), "", bold=True, fill_hex=HEADER_FILL_HEX)
    for po_num in range(1, 13):
        _write_cell(t5.cell(0, po_num), f"PO {po_num}", bold=True, font_size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
        _write_cell(t5.cell(1, po_num), PO_SUBTITLES[po_num - 1], bold=True, font_size=7.5, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
    for idx, co_id in enumerate(co_keys, start=2):
        _write_cell(t5.cell(idx, 0), co_id, bold=True, font_size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        row_m = co_po.get(co_id, {})
        for po_num in range(1, 13):
            val = str(row_m.get(f"PO{po_num}") or "").strip()
            if val in ("None", "-", "NA", "0") or val.startswith("0/"):
                val = ""
            _write_cell(t5.cell(idx, po_num), val, font_size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)

    # 14. CO to PSO Mapping Table (T06) — 4 columns (CO + PSO 1..PSO 3)
    _add_section_heading(doc, "CO to PSO Mapping:")
    t6 = doc.add_table(rows=max(1, len(co_keys)) + 1, cols=4)
    t6.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t6)
    _write_cell(t6.cell(0, 0), "", bold=True, fill_hex=HEADER_FILL_HEX)
    for pso_num in range(1, 4):
        _write_cell(t6.cell(0, pso_num), f"PSO {pso_num}", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
    for idx, co_id in enumerate(co_keys, start=1):
        _write_cell(t6.cell(idx, 0), co_id, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        row_m = co_pso.get(co_id, {})
        for pso_num in range(1, 4):
            val = str(row_m.get(f"PSO{pso_num}") or "").strip()
            if val in ("None", "-", "NA", "0") or val.startswith("0/"):
                val = ""
            _write_cell(t6.cell(idx, pso_num), val, align=WD_ALIGN_PARAGRAPH.CENTER)

    # 15. Annexure: Assessment Criteria of Learning Outcomes (T07)
    _add_section_heading(doc, "Annexure:")
    p_ann = doc.add_paragraph()
    p_ann.paragraph_format.space_after = Pt(4)
    r_ann = p_ann.add_run("Assessment Criteria of Learning Outcomes:")
    r_ann.font.name = "Calibri"
    r_ann.font.size = Pt(10.5)
    r_ann.bold = True

    annexure = [a for a in (content.get("assessment_criteria") or []) if isinstance(a, dict)]
    t7 = doc.add_table(rows=max(1, len(annexure)) + 1, cols=3)
    t7.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t7)
    _write_cell(t7.cell(0, 0), "Learning Outcomes:\nThe Learner will:", bold=True, fill_hex=HEADER_FILL_HEX)
    _write_cell(t7.cell(0, 1), "Assessment Criteria:\nThe Learner can:", bold=True, fill_hex=HEADER_FILL_HEX)
    _write_cell(t7.cell(0, 2), "Evaluated under ISA/MSE/ESE/LAB", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, fill_hex=HEADER_FILL_HEX)
    if annexure:
        for idx, item in enumerate(annexure, start=1):
            _write_cell(t7.cell(idx, 0), str(item.get("lo") or ""), font_size=9.0)
            _write_cell(t7.cell(idx, 1), str(item.get("criteria") or ""), font_size=9.0)
            _write_cell(t7.cell(idx, 2), str(item.get("evaluated_in") or "ISA/MSE/ESE"), align=WD_ALIGN_PARAGRAPH.CENTER, font_size=9.0)
    else:
        _write_cell(t7.cell(1, 0), "--")
        _write_cell(t7.cell(1, 1), "--")
        _write_cell(t7.cell(1, 2), "ISA/MSE/ESE", align=WD_ALIGN_PARAGRAPH.CENTER)

    hdr_code = str(sf_course.get("code") or (content.get("header") or {}).get("course_code") or "").strip()
    footer_label = f"Vidyalankar Institute of Technology – Detailed Syllabus ({hdr_code})" if hdr_code else "Vidyalankar Institute of Technology – Detailed Syllabus"
    apply_standard_footer(doc, footer_label, respect_template_first_page=False)

    doc.save(str(out_path))
    return out_path
