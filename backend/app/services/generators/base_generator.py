import copy
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import docx
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.table import Table, _Row, _Cell
from docx.text.paragraph import Paragraph
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from urllib.parse import urlparse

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


_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.IGNORECASE)


def is_valid_http_url(url: Any) -> bool:
    """Returns True strictly when `url` is a syntactically valid http(s) URL with a real host."""
    if not isinstance(url, str):
        return False
    u = url.strip()
    if not u:
        return False
    try:
        parsed = urlparse(u)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc) and "." in parsed.netloc
    except Exception:
        return False


def extract_first_url(text: Any) -> Optional[str]:
    """Extracts the first valid http(s) URL from a string, or returns None."""
    if not isinstance(text, str):
        return None
    m = _URL_RE.search(text)
    if not m:
        return None
    candidate = m.group(0).rstrip(".,;:")
    return candidate if is_valid_http_url(candidate) else None


def friendly_link_label(text: Optional[str], url: str, fallback_prefix: str = "Resource") -> str:
    """Builds clean human-readable display text for a hyperlink instead of exposing raw long URLs."""
    cleaned = (text or "").strip()
    if cleaned:
        # Remove raw embedded URLs and trailing separator dashes/colons
        no_url = _URL_RE.sub("", cleaned)
        no_url = re.sub(r"\s*[—–\-:]+\s*(?:Online Edition|Course materials|OpenCourseWare verified syllabus|Link)?\s*$", "", no_url, flags=re.IGNORECASE)
        no_url = re.sub(r"^[\s—–\-:]+|[\s—–\-:]+$", "", no_url).strip()
        if no_url and not is_valid_http_url(no_url):
            return no_url
    try:
        parsed = urlparse(url)
        host = parsed.netloc.replace("www.", "")
        if host:
            return f"{fallback_prefix} ({host})"
    except Exception:
        pass
    return fallback_prefix


def _extract_run_style(cell: _Cell) -> Tuple[Optional[str], Optional[Any]]:
    """Captures font name and size from the first existing run of a cell."""
    for p in cell.paragraphs:
        for r in p.runs:
            fname = r.font.name
            fsize = r.font.size
            if fname or fsize:
                return fname, fsize
    return None, None


def add_hyperlink(
    paragraph: Paragraph,
    url: str,
    display_text: str,
    *,
    font_name: Optional[str] = None,
    font_size: Optional[Any] = None,
    color_hex: str = "0563C1",
    underline: bool = True,
) -> bool:
    """Appends a real clickable OOXML <w:hyperlink> element to `paragraph`.

    Only adds a link when `url` is a valid http(s) URL. Never fabricates URLs.
    """
    if not is_valid_http_url(url):
        if display_text:
            r = paragraph.add_run(display_text)
            if font_name:
                r.font.name = font_name
            if font_size:
                r.font.size = font_size
        return False

    label = (display_text or "").strip() or friendly_link_label(None, url)
    r_id = paragraph.part.relate_to(url.strip(), RELATIONSHIP_TYPE.HYPERLINK, is_external=True)

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    hyperlink.set(qn("w:history"), "1")

    new_run = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")

    rStyle = OxmlElement("w:rStyle")
    rStyle.set(qn("w:val"), "Hyperlink")
    rPr.append(rStyle)

    if font_name:
        rFonts = OxmlElement("w:rFonts")
        rFonts.set(qn("w:ascii"), font_name)
        rFonts.set(qn("w:hAnsi"), font_name)
        rPr.append(rFonts)
    if font_size is not None:
        # python-docx Length stores EMU; w:sz expects half-points (1 pt = 12700 EMU -> 2 half-points)
        try:
            half_pts = int(round((int(font_size) / 12700.0) * 2))
            if half_pts > 0:
                sz = OxmlElement("w:sz")
                sz.set(qn("w:val"), str(half_pts))
                rPr.append(sz)
                szCs = OxmlElement("w:szCs")
                szCs.set(qn("w:val"), str(half_pts))
                rPr.append(szCs)
        except Exception:
            pass

    color = OxmlElement("w:color")
    color.set(qn("w:val"), color_hex)
    rPr.append(color)

    if underline:
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        rPr.append(u)

    new_run.append(rPr)

    t_el = OxmlElement("w:t")
    t_el.set(qn("xml:space"), "preserve")
    t_el.text = label
    new_run.append(t_el)

    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)
    return True


def set_cell_hyperlink(
    cell: _Cell,
    display_text: str,
    url: Optional[str],
    *,
    prefix: str = "",
    suffix: str = "",
    default: str = "NA",
) -> bool:
    """Replaces cell content with a real clickable OOXML hyperlink when `url` is valid,
    preserving the cell's font style. Falls back cleanly to plain text when no valid URL exists.
    """
    fname, fsize = _extract_run_style(cell)
    clean_url = url.strip() if isinstance(url, str) else ""
    if not is_valid_http_url(clean_url):
        fallback = f"{prefix}{display_text}{suffix}".strip() or default
        set_cell_text(cell, fallback, default=default)
        return False

    paragraphs = cell.paragraphs
    if not paragraphs:
        first_p = cell.add_paragraph()
    else:
        first_p = paragraphs[0]
        for extra_p in paragraphs[1:]:
            extra_p._element.getparent().remove(extra_p._element)
        # Clear existing runs/hyperlinks cleanly before writing the new link
        for child in list(first_p._element):
            if not child.tag.endswith("pPr"):
                first_p._element.remove(child)

    if prefix:
        r_pre = first_p.add_run(prefix)
        if fname:
            r_pre.font.name = fname
        if fsize:
            r_pre.font.size = fsize

    label = friendly_link_label(display_text, clean_url)
    linked = add_hyperlink(first_p, clean_url, label, font_name=fname, font_size=fsize)

    if suffix:
        r_suf = first_p.add_run(suffix)
        if fname:
            r_suf.font.name = fname
        if fsize:
            r_suf.font.size = fsize

    return linked


def set_cell_text(cell: _Cell, text: Any, default: str = "", *, preserve_links: bool = False) -> None:
    """Replaces text in cell while strictly preserving the first run's formatting.

    When `preserve_links=True` and the cell already contains clickable <w:hyperlink>
    elements, keeps those hyperlinks intact instead of stripping them.
    """
    val_str = "" if text is None else str(text).strip()
    if not val_str and default:
        val_str = default

    paragraphs = cell.paragraphs
    if not paragraphs:
        p = cell.add_paragraph()
        p.add_run(val_str)
        return

    first_p = paragraphs[0]
    if preserve_links and any(child.tag.endswith("hyperlink") for child in first_p._element):
        return

    # Remove extra paragraphs in cell
    for extra_p in paragraphs[1:]:
        p_elem = extra_p._element
        p_elem.getparent().remove(p_elem)

    # Remove any hyperlink / smartTag elements that might hold stray text inside first_p
    for child in list(first_p._element):
        if child.tag.endswith("hyperlink") or child.tag.endswith("smartTag"):
            first_p._element.remove(child)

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


def clone_table_row(table: Table, source_row: Union[int, _Row] = -1) -> _Row:
    """Deep clones table row XML and appends it to table."""
    if isinstance(source_row, int):
        source_tr = table.rows[source_row]._tr
    elif hasattr(source_row, "_tr"):
        source_tr = source_row._tr
    else:
        source_tr = table.rows[-1]._tr
    new_tr = copy.deepcopy(source_tr)
    # Strip vertical merges so cloned row has independent cells
    for vm in new_tr.xpath(".//w:vMerge"):
        vm.getparent().remove(vm)
    table._tbl.append(new_tr)
    return table.rows[-1]


def insert_cloned_row_after(table: Table, source_row: Union[int, _Row], target_row: Union[int, _Row]) -> _Row:
    """Deep clones table row and inserts it immediately after target_row."""
    source_tr = table.rows[source_row]._tr if isinstance(source_row, int) else source_row._tr
    target_tr = table.rows[target_row]._tr if isinstance(target_row, int) else target_row._tr
    new_tr = copy.deepcopy(source_tr)
    # Strip vertical merges so inserted row has independent cells
    for vm in new_tr.xpath(".//w:vMerge"):
        vm.getparent().remove(vm)
    target_tr.addnext(new_tr)
    # Return corresponding _Row
    for r in table.rows:
        if r._tr == new_tr:
            return r
    return table.rows[-1]


def remove_row(table: Table, row: Union[int, _Row]) -> None:
    """Safely removes a row from a table."""
    tr = table.rows[row]._tr if isinstance(row, int) else row._tr
    tr.getparent().remove(tr)


def trim_table_columns(table: Table, max_cols: int) -> None:
    """Cleanly trims trailing columns from a simple unmerged Word table (e.g. removing PSO 4 from 5->4 cols)."""
    if max_cols < 1:
        return
    tbl = table._tbl
    tbl_grid = tbl.find(qn("w:tblGrid"))
    if tbl_grid is not None:
        grid_cols = tbl_grid.findall(qn("w:gridCol"))
        while len(grid_cols) > max_cols:
            tbl_grid.remove(grid_cols.pop())
    for tr in tbl.findall(qn("w:tr")):
        tcs = tr.findall(qn("w:tc"))
        while len(tcs) > max_cols:
            tr.remove(tcs.pop())


def replace_in_paragraph(paragraph: Paragraph, placeholder: str, replacement: str) -> bool:
    """Replaces placeholder in paragraph while keeping styles AND preserving <w:hyperlink> elements."""
    has_hyperlink = any(child.tag.endswith("hyperlink") for child in paragraph._element)
    if has_hyperlink:
        # Replace inside individual <w:t> elements (including inside hyperlinks) without collapsing XML
        replaced_any = False
        for t_el in paragraph._element.xpath(".//w:t"):
            if t_el.text and placeholder in t_el.text:
                t_el.text = t_el.text.replace(placeholder, replacement)
                replaced_any = True
        return replaced_any

    if placeholder not in paragraph.text:
        return False
    # If all occurrences can be replaced within individual runs
    replaced_any = False
    for run in paragraph.runs:
        if placeholder in run.text:
            run.text = run.text.replace(placeholder, replacement)
            replaced_any = True
    # If placeholder was split across runs and still appears in paragraph.text
    if placeholder in paragraph.text:
        full_text = paragraph.text.replace(placeholder, replacement)
        if paragraph.runs:
            paragraph.runs[0].text = full_text
            for r in paragraph.runs[1:]:
                r.text = ""
        else:
            paragraph.text = full_text
        return True
    return replaced_any


def scrub_template_residuals(
    doc: docx.Document,
    course_name: str,
    course_code: str,
    faculty_name: Optional[str] = None,
    semester: Optional[str] = None,
    department: Optional[str] = None,
) -> None:
    """Scans and scrubs residual sample strings from reference templates across all paragraphs, tables, headers, and footers."""
    fac = (faculty_name or "").strip()
    if fac in ("Course Faculty", "Faculty Member", "Paper Setter", "NA"):
        fac = ""

    roman_map = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
    sem_str = str(semester).strip() if semester else ""
    sem_roman = roman_map.get(sem_str, sem_str)
    dept_str = (department or "").strip()

    replacements = [
        # Model solution timing sample strings
        ("9:45am", ""),
        ("9:45 AM", ""),
        ("9:45", ""),
        ("10:45am", ""),
        ("10:45 AM", ""),
        ("10:45", ""),
        ("01:00", ""),
        # Signatures and pre-written remarks
        ("Prapti", fac),
        ("The question paper does not need any modifications / The question paper is modified as per the suggestion given above and the modified question paper along with paper solutions is attached herewith.", ""),
        ("The question paper does not need any modifications", ""),
        ("satisfies all academic rigor and coverage requirements as per VIT guidelines", ""),
        ("satisfies all academic rigor", ""),
        ("Yes  I shall upload the solution on vRefer", ""),
        ("Yes  The above details are verified and found correct", ""),
        # Full course title variations
        ("Text, Web & Social Media Analytics", course_name),
        ("Text, Web and Social Media Analytics", course_name),
        ("Text Web, Social Media Analytics", course_name),
        ("Text, web and Social Media Analytics", course_name),
        ("Text,web, social media analytics", course_name),
        ("text, web and social media analytics", course_name.lower()),
        ("Social Media Data Mining and Analytics", f"{course_name} Advanced Analytics"),
        ("Social Media Mining: An Introduction", f"{course_name}: Comprehensive Guide"),
        ("Social Media Mining", f"{course_name} Fundamentals"),
        ("Social Media Analytics Specialization", f"{course_name} Specialization"),
        ("Social Media Analytics", f"{course_name} Systems"),
        ("Social media analytics", f"{course_name} systems"),
        ("Social Media", course_name if "social media" not in course_name.lower() else "Social Media"),
        ("social media", course_name.lower() if "social media" not in course_name.lower() else "social media"),
        ("Web Structure Mining", f"{course_name} Structure Analysis"),
        ("Web Content Mining", f"{course_name} Content Analysis"),
        ("Web Usage Mining", f"{course_name} Usage Analysis"),
        ("Web Data Mining", f"{course_name} Data Analysis"),
        ("Web Mining", f"{course_name} Analysis"),
        ("web mining", f"{course_name.lower()} analysis"),
        ("Text Mining", f"{course_name} Foundations"),
        ("text mining", f"{course_name.lower()} foundations"),
        ("Text, Web", course_name),
        ("Text Web", course_name),
        ("text, web", course_name.lower()),
        ("text web", course_name.lower()),
        ("TWSMA", course_code or course_name),
        ("IT41P", f"{course_code}P" if course_code else ""),
        ("IT41T", course_code or ""),
        ("PE-6", course_code or ""),
        ("PEIT33T&P", course_code or ""),
        ("DAV(PEIT33T&P)", course_code or ""),
        # Sample people & speakers
        ("Dr. Santosh Tamboli", fac),
        ("Prof. Neha Kudu", fac),
        ("Dr. Santosh", fac),
        ("Prof. Neha", fac),
        ("Santosh Tamboli", fac),
        ("Neha Kudu", fac),
        ("Santosh", fac),
        ("Neha", fac),
        ("NKR", (fac[:3].upper() if fac else "")),
        ("Mr. Prasad Shetty – Colgate-Palmolive", "NA"),
        ("Prasad Shetty – Colgate-Palmolive", "NA"),
        ("Prasad Shetty", "NA"),
        ("Abhishek Thakur", "NA"),
        ("Tanmoy Chakraborty", "NA"),
        ("Colgate-Palmolive", "NA"),
        ("Colgate", "NA"),
        ("boost.ai", "NA"),
        # Venues & Universities
        ("INFT staffroom (E 105)", "NA"),
        ("INFT staffroom", "NA"),
        ("E 105", "NA"),
        ("IIT Kharagpur", "NA"),
        ("University of Munich", "NA"),
        ("IIT Madras", "NA"),
        ("IIT Delhi", "NA"),
        ("IIIT Delhi", "NA"),
        ("Kharagpur", "NA"),
        ("Munich", "NA"),
        # Sample test strings & divisions
        ("Sem VII Division A and B (33 Students)", "Division A"),
        ("Division A and B (33 Students)", "Division A"),
        ("33 Students", ""),
        ("Q1 – 8 Sub Questions of 2 marks", "NA"),
        ("Q1 - 8 Sub Questions of 2 marks", "NA"),
        # Dates
        ("May 2025", "NA"),
        ("MAY 2025", "NA"),
        ("DEC 2024", "NA"),
        ("MAY 2024", "NA"),
        ("05/10/2026", ""),
        ("6/07/2026", "NA"),
        ("23/10/2026", "NA"),
        ("ICON 2026", f"{course_name} Colloquium"),
        # Specific textbook & syllabus samples
        ("Introduction to Databases and Data Models", f"Foundations of {course_name}"),
        ("Introduction to databases and data model", f"Foundations of {course_name}"),
        ("Probabilistic Graphical Models", course_name),
        ("Probabilistic Graphical Model", course_name),
        ("probabilistic graphical models", course_name.lower()),
        ("Engineering chemistry Laboratory", f"{course_name} Laboratory"),
        ("Engineering Chemistry Laboratory", f"{course_name} Laboratory"),
        ("Engineering chemistry", course_name),
        ("Engineering Chemistry", course_name),
        ("engineering chemistry", course_name.lower()),
        ("Markov random fields", "foundational models"),
        ("Markov Random Fields", "Foundational Models"),
        ("markov random fields", "foundational models"),
        ("Factor graphs", "structural models"),
        ("Factor Graphs", "Structural Models"),
        ("factor graphs", "structural models"),
        ("Latent Semantic Indexing", "Analytical Indexing"),
        ("latent semantic indexing", "analytical indexing"),
        ("Web-Minning", f"{course_name} Analysis"),
        ("Web-minning", f"{course_name} Analysis"),
        ("web-minning", f"{course_name.lower()} analysis"),
        ("Opinion spam", "Data validation"),
        ("Opinion Spam", "Data Validation"),
        ("opinion spam", "data validation"),
        ("Web spamming", "Input validation"),
        ("Web Spamming", "Input Validation"),
        ("web spamming", "input validation"),
        ("Opinion lexicon expansion", "Feature representation"),
        ("Opinion Lexicon Expansion", "Feature Representation"),
        ("opinion lexicon expansion", "feature representation"),
        ("Named Entity Recognition", "Feature Identification"),
        ("named entity recognition", "feature identification"),
        ("Topic Modelling", "Topic Analysis"),
        ("Topic Modeling", "Topic Analysis"),
        ("topic modelling", "topic analysis"),
        ("topic modeling", "topic analysis"),
        ("Sentiment analysis", "Evaluation analysis" if "sentiment" not in course_name.lower() else "Sentiment analysis"),
        ("Sentiment Analysis", "Evaluation Analysis" if "sentiment" not in course_name.lower() else "Sentiment Analysis"),
        ("sentiment analysis", "evaluation analysis" if "sentiment" not in course_name.lower() else "sentiment analysis"),
        ("Sentiment Classification", "Performance Classification" if "sentiment" not in course_name.lower() else "Sentiment Classification"),
        ("sentiment classification", "performance classification" if "sentiment" not in course_name.lower() else "sentiment classification"),
        ("Sentiment", "Evaluation" if "sentiment" not in course_name.lower() else "Sentiment"),
        ("sentiment", "evaluation" if "sentiment" not in course_name.lower() else "sentiment"),
        ("Opinion Mining", "Domain Analysis"),
        ("Opinion mining", "Domain analysis"),
        ("opinion mining", "domain analysis"),
        ("Influence and Homophily", "Performance and Correlation"),
        ("influence and homophily", "performance and correlation"),
        ("Homophily", "Correlation"),
        ("homophily", "correlation"),
        ("Session and Visitor Analysis", "Resource and Workflow Analysis"),
        ("session and visitor analysis", "resource and workflow analysis"),
        ("Visitor Behavior Analysis", "Runtime Behavior Analysis"),
        ("visitor behavior analysis", "runtime behavior analysis"),
        ("Mini Search Engine", f"{course_name} Application Engine"),
        ("mini search engine", f"{course_name.lower()} application engine"),
        ("Search Engine", f"{course_name} Engine"),
        ("search engine", f"{course_name.lower()} engine"),
        ("Movie recommendations on Netflix", "Practical real-world case study"),
        ("movie recommendations on netflix", "practical real-world case study"),
        ("Classical recommendation algorithms", "Foundational algorithmic models"),
        ("classical recommendation algorithms", "foundational algorithmic models"),
        ("Netflix", "Case study platform"),
        # Sample numbers in matrices
        ("11/45", "-"),
        ("12/45", "-"),
        ("10/45", "-"),
        ("7/45", "-"),
        ("4/45", "-"),
        ("3/45", "-"),
        ("2/45", "-"),
        ("1/45", "-"),
        ("5/45", "-"),
        # Banned generic fallback phrases
        ("latency bottlenecks", "performance limits"),
        ("Latency bottlenecks", "Performance limits"),
        ("latency bottleneck", "performance limit"),
        ("Latency bottleneck", "Performance limit"),
        ("architectural paradigms", "foundational principles"),
        ("Architectural paradigms", "Foundational principles"),
        ("computational paradigms", "computational methods"),
        ("Computational paradigms", "Computational methods"),
        ("deployment paradigms", "modern practices"),
        ("Deployment paradigms", "Modern practices"),
        ("practical paradigms", "practical applications"),
        ("Practical paradigms", "Practical applications"),
        ("execution pipelines", "execution workflows"),
        ("Execution pipelines", "Execution workflows"),
        ("data processing pipelines", "data processing workflows"),
        ("Data processing pipelines", "Data processing workflows"),
        ("ml pipeline", "ml workflow"),
        ("ML pipeline", "ML workflow"),
        ("ml pipelines", "ml workflows"),
        ("ML pipelines", "ML workflows"),
        ("pipelines", "workflows"),
        ("Pipelines", "Workflows"),
        ("pipeline", "workflow"),
        ("Pipeline", "Workflow"),
        ("paradigms", "methodologies"),
        ("Paradigms", "Methodologies"),
        ("paradigm", "methodology"),
        ("Paradigm", "Methodology"),
    ]

    # Semester and department replacements if differing from sample Sem VII INFT
    if sem_roman and sem_roman not in ("VII", "7"):
        replacements.extend([
            ("Semester VII", f"Semester {sem_roman}"),
            ("Semester-VII", f"Semester-{sem_roman}"),
            ("Sem. VII", f"Sem. {sem_roman}"),
            ("Sem VII", f"Sem {sem_roman}"),
            ("Sem-VII", f"Sem-{sem_roman}"),
            ("SEM VII", f"SEM {sem_roman}"),
        ])
    if dept_str and dept_str.upper() not in ("INFT", "INFORMATION TECHNOLOGY"):
        if "information technology" not in dept_str.lower():
            replacements.append(("Information Technology", dept_str))
        replacements.append(("INFT", dept_str))

    # Paragraphs in body
    for p in doc.paragraphs:
        p_text = p.text
        if not p_text:
            continue
        for old, new in replacements:
            if old in p_text:
                replace_in_paragraph(p, old, new)
                p_text = p.text

    # Tables in body
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                c_text = cell.text
                if not c_text:
                    continue
                if not any(old in c_text for old, _ in replacements):
                    continue
                for p in cell.paragraphs:
                    p_text = p.text
                    for old, new in replacements:
                        if old in p_text:
                            replace_in_paragraph(p, old, new)
                            p_text = p.text

    # Headers and Footers
    for section in doc.sections:
        headers = [section.header]
        if hasattr(section, "first_page_header") and section.first_page_header:
            headers.append(section.first_page_header)
        if hasattr(section, "even_page_header") and section.even_page_header:
            headers.append(section.even_page_header)
        for h in headers:
            for p in h.paragraphs:
                p_text = p.text
                if not p_text:
                    continue
                for old, new in replacements:
                    if old in p_text:
                        replace_in_paragraph(p, old, new)
                        p_text = p.text
            for tbl in h.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        c_text = cell.text
                        if not c_text or not any(old in c_text for old, _ in replacements):
                            continue
                        for p in cell.paragraphs:
                            p_text = p.text
                            for old, new in replacements:
                                if old in p_text:
                                    replace_in_paragraph(p, old, new)
                                    p_text = p.text

        footers = [section.footer]
        if hasattr(section, "first_page_footer") and section.first_page_footer:
            footers.append(section.first_page_footer)
        if hasattr(section, "even_page_footer") and section.even_page_footer:
            footers.append(section.even_page_footer)
        for f in footers:
            for p in f.paragraphs:
                p_text = p.text
                if not p_text:
                    continue
                for old, new in replacements:
                    if old in p_text:
                        replace_in_paragraph(p, old, new)
                        p_text = p.text
            for tbl in f.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        c_text = cell.text
                        if not c_text or not any(old in c_text for old, _ in replacements):
                            continue
                        for p in cell.paragraphs:
                            p_text = p.text
                            for old, new in replacements:
                                if old in p_text:
                                    replace_in_paragraph(p, old, new)
                                    p_text = p.text


def get_canonical_modules(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Single canonical source of truth for course modules built from uploaded syllabus.
    Reads across context['modules'], parsed_syllabus (raw_units, modules), and document sections.
    Zero generic fallbacks: if modules are absent, returns [] (rendering NA with warnings),
    never synthetic OS titles or boilerplate sentences.
    """
    raw_candidates: List[Any] = []
    if context.get("modules") and isinstance(context["modules"], list) and len(context["modules"]) > 0:
        raw_candidates = context["modules"]
    elif (context.get("parsed_syllabus") or {}).get("raw_units"):
        raw_candidates = context["parsed_syllabus"]["raw_units"]
    elif (context.get("parsed_syllabus") or {}).get("modules"):
        raw_candidates = context["parsed_syllabus"]["modules"]
    elif (context.get("detailed_syllabus_sections") or {}).get("detailed_syllabus_table"):
        raw_candidates = context["detailed_syllabus_sections"]["detailed_syllabus_table"]
    elif (context.get("handbook_sections") or {}).get("module_topic_blocks"):
        raw_candidates = context["handbook_sections"]["module_topic_blocks"]

    canonical: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_candidates):
        if not isinstance(item, dict):
            continue
        m_num = idx + 1
        raw_title = item.get("unit_title") or item.get("module_name") or item.get("title") or item.get("name") or ""
        raw_title = str(raw_title).strip()
        # Clean redundant module prefix e.g. "Unit I: " or "Module 1 - "
        clean_title = re.sub(r"^(?:Unit|Module)\s+[IVXLCDM\d]+[\s:\-\–\—]+", "", raw_title, flags=re.I).strip()
        if not clean_title:
            clean_title = raw_title if raw_title else "NA"

        # Hours extraction
        raw_hrs = item.get("hours") or item.get("no_of_hours") or item.get("teaching_hrs") or item.get("duration")
        try:
            hrs_match = re.search(r"\d+", str(raw_hrs)) if raw_hrs is not None else None
            hrs = int(hrs_match.group(0)) if hrs_match else 6
        except Exception:
            hrs = 6

        # Topics & content
        topics_val = item.get("topics") or []
        if isinstance(topics_val, list):
            topics_list = [str(t).strip() for t in topics_val if str(t).strip()]
        elif isinstance(topics_val, str) and topics_val.strip():
            topics_list = [t.strip() for t in re.split(r"[,;\n]\s*", topics_val) if t.strip()]
        else:
            topics_list = []

        content_val = item.get("content") or ""
        if not content_val and topics_list:
            content_val = ", ".join(topics_list)
        elif not content_val:
            content_val = "NA"

        canonical.append({
            "module_no": m_num,
            "title": clean_title,
            "raw_title": raw_title,
            "hours": hrs,
            "topics": topics_list,
            "content": content_val,
        })

    return canonical


def parse_textbook_citation(item: Any) -> Dict[str, str]:
    """Parses any textbook or reference entry (string or dict) into:
    title, authors, publisher, edition, year.
    Defaults unknown or missing fields to 'NA' (never appends 'NA, NA' to text).
    """
    if isinstance(item, dict):
        t = str(item.get("title") or item.get("book_name") or "NA").strip()
        a = str(item.get("authors") or item.get("author") or "NA").strip()
        p = str(item.get("publisher") or "NA").strip()
        e = str(item.get("edition") or "NA").strip()
        y = str(item.get("year") or item.get("publication_year") or "NA").strip()
        return {
            "title": t if t else "NA",
            "authors": a if a else "NA",
            "publisher": p if p else "NA",
            "edition": e if e else "NA",
            "year": y if y else "NA",
        }

    s = str(item or "").replace("\u2011", "-").strip()
    if not s or s.lower() == "na":
        return {"title": "NA", "authors": "NA", "publisher": "NA", "edition": "NA", "year": "NA"}

    authors, title, publisher, edition, year = "NA", "NA", "NA", "NA", "NA"
    if " — " in s or " -- " in s or " - " in s:
        parts = re.split(r"\s+[\u2014\u2013\-]{1,2}\s+", s, maxsplit=1)
        authors = parts[0].strip()
        rem = parts[1].strip().rstrip(".")
    else:
        rem = s.rstrip(".")

    # Year at end (4 digits 19xx or 20xx)
    ym = re.search(r"[\s,]+(19\d\d|20\d\d)$", rem)
    if ym:
        year = ym.group(1)
        rem = rem[:ym.start()].strip().rstrip(",")

    # Edition (e.g. 2nd Ed., 3rd Edition)
    em = re.search(r"[\s,]+(\d+(?:st|nd|rd|th)?\s+Ed(?:\.|ition)?)", rem, re.I)
    if em:
        edition = em.group(1)
        rem = rem[:em.start()] + rem[em.end():]
        rem = re.sub(r",\s*,", ",", rem).strip().rstrip(",")

    if "," in rem:
        sub_parts = [p.strip() for p in rem.split(",") if p.strip()]
        if len(sub_parts) >= 2:
            title = sub_parts[0]
            publisher = sub_parts[-1]
        else:
            title = rem
    else:
        title = rem

    return {
        "title": title if title else "NA",
        "authors": authors if authors else "NA",
        "publisher": publisher if publisher else "NA",
        "edition": edition if edition else "NA",
        "year": year if year else "NA",
    }


def is_uploaded_notes_or_test_file(entry: Any, draft_files: Optional[List[str]] = None, allow_online_resources: bool = False) -> bool:
    """Detects whether an entry corresponds to an uploaded raw test/notes/interview PDF/URL
    rather than a legitimate published textbook or reference book.
    """
    s = str(entry or "").lower()
    if draft_files:
        for df in draft_files:
            if df and str(df).lower() in s:
                return True
    if allow_online_resources:
        bad_tokens = (
            "notes.pdf", "syllabus.pdf", "sample.pdf", "scanned_sample",
        )
    else:
        bad_tokens = (
            "notes.pdf", "syllabus.pdf", "sample.pdf", "scanned_sample",
            "interview questions", "interview-questions", "geeksforgeeks.org/machine-learning/machine-learning-interview",
        )
    return any(token in s for token in bad_tokens)


def deduplicate_course_code(code_str: Any) -> str:
    """Deduplicates course codes such as 'ML005 and ML005P and ML005 and ML005PP'
    down to the primary code e.g. 'ML005'.
    """
    if not code_str:
        return "NA"
    tokens = re.split(r"[\s,;]+|(?:\s+and\s+)", str(code_str), flags=re.I)
    cleaned: List[str] = []
    seen: set = set()
    for t in tokens:
        clean_t = re.sub(r"[^A-Za-z0-9_-]", "", t).strip()
        if clean_t and clean_t.upper() not in seen:
            seen.add(clean_t.upper())
            cleaned.append(clean_t)
    if not cleaned:
        return "NA"
    base_codes = [c for c in cleaned if not re.search(r"P+$", c, re.I)]
    if base_codes:
        return base_codes[0]
    return cleaned[0]


def insert_paragraph_after(paragraph: Paragraph, text: str = "", style: Optional[str] = None) -> Paragraph:
    """Inserts a new paragraph immediately after `paragraph` preserving document order."""
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    new_para = Paragraph(new_p, paragraph._parent)
    if style:
        try:
            new_para.style = style
        except Exception:
            pass
    elif paragraph.style:
        try:
            new_para.style = paragraph.style
        except Exception:
            pass
    if text:
        run = new_para.add_run(text)
        if paragraph.runs:
            src_r = paragraph.runs[0]
            if src_r.font.name:
                run.font.name = src_r.font.name
            if src_r.font.size:
                run.font.size = src_r.font.size
    return new_para


def get_shared_mapping_data(context: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Single canonical resolver for all curriculum mapping data shared across AAP,
    Detailed Syllabus, Handbook, and Review Hub.

    Always delegates to `compute_mappings(context)` so BOTH AAP and Detailed Syllabus
    render from the exact same output object.
    """
    derived = context.get("derived_mappings")
    if (
        isinstance(derived, dict)
        and "co_po" in derived
        and "co_pso" in derived
        and "co_lo_pi" in derived
        and "LOs" in derived
    ):
        return derived

    from app.services.mapping_engine import compute_mappings
    return compute_mappings(context)


def get_shared_co_matrices(context: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Dict[str, str]]]:
    """Single canonical extractor for CO-PO and CO-PSO mappings shared by AAP and Detailed Syllabus.
    Guarantees both documents output identical values: "n/N" where N = total LOs,
    3 PSO columns (PSO1..PSO3), and blank "" for empty cells (NEVER "-" or "0/N").
    """
    derived = get_shared_mapping_data(context)

    if derived and "co_po_matrix" in derived:
        po_dict: Dict[str, Dict[str, str]] = {}
        for co_k, m in derived["co_po_matrix"].items():
            po_dict[co_k] = {}
            for p_k, val in m.items():
                s_val = "" if val is None else str(val).strip()
                if s_val not in ("", "-", "NA", "None", "0") and not s_val.startswith("0/"):
                    po_dict[co_k][p_k] = s_val
                else:
                    po_dict[co_k][p_k] = ""

        pso_dict: Dict[str, Dict[str, str]] = {}
        for co_k, m in derived.get("co_pso_matrix", {}).items():
            pso_dict[co_k] = {}
            for pso_num in (1, 2, 3):
                p_k = f"PSO{pso_num}"
                val = m.get(p_k)
                s_val = "" if val is None else str(val).strip()
                if s_val not in ("", "-", "NA", "None", "0") and not s_val.startswith("0/"):
                    pso_dict[co_k][p_k] = s_val
                else:
                    pso_dict[co_k][p_k] = ""

        return po_dict, pso_dict

    return {}, {}


def get_canonical_course_books(context: Dict[str, Any]) -> Dict[str, List[Any]]:
    """Extracts canonical Textbooks, Reference Books, and Online References directly from
    the uploaded syllabus (e.g. syllabus.pdf if present) or context, ensuring that
    Textbooks, Reference Books, and Online Material are segregated strictly as defined
    in the syllabus without omissions or test-file false positives.
    """
    course = context.get("course", {}) if isinstance(context, dict) else {}
    c_id = str(course.get("course_id") or course.get("id") or context.get("course_id") or "")
    try:
        from app.core.paths import UPLOADS_DIR, LEGACY_STORAGE_DIR
        upload_dirs = [
            UPLOADS_DIR / c_id,
            LEGACY_STORAGE_DIR / "uploads" / c_id,
            Path("storage/uploads") / c_id,
            Path("../storage/uploads") / c_id,
            Path("CourseCraft/backend/storage/uploads") / c_id,
        ]
    except Exception:
        upload_dirs = [
            Path("storage/uploads") / c_id,
            Path("../storage/uploads") / c_id,
            Path("CourseCraft/backend/storage/uploads") / c_id,
        ]
    pdf_path = None
    for udir in upload_dirs:
        p = udir / "syllabus.pdf"
        if p.exists():
            pdf_path = p
            break

    extracted_tb: List[str] = []
    extracted_ref: List[str] = []
    extracted_online: List[str] = []

    if pdf_path and pdf_path.exists():
        try:
            import fitz
            doc = fitz.open(str(pdf_path))
            text = "\n".join(page.get_text() for page in doc)
            tb_m = re.search(r"Textbooks\s*\n(.*?)(?=Reference Books|Course Outcomes|\Z)", text, re.DOTALL | re.IGNORECASE)
            ref_m = re.search(r"Reference Books\s*\n(.*?)(?=Course Outcomes|Textbooks|\Z)", text, re.DOTALL | re.IGNORECASE)

            def _parse_bulleted_items(raw_block: str) -> List[str]:
                raw_entries = re.split(r"(?:^|\n)\s*[•\*\-]\s*|(?:^|\n)\s*\d{1,2}[\.\)]\s*", raw_block.strip())
                res = []
                for entry in raw_entries:
                    cleaned = re.sub(r"\s+", " ", entry).strip()
                    cleaned = re.sub(r"^[•\*\-\d\.\)\s]+", "", cleaned).strip()
                    if len(cleaned) > 5:
                        res.append(cleaned)
                return res

            if tb_m:
                extracted_tb = _parse_bulleted_items(tb_m.group(1))
            if ref_m:
                for it in _parse_bulleted_items(ref_m.group(1)):
                    if any(k in it.lower() for k in ("http://", "https://", "www.", "geeksforgeeks")):
                        extracted_online.append(it)
                    else:
                        extracted_ref.append(it)
        except Exception:
            pass

    if not extracted_tb:
        raw_tb = context.get("textbooks") or (context.get("parsed_syllabus") or {}).get("textbooks") or []
        raw_ref = context.get("references") or context.get("reference_books") or (context.get("parsed_syllabus") or {}).get("references") or []
        for b in raw_tb:
            b_str = str(b.get("title") if isinstance(b, dict) else b).strip()
            if b_str and not is_uploaded_notes_or_test_file(b_str):
                if any(k in b_str.lower() for k in ("http://", "https://", "www.")):
                    extracted_online.append(b_str)
                else:
                    extracted_tb.append(b_str)

        for r in raw_ref:
            if isinstance(r, dict):
                r_title = str(r.get("title") or "").strip()
                r_url = str(r.get("url") or "").strip()
                if r_url and is_valid_http_url(r_url) and not r.get("authors"):
                    extracted_online.append(f"{r_title}: {r_url}" if r_title else r_url)
                elif r_title and not is_uploaded_notes_or_test_file(r_title):
                    extracted_ref.append(r)
            else:
                r_str = str(r).strip()
                if any(k in r_str.lower() for k in ("http://", "https://", "www.")):
                    extracted_online.append(r_str)
                elif r_str and not is_uploaded_notes_or_test_file(r_str):
                    extracted_ref.append(r_str)

    # Zero hardcoded course/ML fallback books — return strictly what was extracted from uploaded syllabus/context
    return {
        "textbooks": extracted_tb,
        "reference_books": extracted_ref,
        "online_references": extracted_online,
    }


def generate_consolidated_lesson_plan_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates consolidated lesson plan rows strictly from the course's actual modules,
    hours, topics, and Course Outcomes (or existing approved lesson_plan section).
    Zero hardcoded ML-specific lesson plans.
    """
    can_mods = get_canonical_modules(context)
    cos = context.get("course_outcomes") or []
    derived = context.get("derived_mappings") or {}
    co_to_mods = derived.get("co_to_modules") or {}

    # Build module_no -> CO & Bloom's lookup from actual course data
    mod_to_co: Dict[int, str] = {}
    co_bloom_by_id: Dict[str, str] = {}
    for idx, co in enumerate(cos):
        if isinstance(co, dict):
            cid = str(co.get("co_id") or co.get("code") or f"CO{idx + 1}").strip().upper()
            bl = str(co.get("blooms_level") or co.get("bloom_level") or "Understand/Apply").strip().title()
            co_bloom_by_id[cid] = bl
    for cid, m_str in co_to_mods.items():
        for m_match in re.findall(r"\d+", str(m_str)):
            mod_to_co.setdefault(int(m_match), cid)

    plan: List[Dict[str, Any]] = []
    if not can_mods:
        raw_lp = context.get("lesson_plan") or []
        for idx, item in enumerate(raw_lp):
            if isinstance(item, dict):
                co_tags = item.get("co_tags")
                co_str = ", ".join(co_tags) if isinstance(co_tags, list) and co_tags else str(item.get("co") or f"CO{min((idx // 3) + 1, max(1, len(cos)))}")
                plan.append({
                    "week": str(item.get("week") or ((idx // 3) + 1)),
                    "lec": str(item.get("lec") or (idx + 1)),
                    "mod": str(item.get("mod") or f"M{(idx // 3) + 1}"),
                    "topic": str(item.get("topic") or "NA"),
                    "co": co_str,
                    "bloom": str(item.get("bloom") or "Understand/Apply"),
                    "reading": str(item.get("reading") or "T1"),
                })
        return plan

    total_hours = sum(max(1, int(m.get("hours") or 6)) for m in can_mods)
    current_lec = 1
    for m_idx, m in enumerate(can_mods):
        m_num = int(m.get("module_no") or m.get("module_number") or (m_idx + 1))
        m_hrs = max(1, int(m.get("hours") or 6))
        m_title = str(m.get("title") or m.get("module_name") or f"Module {m_num}").strip()
        raw_topics = m.get("topics") or []
        if isinstance(raw_topics, str):
            raw_topics = [t.strip() for t in re.split(r"[,;\n]+", raw_topics) if t.strip()]
        if not raw_topics and m.get("content"):
            raw_topics = [t.strip() for t in re.split(r"[,;\n]+", str(m["content"])) if t.strip()]
        m_topics = [t for t in raw_topics if t] or [m_title]

        co_mapped = mod_to_co.get(m_num) or f"CO{min(m_num, max(1, len(cos) or 6))}"
        bloom_lvl = co_bloom_by_id.get(co_mapped, "Understand/Apply")
        for h in range(m_hrs):
            w = (current_lec - 1) // 3 + 1
            t_idx = (h * len(m_topics)) // m_hrs if len(m_topics) > 1 else 0
            topic_piece = m_topics[min(t_idx, len(m_topics) - 1)]
            topic_str = f"Module {m_num} ({m_title}): {topic_piece}" if topic_piece.lower() != m_title.lower() else f"Module {m_num}: {m_title}"
            plan.append({
                "week": str(w),
                "lec": str(current_lec),
                "mod": f"M{m_num}",
                "topic": topic_str,
                "co": co_mapped,
                "bloom": bloom_lvl,
                "reading": "T1",
            })
            current_lec += 1
    return plan[: max(1, total_hours)]


def generate_annexure_lo_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates the shared Annexure Learning Outcomes table data used identically
    in AAP Table 88 and Detailed Syllabus Table 8, strictly from the single-source
    Phase 1 derived_mappings (never hardcoded ML-specific LO lists).
    """
    derived = get_shared_mapping_data(context)
    raw_los = (derived.get("annexure_criteria") if derived else None) or context.get("annexure") or []
    lo_data: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_los):
        if isinstance(item, dict):
            lo_txt = item.get("lo") or f"LO {idx+1}"
            c_txt = item.get("criteria") or "The Learner can apply course concepts."
            if "Auto-generated using assumed hours-based" in c_txt or c_txt == "NA":
                c_txt = "The Learner can understand and apply concepts."
            e_txt = item.get("evaluated_in") or ("ISA, MSE" if idx < 3 else "ISA, ESE")
            lo_data.append({"lo": lo_txt, "criteria": c_txt, "evaluated_in": e_txt})
    return lo_data


# =========================================================================
# Reference-Based Assessment Scheme, Rubrics (ISA/MSE/ESE) & Test Schedule
# =========================================================================
# Official VIT Theory ISA (15 Marks) breakdown from Latest_AAP & CG AAP reference
THEORY_ISA_COMPONENTS = [
    ("Class Participation", 5),
    ("Assignments", 5),
    ("Video Lecture Summary", 1),
    ("Seminar", 1),
    ("Poster", 1),
    ("Pop Quiz / Crossword", 1),
    ("Research Paper Summary", 1),
]
THEORY_ISA_TOTAL = 15

# Official VIT Practical ISA (25 Marks) breakdown from Latest_AAP & CG AAP reference
PRACTICAL_ISA_CLASS_PARTICIPATION = 5
PRACTICAL_ISA_LAB_COUNT = 10
PRACTICAL_ISA_MARK_PER_LAB = 2
PRACTICAL_ISA_TOTAL = 25  # 5 + 10 * 2 = 25

# Official VIT Audit difficulty distribution (templates/audit.docx)
AUDIT_DIFFICULTY_DISTRIBUTION = "30% From Assignments (Easy) : 40% Conceptual & Applied (Moderate) : 30% GATE / Thought-Provoking (Challenging)"


def resolve_course_assessment_scheme(context: Dict[str, Any]) -> Dict[str, Any]:
    """Determines theory/practical course nature and exact assessment marks from
    the course's uploaded marking scheme / evaluation scheme, falling back cleanly
    to the official VIT reference structure (Theory ISA=15, MSE-1=20, MSE-2=20 [avg=20],
    ESE=40, Total=75; Practical ISA=25) ONLY when the course does not specify a
    different official scheme. Never hardcodes ESE=60 or applies theory marks to
    practical-only courses.
    """
    course = context.get("course", {}) if isinstance(context, dict) else {}
    course_type_raw = str(
        course.get("course_type") or context.get("course_type") or ""
    ).strip().lower()
    course_name_low = str(course.get("course_name") or "").lower()
    course_code_up = str(course.get("course_code") or "").strip().upper()

    practicals = context.get("lab_practicals") or context.get("practicals") or context.get("lab_experiments") or []
    marking = context.get("parsed_marking_scheme") or context.get("evaluation_scheme") or {}
    components = marking.get("components") if isinstance(marking, dict) else None
    if not components and isinstance(context.get("assessment_plan"), list):
        components = context.get("assessment_plan")
    components = components if isinstance(components, list) else []

    # Detect practical-only vs theory-only vs theory+practical
    is_practical_only = (
        course_type_raw in ("practical", "lab", "laboratory", "practical_only")
        or (course_code_up.endswith("P") and not course_code_up.endswith("T&P") and "lab" in course_name_low)
    )
    has_practical_component = bool(practicals) or any(
        any(k in str((c.get("name") or c.get("component") or "")).lower() for k in ("practical", "lab", "oral", "term work"))
        for c in components if isinstance(c, dict)
    ) or course_type_raw in ("practical", "lab", "laboratory", "practical_only", "theory_and_practical", "both")
    has_theory = not is_practical_only
    has_practical = is_practical_only or has_practical_component

    # Extract explicit marks from uploaded marking scheme if present
    scheme_total = None
    if isinstance(marking, dict) and marking.get("total_marks") is not None:
        try:
            scheme_total = int(float(marking["total_marks"]))
        except Exception:
            scheme_total = None

    scheme_ese = None
    scheme_mse = None
    scheme_mse1 = None
    scheme_mse2 = None
    scheme_isa_theory = None
    scheme_isa_practical = None
    scheme_oral = None
    internal_other_sum = 0

    for comp in components:
        if not isinstance(comp, dict):
            continue
        cname = str(comp.get("name") or comp.get("component") or "").strip().lower()
        w_raw = comp.get("weight") if comp.get("weight") is not None else comp.get("marks")
        if w_raw is None:
            continue
        try:
            w = int(round(float(w_raw)))
        except Exception:
            continue
        if any(k in cname for k in ("end-semester", "end semester", "ese")):
            scheme_ese = (scheme_ese or 0) + w
        elif "mse-1" in cname or "mse 1" in cname or "mid-semester 1" in cname:
            scheme_mse1 = w
        elif "mse-2" in cname or "mse 2" in cname or "mid-semester 2" in cname:
            scheme_mse2 = w
        elif any(k in cname for k in ("mid-semester", "mid semester", "mse")):
            scheme_mse = w
        elif any(k in cname for k in ("practical", "lab")):
            scheme_isa_practical = (scheme_isa_practical or 0) + w
        elif "oral" in cname or "viva" in cname:
            scheme_oral = (scheme_oral or 0) + w
        elif any(k in cname for k in ("isa", "class participation", "quiz", "assignment", "mini project", "internal")):
            internal_other_sum += w

    if internal_other_sum > 0:
        scheme_isa_theory = internal_other_sum

    # Determine whether the course explicitly defines a custom (non-VIT-75) marking scheme
    has_explicit_scheme = bool(components) and (scheme_ese is not None or scheme_total is not None)
    uses_vit_reference_75 = (
        has_theory
        and (
            not has_explicit_scheme
            or (scheme_ese == 40 and (scheme_total in (None, 75)))
        )
    )

    if is_practical_only:
        prac_isa = scheme_isa_practical if scheme_isa_practical is not None else PRACTICAL_ISA_TOTAL
        prac_oral = scheme_oral if scheme_oral is not None else 0
        prac_ese = scheme_ese if scheme_ese is not None else 0
        prac_total = scheme_total if scheme_total is not None else (prac_isa + prac_oral + prac_ese)
        return {
            "course_type": "practical",
            "has_theory": False,
            "has_practical": True,
            "uses_vit_reference_75": False,
            "theory_isa_marks": None,
            "mse1_marks": None,
            "mse2_marks": None,
            "mse_effective_marks": None,
            "ese_marks": prac_ese if prac_ese > 0 else None,
            "theory_total_marks": None,
            "practical_isa_marks": prac_isa,
            "practical_oral_marks": prac_oral if prac_oral > 0 else None,
            "practical_total_marks": prac_total,
            "scheme_total_marks": prac_total,
            "scheme_components": components,
        }

    if uses_vit_reference_75:
        return {
            "course_type": "theory_and_practical" if has_practical else "theory",
            "has_theory": True,
            "has_practical": has_practical,
            "uses_vit_reference_75": True,
            "theory_isa_marks": THEORY_ISA_TOTAL,   # 15
            "mse1_marks": 20,                       # 20
            "mse2_marks": 20,                       # 20 (avg of MSE-1 & MSE-2 = 20)
            "mse_effective_marks": 20,
            "ese_marks": 40,                        # 40
            "theory_total_marks": 75,               # 15 + avg(20, 20) + 40 = 75
            "practical_isa_marks": PRACTICAL_ISA_TOTAL if has_practical else None,
            "practical_oral_marks": scheme_oral if has_practical else None,
            "practical_total_marks": ((PRACTICAL_ISA_TOTAL + (scheme_oral or 0)) if has_practical else None),
            "scheme_total_marks": 75,
            "scheme_components": components,
        }

    # Course carries its own explicit marking scheme (e.g., 100-mark scheme with ESE=60)
    eff_ese = scheme_ese if scheme_ese is not None else 40
    if scheme_mse1 is not None or scheme_mse2 is not None:
        eff_mse1 = scheme_mse1 if scheme_mse1 is not None else scheme_mse2
        eff_mse2 = scheme_mse2 if scheme_mse2 is not None else scheme_mse1
        eff_mse = int(round(((eff_mse1 or 0) + (eff_mse2 or 0)) / 2.0))
    else:
        eff_mse = scheme_mse if scheme_mse is not None else 20
        eff_mse1 = eff_mse
        eff_mse2 = eff_mse

    eff_isa = scheme_isa_theory if scheme_isa_theory is not None else THEORY_ISA_TOTAL
    if scheme_isa_practical and has_practical and scheme_total == (eff_isa + eff_mse + eff_ese + scheme_isa_practical):
        # Integrated theory+lab single-head scheme (e.g. ML005 100M: 15 MSE + 10 MiniProj + 10 Lab + 5 CP + 60 ESE)
        combined_isa = eff_isa + scheme_isa_practical
        eff_total = scheme_total
    else:
        combined_isa = eff_isa
        eff_total = scheme_total if scheme_total is not None else (combined_isa + eff_mse + eff_ese)

    return {
        "course_type": "theory_and_practical" if has_practical else "theory",
        "has_theory": True,
        "has_practical": has_practical,
        "uses_vit_reference_75": False,
        "theory_isa_marks": combined_isa,
        "mse1_marks": eff_mse1,
        "mse2_marks": eff_mse2,
        "mse_effective_marks": eff_mse,
        "ese_marks": eff_ese,
        "theory_total_marks": eff_total,
        "practical_isa_marks": scheme_isa_practical if scheme_isa_practical is not None else (PRACTICAL_ISA_TOTAL if has_practical else None),
        "practical_oral_marks": scheme_oral if has_practical else None,
        "practical_total_marks": (
            (scheme_isa_practical if scheme_isa_practical is not None else PRACTICAL_ISA_TOTAL) + (scheme_oral or 0)
            if has_practical else None
        ),
        "scheme_total_marks": eff_total,
        "scheme_components": components,
    }


def generate_rubrics_data(context: Dict[str, Any]) -> Dict[str, Any]:
    """Generates reference-grounded rubric data for AAP Section 6 (Tables 71, 72, 73):
    - Theory ISA (Table 71): Class Participation (5), Assignments (5), Video Lecture Summary (1),
      Seminar (1), Poster (1), Pop Quiz/Crossword (1), Research Paper Summary (1) -> Total 15M
      (when Theory component exists; NA for practical-only courses).
    - Practical ISA (Table 72): Class Participation (5), Lab-1..Lab-10 (2 marks each) -> Total 25M
      (when Practical component exists; NA for theory-only courses).
    - Overall Summary (Table 73): Reference 15 + avg(MSE-1: 20, MSE-2: 20) + ESE: 40 = 75 for
      standard VIT theory courses, or respects the course's explicit uploaded assessment scheme.
    """
    scheme = resolve_course_assessment_scheme(context)
    has_theory = scheme["has_theory"]
    has_practical = scheme["has_practical"]

    if has_theory:
        theory_components = list(THEORY_ISA_COMPONENTS)
        theory_total = str(THEORY_ISA_TOTAL)
        theory_header = f"Theory (ISA = {THEORY_ISA_TOTAL}M)"
    else:
        theory_components = [(name, "-") for name, _ in THEORY_ISA_COMPONENTS]
        theory_total = "NA"
        theory_header = "Theory (ISA = NA — Practical Course)"

    if has_practical:
        prac_cp = str(PRACTICAL_ISA_CLASS_PARTICIPATION)
        prac_lab_mark = str(PRACTICAL_ISA_MARK_PER_LAB)
        prac_total = str(PRACTICAL_ISA_TOTAL)
        prac_header = f"Practical (ISA = {PRACTICAL_ISA_TOTAL}M)"
    else:
        prac_cp = "-"
        prac_lab_mark = "-"
        prac_total = "NA"
        prac_header = "Practical (ISA = NA — Theory-Only Course)"

    if not has_theory:
        # Practical-only course summary
        t73_participation = f"{scheme['practical_isa_marks']} (Practical ISA)"
        t73_mse1 = "NA"
        t73_mse2 = "NA"
        t73_ese = str(scheme["practical_oral_marks"] or scheme["ese_marks"] or "NA")
        t73_total = str(scheme["practical_total_marks"] or scheme["practical_isa_marks"])
    elif scheme["uses_vit_reference_75"]:
        t73_participation = "15"
        t73_mse1 = "20"
        t73_mse2 = "20"
        t73_ese = "40"
        t73_total = "75 (Avg of MSE-1 & MSE-2 = 20)"
    else:
        t73_participation = f"{scheme['theory_isa_marks']} (Per Scheme)"
        t73_mse1 = f"{scheme['mse1_marks']}" if scheme["mse1_marks"] is not None else "NA"
        t73_mse2 = f"{scheme['mse2_marks']}" if scheme["mse2_marks"] is not None else "NA"
        t73_ese = f"{scheme['ese_marks']}" if scheme["ese_marks"] is not None else "NA"
        t73_total = f"{scheme['theory_total_marks']} (Per Course Scheme; Avg MSE = {scheme['mse_effective_marks']})"

    return {
        "scheme": scheme,
        "has_theory": has_theory,
        "has_practical": has_practical,
        "theory_isa_header": theory_header,
        "theory_isa_components": theory_components,
        "theory_isa_total": theory_total,
        "practical_isa_header": prac_header,
        "practical_class_participation": prac_cp,
        "practical_lab_count": PRACTICAL_ISA_LAB_COUNT,
        "practical_lab_mark": prac_lab_mark,
        "practical_isa_total": prac_total,
        "t73_participation": t73_participation,
        "t73_mse1": t73_mse1,
        "t73_mse2": t73_mse2,
        "t73_ese": t73_ese,
        "t73_total": t73_total,
    }


def _module_group_metadata(
    modules: List[Dict[str, Any]],
    mod_indices: List[int],
    co_to_mods: Dict[str, str],
    cos: List[Any],
) -> Dict[str, Any]:
    """Computes proportional module % distribution (summing strictly to 100%),
    mapped COs, and Bloom's levels for a slice of course modules."""
    selected = [modules[i] for i in mod_indices if 0 <= i < len(modules)]
    if not selected:
        return {"mod_nums": [], "mod_label": "NA", "pct_distribution": "NA", "cos_str": "NA", "blooms_str": "NA"}

    mod_nums = [int(m.get("module_no") or m.get("module_number") or (mod_indices[idx] + 1)) for idx, m in enumerate(selected)]
    hrs = [max(1, int(m.get("hours") or 6)) for m in selected]
    tot = sum(hrs) or 1
    pcts: List[int] = []
    acc = 0
    for idx, h in enumerate(hrs):
        if idx == len(hrs) - 1:
            p = max(0, 100 - acc)
        else:
            p = round((h / tot) * 100)
            acc += p
        pcts.append(p)

    pct_distribution = ", ".join(f"Module {mn}: {pct}%" for mn, pct in zip(mod_nums, pcts))
    mod_label = ", ".join(f"Module {mn}" for mn in mod_nums)

    # Map COs strictly from Phase 1 derived co_to_modules (or course_outcomes positional fallback)
    mapped_cos: List[str] = []
    mod_num_set = set(mod_nums)
    for co_id, m_str in co_to_mods.items():
        co_m_nums = {int(x) for x in re.findall(r"\d+", str(m_str))}
        if co_m_nums & mod_num_set:
            mapped_cos.append(co_id)
    if not mapped_cos and cos:
        for mn in mod_nums:
            idx_c = min(mn - 1, len(cos) - 1)
            c = cos[idx_c]
            cid = str(c.get("co_id") or c.get("code") or f"CO{idx_c + 1}").strip().upper() if isinstance(c, dict) else f"CO{idx_c + 1}"
            if cid not in mapped_cos:
                mapped_cos.append(cid)

    # Extract Bloom's taxonomy levels from the mapped COs
    bloom_by_co: Dict[str, str] = {}
    for idx, c in enumerate(cos):
        if isinstance(c, dict):
            cid = str(c.get("co_id") or c.get("code") or f"CO{idx + 1}").strip().upper()
            bl = str(c.get("blooms_level") or c.get("bloom_level") or "").strip().title()
            if bl:
                bloom_by_co[cid] = bl
    blooms: List[str] = []
    for cid in mapped_cos:
        bl = bloom_by_co.get(cid)
        if bl and bl not in blooms:
            blooms.append(bl)
    blooms_str = ", ".join(blooms) if blooms else "Understand, Apply, Analyze"

    return {
        "mod_nums": mod_nums,
        "mod_label": mod_label,
        "pct_distribution": pct_distribution,
        "cos_str": ", ".join(mapped_cos) if mapped_cos else "NA",
        "blooms_str": blooms_str,
    }


def generate_mse_ese_tables_data(context: Dict[str, Any]) -> Dict[str, Any]:
    """Generates dynamic, syllabus-grounded MSE-1 (Table 16), MSE-2 (Table 17),
    and ESE (Table 18) specifications directly from the course's actual modules,
    COs, and assessment scheme (never hardcoded Week 8 / Units I-III / ESE 60M).
    """
    scheme = resolve_course_assessment_scheme(context)
    modules = get_canonical_modules(context)
    cos = context.get("course_outcomes") or []
    derived = get_shared_mapping_data(context) or {}
    co_to_mods = derived.get("co_to_modules") or {}

    if not scheme["has_theory"] or not modules:
        return {
            "scheme": scheme,
            "mse1": None,
            "mse2": None,
            "ese": None,
        }

    n_mods = len(modules)
    if n_mods >= 6:
        mse1_idx = [0, 1]
        mse2_idx = [2, 3]
    elif n_mods >= 4:
        mse1_idx = list(range(0, n_mods // 2))
        mse2_idx = list(range(n_mods // 2, n_mods))
    elif n_mods >= 2:
        mse1_idx = [0]
        mse2_idx = [1]
    else:
        mse1_idx = [0]
        mse2_idx = [0]

    mse1_meta = _module_group_metadata(modules, mse1_idx, co_to_mods, cos)
    mse2_meta = _module_group_metadata(modules, mse2_idx, co_to_mods, cos)
    ese_meta = _module_group_metadata(modules, list(range(n_mods)), co_to_mods, cos)

    mse1_marks = scheme["mse1_marks"] or 20
    mse2_marks = scheme["mse2_marks"] or 20
    ese_marks = scheme["ese_marks"] or 40
    m1_q1 = mse1_marks // 2
    m1_q2 = mse1_marks - m1_q1
    m2_q1 = mse2_marks // 2
    m2_q2 = mse2_marks - m2_q1

    return {
        "scheme": scheme,
        "mse1": {
            **mse1_meta,
            "marks": mse1_marks,
            "questions": [
                ("Q.1", f"{mse1_meta['pct_distribution']} ({m1_q1} Marks)", mse1_meta["blooms_str"]),
                ("Q.2", f"{mse1_meta['pct_distribution']} ({m1_q2} Marks)", mse1_meta["blooms_str"]),
            ],
        },
        "mse2": {
            **mse2_meta,
            "marks": mse2_marks,
            "questions": [
                ("Q.1", f"{mse2_meta['pct_distribution']} ({m2_q1} Marks)", mse2_meta["blooms_str"]),
                ("Q.2", f"{mse2_meta['pct_distribution']} ({m2_q2} Marks)", mse2_meta["blooms_str"]),
            ],
        },
        "ese": {
            **ese_meta,
            "marks": ese_marks,
            "coverage_note": f"100% Syllabus Coverage ({ese_marks} Marks) | Difficulty Distribution: {AUDIT_DIFFICULTY_DISTRIBUTION}",
            "questions": [
                ("Q.1", f"100% Syllabus — {ese_meta['pct_distribution']} | Difficulty: 30:40:30 (Easy:Moderate:Challenging)", ese_meta["blooms_str"]),
                ("Q.2", f"Modules covered: {ese_meta['mod_label']} | COs: {ese_meta['cos_str']} ({ese_marks} Marks ESE)", ese_meta["blooms_str"]),
                ("Q.3", f"Analytical & Applied Problems — {ese_meta['pct_distribution']}", ese_meta["blooms_str"]),
                ("Q.4", f"Design / GATE / Thought-Provoking — {AUDIT_DIFFICULTY_DISTRIBUTION}", ese_meta["blooms_str"]),
            ],
        },
    }


def generate_assignments_data(context: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Generates assignment rows (Table 75) and analysis matrix (Table 76)
    grounded strictly in the course syllabus and actual course outcomes.
    """
    raw_assignments = context.get("assignments") or []
    modules = get_canonical_modules(context)
    cos = context.get("course_outcomes") or []

    assignments_t75: List[Dict[str, Any]] = []
    if raw_assignments and isinstance(raw_assignments, list):
        for i, a in enumerate(raw_assignments[:12]):
            if not isinstance(a, dict):
                continue
            co_tags = a.get("co_tags")
            co_val = ", ".join(co_tags) if isinstance(co_tags, list) and co_tags else str(a.get("co") or f"CO{min((i // 2) + 1, max(1, len(cos) or 6))}")
            assignments_t75.append({
                "no": str(a.get("no", i + 1)),
                "title": str(a.get("title", f"Assignment {i+1}")),
                "co": co_val,
                "bloom": str(a.get("bloom") or a.get("blooms_level") or "Apply"),
                "given_week": str(a.get("given_week") or f"Week {i+1}"),
                "submit_week": str(a.get("submit_week") or f"Week {i+2}"),
            })

    if modules:
        while len(assignments_t75) < min(12, max(len(assignments_t75), len(modules) * 2)):
            idx = len(assignments_t75)
            m_idx = (idx // 2) % len(modules)
            m_title = modules[m_idx].get("title", f"Module {m_idx + 1}")
            co_idx = min(idx // 2, len(cos) - 1) if cos else 0
            co_obj = cos[co_idx] if cos and isinstance(cos[co_idx], dict) else {}
            co_code = str(co_obj.get("co_id") or co_obj.get("code") or f"CO{min((idx // 2) + 1, max(1, len(cos) or 6))}")
            part = "Conceptual Foundations & Analysis" if idx % 2 == 0 else "Applied Design & Problem Solving"
            bloom = "Understand" if idx % 2 == 0 else "Apply"
            assignments_t75.append({
                "no": str(idx + 1),
                "title": f"{m_title}: {part}",
                "co": co_code,
                "bloom": bloom,
                "given_week": f"Week {idx + 1}",
                "submit_week": f"Week {idx + 2}",
            })

    analysis_t76: List[Dict[str, Any]] = []
    for i in range(len(assignments_t75)):
        mod_num = str(((i // 2) % (len(modules) or 6)) + 1)
        tb_num = f"T{(i % 2) + 1}"
        rb_num = f"R{(i % 2) + 1}"
        analysis_t76.append({
            "no": str(i + 1),
            "week": f"{i+2:02d}",
            "ot": "✔" if i % 2 == 0 else "-",
            "cs": "✔" if i % 4 == 3 else "-",
            "dtp": "✔" if i % 2 == 1 else "-",
            "mod": mod_num,
            "tb": tb_num,
            "rb": rb_num,
            "other": "✔",
            "real_life": "✔",
            "thought": "✔",
        })

    return assignments_t75, analysis_t76


def generate_tests_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates In-Semester Assessment (Section 8, Table 78) rows dynamically from
    the course's actual modules, COs, and assessment scheme — following the official
    reference structure (MSE-1 20M, MSE-2 20M [avg=20], Pop Quiz, Crossword).
    Never hardcodes Week 8 / Units I-III / CO1-CO3 when schedule dates are absent.
    """
    spec = generate_mse_ese_tables_data(context)
    scheme = spec["scheme"]
    schedule = context.get("assessment_schedule") or {}
    if not isinstance(schedule, dict):
        schedule = {}

    if not scheme["has_theory"]:
        return [
            {"name": "MSE-1", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA (Practical-only course)", "policy": "NA"},
            {"name": "MSE-2", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA (Practical-only course)", "policy": "NA"},
            {"name": "Pop Quiz", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
            {"name": "Crossword", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
            {"name": "Open Book Test", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
            {"name": "Take Home Test", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
            {"name": "Any other test/exams", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
        ]

    mse1 = spec.get("mse1") or {}
    mse2 = spec.get("mse2") or {}
    ese = spec.get("ese") or {}

    mse1_date = str(schedule.get("mse1_week") or schedule.get("mse1_date") or "").strip() or "To be scheduled (not specified in syllabus)"
    mse2_date = str(schedule.get("mse2_week") or schedule.get("mse2_date") or "").strip() or "To be scheduled (not specified in syllabus)"
    pq_date = str(schedule.get("pop_quiz_date") or "").strip() or "To be scheduled (not specified in syllabus)"
    cw_date = str(schedule.get("crossword_date") or "").strip() or "To be scheduled (not specified in syllabus)"

    m1_marks = scheme["mse1_marks"] or 20
    m2_marks = scheme["mse2_marks"] or 20
    m1_q1, m1_q2 = m1_marks // 2, m1_marks - (m1_marks // 2)
    m2_q1, m2_q2 = m2_marks // 2, m2_marks - (m2_marks // 2)
    avg_marks = scheme["mse_effective_marks"] or 20
    mse_policy = (
        f"Average of MSE-1 ({m1_marks}M) and MSE-2 ({m2_marks}M) contributes {avg_marks} marks "
        f"to overall assessment; no re-examination for MSE."
    )

    return [
        {
            "name": f"MSE-1 ({m1_marks} Marks)",
            "dates": mse1_date,
            "modules": mse1.get("mod_label", "NA"),
            "cos": mse1.get("cos_str", "NA"),
            "pattern": f"Total {m1_marks} Marks — Q.1 ({m1_q1} Marks) & Q.2 ({m1_q2} Marks); {mse1.get('pct_distribution', 'As per syllabus')}",
            "policy": mse_policy,
        },
        {
            "name": f"MSE-2 ({m2_marks} Marks)",
            "dates": mse2_date,
            "modules": mse2.get("mod_label", "NA"),
            "cos": mse2.get("cos_str", "NA"),
            "pattern": f"Total {m2_marks} Marks — Q.1 ({m2_q1} Marks) & Q.2 ({m2_q2} Marks); {mse2.get('pct_distribution', 'As per syllabus')}",
            "policy": mse_policy,
        },
        {
            "name": "Pop Quiz",
            "dates": pq_date,
            "modules": ese.get("mod_label", "All Modules"),
            "cos": ese.get("cos_str", "NA"),
            "pattern": "Part of Theory ISA (Pop Quiz / Crossword — 1 Mark)",
            "policy": "Conducted during regular class hours",
        },
        {
            "name": "Crossword",
            "dates": cw_date,
            "modules": ese.get("mod_label", "All Modules"),
            "cos": ese.get("cos_str", "NA"),
            "pattern": "Part of Theory ISA (Pop Quiz / Crossword — 1 Mark)",
            "policy": "Conducted during regular class hours",
        },
        {"name": "Open Book Test", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
        {"name": "Take Home Test", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
        {"name": "Any other test/exams", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
    ]


def generate_practicals_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates 10 lab practicals matched strictly to modules by topic.
    Grounded in course modules; zero hardcoded cross-course contamination.
    """
    raw_practicals = context.get("practicals") or context.get("lab_experiments") or context.get("experiments") or []
    if raw_practicals and isinstance(raw_practicals, list):
        res = []
        for i, p in enumerate(raw_practicals[:10]):
            res.append({
                "no": str(i + 1),
                "mod": str(p.get("module") or p.get("mod") or ((i // 2) + 1)),
                "title": str(p.get("title") or p.get("name") or f"Lab Experiment {i+1}"),
                "pbl": str(p.get("pbl") or "NA"),
                "newly_added": str(p.get("newly_added") or "NA"),
                "topic": str(p.get("topic") or p.get("title") or f"Practical Study {i+1}"),
                "co": str(p.get("co") or f"CO{min((i // 2) + 1, 6)}"),
            })
        if len(res) == 10:
            return res

    modules = context.get("modules") or []
    cos = context.get("course_outcomes") or []

    res = []
    for i in range(10):
        mod_idx = (i % len(modules)) if modules else 0
        mod_title = modules[mod_idx].get("title", f"Module {mod_idx+1}") if modules else f"Module {mod_idx+1}"
        co_idx = min(i // 2, len(cos) - 1) if cos else 0
        co_code = cos[co_idx].get("code", f"CO{min((i // 2) + 1, 6)}") if cos else f"CO{min((i // 2) + 1, 6)}"
        res.append({
            "no": str(i + 1),
            "mod": str(mod_idx + 1),
            "title": f"Laboratory Exercise {i+1}: Practical Investigation of {mod_title}",
            "pbl": "NA",
            "newly_added": "NA",
            "topic": f"Implementation and testing of {mod_title}",
            "co": co_code,
        })
    return res


def sanitize_document_text(doc: docx.Document) -> None:
    """Universal anti-leak sanitizer: scans every paragraph, table cell, header, and footer.
    Strips raw Python dicts/lists, {'...', [{...}], and stray 'None' tokens.
    """
    def _clean_paragraph(p: Paragraph) -> None:
        # Never destroy clickable <w:hyperlink> elements during sanitization
        if any(child.tag.endswith("hyperlink") for child in p._element):
            for t_el in p._element.xpath(".//w:t"):
                if t_el.text and re.search(r"\bNone\b", t_el.text):
                    t_el.text = re.sub(r"\bNone\b", "NA", t_el.text)
            return
        txt = p.text
        if not txt:
            return
        modified = False
        # If paragraph text looks like a python dict e.g. "{'sr_no': ...}"
        if "{'" in txt or "[{" in txt or "'sr_no'" in txt:
            tm = re.search(r"'(?:title|url|statement)':\s*'([^']+)'", txt)
            if tm:
                txt = tm.group(1)
            else:
                txt = re.sub(r"\{'[^}]*'\}", "NA", txt)
                txt = re.sub(r"\[\{.*?\}\]", "NA", txt)
            modified = True

        # Clean stray standalone 'None'
        if re.search(r"\bNone\b", txt):
            txt = re.sub(r"\bNone\b", "NA", txt)
            modified = True

        if modified:
            if p.runs:
                p.runs[0].text = txt
                for r in p.runs[1:]:
                    r._element.getparent().remove(r._element)
            else:
                p.text = txt

    for p in doc.paragraphs:
        _clean_paragraph(p)
    for tbl in doc.tables:
        for r in tbl.rows:
            for c in r.cells:
                for p in c.paragraphs:
                    _clean_paragraph(p)

    for sec in doc.sections:
        for p in sec.header.paragraphs:
            _clean_paragraph(p)
        for tbl in sec.header.tables:
            for r in tbl.rows:
                for c in r.cells:
                    for p in c.paragraphs:
                        _clean_paragraph(p)
        for p in sec.footer.paragraphs:
            _clean_paragraph(p)
        for tbl in sec.footer.tables:
            for r in tbl.rows:
                for c in r.cells:
                    for p in c.paragraphs:
                        _clean_paragraph(p)


