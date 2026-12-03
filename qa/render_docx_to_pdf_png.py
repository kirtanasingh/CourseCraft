"""
DOCX -> Styled HTML (python-docx, preserving merged cells, borders, bold/italic, hyperlinks)
     -> PDF (Microsoft Edge Headless --print-to-pdf)
     -> PNG (PyMuPDF / fitz)

Renders key pages (Header, Matrices, Section 4, Lesson Plan, Annexure) of:
  - PCIT03T_1_AAP.docx
  - PCIT03T_3_Detailed_Syllabus.docx
  - PCIT15T_1_AAP.docx
  - PCIT15T_3_Detailed_Syllabus.docx
"""

from __future__ import annotations

import html
import subprocess
from pathlib import Path
from typing import Dict, List

import docx
from docx.oxml.ns import qn
import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "qa" / "e2e_outputs"
PNG_DIR = OUT_DIR / "rendered_pages"
EDGE_EXE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def _cell_html(cell) -> str:
    parts = []
    for p in cell.paragraphs:
        runs_html = []
        for r in p.runs:
            t = html.escape(r.text or "")
            if not t:
                continue
            if r.bold:
                t = f"<b>{t}</b>"
            if r.italic:
                t = f"<i>{t}</i>"
            runs_html.append(t)
        line = "".join(runs_html) if runs_html else html.escape(p.text or "")
        if line.strip():
            parts.append(f"<div>{line}</div>")
    return "".join(parts) or "&nbsp;"


def _table_to_html(tbl) -> str:
    rows_html = ["<table>"]
    tr_list = tbl._tbl.tr_lst
    # Compute grid merges (gridSpan / vMerge) cleanly
    grid_rows: List[List[dict]] = []
    for tr in tr_list:
        row_cells = []
        for tc in tr.tc_lst:
            tcPr = tc.find(qn("w:tcPr"))
            colspan = 1
            vmerge = None
            shd_fill = None
            if tcPr is not None:
                gs = tcPr.find(qn("w:gridSpan"))
                if gs is not None:
                    colspan = int(gs.get(qn("w:val"), "1"))
                vm = tcPr.find(qn("w:vMerge"))
                if vm is not None:
                    vmerge = vm.get(qn("w:val"), "continue")
                shd = tcPr.find(qn("w:shd"))
                if shd is not None:
                    fill = shd.get(qn("w:fill"))
                    if fill and fill.lower() not in ("auto", "ffffff"):
                        shd_fill = f"#{fill}"
            # Wrap tc in python-docx _Cell
            from docx.table import _Cell
            c_obj = _Cell(tc, tbl)
            row_cells.append({
                "html": _cell_html(c_obj),
                "colspan": colspan,
                "rowspan": 1,
                "vmerge": vmerge,
                "fill": shd_fill,
                "skip": False,
            })
        grid_rows.append(row_cells)

    # Collapse vMerge continuations into rowspan
    for r_idx, row in enumerate(grid_rows):
        col_cursor = 0
        for cell in row:
            if cell["vmerge"] == "continue":
                cell["skip"] = True
                # Walk up to find restart cell at same column cursor
                for up in range(r_idx - 1, -1, -1):
                    u_col = 0
                    found = False
                    for u_cell in grid_rows[up]:
                        if u_col == col_cursor and not u_cell["skip"]:
                            u_cell["rowspan"] += 1
                            found = True
                            break
                        u_col += u_cell["colspan"]
                    if found:
                        break
            col_cursor += cell["colspan"]

    for r_idx, row in enumerate(grid_rows):
        rows_html.append("<tr>")
        for cell in row:
            if cell["skip"]:
                continue
            tag = "th" if r_idx == 0 else "td"
            attrs = []
            if cell["colspan"] > 1:
                attrs.append(f'colspan="{cell["colspan"]}"')
            if cell["rowspan"] > 1:
                attrs.append(f'rowspan="{cell["rowspan"]}"')
            if cell["fill"]:
                attrs.append(f'style="background:{cell["fill"]};"')
            attr_str = (" " + " ".join(attrs)) if attrs else ""
            rows_html.append(f"<{tag}{attr_str}>{cell['html']}</{tag}>")
        rows_html.append("</tr>")
    rows_html.append("</table>")
    return "\n".join(rows_html)


def docx_to_html(docx_path: Path, html_path: Path) -> None:
    doc = docx.Document(str(docx_path))
    body_elems = []
    from docx.document import Document as _Doc
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            p = Paragraph(child, doc)
            txt = p.text.strip()
            if not txt:
                continue
            style_name = (p.style.name or "").lower()
            esc = html.escape(txt)
            if "heading 1" in style_name or "title" in style_name:
                body_elems.append(f"<h1>{esc}</h1>")
            elif "heading 2" in style_name:
                body_elems.append(f"<h2>{esc}</h2>")
            elif "heading" in style_name:
                body_elems.append(f"<h3>{esc}</h3>")
            else:
                # Preserve bold paragraphs as sub-headings
                all_bold = bool(p.runs) and all(r.bold for r in p.runs if r.text.strip())
                if all_bold:
                    body_elems.append(f"<p class='bold-p'>{esc}</p>")
                else:
                    body_elems.append(f"<p>{esc}</p>")
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, doc)
            body_elems.append(_table_to_html(tbl))

    page_html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<title>{html.escape(docx_path.name)}</title>
<style>
  @page {{ size: A4 portrait; margin: 12mm 10mm; }}
  body {{ font-family: 'Calibri', 'Segoe UI', Arial, sans-serif; font-size: 9pt; color: #111; line-height: 1.28; }}
  h1 {{ font-size: 13pt; color: #1b365d; margin: 10px 0 6px; border-bottom: 1.5px solid #1b365d; padding-bottom: 2px; }}
  h2 {{ font-size: 11pt; color: #1b365d; margin: 8px 0 4px; }}
  h3 {{ font-size: 10pt; color: #222; margin: 6px 0 3px; }}
  p {{ margin: 3px 0; }}
  p.bold-p {{ font-weight: 700; margin-top: 7px; color: #1b365d; }}
  table {{ width: 100%; border-collapse: collapse; margin: 5px 0 9px; table-layout: auto; page-break-inside: auto; }}
  tr {{ page-break-inside: avoid; }}
  th, td {{ border: 1px solid #555; padding: 3px 5px; vertical-align: top; word-wrap: break-word; font-size: 8.2pt; }}
  th {{ background: #e8eef5; font-weight: 700; text-align: left; }}
</style>
</head>
<body>
{"".join(body_elems)}
</body>
</html>
"""
    html_path.write_text(page_html, encoding="utf-8")


def html_to_pdf_edge(html_path: Path, pdf_path: Path) -> None:
    url = html_path.resolve().as_uri()
    cmd = [
        str(EDGE_EXE),
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--run-all-compositor-stages-before-draw",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path.resolve()}",
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    if res.returncode != 0 or not pdf_path.exists():
        raise RuntimeError(f"Edge print-to-pdf failed ({res.returncode}): {res.stderr}")


def render_selected_pages(pdf_path: Path, targets: Dict[str, List[str]]) -> Dict[str, str]:
    PNG_DIR.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))
    print(f"=== {pdf_path.name}: {len(doc)} pages ({pdf_path.stat().st_size / 1024:.1f} KB) ===")
    saved: Dict[str, str] = {}
    for label, keywords in targets.items():
        found_pno = None
        for i in range(len(doc)):
            txt = doc[i].get_text("text").lower()
            if all(k.lower() in txt for k in keywords):
                found_pno = i
                break
        if found_pno is None:
            print(f"  WARN: {label} not matched for {keywords}")
            continue
        pix = doc[found_pno].get_pixmap(dpi=130)
        out_png = PNG_DIR / f"{pdf_path.stem}_p{found_pno + 1:02d}_{label}.png"
        pix.save(str(out_png))
        saved[label] = str(out_png)
        print(f"  {label:16s} -> page {found_pno + 1:02d}/{len(doc)} -> {out_png.name} ({pix.width}x{pix.height})")
    doc.close()
    return saved


def main() -> None:
    jobs = [
        (
            "PCIT03T_1_AAP.docx",
            {
                "header": ["consolidated academic administration plan", "pcit03t"],
                "matrices": ["po 1", "pso 1"],
                "sec4_books": ["textbook titles", "reference book titles"],
                "lesson_plan": ["week 1 (2 hrs)", "lecture topics"],
                "annexure": ["learning outcomes: the learner will", "assessment criteria"],
            },
        ),
        (
            "PCIT03T_3_Detailed_Syllabus.docx",
            {
                "header": ["pcit03t", "contact hours"],
                "matrices": ["po 1", "pso 1"],
                "annexure": ["learning outcomes: the learner will"],
            },
        ),
        (
            "PCIT15T_1_AAP.docx",
            {
                "header": ["consolidated academic administration plan", "pcit15t"],
                "matrices": ["po 1", "pso 1"],
                "sec4_books": ["textbook titles"],
                "lesson_plan": ["week 1 (2 hrs)"],
                "annexure": ["learning outcomes: the learner will"],
            },
        ),
    ]
    for name, targets in jobs:
        src = OUT_DIR / name
        html_p = OUT_DIR / (src.stem + ".html")
        pdf_p = OUT_DIR / (src.stem + ".pdf")
        docx_to_html(src, html_p)
        html_to_pdf_edge(html_p, pdf_p)
        render_selected_pages(pdf_p, targets)


if __name__ == "__main__":
    main()
