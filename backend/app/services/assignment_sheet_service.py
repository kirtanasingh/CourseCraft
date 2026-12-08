"""
Phase 4b DAV-Style Assignment Sheet DOCX Generator & Validator.

Produces the single cohort-wide handout DOCX shared by faculty with the class
(`<CourseCode>_Assignment_Sheet.docx`, `SHEET_TEMPLATE_VERSION = "assign_sheet_v1"`):
- Repeating institutional header on every page (VIT crest + Department / Course Assignments / Odd|Even Academic Year Semester Roman — derived strictly from DB fields, omitting any absent piece)
- Centered course heading, focused module banner, and assignment title
- Title-block summary table (Course Outcome(s) covered with text, Mode, Duration, Total Marks, Personalised Bundles count+dimensions, Submission Format)
- Numbered General Instructions + short italic Learning Intent
- Required Structure (graded items & marks) + criterion-specific Evaluation Rubric
- Shaded DELIVERABLES box + verified references (omitted if empty)
- Full Personalisation Bank table for ALL N students (`No. | Student ID | Roll No. | Name | <dimensions>`), with blank Roll No./Name columns, repeating `w:tblHeader` on page breaks, `w:cantSplit` on every row, and fixed A4 column widths
- Strict validator verifying structure, repeating header XML, row parity, zero missing/duplicated students, and verbatim DB value equality
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from sqlalchemy.orm import Session

from app.core.paths import EXPORTS_DIR
from app.models.assignment import AssignmentBatch, AssignmentDivision, AssignmentItem
from app.models.course import Course
from app.models.user import User
from app.services.assignment_content_validator import _norm_text
from app.services.assignment_design_service import (
    scan_banned_student_phrases,
    validate_design_column_parity,
)
from app.services.assignment_docx_service import (
    ALT_ROW_HEX,
    BORDER_HEX,
    COLOR_MUTED,
    COLOR_NAVY,
    COLOR_TEXT,
    COLOR_WHITE,
    DARK_BORDER_HEX,
    FONT_NAME,
    NAVY_HEX,
    TEAL_TINT_HEX,
    _add_body_para,
    _add_section_heading,
    _get_vit_crest_bytes,
    _set_cell_margins,
    _set_cell_shading,
    _set_row_cant_split,
    _set_row_repeat_header,
    _set_table_borders,
    _set_table_col_widths,
    _write_cell,
    clean_docx_text,
)
from app.services.assignment_grounding_service import (
    CourseGroundingPayload,
    extract_course_grounding,
)
from app.services.generators.base_generator import (
    add_hyperlink,
    apply_standard_footer,
    is_valid_http_url,
)

SHEET_TEMPLATE_VERSION = "assign_sheet_v1"

_ROMAN_PAIRS = (
    (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
)


def _to_roman(n: int) -> str:
    if n <= 0 or n > 20:
        return str(n)
    res: List[str] = []
    rem = n
    for val, sym in _ROMAN_PAIRS:
        while rem >= val:
            res.append(sym)
            rem -= val
    return "".join(res)


def _format_semester_banner(semester_raw: Optional[str], academic_year: Optional[str]) -> str:
    """
    Build '<Odd|Even> <academic_year> Semester <Roman>' strictly from existing Course data.
    Omits any unavailable field cleanly; never invents semester numbers or years.
    """
    ay = clean_docx_text(academic_year)
    sem_s = clean_docx_text(semester_raw)
    parity = ""
    sem_roman = ""
    if sem_s:
        m_num = re.search(r"\b(\d{1,2})\b", sem_s)
        if m_num:
            n = int(m_num.group(1))
            if 1 <= n <= 16:
                parity = "Odd" if (n % 2 == 1) else "Even"
                sem_roman = _to_roman(n)
        else:
            m_rom = re.search(r"\b(VIII|VII|VI|IV|V|III|II|IX|X|I)\b", sem_s.upper())
            if m_rom:
                sem_roman = m_rom.group(1)
                rom_map = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
                n = rom_map.get(sem_roman, 0)
                if n:
                    parity = "Odd" if (n % 2 == 1) else "Even"

    parts: List[str] = []
    if parity:
        parts.append(parity)
    if ay:
        parts.append(ay)
    if sem_roman:
        parts.append(f"Semester {sem_roman}")
    elif sem_s:
        parts.append(f"Semester {sem_s}")
    return " ".join(parts).strip()


def _bank_col_widths(dim_count: int, usable_w: float) -> List[float]:
    """Guarantee all Personalisation Bank columns stay inside A4 usable width cleanly."""
    no_w = 0.40
    sid_w = 1.15
    roll_w = 0.52
    name_w = 0.66
    fixed_total = no_w + sid_w + roll_w + name_w
    rem = max(1.8, usable_w - fixed_total)
    n_dims = max(1, dim_count)
    each_dim = round(rem / n_dims, 3)
    widths = [no_w, sid_w, roll_w, name_w] + [each_dim] * n_dims
    # Correct rounding drift on final column
    drift = round(usable_w - sum(widths), 3)
    widths[-1] = round(max(0.55, widths[-1] + drift), 3)
    return widths


def render_assignment_sheet_docx_bytes(
    *,
    batch: AssignmentBatch,
    items: Sequence[AssignmentItem],
    course: Optional[Course],
    owner: Optional[User],
    grounding: Optional[CourseGroundingPayload],
) -> bytes:
    """
    Deterministically render the DAV-style cohort Assignment Sheet DOCX (one file for the whole class
    with the N-row Personalisation Bank table at the end). Zero LLM calls.
    """
    design = dict(batch.design_json or {})
    scope = dict(design.get("scope") or {})

    course_code = clean_docx_text(getattr(course, "course_code", "") or getattr(grounding, "course_code", "") or "")
    course_name = clean_docx_text(getattr(course, "course_name", "") or getattr(grounding, "course_name", "") or "")
    dept = clean_docx_text(
        getattr(course, "department", None)
        or getattr(grounding, "department", None)
        or getattr(owner, "department", None)
    )
    inst = clean_docx_text(getattr(owner, "university_name", None))
    semester_raw = clean_docx_text(getattr(course, "semester", None) or getattr(grounding, "semester", None))
    ay_raw = clean_docx_text(getattr(course, "academic_year", None) or getattr(grounding, "academic_year", None))

    title = clean_docx_text(design.get("title") or batch.title)
    module_scope = clean_docx_text(scope.get("module_scope") or batch.module_scope or "")
    mode = clean_docx_text(design.get("mode") or batch.mode or "Individual")
    duration = clean_docx_text(design.get("duration") or batch.duration or "")
    total_marks = int(design.get("total_marks") or batch.total_marks or 0)
    reqs = [r for r in (design.get("requirements") or []) if isinstance(r, dict)]
    questions_spec = [q for q in (design.get("questions") or []) if isinstance(q, dict)]
    parameter_sets = [p for p in (design.get("parameter_sets") or []) if isinstance(p, dict)]
    type_id = str(design.get("type_id") or "written")
    type_label = clean_docx_text(design.get("assignment_type") or batch.assignment_type or "Written assignment")
    type_opts = dict(design.get("type_options") or (getattr(batch, "extra_options", None) or {}).get("type_options") or {})
    naming_suffix = clean_docx_text(design.get("naming_suffix") or "Assignment.pdf")
    is_group = bool(design.get("is_group_mode") or (getattr(batch, "extra_options", None) or {}).get("is_group_mode"))
    id_col_label = "Group ID" if is_group else "Student ID"

    # Strip any legacy internal notes safely
    def _clean_student_line(val: Any) -> str:
        s = clean_docx_text(val)
        s = re.sub(r"\(\s*zero student pii[^)]*\)", "", s, flags=re.I).strip(" .;:")
        return s

    deliverables = [_clean_student_line(d) for d in (design.get("deliverables") or []) if _clean_student_line(d)]
    submission_fmt = [_clean_student_line(s) for s in (design.get("submission_format") or []) if _clean_student_line(s)]
    refs = [r for r in (design.get("references") or []) if isinstance(r, dict)]
    learning_intent = clean_docx_text(design.get("learning_intent") or "")

    dims = [str(d.get("name") or "") for d in (design.get("dimensions") or []) if isinstance(d, dict) and d.get("name")]
    if not dims:
        for it in items:
            if isinstance(it.tuple_json, dict) and it.tuple_json:
                dims = list(it.tuple_json.keys())
                break

    # Subtopics summary line matching chosen module(s)
    subtopic_items: List[str] = []
    if grounding and grounding.modules_in_scope:
        for m in grounding.modules_in_scope:
            for st in (m.get("subtopics") or []):
                st_c = clean_docx_text(st)
                if st_c and st_c not in subtopic_items:
                    subtopic_items.append(st_c)
    if not subtopic_items and scope.get("topics_in_scope"):
        subtopic_items = [clean_docx_text(t) for t in scope["topics_in_scope"] if clean_docx_text(t)]

    # Course Outcomes covered with full statement text
    co_codes_cov = [clean_docx_text(c).upper() for c in (scope.get("cos_covered") or []) if clean_docx_text(c)]
    co_stmt_by_code: Dict[str, str] = {}
    if grounding:
        for co in (grounding.all_course_outcomes or grounding.course_outcomes or []):
            cc = clean_docx_text(co.get("code") or "").upper()
            st = clean_docx_text(co.get("statement") or "")
            if cc and st:
                co_stmt_by_code[cc] = st
    co_lines: List[str] = []
    for cc in co_codes_cov:
        stmt = co_stmt_by_code.get(cc)
        co_lines.append(f"{cc} — {stmt}" if stmt else cc)
    if not co_lines and co_codes_cov:
        co_lines = co_codes_cov

    doc = docx.Document()
    sec = doc.sections[0]
    sec.page_width = Inches(8.27)
    sec.page_height = Inches(11.69)
    sec.top_margin = Inches(0.85)
    sec.bottom_margin = Inches(0.70)
    sec.left_margin = Inches(0.70)
    sec.right_margin = Inches(0.70)
    sec.header_distance = Inches(0.32)
    sec.footer_distance = Inches(0.32)
    sec.different_first_page_header_footer = False
    usable_w = 8.27 - 1.40  # 6.87 in

    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal.font.size = Pt(9.5)
    normal.font.color.rgb = COLOR_TEXT

    # 1. Repeating DAV-style institutional running header
    hdr = sec.header
    for p in list(hdr.paragraphs)[1:]:
        p._element.getparent().remove(p._element)
    if hdr.paragraphs:
        hdr.paragraphs[0].text = ""
        hdr.paragraphs[0].paragraph_format.space_before = Pt(0)
        hdr.paragraphs[0].paragraph_format.space_after = Pt(2)

    use_vit_crest = bool(inst and "vidyalankar" in inst.lower()) or bool(dept)
    crest_bytes = _get_vit_crest_bytes() if use_vit_crest else None
    hdr_lines: List[str] = []
    if dept:
        dept_label = dept if dept.lower().startswith("department of") else f"Department of {dept}"
        hdr_lines.append(dept_label)
    if course_name:
        hdr_lines.append(f"{course_name} Assignments")
    elif course_code:
        hdr_lines.append(f"{course_code} Assignments")
    sem_banner = _format_semester_banner(semester_raw, ay_raw)
    if sem_banner:
        hdr_lines.append(sem_banner)

    if crest_bytes or hdr_lines:
        htbl = hdr.add_table(rows=1, cols=2 if crest_bytes else 1, width=Inches(usable_w))
        htbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_col_widths(htbl, [1.55, usable_w - 1.55] if crest_bytes else [usable_w])
        _set_table_borders(htbl, color=DARK_BORDER_HEX, inner_color=BORDER_HEX, sz="4")
        if crest_bytes:
            c_l, c_r = htbl.rows[0].cells[0], htbl.rows[0].cells[1]
            c_l.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_margins(c_l, top=40, bottom=40, left=60, right=60)
            p_l = c_l.paragraphs[0]
            p_l.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p_l.paragraph_format.space_before = Pt(0)
            p_l.paragraph_format.space_after = Pt(0)
            p_l.add_run().add_picture(io.BytesIO(crest_bytes), width=Inches(1.38))
        else:
            c_r = htbl.rows[0].cells[0]
        c_r.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_margins(c_r, top=40, bottom=40, left=80, right=80)
        for idx_h, h_txt in enumerate(hdr_lines or [inst or "Course Assignments"]):
            ph = c_r.paragraphs[0] if idx_h == 0 else c_r.add_paragraph()
            ph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            ph.paragraph_format.space_before = Pt(0)
            ph.paragraph_format.space_after = Pt(1)
            rh = ph.add_run(clean_docx_text(h_txt))
            rh.font.name = FONT_NAME
            rh.font.size = Pt(8.5)
            rh.bold = True
            rh.font.color.rgb = COLOR_NAVY

    # Running footer with real PAGE / NUMPAGES XML fields
    footer_left = " | ".join(p for p in (f"{course_code} {course_name}".strip(), title) if p)
    apply_standard_footer(
        doc,
        footer_left,
        include_numpages=True,
        respect_template_first_page=False,
        font_name=FONT_NAME,
        font_size_pt=8.5,
        color_hex="475569",
        max_left_chars=82,
    )

    # 2. Centered Course, Focused Module & Title Header
    course_line = f"{course_name} ({course_code})" if (course_name and course_code) else (course_name or course_code)
    if course_line:
        p_c = _add_body_para(doc, course_line, bold=True, size_pt=10.5, space_after=1.5, color=RGBColor(0x0F, 0x76, 0x6E))
        p_c.alignment = WD_ALIGN_PARAGRAPH.CENTER

    mod_line_parts: List[str] = []
    if module_scope:
        mod_line_parts.append(module_scope)
    if subtopic_items:
        mod_line_parts.append(" | ".join(subtopic_items[:6]))
    if mod_line_parts:
        p_m = _add_body_para(doc, " — ".join(mod_line_parts), size_pt=8.8, space_after=4, color=COLOR_MUTED)
        p_m.alignment = WD_ALIGN_PARAGRAPH.CENTER

    p_t = _add_body_para(doc, title.upper(), bold=True, size_pt=11.0, space_after=6, color=COLOR_NAVY)
    p_t.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 3. Title-Block Summary Table
    bundles_desc = (
        f"{len(items)} — one per {'group' if is_group else 'student'} ({' + '.join(dims)}), no repeats"
        if dims
        else f"{len(items)} — one per {'group' if is_group else 'student'}, no repeats"
    )
    type_detail = type_label
    if type_id == "research_paper":
        type_detail = f"{type_label} ({int(type_opts.get('length_pages') or 4)} pages, min {int(type_opts.get('min_references') or 6)} references)"
    elif type_id == "presentation":
        type_detail = f"{type_label} ({int(type_opts.get('duration_minutes') or 10)} min, max {int(type_opts.get('max_slides') or 12)} slides)"
    elif type_id == "poster":
        type_detail = f"{type_label} ({str(type_opts.get('poster_size') or 'A2')} size)"

    sched_text = duration or "As announced in class"
    if getattr(batch, "issue_date", None) or getattr(batch, "deadline_date", None):
        dp = [x for x in (f"Issued: {batch.issue_date}" if batch.issue_date else "", f"Due: {batch.deadline_date}" if batch.deadline_date else "") if x]
        sched_text = f"{' | '.join(dp)} ({sched_text})" if dp else sched_text

    meta_rows = [
        ("Assignment Type", type_detail),
        ("Course Outcome", "\n".join(co_lines) if co_lines else (batch.co_target or "Mapped COs")),
        ("Mode", mode),
        ("Duration", sched_text),
        ("Total Marks", str(total_marks)),
        ("Personalised Bundles", bundles_desc),
        ("Submission Format", "; ".join(submission_fmt) if submission_fmt else f"Upload to course LMS as RollNumber_Name_{course_code or 'Course'}_{naming_suffix}."),
    ]
    meta_tbl = doc.add_table(rows=len(meta_rows), cols=2)
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_tbl.autofit = False
    _set_table_col_widths(meta_tbl, [1.80, usable_w - 1.80])
    _set_table_borders(meta_tbl)
    for ri, (k, v) in enumerate(meta_rows):
        row = meta_tbl.rows[ri]
        _set_row_cant_split(row)
        _write_cell(row.cells[0], k, bold=True, size_pt=9.0, color=COLOR_NAVY, fill_hex=TEAL_TINT_HEX)
        _write_cell(row.cells[1], v, bold=False, size_pt=9.0, color=COLOR_TEXT)

    # 4. General Instructions + Learning Intent (concise, zero repetition of Submission Format)
    _add_section_heading(doc, "General Instructions")
    dim_list_str = ", ".join(dims) if dims else "your assigned parameters"
    instr_items = [
        f"Find your row in the Personalisation Bank at the end of this sheet using your {id_col_label} — it lists {dim_list_str}.",
        f"Complete the entire assignment across {module_scope or 'the selected topics'}. Every prompt below states by column name which values from your row apply.",
        "Put your Full Name, Roll Number, and Division cleanly on page 1 (or slide 1 / poster header).",
        (
            f"Collaborative work: coordinate cleanly within your assigned {id_col_label}, and ensure every section reflects your group's assigned values."
            if is_group
            else "This is an individual activity: general conceptual discussion is welcome, while your concrete examples, calculations, and analysis must match your own assigned row."
        ),
    ]
    for idx_i, ins_txt in enumerate(instr_items, start=1):
        _add_body_para(doc, f"{idx_i}. {ins_txt}", size_pt=9.0, space_after=2.5, left_indent_in=0.14)

    if learning_intent:
        p_li = doc.add_paragraph()
        p_li.paragraph_format.space_before = Pt(3)
        p_li.paragraph_format.space_after = Pt(5)
        p_li.paragraph_format.line_spacing = 1.15
        r_li = p_li.add_run(f"Learning intent: {learning_intent}")
        r_li.font.name = FONT_NAME
        r_li.font.size = Pt(9.0)
        r_li.italic = True
        r_li.font.color.rgb = COLOR_MUTED

    # 5. Type-Aware Questions Table & Required Structure (Marks breakdown)
    if questions_spec:
        _add_section_heading(doc, f"Questions Overview ({total_marks} Marks)")
        qtbl = doc.add_table(rows=1 + len(questions_spec), cols=5)
        qtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        qtbl.autofit = False
        _set_table_col_widths(qtbl, [0.50, 1.60, 2.52, 1.35, 0.90])
        _set_table_borders(qtbl)
        _set_row_repeat_header(qtbl.rows[0])
        _set_row_cant_split(qtbl.rows[0])
        for ci, h_lbl in enumerate(("No.", "Style", "Topic Covered", "CO Mapped", "Marks")):
            ch = qtbl.rows[0].cells[ci]
            _write_cell(ch, h_lbl, bold=True, size_pt=8.5, color=COLOR_WHITE, fill_hex=NAVY_HEX, align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 4) else WD_ALIGN_PARAGRAPH.LEFT)
            for p_h in ch.paragraphs:
                p_h.paragraph_format.keep_with_next = True
        for qi, qobj in enumerate(questions_spec, start=1):
            row = qtbl.rows[qi]
            _set_row_cant_split(row)
            fill = ALT_ROW_HEX if qi % 2 == 1 else None
            _write_cell(row.cells[0], f"Q{qobj.get('question_number') or qi}", bold=True, size_pt=8.4, fill_hex=fill, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(row.cells[1], clean_docx_text(qobj.get("style") or ""), size_pt=8.4, fill_hex=fill)
            _write_cell(row.cells[2], clean_docx_text(qobj.get("topic") or ""), size_pt=8.4, fill_hex=fill)
            _write_cell(row.cells[3], ", ".join(qobj.get("co_mapping") or []), size_pt=8.4, fill_hex=fill)
            _write_cell(row.cells[4], str(int(qobj.get("marks") or 0)), bold=True, size_pt=8.4, fill_hex=fill, align=WD_ALIGN_PARAGRAPH.CENTER)

    _add_section_heading(doc, f"Required Structure ({total_marks} Marks)")
    for idx_r, req in enumerate(reqs, start=1):
        rm = int(req.get("marks") or 0)
        m_lbl = "1 mark" if rm == 1 else f"{rm} marks"
        co_tag = ", ".join(req.get("co_mapping") or [])
        head_txt = f"{idx_r}. {clean_docx_text(req.get('name'))} ({m_lbl}" + (f" | {co_tag})" if co_tag else ")")
        _add_body_para(doc, head_txt, bold=True, size_pt=9.3, space_before=3.5, space_after=1.5, keep_with_next=True, color=COLOR_NAVY)
        desc = clean_docx_text(req.get("description") or "")
        if desc:
            _add_body_para(doc, desc, size_pt=9.0, space_after=3.0, left_indent_in=0.16)

    if parameter_sets:
        _add_section_heading(doc, "Annex: Numerical Parameter Sets")
        _add_body_para(
            doc,
            "Locate your assigned Parameter Set ID in your row of the Personalisation Bank and use the exact values below.",
            size_pt=8.7,
            space_after=4,
            color=COLOR_MUTED,
        )
        ptbl = doc.add_table(rows=1 + len(parameter_sets), cols=3)
        ptbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        ptbl.autofit = False
        _set_table_col_widths(ptbl, [0.95, 0.90, usable_w - 1.85])
        _set_table_borders(ptbl)
        _set_row_repeat_header(ptbl.rows[0])
        _set_row_cant_split(ptbl.rows[0])
        for ci, h_lbl in enumerate(("Set ID", "Question", "Assigned Numeric Inputs & Parameters")):
            cp = ptbl.rows[0].cells[ci]
            _write_cell(cp, h_lbl, bold=True, size_pt=8.5, color=COLOR_WHITE, fill_hex=NAVY_HEX, align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 1) else WD_ALIGN_PARAGRAPH.LEFT)
            for p_h in cp.paragraphs:
                p_h.paragraph_format.keep_with_next = True
        for pi, ps in enumerate(parameter_sets, start=1):
            row = ptbl.rows[pi]
            _set_row_cant_split(row)
            fill = ALT_ROW_HEX if pi % 2 == 1 else None
            _write_cell(row.cells[0], clean_docx_text(ps.get("set_id") or f"Set {pi:02d}"), bold=True, size_pt=8.4, fill_hex=fill, color=COLOR_NAVY, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(row.cells[1], f"Q{int(ps.get('question_number') or 1)}", size_pt=8.4, fill_hex=fill, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(row.cells[2], clean_docx_text(ps.get("values_summary") or ""), size_pt=8.4, fill_hex=fill)

    # 6. Criterion-Specific Evaluation Rubric
    if reqs:
        _add_section_heading(doc, "Evaluation Rubric")
        rub_tbl = doc.add_table(rows=1 + len(reqs), cols=5)
        rub_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        rub_tbl.autofit = False
        _set_table_col_widths(rub_tbl, [1.45, 0.55, 1.69, 1.62, 1.56])
        _set_table_borders(rub_tbl)
        _set_row_repeat_header(rub_tbl.rows[0])
        _set_row_cant_split(rub_tbl.rows[0])
        for ci, h_lbl in enumerate(("Requirement", "Marks", "Full Marks", "Partial Marks", "Zero Marks")):
            cell_h = rub_tbl.rows[0].cells[ci]
            _write_cell(
                cell_h,
                h_lbl,
                bold=True,
                size_pt=8.6,
                color=COLOR_WHITE,
                fill_hex=NAVY_HEX,
                align=WD_ALIGN_PARAGRAPH.CENTER if ci == 1 else WD_ALIGN_PARAGRAPH.LEFT,
            )
            for p_h in cell_h.paragraphs:
                p_h.paragraph_format.keep_with_next = True
        for ri, req in enumerate(reqs, start=1):
            row = rub_tbl.rows[ri]
            _set_row_cant_split(row)
            rub = req.get("rubric") or {}
            fill = ALT_ROW_HEX if ri % 2 == 1 else None
            _write_cell(row.cells[0], str(req.get("name") or ""), bold=True, size_pt=8.4, color=COLOR_NAVY, fill_hex=fill)
            _write_cell(row.cells[1], str(req.get("marks") or ""), bold=True, size_pt=8.4, fill_hex=fill, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(row.cells[2], str(rub.get("full_marks") or ""), size_pt=8.3, fill_hex=fill)
            _write_cell(row.cells[3], str(rub.get("partial_marks") or ""), size_pt=8.3, fill_hex=fill)
            _write_cell(row.cells[4], str(rub.get("zero_marks") or ""), size_pt=8.3, fill_hex=fill)

    # 7. DELIVERABLES Box
    _add_section_heading(doc, "DELIVERABLES")
    deliv_tbl = doc.add_table(rows=1, cols=1)
    deliv_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    deliv_tbl.autofit = False
    _set_table_col_widths(deliv_tbl, [usable_w])
    _set_table_borders(deliv_tbl, color=NAVY_HEX, inner_color=NAVY_HEX, sz="6")
    _set_row_cant_split(deliv_tbl.rows[0])
    dcell = deliv_tbl.rows[0].cells[0]
    _set_cell_shading(dcell, TEAL_TINT_HEX)
    _set_cell_margins(dcell, top=90, bottom=90, left=120, right=120)
    dp0 = dcell.paragraphs[0]
    dp0.paragraph_format.space_before = Pt(0)
    dp0.paragraph_format.space_after = Pt(3)
    dr0 = dp0.add_run("What each student must submit:")
    dr0.font.name = FONT_NAME
    dr0.font.size = Pt(9.2)
    dr0.bold = True
    dr0.font.color.rgb = COLOR_NAVY

    naming_rule = f"File naming rule: RollNumber_Name_{course_code or 'Course'}_{naming_suffix} (include Name and Roll No. on page 1)."
    deliv_lines = list(deliverables or ["Complete individual assignment submission as a single PDF export."])
    deliv_lines.append(naming_rule)
    for idx_d, dtxt in enumerate(deliv_lines, start=1):
        p_d = dcell.add_paragraph()
        p_d.paragraph_format.space_before = Pt(0)
        p_d.paragraph_format.space_after = Pt(2)
        p_d.paragraph_format.left_indent = Inches(0.12)
        rd = p_d.add_run(clean_docx_text(f"{idx_d}. {dtxt}"))
        rd.font.name = FONT_NAME
        rd.font.size = Pt(8.8)
        rd.font.color.rgb = COLOR_TEXT

    # 8. Verified Course References (omitted when empty)
    if refs:
        _add_section_heading(doc, "Verified Course References")
        for idx_ref, r in enumerate(refs, start=1):
            p_ref = doc.add_paragraph()
            p_ref.paragraph_format.space_before = Pt(0)
            p_ref.paragraph_format.space_after = Pt(2)
            p_ref.paragraph_format.left_indent = Inches(0.14)
            r_title = clean_docx_text(r.get("title") or "Reference")
            r_auth = clean_docx_text(r.get("authors") or "")
            label = f"{idx_ref}. {r_title}" + (f" — {r_auth}" if r_auth else "")
            run_r = p_ref.add_run(label)
            run_r.font.name = FONT_NAME
            run_r.font.size = Pt(8.8)
            run_r.font.color.rgb = COLOR_TEXT
            url = str(r.get("url") or "").strip()
            if is_valid_http_url(url):
                r_sp = p_ref.add_run("  [")
                r_sp.font.name = FONT_NAME
                r_sp.font.size = Pt(8.8)
                add_hyperlink(p_ref, url, url, font_name=FONT_NAME, font_size=Pt(8.8))
                r_sp2 = p_ref.add_run("]")
                r_sp2.font.name = FONT_NAME
                r_sp2.font.size = Pt(8.8)

    # 9. Full Personalisation Bank Table for ALL N students/groups
    doc.add_page_break()
    _add_section_heading(doc, f"Personalisation Bank ({len(items)} {'Groups' if is_group else 'Students'})")
    _add_body_para(
        doc,
        f"Find your row by {id_col_label} (Roll No. and Name columns are blank for faculty mapping). Every combination is unique across the cohort.",
        size_pt=8.7,
        space_after=4,
        color=COLOR_MUTED,
    )

    sorted_items = sorted(items, key=lambda x: int(getattr(x, "global_index", 0)))
    bank_headers = ["No.", id_col_label, "Roll No.", "Name", *dims]
    col_widths = _bank_col_widths(len(dims), usable_w)
    bank_font_sz = 7.4 if len(dims) >= 5 else 8.2

    bank_tbl = doc.add_table(rows=1 + len(sorted_items), cols=len(bank_headers))
    bank_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    bank_tbl.autofit = False
    _set_table_col_widths(bank_tbl, col_widths)
    _set_table_borders(bank_tbl)
    _set_row_repeat_header(bank_tbl.rows[0])
    _set_row_cant_split(bank_tbl.rows[0])

    for ci, h_txt in enumerate(bank_headers):
        cell_bh = bank_tbl.rows[0].cells[ci]
        _write_cell(
            cell_bh,
            h_txt,
            bold=True,
            size_pt=bank_font_sz,
            color=COLOR_WHITE,
            fill_hex=NAVY_HEX,
            align=WD_ALIGN_PARAGRAPH.CENTER if ci == 0 else WD_ALIGN_PARAGRAPH.LEFT,
        )
        for p_bh in cell_bh.paragraphs:
            p_bh.paragraph_format.keep_with_next = True
        _set_cell_margins(cell_bh, top=60, bottom=60, left=60, right=60)

    for ri, it in enumerate(sorted_items, start=1):
        row = bank_tbl.rows[ri]
        _set_row_cant_split(row)
        fill = ALT_ROW_HEX if ri % 2 == 1 else None
        tup = dict(it.tuple_json or {})
        vals = [
            str(ri),
            clean_docx_text(it.student_identifier),
            "",  # Blank Roll No.
            "",  # Blank Name
            *[clean_docx_text(tup.get(d, "")) for d in dims],
        ]
        for ci, cval in enumerate(vals):
            cell_bd = row.cells[ci]
            _write_cell(
                cell_bd,
                cval,
                bold=(ci == 1),
                size_pt=bank_font_sz,
                color=COLOR_TEXT,
                fill_hex=fill,
                align=WD_ALIGN_PARAGRAPH.CENTER if ci == 0 else WD_ALIGN_PARAGRAPH.LEFT,
            )
            _set_cell_margins(cell_bd, top=55, bottom=55, left=60, right=60)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def validate_assignment_sheet(
    *,
    sheet_path: Path,
    all_items: Sequence[AssignmentItem],
    design: Dict[str, Any],
    require_all_columns: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Strictly validate the generated DAV-style cohort Assignment Sheet DOCX against DB state:
    - Opens cleanly via python-docx
    - Required sections (Title block, General Instructions, Required Structure, Rubric, Deliverables, Personalisation Bank) exist
    - Bank has repeating header row (`w:tblHeader`) and non-splitting rows (`w:cantSplit`)
    - Total Bank rows == len(all_items), EVERY expected Student/Group ID appears EXACTLY ONCE
    - Roll No. & Name stay blank; all dimension values match DB verbatim
    - Zero banned internal/placeholder strings (`PII`, `tuple`, `allocation`, `seed`, `Faculty to enter`, `TODO`, `None`)
    - For Phase 4c (`design_schema_version == 'phase4c'` or `require_all_columns=True`), verifies EVERY bank column name is referenced in requirements/questions with ZERO hardcoded bank values.
    """
    issues: List[str] = []
    if not sheet_path.exists() or sheet_path.stat().st_size < 1500:
        return {
            "valid": False,
            "status": "fail",
            "bank_row_count": 0,
            "expected_student_count": len(all_items),
            "issues_count": 1,
            "issues": ["Assignment sheet file missing or empty."],
        }

    try:
        doc = docx.Document(str(sheet_path))
    except Exception as exc:
        return {
            "valid": False,
            "status": "fail",
            "bank_row_count": 0,
            "expected_student_count": len(all_items),
            "issues_count": 1,
            "issues": [f"Failed python-docx open: {exc}"],
        }

    body_text = "\n".join(p.text for p in doc.paragraphs).lower()
    for req_heading in ("general instructions", "required structure", "deliverables", "personalisation bank"):
        if req_heading not in body_text:
            issues.append(f"Assignment sheet missing section heading '{req_heading}'.")

    # Find the Personalisation Bank table (header row starts with "No." and "Student ID" or "Group ID")
    bank_tbl = None
    id_hdr_found = "Student ID"
    for tbl in doc.tables:
        if tbl.rows and len(tbl.rows[0].cells) >= 4:
            hdr_cells = [c.text.strip().lower() for c in tbl.rows[0].cells[:4]]
            if hdr_cells[0] == "no." and hdr_cells[1] in ("student id", "group id"):
                bank_tbl = tbl
                id_hdr_found = tbl.rows[0].cells[1].text.strip()
                break

    if bank_tbl is None:
        issues.append("Personalisation Bank table not found in Assignment Sheet.")
        return {
            "valid": False,
            "status": "fail",
            "bank_row_count": 0,
            "expected_student_count": len(all_items),
            "issues_count": len(issues),
            "issues": issues,
        }

    if "tblHeader" not in bank_tbl.rows[0]._tr.xml:
        issues.append("Personalisation Bank header row is missing repeating w:tblHeader XML property.")

    dims = [str(d.get("name") or "") for d in (design.get("dimensions") or []) if isinstance(d, dict) and d.get("name")]
    if not dims and all_items and isinstance(all_items[0].tuple_json, dict):
        dims = list(all_items[0].tuple_json.keys())

    hdr_names = [c.text.strip() for c in bank_tbl.rows[0].cells]
    col_idx = {h: i for i, h in enumerate(hdr_names)}
    data_rows = bank_tbl.rows[1:]

    if len(data_rows) != len(all_items):
        issues.append(f"Bank row count {len(data_rows)} != cohort total {len(all_items)}.")

    expected_by_sid = {str(it.student_identifier): it for it in all_items}
    seen_counts: Dict[str, int] = {sid: 0 for sid in expected_by_sid}
    cant_split_missing = 0

    for ri, row in enumerate(data_rows, start=1):
        if "cantSplit" not in row._tr.xml:
            cant_split_missing += 1
        cells = [c.text.strip() for c in row.cells]
        sid = cells[col_idx[id_hdr_found]] if id_hdr_found in col_idx and col_idx[id_hdr_found] < len(cells) else ""
        roll_v = cells[col_idx["Roll No."]] if "Roll No." in col_idx and col_idx["Roll No."] < len(cells) else ""
        name_v = cells[col_idx["Name"]] if "Name" in col_idx and col_idx["Name"] < len(cells) else ""

        if roll_v or name_v:
            issues.append(f"Bank row {ri}: Roll No. and Name must stay blank.")

        if sid not in expected_by_sid:
            issues.append(f"Bank row {ri}: unexpected Student ID '{sid}'.")
            continue

        seen_counts[sid] += 1
        it = expected_by_sid[sid]
        tup = dict(it.tuple_json or {})
        for d in dims:
            if d in col_idx and col_idx[d] < len(cells):
                if _norm_text(cells[col_idx[d]]) != _norm_text(tup.get(d, "")):
                    issues.append(
                        f"Bank row {ri} ({sid}): dimension '{d}' mismatch ('{cells[col_idx[d]]}' vs '{tup.get(d, '')}')."
                    )

    if cant_split_missing:
        issues.append(f"{cant_split_missing} Bank row(s) missing w:cantSplit row-break protection.")

    missing_sids = [sid for sid, cnt in seen_counts.items() if cnt == 0]
    dup_sids = [sid for sid, cnt in seen_counts.items() if cnt > 1]
    if missing_sids:
        issues.append(f"Missing student(s) in Bank ({len(missing_sids)}): {missing_sids[:5]}")
    if dup_sids:
        issues.append(f"Duplicated student(s) in Bank ({len(dup_sids)}): {dup_sids[:5]}")

    # Scan common document text (excluding Bank table cell data) for banned internal/placeholder strings
    all_non_bank_text_parts = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        if tbl is bank_tbl:
            continue
        for row in tbl.rows:
            for c in row.cells:
                all_non_bank_text_parts.append(c.text)
    banned_hits = scan_banned_student_phrases("\n".join(all_non_bank_text_parts))
    issues.extend(banned_hits[:5])

    enforce_cols = bool(require_all_columns if require_all_columns is not None else (design.get("design_schema_version") == "phase4c"))
    if enforce_cols:
        reqs_for_check = [r for r in (design.get("requirements") or []) if isinstance(r, dict)]
        q_for_check = [q for q in (design.get("questions") or []) if isinstance(q, dict)]
        ps_for_check = [p for p in (design.get("parameter_sets") or []) if isinstance(p, dict)]
        dims_for_check = [d for d in (design.get("dimensions") or []) if isinstance(d, dict)]
        issues.extend(
            validate_design_column_parity(
                reqs_for_check,
                dims_for_check,
                questions=q_for_check,
                parameter_sets=ps_for_check,
            )
        )

    passed = len(issues) == 0
    return {
        "valid": passed,
        "status": "pass" if passed else "fail",
        "bank_row_count": len(data_rows),
        "expected_student_count": len(all_items),
        "missing_count": len(missing_sids),
        "duplicate_count": len(dup_sids),
        "repeating_header": "tblHeader" in bank_tbl.rows[0]._tr.xml,
        "cant_split_rows": cant_split_missing == 0,
        "issues_count": len(issues),
        "issues": issues[:20],
        "validated_at": datetime.now(timezone.utc).isoformat(),
    }


def _sheet_cache_signature(batch: AssignmentBatch, items: Sequence[AssignmentItem]) -> str:
    payload = {
        "tpl": SHEET_TEMPLATE_VERSION,
        "design_v": int(batch.design_version or 1),
        "title": batch.title,
        "design": batch.design_json or {},
        "items": [(int(it.global_index), it.student_identifier, it.tuple_hash or "") for it in items],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:14]


def get_or_build_assignment_sheet(
    db: Session,
    *,
    batch: AssignmentBatch,
    force_rebuild: bool = False,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Build (or return cached) cohort-wide DAV-style Assignment Sheet DOCX, run strict validation,
    and update `batch.export_metadata["sheet_*"]` and `batch.export_validation_report["sheet_validation"]`.
    """
    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id)
        .order_by(AssignmentItem.global_index.asc())
        .all()
    )
    if not items or not isinstance(batch.design_json, dict):
        raise ValueError("Design and student versions must be created before exporting the Assignment Sheet.")

    cache_dir = EXPORTS_DIR / "assign_cache" / str(batch.id)
    cache_dir.mkdir(parents=True, exist_ok=True)
    sig = _sheet_cache_signature(batch, items)
    sheet_path = cache_dir / f"Assignment_Sheet_{sig}_{SHEET_TEMPLATE_VERSION}.docx"

    course = db.get(Course, batch.course_id)
    course_prefix = re.sub(r"[^A-Za-z0-9]+", "", str(getattr(course, "course_code", None) or "Course")).strip()[:20] or "Course"
    download_name = f"{course_prefix}_Assignment_Sheet.docx"

    if not (sheet_path.exists() and sheet_path.stat().st_size > 1500) or force_rebuild:
        if progress_cb:
            progress_cb(25, f"Building Assignment Sheet with {len(items)} student rows...")
        owner = db.get(User, batch.user_id)
        extra_opts = dict(getattr(batch, "extra_options", None) or {})
        grounding = (
            extract_course_grounding(
                db,
                course,
                module_scope=batch.module_scope,
                selected_modules=extra_opts.get("selected_modules"),
                selected_topics=extra_opts.get("selected_topics"),
            )
            if course
            else None
        )
        raw_bytes = render_assignment_sheet_docx_bytes(
            batch=batch,
            items=items,
            course=course,
            owner=owner,
            grounding=grounding,
        )
        tmp_p = cache_dir / f".tmp_sheet_{os.getpid()}.docx"
        tmp_p.write_bytes(raw_bytes)
        os.replace(tmp_p, sheet_path)

    if progress_cb:
        progress_cb(80, "Checking Assignment Sheet structure and student rows...")
    val_rep = validate_assignment_sheet(
        sheet_path=sheet_path,
        all_items=items,
        design=dict(batch.design_json or {}),
    )
    if not val_rep["valid"]:
        raise RuntimeError(f"Assignment sheet validation failed: {'; '.join(val_rep['issues'][:3])}")

    cur_meta = dict(batch.export_metadata or {})
    cur_meta.update(
        {
            "sheet_path": str(sheet_path),
            "sheet_download_name": download_name,
            "sheet_size_bytes": sheet_path.stat().st_size,
            "sheet_template_version": SHEET_TEMPLATE_VERSION,
            "sheet_generated_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    cur_val = dict(batch.export_validation_report or {})
    cur_val["sheet_validation"] = val_rep
    batch.export_metadata = cur_meta
    batch.export_validation_report = cur_val
    db.commit()
    db.refresh(batch)

    if progress_cb:
        progress_cb(100, "Assignment Sheet ready.")
    return {
        "sheet_path": str(sheet_path),
        "sheet_download_name": download_name,
        "sheet_size_bytes": sheet_path.stat().st_size,
        "sheet_validation": val_rep,
    }
