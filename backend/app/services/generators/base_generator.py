import copy
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import docx
from docx.table import Table, _Row, _Cell
from docx.text.paragraph import Paragraph
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

# Common search paths for templates
TEMPLATE_CANDIDATES = [
    Path("templates"),
    Path("CourseCraft/templates"),
    Path("../templates"),
    Path(__file__).resolve().parent.parent.parent.parent / "templates",
]

TEMPLATE_FILENAMES = {
    "aap": ["AAP template.docx", "AAP_template.docx", "aap_template.docx"],
    "handbook": ["hand book.docx", "hand_book.docx", "handbook.docx"],
    "detailed_syllabus": ["detailed syllabus.docx", "detailed_syllabus.docx"],
    "audit": ["audit.docx"],
    "question_paper": ["question paper format.docx", "question_paper_format.docx"],
}


def find_template_file(template_key: str) -> Path:
    """Finds the actual template file path regardless of spaces or underscores."""
    filenames = TEMPLATE_FILENAMES.get(template_key, [template_key])
    for candidate_dir in TEMPLATE_CANDIDATES:
        if candidate_dir.exists():
            for fname in filenames:
                p = candidate_dir / fname
                if p.exists():
                    return p.resolve()
    # If not found directly, search all *.docx in candidate dirs
    for candidate_dir in TEMPLATE_CANDIDATES:
        if candidate_dir.exists():
            for p in candidate_dir.glob("*.docx"):
                p_lower = p.name.lower().replace(" ", "_")
                for fname in filenames:
                    f_lower = fname.lower().replace(" ", "_")
                    if p_lower == f_lower:
                        return p.resolve()
    raise FileNotFoundError(f"Template '{template_key}' not found in any templates directory!")


def prepare_document_from_template(template_key: str, output_path: Union[str, Path]) -> docx.Document:
    """Copies the template to output_path and loads it as a Document."""
    src = find_template_file(template_key)
    out_p = Path(output_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, out_p)
    return docx.Document(str(out_p))


def unique_cells(row: _Row) -> List[_Cell]:
    """Returns unique cells in a row, deduplicating merged cells (gridSpan)."""
    seen = set()
    out = []
    for c in row.cells:
        key = id(c._tc)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def set_cell_text(cell: _Cell, text: Any, default: str = "NA") -> None:
    """Replaces text in cell while strictly preserving the first run's formatting."""
    val_str = "" if text is None else str(text).strip()
    if not val_str and default:
        val_str = default

    paragraphs = cell.paragraphs
    if not paragraphs:
        p = cell.add_paragraph()
        p.add_run(val_str)
        return

    first_p = paragraphs[0]
    # Remove extra paragraphs in cell
    for extra_p in paragraphs[1:]:
        p_elem = extra_p._element
        p_elem.getparent().remove(p_elem)

    runs = first_p.runs
    if runs:
        # Preserve font formatting from first run
        first_r = runs[0]
        first_r.text = val_str
        # Remove subsequent runs
        for extra_r in runs[1:]:
            r_elem = extra_r._element
            r_elem.getparent().remove(r_elem)
    else:
        first_p.add_run(val_str)


def clone_table_row(table: Table, source_row_idx: int) -> _Row:
    """Deep clones table row XML and appends it to table."""
    source_tr = table.rows[source_row_idx]._tr
    new_tr = copy.deepcopy(source_tr)
    table._tbl.append(new_tr)
    return table.rows[-1]


def insert_cloned_row_after(table: Table, source_row_idx: int, target_row_idx: int) -> _Row:
    """Deep clones table row and inserts it immediately after target_row_idx."""
    source_tr = table.rows[source_row_idx]._tr
    target_tr = table.rows[target_row_idx]._tr
    new_tr = copy.deepcopy(source_tr)
    target_tr.addnext(new_tr)
    # Return corresponding _Row
    for r in table.rows:
        if r._tr == new_tr:
            return r
    return table.rows[-1]


def remove_row(table: Table, row_idx: int) -> None:
    """Safely removes a row from a table."""
    tr = table.rows[row_idx]._tr
    tr.getparent().remove(tr)


def replace_in_paragraph(paragraph: Paragraph, placeholder: str, replacement: str) -> bool:
    """Replaces placeholder in paragraph while keeping styles where possible."""
    if placeholder not in paragraph.text:
        return False
    # If placeholder is in one run
    for run in paragraph.runs:
        if placeholder in run.text:
            run.text = run.text.replace(placeholder, replacement)
            return True
    # If spans multiple runs, replace entire text in first run and clear others
    full_text = paragraph.text.replace(placeholder, replacement)
    if paragraph.runs:
        paragraph.runs[0].text = full_text
        for r in paragraph.runs[1:]:
            r.text = ""
    else:
        paragraph.text = full_text
    return True
