import copy
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from app.services.generators.base_generator import (
    prepare_document_from_template,
    sanitize_document_text,
    scrub_template_residuals,
    set_cell_text,
    strip_xml_control_chars,
    unique_cells,
    apply_standard_footer,
)
from app.services.question_blocks import normalize_question_blocks

_BODY_FONT_NAME = "Segoe UI"
_BODY_FONT_SIZE = Pt(10)
_TABLE_FONT_SIZE = Pt(9)
_MARKS_TAB_POS = Inches(6.25)
_QUESTION_COL_WIDTH_IN = 6.15


def _format_exam_date(raw_date: Any) -> str:
    s = str(raw_date or "").strip()
    if s:
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
        if m:
            return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
        return s
    return datetime.now().strftime("%d/%m/%Y")


def _format_header_line(semester: str, department: str, exam_name: str) -> str:
    roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
    sem_roman = roman_map.get(semester, semester) if semester else ""
    left_parts = []
    if sem_roman:
        left_parts.append(f"Semester {sem_roman}")
    if department:
        left_parts.append(department)
    left = " – ".join(left_parts)
    if left and exam_name:
        return f"{left} - {exam_name}"
    return left or exam_name


def _set_paragraph_style(
    p,
    *,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    space_before: float = 0.0,
    space_after: float = 3.0,
    keep_with_next: bool = False,
    keep_together: bool = False,
    left_indent_in: float = 0.0,
    first_line_indent_in: float = 0.0,
) -> None:
    p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.keep_with_next = keep_with_next
    pf.keep_together = keep_together
    pf.widow_control = True
    if left_indent_in:
        pf.left_indent = Inches(left_indent_in)
    if first_line_indent_in:
        pf.first_line_indent = Inches(first_line_indent_in)


def _style_run(run, *, bold: bool = False, size: Pt = _BODY_FONT_SIZE, italic: bool = False, color: Optional[RGBColor] = None) -> None:
    run.font.name = _BODY_FONT_NAME
    run.font.size = size
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def _set_cell_borders_and_margins(tbl) -> None:
    """Applies clean thin borders, compact cell padding, and prevents inner rows splitting awkwardly."""
    tblPr = tbl._tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        tbl._tbl.insert(0, tblPr)

    for existing in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(existing)
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "64748B")
        borders.append(el)
    tblPr.append(borders)

    for existing in tblPr.findall(qn("w:tblCellMar")):
        tblPr.remove(existing)
    mar = OxmlElement("w:tblCellMar")
    for side, val in (("top", "36"), ("bottom", "36"), ("left", "80"), ("right", "80")):
        m = OxmlElement(f"w:{side}")
        m.set(qn("w:w"), val)
        m.set(qn("w:type"), "dxa")
        mar.append(m)
    tblPr.append(mar)


def _shade_cell(cell, hex_fill: str = "F1F5F9") -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for existing in tcPr.findall(qn("w:shd")):
        tcPr.remove(existing)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def _set_row_cant_split(row, allow_split: bool = False) -> None:
    trPr = row._tr.get_or_add_trPr()
    for existing in trPr.findall(qn("w:cantSplit")):
        trPr.remove(existing)
    if not allow_split:
        trPr.append(OxmlElement("w:cantSplit"))


def _add_nested_table(cell, headers: List[str], rows: List[List[str]]) -> None:
    """Renders a compact, bordered Word table inside the question cell."""
    all_rows = ([headers] if headers else []) + list(rows or [])
    if not all_rows:
        return
    num_cols = max(len(r) for r in all_rows)
    if num_cols <= 0:
        return

    tbl = cell.add_table(rows=len(all_rows), cols=num_cols)
    tbl.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl.autofit = False
    _set_cell_borders_and_margins(tbl)

    # Compute compact column widths proportional to max content length
    col_lens = [1] * num_cols
    for r in all_rows:
        for ci in range(num_cols):
            val = str(r[ci]) if ci < len(r) else ""
            col_lens[ci] = max(col_lens[ci], min(len(val), 28))
    total_len = sum(col_lens) or num_cols
    max_table_w = min(_QUESTION_COL_WIDTH_IN, 5.8 if num_cols >= 3 else 4.2)
    col_widths = [max(Inches(0.55), Inches((cl / total_len) * max_table_w)) for cl in col_lens]

    for ri, r_data in enumerate(all_rows):
        row = tbl.rows[ri]
        _set_row_cant_split(row, allow_split=False)
        is_header = bool(headers) and ri == 0
        for ci in range(num_cols):
            c = row.cells[ci]
            c.width = col_widths[ci]
            val = str(r_data[ci]) if ci < len(r_data) else ""
            p = c.paragraphs[0]
            # Numeric or ultra-short matrix cells look crisp centered; text columns left-aligned
            is_short_num = bool(re.match(r"^[-+]?\d+(?:\.\d+)?%?$", val)) or (is_header and len(val) <= 6)
            align = WD_ALIGN_PARAGRAPH.CENTER if (is_short_num and ci > 0) else WD_ALIGN_PARAGRAPH.LEFT
            _set_paragraph_style(p, align=align, space_before=0.0, space_after=1.0, keep_with_next=is_header)
            run = p.add_run(strip_xml_control_chars(val))
            _style_run(run, bold=is_header or (ci == 0 and len(all_rows[0]) > 2 and is_header), size=_TABLE_FONT_SIZE)
            if is_header:
                _shade_cell(c, "F1F5F9")

    # Spacer only when followed by another table/block needs tiny breathing room without huge gap
    spacer = cell.add_paragraph()
    _set_paragraph_style(spacer, align=WD_ALIGN_PARAGRAPH.LEFT, space_before=0.0, space_after=1.0)
    if spacer.runs:
        _style_run(spacer.runs[0], size=Pt(4))
    else:
        r_sp = spacer.add_run("")
        _style_run(r_sp, size=Pt(4))


def _render_question_blocks_into_cell(cell, question_dict: Dict[str, Any]) -> None:
    """Populates a sub-question cell cleanly with left-aligned prose, hanging lists, w:tbl tables, and tabbed subparts."""
    blocks = normalize_question_blocks(question_dict)
    # Remove all initial paragraphs from cell except we overwrite/clear cleanly
    for p in list(cell.paragraphs):
        p_el = p._element
        p_el.getparent().remove(p_el)

    n_blocks = len(blocks)
    first_subpart_idx = next((idx for idx, b in enumerate(blocks) if b.get("type") == "subpart"), None)

    def _add_para() -> Any:
        return cell.add_paragraph()

    for idx, blk in enumerate(blocks):
        btype = str(blk.get("type") or "paragraph").lower()
        nxt_type = str(blocks[idx + 1].get("type") or "").lower() if idx + 1 < n_blocks else ""
        # Keep stem attached to its table/list OR its first sub-part (preventing orphan Part (a) jumps)
        should_keep_next = (
            nxt_type in ("table", "list")
            or (first_subpart_idx is not None and idx < first_subpart_idx and idx == first_subpart_idx - 1)
        )

        if btype == "table":
            caption = str(blk.get("caption") or "").strip()
            if caption:
                p_cap = _add_para()
                _set_paragraph_style(
                    p_cap,
                    align=WD_ALIGN_PARAGRAPH.LEFT,
                    space_before=2.0,
                    space_after=2.0,
                    keep_with_next=True,
                )
                r_cap = p_cap.add_run(strip_xml_control_chars(caption))
                _style_run(r_cap, bold=True, size=_BODY_FONT_SIZE)
            _add_nested_table(cell, blk.get("headers") or [], blk.get("rows") or [])

        elif btype == "list":
            ordered = bool(blk.get("ordered"))
            items = blk.get("items") or []
            for item_idx, item_text in enumerate(items):
                p_li = _add_para()
                is_last_li = item_idx == len(items) - 1
                li_keep_next = (not is_last_li and item_idx == 0) or (is_last_li and should_keep_next)
                _set_paragraph_style(
                    p_li,
                    align=WD_ALIGN_PARAGRAPH.LEFT,
                    space_before=0.5,
                    space_after=1.5,
                    keep_with_next=li_keep_next,
                    keep_together=True,
                    left_indent_in=0.28,
                    first_line_indent_in=-0.18,
                )
                prefix = f"{item_idx + 1}. " if ordered else "• "
                r_pre = p_li.add_run(prefix)
                _style_run(r_pre, bold=ordered, size=_BODY_FONT_SIZE)
                r_txt = p_li.add_run(strip_xml_control_chars(item_text))
                _style_run(r_txt, bold=False, size=_BODY_FONT_SIZE)

        elif btype == "subpart":
            p_sp = _add_para()
            _set_paragraph_style(
                p_sp,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                space_before=3.0,
                space_after=2.5,
                keep_with_next=(nxt_type in ("table", "list")),
                keep_together=True,
                left_indent_in=0.22,
                first_line_indent_in=-0.22,
            )
            p_sp.paragraph_format.tab_stops.clear_all()
            p_sp.paragraph_format.tab_stops.add_tab_stop(_MARKS_TAB_POS, WD_TAB_ALIGNMENT.RIGHT)

            lbl = strip_xml_control_chars(blk.get("label") or "(a)").strip()
            body = strip_xml_control_chars(blk.get("text") or "").strip()
            marks = strip_xml_control_chars(blk.get("marks") or "").strip()

            r_lbl = p_sp.add_run(f"{lbl} ")
            _style_run(r_lbl, bold=True, size=_BODY_FONT_SIZE)
            r_body = p_sp.add_run(body)
            _style_run(r_body, bold=False, size=_BODY_FONT_SIZE)
            if marks:
                r_tab = p_sp.add_run(f"\t[{marks}]")
                _style_run(r_tab, bold=True, size=_BODY_FONT_SIZE)

        elif btype == "formula":
            p_fm = _add_para()
            _set_paragraph_style(
                p_fm,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                space_before=1.5,
                space_after=2.0,
                keep_with_next=should_keep_next,
                keep_together=True,
                left_indent_in=0.2,
            )
            r_fm = p_fm.add_run(strip_xml_control_chars(blk.get("text") or "").strip())
            _style_run(r_fm, bold=False, italic=True, size=_BODY_FONT_SIZE)

        else:
            p_tx = _add_para()
            _set_paragraph_style(
                p_tx,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                space_before=1.0,
                space_after=3.0,
                keep_with_next=should_keep_next,
                keep_together=True,
            )
            r_tx = p_tx.add_run(strip_xml_control_chars(blk.get("text") or "").strip())
            _style_run(r_tx, bold=False, size=_BODY_FONT_SIZE)

    # Guarantee cell always has at least one paragraph for valid OOXML schema
    if not cell.paragraphs:
        p = cell.add_paragraph("")
        _set_paragraph_style(p)


def _is_real_co_statement(stmt: Any) -> bool:
    s = str(stmt or "").strip()
    if not s or s.upper() in ("NA", "N/A", "NONE", "-", "--"):
        return False
    low = s.lower()
    return not (low.startswith("course outcome co") or low.startswith("faculty to"))


def fill_question_paper_template(
    paper_data: Dict[str, Any],
    output_path: Union[Path, io.BytesIO, str],
) -> Union[Path, io.BytesIO]:
    """Generates question paper matching question paper format.docx in clean VIT styling.
    Supports structured question blocks (tables as w:tbl, hanging lists, left alignment,
    right-aligned subpart marks tabs, complete header, and body-size real CO table).
    """
    doc = prepare_document_from_template("question_paper", output_path)

    exam_type = str(paper_data.get("exam_type") or "MSE-2").strip()
    exam_name = str(paper_data.get("exam_name") or (
        "End Semester Examination" if "ESE" in exam_type.upper()
        else ("Mid Semester Assessment – 1" if "1" in exam_type else (
            "Mid Semester Assessment – 2" if "2" in exam_type else exam_type
        ))
    )).strip()
    exam_date = _format_exam_date(paper_data.get("exam_date"))
    duration = str(paper_data.get("duration") or "45 min").strip()
    total_marks = paper_data.get("total_marks", "")
    course_name = str(paper_data.get("course_name") or "Course Name").strip()
    course_code = str(paper_data.get("course_code") or "").strip()
    faculty_name = str(paper_data.get("faculty_name") or paper_data.get("faculty_list") or "").strip()
    department = str(paper_data.get("department") or paper_data.get("branch") or paper_data.get("program") or "").strip()
    semester = str(paper_data.get("semester") or "").strip()

    # Paragraph 1 (Header line matching reference): Semester {sem_roman} – {department} - {exam_name}
    header_text = strip_xml_control_chars(_format_header_line(semester, department, exam_name))
    if len(doc.paragraphs) > 1:
        p1 = doc.paragraphs[1]
        p1.text = ""
        r1 = p1.add_run(header_text)
        _style_run(r1, bold=True, size=Pt(10.5))
        for sec in doc.sections:
            if len(sec.header.paragraphs) > 1:
                hp1 = sec.header.paragraphs[1]
                hp1.text = ""
                hr1 = hp1.add_run(header_text)
                _style_run(hr1, bold=True, size=Pt(10.5))

    # Table 0: Metadata row (never leave Date: empty)
    t0 = doc.tables[0]
    set_cell_text(t0.rows[0].cells[0], f"Date: {exam_date}")
    set_cell_text(t0.rows[0].cells[1], course_name)
    set_cell_text(t0.rows[0].cells[2], course_code)
    dur_marks = []
    if total_marks:
        dur_marks.append(f"{total_marks} Marks")
    if duration:
        dur_marks.append(str(duration))
    set_cell_text(t0.rows[0].cells[3], " / ".join(dur_marks))
    for c in unique_cells(t0.rows[0]):
        for p in c.paragraphs:
            for r in p.runs:
                _style_run(r, bold=r.bold or False, size=_BODY_FONT_SIZE)

    # Table 1: Question layout (Dynamic N Questions)
    t1 = doc.tables[1]
    raw_questions = paper_data.get("questions", [])

    grouped_questions: Dict[int, Dict[str, Any]] = {}
    if isinstance(raw_questions, list) and raw_questions:
        for item in raw_questions:
            q_num = int(item.get("question_number", 1) or 1)
            if q_num not in grouped_questions:
                grouped_questions[q_num] = {
                    "choice_rule": item.get("choice_rule", "Solve any two (5 marks each)"),
                    "sub_questions": [],
                }
            grouped_questions[q_num]["sub_questions"].append(item)
    elif "structure_settings" in paper_data and "questions_config" in paper_data["structure_settings"]:
        for q_cfg in paper_data["structure_settings"]["questions_config"]:
            q_num = int(q_cfg.get("question_number", 1) or 1)
            grouped_questions[q_num] = {
                "choice_rule": q_cfg.get("choice_rule", f"Answer questions ({q_cfg.get('marks_per_subquestion', 5)} marks each)"),
                "sub_questions": q_cfg.get("sub_questions", []),
            }

    if not grouped_questions:
        raise ValueError("Cannot generate Question Paper: No approved questions provided.")

    tr_header = copy.deepcopy(t1.rows[0]._tr)
    tr_subq = copy.deepcopy(t1.rows[1]._tr)
    tr_spacer = copy.deepcopy(t1.rows[4]._tr)

    for r in list(t1.rows):
        r._tr.getparent().remove(r._tr)

    q_keys = sorted(grouped_questions.keys())
    used_co_keys = set()

    for q_idx, q_num in enumerate(q_keys):
        q_data = grouped_questions[q_num]
        choice_rule = q_data.get("choice_rule", "")
        sub_qs = q_data.get("sub_questions", [])

        if q_idx > 0:
            t1._tbl.append(copy.deepcopy(tr_spacer))

        new_h_tr = copy.deepcopy(tr_header)
        t1._tbl.append(new_h_tr)
        h_row = t1.rows[-1]
        _set_row_cant_split(h_row, allow_split=False)
        for p_hdr in unique_cells(h_row):
            for p in p_hdr.paragraphs:
                p.paragraph_format.keep_with_next = True
        u_h = unique_cells(h_row)
        set_cell_text(u_h[0], str(q_num))
        set_cell_text(u_h[1], choice_rule)
        if u_h[1].paragraphs:
            u_h[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
        set_cell_text(u_h[2], "COs" if q_idx == 0 else "", default="")

        for s_idx, sq in enumerate(sub_qs):
            sub_letter = sq.get("sub_letter") or chr(65 + s_idx)
            co = str(sq.get("co_mapped") or sq.get("co") or "CO1").strip().upper()
            used_co_keys.add(co)

            new_s_tr = copy.deepcopy(tr_subq)
            t1._tbl.append(new_s_tr)
            s_row = t1.rows[-1]
            # Allow long sub-question rows to break cleanly across pages; paragraphs inside control breaks
            _set_row_cant_split(s_row, allow_split=True)
            u_s = unique_cells(s_row)
            set_cell_text(u_s[0], "", default="")
            set_cell_text(u_s[1], sub_letter)
            _render_question_blocks_into_cell(u_s[2], sq)
            set_cell_text(u_s[3], co)

    # Table 2: CO statements table (same body font size 10pt, real COs or '--', never placeholders)
    t2 = doc.tables[2]
    all_cos = paper_data.get("course_outcomes", [])
    co_stmt_map: Dict[str, str] = {}
    for co_item in all_cos:
        if isinstance(co_item, dict):
            cid = str(co_item.get("co_id") or co_item.get("code") or co_item.get("no") or "").strip().upper()
            stmt = str(co_item.get("statement") or co_item.get("description") or co_item.get("text") or "").strip()
        elif isinstance(co_item, str):
            parts = co_item.split(":", 1)
            cid = parts[0].strip().upper()
            stmt = parts[1].strip() if len(parts) > 1 else ""
        else:
            continue
        if cid and _is_real_co_statement(stmt):
            co_stmt_map[cid] = stmt

    def _co_sort_key(cid: str):
        m = re.search(r"(\d+)", cid)
        return (int(m.group(1)) if m else 999, cid)

    target_cos = sorted(list(used_co_keys), key=_co_sort_key)
    tr_co = copy.deepcopy(t2.rows[0]._tr)

    for r in list(t2.rows):
        r._tr.getparent().remove(r._tr)

    for cid in target_cos:
        stmt = co_stmt_map.get(cid) or "--"
        new_tr = copy.deepcopy(tr_co)
        t2._tbl.append(new_tr)
        co_row = t2.rows[-1]
        _set_row_cant_split(co_row, allow_split=False)
        u_co = unique_cells(co_row)
        set_cell_text(u_co[0], cid)
        if u_co[0].paragraphs:
            _set_paragraph_style(u_co[0].paragraphs[0], align=WD_ALIGN_PARAGRAPH.CENTER, space_before=1.5, space_after=1.5)
            for run in u_co[0].paragraphs[0].runs:
                _style_run(run, bold=True, size=_BODY_FONT_SIZE)
        set_cell_text(u_co[1], stmt)
        if u_co[1].paragraphs:
            _set_paragraph_style(u_co[1].paragraphs[0], align=WD_ALIGN_PARAGRAPH.LEFT, space_before=1.5, space_after=1.5)
            for run in u_co[1].paragraphs[0].runs:
                _style_run(run, bold=False, size=_BODY_FONT_SIZE)

    # Scrub residual template strings BEFORE restoring exact Date: (base_generator scrubs "05/10/2026")
    scrub_template_residuals(doc, course_name, course_code, faculty_name, semester=semester, department=department)
    set_cell_text(t0.rows[0].cells[0], f"Date: {exam_date}")
    if t0.rows[0].cells[0].paragraphs:
        for r in t0.rows[0].cells[0].paragraphs[0].runs:
            _style_run(r, bold=r.bold or False, size=_BODY_FONT_SIZE)
    sanitize_document_text(doc)

    qp_title_code = f"{course_code} – " if course_code else ""
    apply_standard_footer(
        doc,
        f"{qp_title_code}{course_name} – {exam_name}",
        respect_template_first_page=False,
    )

    if isinstance(output_path, io.BytesIO):
        output_path.seek(0)
        output_path.truncate()
        doc.save(output_path)
        output_path.seek(0)
        return output_path
    doc.save(str(output_path))
    return Path(output_path)
