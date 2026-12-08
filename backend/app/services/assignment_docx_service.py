"""
Phase 4 Per-Student DOCX Generator for Assignment Generator.

Builds deterministic A4 Word documents (`TEMPLATE_VERSION = "assign_docx_v2"`)
from immutable stored AssignmentItemVersion JSON + Course metadata:
- Reuses `base_generator.py` primitives (`strip_xml_control_chars`, `add_hyperlink`,
  `apply_standard_footer` with real Word PAGE/NUMPAGES fields, and AAP template VIT crest).
- Mirrors the visual table/spacing discipline of `Assignment_10_DAV.docx`
  (A4, Segoe UI, Navy #1F3864 headers, #EAF3F3 accent tint, bordered structured tables)
  while containing ZERO DAV text, ZERO Section B leftovers, and ZERO invented dates/fields.
"""
from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from app.services.generators.base_generator import (
    add_hyperlink,
    apply_standard_footer,
    find_template_file,
    is_valid_http_url,
    strip_xml_control_chars,
)

TEMPLATE_VERSION = "assign_docx_v2"

FONT_NAME = "Segoe UI"
NAVY_HEX = "1F3864"
TEAL_TINT_HEX = "EAF3F3"
ALT_ROW_HEX = "F8FAFC"
BORDER_HEX = "CBD5E1"
DARK_BORDER_HEX = "64748B"

COLOR_NAVY = RGBColor(0x1F, 0x38, 0x64)
COLOR_TEXT = RGBColor(0x1E, 0x29, 0x3B)
COLOR_MUTED = RGBColor(0x47, 0x55, 0x69)
COLOR_WHITE = RGBColor(0xFF, 0xFF, 0xFF)

_BANNED_PLACEHOLDER_PATTERNS = (
    re.compile(r"faculty\s+to\s+(?:enter|add|fill)[^.;\n]*", re.I),
    re.compile(r"\{\{[^}]*\}\}"),
    re.compile(r"\bTODO\b\s*:?[^.;\n]*", re.I),
)

_CACHED_VIT_LOGO: Optional[bytes] = None
_VIT_LOGO_CHECKED = False


def clean_docx_text(value: Any) -> str:
    """Sanitize LLM/DB strings for safe OOXML rendering without control chars or placeholders."""
    s = strip_xml_control_chars(value)
    s = re.sub(r"\s+", " ", s).strip()
    if not s or s.lower() in ("none", "null", "n/a", "nan"):
        return ""
    for pat in _BANNED_PLACEHOLDER_PATTERNS:
        s = pat.sub("", s).strip()
    return re.sub(r"\s+", " ", s).strip()


def _get_vit_crest_bytes() -> Optional[bytes]:
    """Load the official VIT crest PNG from templates/AAP template.docx cleanly (cached once)."""
    global _CACHED_VIT_LOGO, _VIT_LOGO_CHECKED
    if _VIT_LOGO_CHECKED:
        return _CACHED_VIT_LOGO
    _VIT_LOGO_CHECKED = True
    try:
        aap_path = find_template_file("aap")
        doc = docx.Document(str(aap_path))
        for rel in doc.part.related_parts.values():
            ctype = getattr(rel, "content_type", "") or ""
            if "image" in ctype and getattr(rel, "blob", None):
                _CACHED_VIT_LOGO = bytes(rel.blob)
                break
    except Exception:
        _CACHED_VIT_LOGO = None
    return _CACHED_VIT_LOGO


def _set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:shd")):
        tcPr.remove(old)
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _set_cell_margins(cell, *, top: int = 75, bottom: int = 75, left: int = 110, right: int = 110) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:tcMar")):
        tcPr.remove(old)
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        n = OxmlElement(f"w:{side}")
        n.set(qn("w:w"), str(val))
        n.set(qn("w:type"), "dxa")
        tcMar.append(n)
    tcPr.append(tcMar)


def _set_table_borders(table, *, color: str = DARK_BORDER_HEX, inner_color: str = BORDER_HEX, sz: str = "6") -> None:
    tblPr = table._tbl.tblPr
    for old in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(old)
    tblPr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
            f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
            "</w:tblBorders>"
        )
    )


def _set_table_col_widths(table, col_widths_in: List[float]) -> None:
    """Lock exact fixed table & cell widths in dxa so Word/COM never overflows or clips."""
    tblPr = table._tbl.tblPr
    total_dxa = int(round(sum(col_widths_in) * 1440))
    for old in tblPr.findall(qn("w:tblW")):
        tblPr.remove(old)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(total_dxa))
    tblW.set(qn("w:type"), "dxa")
    tblPr.append(tblW)

    for old_lo in tblPr.findall(qn("w:tblLayout")):
        tblPr.remove(old_lo)
    lo = OxmlElement("w:tblLayout")
    lo.set(qn("w:type"), "fixed")
    tblPr.append(lo)

    tblGrid = table._tbl.find(qn("w:tblGrid"))
    if tblGrid is not None:
        for gc in list(tblGrid.findall(qn("w:gridCol"))):
            tblGrid.remove(gc)
        for w_in in col_widths_in:
            gc = OxmlElement("w:gridCol")
            gc.set(qn("w:w"), str(int(round(w_in * 1440))))
            tblGrid.append(gc)

    for row in table.rows:
        for idx, w_in in enumerate(col_widths_in):
            if idx < len(row.cells):
                cell = row.cells[idx]
                cell.width = Inches(w_in)
                tcPr = cell._tc.get_or_add_tcPr()
                for old_cw in tcPr.findall(qn("w:tcW")):
                    tcPr.remove(old_cw)
                tcW = OxmlElement("w:tcW")
                tcW.set(qn("w:w"), str(int(round(w_in * 1440))))
                tcW.set(qn("w:type"), "dxa")
                tcPr.append(tcW)


def _set_row_repeat_header(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:tblHeader")) is None:
        trPr.append(OxmlElement("w:tblHeader"))


def _set_row_cant_split(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:cantSplit")) is None:
        trPr.append(OxmlElement("w:cantSplit"))


def _write_cell(
    cell,
    text: str,
    *,
    bold: bool = False,
    size_pt: float = 9.0,
    color: RGBColor = COLOR_TEXT,
    fill_hex: Optional[str] = None,
    align=WD_ALIGN_PARAGRAPH.LEFT,
) -> None:
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_margins(cell)
    if fill_hex:
        _set_cell_shading(cell, fill_hex)
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.line_spacing = 1.12
    run = p.add_run(clean_docx_text(text))
    run.font.name = FONT_NAME
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.font.color.rgb = color


def _add_section_heading(doc: docx.Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(9)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="2" w:color="{NAVY_HEX}"/></w:pBdr>'
    )
    pPr.append(pBdr)
    run = p.add_run(clean_docx_text(text))
    run.font.name = FONT_NAME
    run.font.size = Pt(10.5)
    run.bold = True
    run.font.color.rgb = COLOR_NAVY


def _add_body_para(
    doc: docx.Document,
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    size_pt: float = 9.5,
    space_before: float = 0.0,
    space_after: float = 4.0,
    left_indent_in: float = 0.0,
    keep_with_next: bool = False,
    color: RGBColor = COLOR_TEXT,
) -> docx.text.paragraph.Paragraph:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.keep_with_next = keep_with_next
    p.paragraph_format.widow_control = True
    if left_indent_in > 0:
        p.paragraph_format.left_indent = Inches(left_indent_in)
    r = p.add_run(clean_docx_text(text))
    r.font.name = FONT_NAME
    r.font.size = Pt(size_pt)
    r.bold = bold
    r.italic = italic
    r.font.color.rgb = color
    return p


def render_student_docx_bytes(
    *,
    content: Dict[str, Any],
    student_identifier: str,
    division_name: str,
    version_number: int,
    institution_name: Optional[str] = None,
    department_name: Optional[str] = None,
    course_outcomes: Optional[List[Dict[str, Any]]] = None,
    learning_outcomes: Optional[List[Dict[str, Any]]] = None,
    issue_date: Optional[str] = None,
    deadline_date: Optional[str] = None,
) -> bytes:
    """
    Deterministically render a single student's personalised assignment DOCX (A4)
    matching DAV formatting geometry & VIT institutional branding with zero invented values.
    """
    common = dict((content or {}).get("common") or {})
    personal = dict((content or {}).get("personal") or {})

    doc = docx.Document()
    sec = doc.sections[0]
    # A4 portrait (8.27 x 11.69 in), clean margins leaving 6.97 in printable width
    sec.page_width = Inches(8.27)
    sec.page_height = Inches(11.69)
    sec.left_margin = Inches(0.65)
    sec.right_margin = Inches(0.65)
    sec.top_margin = Inches(0.60)
    sec.bottom_margin = Inches(0.60)
    sec.header_distance = Inches(0.28)
    sec.footer_distance = Inches(0.28)
    sec.different_first_page_header_footer = False

    normal_style = doc.styles["Normal"]
    normal_style.font.name = FONT_NAME
    normal_style.font.size = Pt(9.5)

    usable_w = 6.97

    course_code = clean_docx_text(common.get("course_code"))
    course_name = clean_docx_text(common.get("course_name"))
    dept = clean_docx_text(department_name or common.get("department"))
    program = clean_docx_text(common.get("program"))
    semester = clean_docx_text(common.get("semester"))
    inst = clean_docx_text(institution_name)
    title_str = clean_docx_text(common.get("title") or "Course Assignment")
    sid_clean = clean_docx_text(student_identifier)
    div_clean = clean_docx_text(division_name)

    # Top running header + bottom running footer with student ID & real Page X of Y fields
    hdr = sec.header
    hp = hdr.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    h_parts = [p for p in (course_code, sid_clean, f"v{int(version_number)}") if p]
    hr = hp.add_run("  |  ".join(h_parts))
    hr.font.name = FONT_NAME
    hr.font.size = Pt(8.0)
    hr.font.color.rgb = COLOR_MUTED

    footer_left = " | ".join(p for p in (sid_clean, f"{course_code} {course_name}".strip(), f"v{int(version_number)}") if p)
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

    # 1. Institutional Header + Course Banner
    use_vit_crest = bool(inst and "vidyalankar" in inst.lower())
    crest_bytes = _get_vit_crest_bytes() if use_vit_crest else None
    if crest_bytes or inst or dept:
        if crest_bytes:
            hdr_tbl = doc.add_table(rows=1, cols=2)
            hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_col_widths(hdr_tbl, [1.65, usable_w - 1.65])
            _set_table_borders(hdr_tbl, color=NAVY_HEX, inner_color=NAVY_HEX, sz="4")
            c_logo, c_txt = hdr_tbl.rows[0].cells[0], hdr_tbl.rows[0].cells[1]
            c_logo.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            c_txt.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_margins(c_logo, top=50, bottom=50, left=60, right=60)
            _set_cell_margins(c_txt, top=50, bottom=50, left=100, right=80)
            p_img = c_logo.paragraphs[0]
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.paragraph_format.space_before = Pt(0)
            p_img.paragraph_format.space_after = Pt(0)
            p_img.add_run().add_picture(io.BytesIO(crest_bytes), width=Inches(1.42))

            p_inst = c_txt.paragraphs[0]
            p_inst.paragraph_format.space_before = Pt(0)
            p_inst.paragraph_format.space_after = Pt(2)
            r_inst = p_inst.add_run(inst)
            r_inst.font.name = FONT_NAME
            r_inst.font.size = Pt(11.5)
            r_inst.bold = True
            r_inst.font.color.rgb = COLOR_NAVY
            meta_line = "  •  ".join(x for x in (f"Department of {dept}" if dept else "", program, f"Semester {semester}" if semester else "") if x)
            if meta_line:
                p_sub = c_txt.add_paragraph()
                p_sub.paragraph_format.space_before = Pt(0)
                p_sub.paragraph_format.space_after = Pt(0)
                r_sub = p_sub.add_run(meta_line)
                r_sub.font.name = FONT_NAME
                r_sub.font.size = Pt(8.5)
                r_sub.font.color.rgb = COLOR_MUTED
        else:
            if inst:
                p_i = _add_body_para(doc, inst, bold=True, size_pt=11.5, space_after=1, color=COLOR_NAVY)
                p_i.alignment = WD_ALIGN_PARAGRAPH.CENTER
            meta_line = "  •  ".join(x for x in (f"Department of {dept}" if dept else "", program, f"Semester {semester}" if semester else "") if x)
            if meta_line:
                p_m = _add_body_para(doc, meta_line, size_pt=8.5, space_after=4, color=COLOR_MUTED)
                p_m.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 2 & 3. Course Name/Code & Assignment Title + Slot Identifier
    course_heading = f"{course_code} — {course_name}".strip(" —") if (course_code or course_name) else ""
    if course_heading:
        p_ch = _add_body_para(doc, course_heading, bold=True, size_pt=10.5, space_before=6, space_after=2, color=COLOR_NAVY)
        p_ch.alignment = WD_ALIGN_PARAGRAPH.CENTER

    p_title = _add_body_para(doc, title_str, bold=True, size_pt=12.0, space_before=1, space_after=2, color=COLOR_TEXT)
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    slot_badge_line = "  |  ".join(
        x for x in (sid_clean, f"Division: {div_clean}" if div_clean else "", f"Version v{int(version_number)}") if x
    )
    p_sid = _add_body_para(doc, slot_badge_line, bold=True, size_pt=9.5, space_before=0, space_after=5, color=COLOR_NAVY)
    p_sid.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 4. Title Block Table (mirroring DAV Table 0 with COs, Mode, Duration/Dates, Marks, Submission Format)
    scope = dict(common.get("scope") or {})
    cos_covered = ", ".join(clean_docx_text(c) for c in (scope.get("cos_covered") or []) if clean_docx_text(c))
    mod_scope = clean_docx_text(scope.get("module_scope"))
    co_line = cos_covered or mod_scope or "Course-aligned Outcomes"
    if mod_scope and cos_covered:
        co_line = f"{cos_covered} ({mod_scope})"

    eff_issue = clean_docx_text(issue_date if issue_date is not None else common.get("issue_date"))
    eff_deadline = clean_docx_text(deadline_date if deadline_date is not None else common.get("deadline_date"))
    rel_dur = clean_docx_text(common.get("duration") or "1 week from date of issue")
    if eff_issue or eff_deadline:
        date_parts = []
        if eff_issue:
            date_parts.append(f"Issued: {eff_issue}")
        if eff_deadline:
            date_parts.append(f"Due: {eff_deadline}")
        if rel_dur:
            date_parts.append(f"({rel_dur})")
        dur_display = " ".join(date_parts)
    else:
        dur_display = rel_dur

    total_marks = int(common.get("total_marks") or 0)
    sub_fmt_list = [clean_docx_text(x) for x in (common.get("submission_format") or []) if clean_docx_text(x)]
    sub_fmt = "; ".join(sub_fmt_list) if sub_fmt_list else "LMS / Printed report as instructed by course faculty"

    title_rows = [
        ("Course Outcomes Covered", co_line),
        ("Assignment Mode", clean_docx_text(common.get("mode") or "Individual")),
        ("Duration / Schedule", dur_display),
        ("Total Marks", str(total_marks)),
        ("Submission Format", sub_fmt),
    ]
    t0 = doc.add_table(rows=len(title_rows), cols=2)
    t0.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_col_widths(t0, [2.05, usable_w - 2.05])
    _set_table_borders(t0)
    for idx, (lbl, val) in enumerate(title_rows):
        row = t0.rows[idx]
        _set_row_cant_split(row)
        _write_cell(row.cells[0], lbl, bold=True, size_pt=9.0, fill_hex=TEAL_TINT_HEX, color=COLOR_NAVY)
        _write_cell(row.cells[1], val, bold=(lbl == "Total Marks"), size_pt=9.0)

    # 5. Student Write-In Row
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    t_wi = doc.add_table(rows=1, cols=2)
    t_wi.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_col_widths(t_wi, [usable_w * 0.58, usable_w * 0.42])
    _set_table_borders(t_wi, color=NAVY_HEX, inner_color=NAVY_HEX, sz="6")
    _set_row_cant_split(t_wi.rows[0])
    _write_cell(t_wi.rows[0].cells[0], "Name: ____________________________________", bold=True, size_pt=9.0, fill_hex=ALT_ROW_HEX)
    _write_cell(t_wi.rows[0].cells[1], "Roll No.: _____________________", bold=True, size_pt=9.0, fill_hex=ALT_ROW_HEX)

    # 6. Code-Generated Box: "Your personalised parameters"
    params_list = list(personal.get("personalised_parameters") or [])
    if not params_list and isinstance(personal.get("assigned_tuple"), dict):
        params_list = [{"dimension": k, "value": v} for k, v in personal["assigned_tuple"].items()]

    if params_list:
        _add_section_heading(doc, clean_docx_text(personal.get("personalised_parameters_title") or "Your personalised parameters"))
        tp = doc.add_table(rows=len(params_list) + 1, cols=2)
        tp.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_col_widths(tp, [2.15, usable_w - 2.15])
        _set_table_borders(tp, color=NAVY_HEX, inner_color=BORDER_HEX, sz="6")
        _set_row_repeat_header(tp.rows[0])
        _set_row_cant_split(tp.rows[0])
        _write_cell(tp.rows[0].cells[0], "Parameter Dimension", bold=True, size_pt=9.0, color=COLOR_WHITE, fill_hex=NAVY_HEX)
        _write_cell(tp.rows[0].cells[1], "Assigned Value (Use Strictly)", bold=True, size_pt=9.0, color=COLOR_WHITE, fill_hex=NAVY_HEX)
        for p_idx, entry in enumerate(params_list, start=1):
            row = tp.rows[p_idx]
            _set_row_cant_split(row)
            dim_s = clean_docx_text(entry.get("dimension"))
            val_s = clean_docx_text(entry.get("display_value") or entry.get("value") or entry.get("raw_value"))
            _write_cell(row.cells[0], dim_s, bold=True, size_pt=9.0, fill_hex=TEAL_TINT_HEX, color=COLOR_NAVY)
            _write_cell(row.cells[1], val_s, bold=True, size_pt=9.0)

    # 7. Personalised Scenario
    scenario = clean_docx_text(personal.get("scenario"))
    if scenario:
        _add_section_heading(doc, "Personalised Problem Scenario")
        _add_body_para(doc, scenario, size_pt=9.5, space_after=4)

    # 8. Requirements & Tasks + Marks Table
    tasks = list(personal.get("tasks") or [])
    if tasks:
        _add_section_heading(doc, f"Requirements & Tasks ({total_marks} Marks)")
        for t_idx, t in enumerate(tasks, start=1):
            r_name = clean_docx_text(t.get("requirement_name") or f"Task {t_idx}")
            r_marks = int(t.get("marks") or 0)
            r_cos = ", ".join(clean_docx_text(c) for c in (t.get("co_mapping") or []) if clean_docx_text(c))
            meta_tail = f" ({r_marks} mark{'s' if r_marks != 1 else ''}" + (f" | {r_cos}" if r_cos else "") + ")"
            _add_body_para(doc, f"{t_idx}. {r_name}{meta_tail}", bold=True, size_pt=9.5, space_before=4, space_after=1.5, keep_with_next=True, color=COLOR_NAVY)
            t_txt = clean_docx_text(t.get("task_text"))
            if t_txt:
                _add_body_para(doc, t_txt, size_pt=9.5, space_after=2, left_indent_in=0.18)
            for sq in t.get("sub_questions") or []:
                sq_clean = clean_docx_text(sq)
                if sq_clean:
                    _add_body_para(doc, f"• {sq_clean}", size_pt=9.0, space_after=1.5, left_indent_in=0.35, color=COLOR_MUTED)

    marks_table = list(common.get("marks_table") or [])
    if marks_table:
        _add_section_heading(doc, "Marks Distribution")
        tm = doc.add_table(rows=len(marks_table) + 2, cols=4)
        tm.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_col_widths(tm, [0.45, usable_w - 2.35, 1.15, 0.75])
        _set_table_borders(tm)
        _set_row_repeat_header(tm.rows[0])
        _set_row_cant_split(tm.rows[0])
        for ci, h_txt in enumerate(("No.", "Requirement", "COs", "Marks")):
            _write_cell(tm.rows[0].cells[ci], h_txt, bold=True, size_pt=9.0, color=COLOR_WHITE, fill_hex=NAVY_HEX, align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 3) else WD_ALIGN_PARAGRAPH.LEFT)
        sum_m = 0
        for r_i, mr in enumerate(marks_table, start=1):
            row = tm.rows[r_i]
            _set_row_cant_split(row)
            m_val = int(mr.get("marks") or 0)
            sum_m += m_val
            fill = ALT_ROW_HEX if r_i % 2 == 0 else None
            _write_cell(row.cells[0], str(r_i), size_pt=9.0, fill_hex=fill, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(row.cells[1], clean_docx_text(mr.get("name")), bold=True, size_pt=9.0, fill_hex=fill)
            _write_cell(row.cells[2], ", ".join(clean_docx_text(c) for c in (mr.get("co_mapping") or []) if clean_docx_text(c)), size_pt=8.5, fill_hex=fill)
            _write_cell(row.cells[3], str(m_val), bold=True, size_pt=9.0, fill_hex=fill, align=WD_ALIGN_PARAGRAPH.CENTER)
        tot_row = tm.rows[-1]
        _set_row_cant_split(tot_row)
        _write_cell(tot_row.cells[0], "", fill_hex=TEAL_TINT_HEX)
        _write_cell(tot_row.cells[1], "Total Marks", bold=True, size_pt=9.0, fill_hex=TEAL_TINT_HEX, color=COLOR_NAVY)
        _write_cell(tot_row.cells[2], cos_covered, size_pt=8.5, fill_hex=TEAL_TINT_HEX)
        _write_cell(tot_row.cells[3], str(sum_m), bold=True, size_pt=9.5, fill_hex=TEAL_TINT_HEX, color=COLOR_NAVY, align=WD_ALIGN_PARAGRAPH.CENTER)

    # 9. Individual Instructions
    ind_reqs = [clean_docx_text(x) for x in (personal.get("individual_requirements") or []) if clean_docx_text(x)]
    if ind_reqs:
        _add_section_heading(doc, "Individual Execution Checklist")
        for req_s in ind_reqs:
            _add_body_para(doc, f"• {req_s}", size_pt=9.0, space_after=1.5, left_indent_in=0.20)

    # 10. Deliverables & File-Naming Rule (mirroring DAV Table 2 callout)
    delivs = [clean_docx_text(x) for x in (common.get("deliverables") or []) if clean_docx_text(x)]
    if delivs or course_code:
        _add_section_heading(doc, "Deliverables & Submission Naming Rule")
        safe_code = re.sub(r"[^A-Za-z0-9]+", "", course_code or "Course")
        safe_sid = re.sub(r"[^A-Za-z0-9]+", "_", sid_clean).strip("_")
        suffix_raw = clean_docx_text(common.get("naming_suffix") or "Assignment.pdf")
        ext = Path(suffix_raw).suffix or ".pdf"
        naming_rule = f"Required submission filename: {safe_code}_{safe_sid}_v{int(version_number)}{ext} (or .zip if code is requested)"
        td = doc.add_table(rows=1, cols=1)
        td.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_col_widths(td, [usable_w])
        _set_table_borders(td, color=NAVY_HEX, inner_color=BORDER_HEX, sz="6")
        _set_row_cant_split(td.rows[0])
        cell = td.rows[0].cells[0]
        _set_cell_shading(cell, TEAL_TINT_HEX)
        _set_cell_margins(cell, top=80, bottom=80, left=120, right=120)
        p0 = cell.paragraphs[0]
        p0.paragraph_format.space_after = Pt(3)
        r0 = p0.add_run("What you must submit:")
        r0.font.name = FONT_NAME
        r0.font.size = Pt(9.5)
        r0.bold = True
        r0.font.color.rgb = COLOR_NAVY
        for di, dv in enumerate(delivs, start=1):
            pd = cell.add_paragraph()
            pd.paragraph_format.space_before = Pt(0)
            pd.paragraph_format.space_after = Pt(2)
            pd.paragraph_format.left_indent = Inches(0.15)
            rd = pd.add_run(f"{di}. {dv}")
            rd.font.name = FONT_NAME
            rd.font.size = Pt(9.0)
            rd.font.color.rgb = COLOR_TEXT
        pn = cell.add_paragraph()
        pn.paragraph_format.space_before = Pt(3)
        pn.paragraph_format.space_after = Pt(0)
        rn = pn.add_run(naming_rule)
        rn.font.name = FONT_NAME
        rn.font.size = Pt(9.0)
        rn.bold = True
        rn.font.color.rgb = COLOR_NAVY

    # 11. Common General Instructions
    gen_inst = [clean_docx_text(x) for x in (common.get("general_instructions") or []) if clean_docx_text(x)]
    if gen_inst:
        _add_section_heading(doc, "General Instructions")
        for gi in gen_inst:
            _add_body_para(doc, f"• {gi}", size_pt=9.0, space_after=1.5, left_indent_in=0.20)

    # 12. Criterion-Specific Evaluation Rubric Table
    rubric = list(common.get("rubric") or [])
    if rubric:
        _add_section_heading(doc, "Evaluation Rubric")
        tr = doc.add_table(rows=len(rubric) + 1, cols=5)
        tr.alignment = WD_TABLE_ALIGNMENT.CENTER
        col_w_rub = [1.25, 0.55, 1.85, 1.82, 1.50]  # sums to 6.97 in
        _set_table_col_widths(tr, col_w_rub)
        _set_table_borders(tr)
        _set_row_repeat_header(tr.rows[0])
        _set_row_cant_split(tr.rows[0])
        for ci, h_txt in enumerate(("Criterion", "Marks", "Full Marks", "Partial Marks", "Zero Marks")):
            _write_cell(
                tr.rows[0].cells[ci],
                h_txt,
                bold=True,
                size_pt=8.5,
                color=COLOR_WHITE,
                fill_hex=NAVY_HEX,
                align=WD_ALIGN_PARAGRAPH.CENTER if ci == 1 else WD_ALIGN_PARAGRAPH.LEFT,
            )
        for ri, r_entry in enumerate(rubric, start=1):
            row = tr.rows[ri]
            _set_row_cant_split(row)
            fill = ALT_ROW_HEX if ri % 2 == 0 else None
            _write_cell(row.cells[0], clean_docx_text(r_entry.get("name")), bold=True, size_pt=8.5, fill_hex=fill)
            _write_cell(row.cells[1], str(int(r_entry.get("marks") or 0)), bold=True, size_pt=8.5, fill_hex=fill, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell(row.cells[2], clean_docx_text(r_entry.get("full_marks")), size_pt=8.0, fill_hex=fill)
            _write_cell(row.cells[3], clean_docx_text(r_entry.get("partial_marks")), size_pt=8.0, fill_hex=fill)
            _write_cell(row.cells[4], clean_docx_text(r_entry.get("zero_marks")), size_pt=8.0, fill_hex=fill)

    # 13. Relevant COs & LOs (grounded course data only)
    co_set = {clean_docx_text(c).upper() for c in (scope.get("cos_covered") or []) if clean_docx_text(c)}
    rel_cos = [
        co for co in (course_outcomes or [])
        if clean_docx_text(co.get("statement")) and (not co_set or clean_docx_text(co.get("code")).upper() in co_set)
    ]
    if not rel_cos and course_outcomes:
        rel_cos = [co for co in course_outcomes if clean_docx_text(co.get("statement"))][:4]
    rel_los = [
        lo for lo in (learning_outcomes or [])
        if clean_docx_text(lo.get("statement"))
    ][:6]
    if rel_cos or rel_los:
        _add_section_heading(doc, "Relevant Course & Learning Outcomes")
        for co in rel_cos:
            _add_body_para(doc, f"• {clean_docx_text(co.get('code'))}: {clean_docx_text(co.get('statement'))}", size_pt=8.5, space_after=1.5, left_indent_in=0.18)
        for lo in rel_los:
            code_l = clean_docx_text(lo.get("code"))
            pref = f"{code_l}: " if code_l else ""
            _add_body_para(doc, f"• {pref}{clean_docx_text(lo.get('statement'))}", size_pt=8.5, space_after=1.5, left_indent_in=0.18, color=COLOR_MUTED)

    # 14. Verified References (omitted completely if none exist!)
    refs = [
        r for r in (common.get("verified_references") or [])
        if isinstance(r, dict) and clean_docx_text(r.get("title"))
    ]
    if refs:
        _add_section_heading(doc, "Verified Course References")
        for idx, ref in enumerate(refs, start=1):
            r_title = clean_docx_text(ref.get("title"))
            r_auth = clean_docx_text(ref.get("authors"))
            r_url = clean_docx_text(ref.get("url"))
            p_ref = _add_body_para(
                doc,
                f"{idx}. {r_title}" + (f" — {r_auth}" if r_auth else ""),
                size_pt=8.5,
                space_after=2,
                left_indent_in=0.18,
            )
            if r_url and is_valid_http_url(r_url):
                p_ref.add_run("  [")
                add_hyperlink(p_ref, r_url, r_url, font_size=Pt(8.5), font_name=FONT_NAME)
                p_ref.add_run("]")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
