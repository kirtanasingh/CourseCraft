import copy
import io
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
from urllib.parse import urlparse, urlsplit, urlunsplit, parse_qsl, urlencode

_XML_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def strip_xml_control_chars(value: Any) -> str:
    """Recovers common unescaped JSON LaTeX control sequences and strips XML-illegal control bytes."""
    if value is None:
        return ""
    s = str(value)
    if "\x08" in s:
        s = s.replace("\x08eta", "β").replace("\x08ar", "bar").replace("\x08egin", "begin")
    if "\x0c" in s:
        s = s.replace("\x0crac", "frac")
    return _XML_CTRL_CHARS_RE.sub("", s)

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


def prepare_document_from_template(template_key: str, output_path: Union[str, Path, io.BytesIO, None]) -> docx.Document:
    """Loads a template Document. Writes to disk only when a filesystem path is given;
    when output_path is BytesIO or None, operates purely in memory (avoiding MAX_PATH issues).
    """
    src = find_template_file(template_key)
    if output_path is None or isinstance(output_path, io.BytesIO):
        return docx.Document(str(src))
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


_TRACKING_PARAM_EXACT = {"msockid", "gclid", "fbclid", "mc_cid", "mc_eid", "ref_src", "_hsenc", "_hsmi"}


def strip_tracking_params(url: Any) -> str:
    """Removes tracking query params (utm_*, msockid, gclid, fbclid, etc.) from a URL."""
    if not isinstance(url, str):
        return ""
    u = url.strip()
    if not u:
        return ""
    try:
        parts = urlsplit(u)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            return u
        filtered = [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAM_EXACT
        ]
        new_query = urlencode(filtered, doseq=True)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))
    except Exception:
        return u


def is_valid_http_url(url: Any) -> bool:
    """Returns True strictly when `url` is a syntactically valid http(s) URL with a real host."""
    if not isinstance(url, str):
        return False
    u = strip_tracking_params(url)
    if not u:
        return False
    try:
        parsed = urlparse(u)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc) and "." in parsed.netloc
    except Exception:
        return False


def extract_first_url(text: Any) -> Optional[str]:
    """Extracts the first valid http(s) URL from a string, stripped of tracking params, or None."""
    if not isinstance(text, str):
        return None
    m = _URL_RE.search(text)
    if not m:
        return None
    candidate = strip_tracking_params(m.group(0).rstrip(".,;:"))
    return candidate if is_valid_http_url(candidate) else None


_BANNED_LINK_LABELS = (
    "resource",
    "view paper",
    "view source paper",
    "course materials",
    "link",
)


def friendly_link_label(text: Optional[str], url: str, fallback_prefix: str = "") -> str:
    """Builds clean human-readable display text for a hyperlink without generic 'Resource (...)' placeholders."""
    cleaned = (text or "").strip()
    if cleaned:
        # Remove raw embedded URLs and trailing separator dashes/colons
        no_url = _URL_RE.sub("", cleaned)
        no_url = re.sub(r"\s*[—–\-:]+\s*(?:Online Edition|Course materials|OpenCourseWare verified syllabus|Link)?\s*$", "", no_url, flags=re.IGNORECASE)
        no_url = re.sub(r"^[\s—–\-:]+|[\s—–\-:]+$", "", no_url).strip()
        low_lbl = no_url.lower()
        is_banned = (
            low_lbl in ("", "--", "na", "n/a", "none", "null")
            or any(low_lbl == b or low_lbl.startswith(f"{b} (") for b in _BANNED_LINK_LABELS)
        )
        if no_url and not is_banned and not is_valid_http_url(no_url):
            return no_url
    try:
        parsed = urlparse(url)
        host = parsed.netloc.replace("www.", "").strip()
        if host:
            if "arxiv.org" in host.lower():
                return "arXiv preprint"
            pref = (fallback_prefix or "").strip()
            if pref and pref.lower() != "resource":
                return f"{pref} ({host})"
            return host
    except Exception:
        pass
    pref = (fallback_prefix or "").strip()
    if pref and pref.lower() != "resource":
        return pref
    return url or "--"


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
    url = strip_tracking_params(url)
    if not is_valid_http_url(url):
        if display_text:
            r = paragraph.add_run(display_text)
            if font_name:
                r.font.name = font_name
            if font_size:
                r.font.size = font_size
        return False

    label = (display_text or "").strip() or friendly_link_label(None, url)
    r_id = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)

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
    preserve_label: bool = False,
) -> bool:
    """Replaces cell content with a real clickable OOXML hyperlink when `url` is valid,
    preserving the cell's font style. Falls back cleanly to plain text when no valid URL exists.
    """
    fname, fsize = _extract_run_style(cell)
    clean_url = strip_tracking_params(url) if isinstance(url, str) else ""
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

    label = display_text if (preserve_label and str(display_text or "").strip()) else friendly_link_label(display_text, clean_url)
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
    val_str = "" if text is None else strip_xml_control_chars(text).strip()
    if not val_str and default:
        val_str = strip_xml_control_chars(default)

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


def append_table_column(table: Table, header_text: str, width_twips: int = 1200) -> None:
    """Cleanly appends a new trailing column to a Word table, preserving borders & styles."""
    tbl = table._tbl
    tbl_grid = tbl.find(qn("w:tblGrid"))
    if tbl_grid is not None:
        new_gc = OxmlElement("w:gridCol")
        new_gc.set(qn("w:w"), str(width_twips))
        tbl_grid.append(new_gc)
    for r_idx, tr in enumerate(tbl.findall(qn("w:tr"))):
        tcs = tr.findall(qn("w:tc"))
        if tcs:
            new_tc = copy.deepcopy(tcs[-1])
            # Strip gridSpan/vMerge from copied cell so it stays a clean single cell
            tcPr = new_tc.find(qn("w:tcPr"))
            if tcPr is not None:
                for tag in ("w:gridSpan", "w:vMerge"):
                    el = tcPr.find(qn(tag))
                    if el is not None:
                        tcPr.remove(el)
                tcW = tcPr.find(qn("w:tcW"))
                if tcW is not None:
                    tcW.set(qn("w:w"), str(width_twips))
            # Clear text runs
            for p in new_tc.findall(qn("w:p")):
                for r_el in p.findall(qn("w:r")):
                    for t_el in r_el.findall(qn("w:t")):
                        t_el.text = ""
            tr.append(new_tc)
    if len(table.rows) > 0:
        set_cell_text(table.rows[0].cells[-1], header_text)


_BLOOM_VERB_MAP = [
    ("Creating", ("create", "design", "develop", "formulate", "synthesize", "architect", "invent", "devise", "compose", "propose", "build")),
    ("Evaluating", ("evaluate", "assess", "validate", "critique", "judge", "justify", "appraise", "recommend", "verify", "defend", "prioritize", "select")),
    ("Analysing", ("analyze", "analyse", "differentiate", "examine", "deconstruct", "investigate", "inspect", "diagnose", "categorize", "distinguish", "compare", "contrast")),
    ("Applying", ("apply", "implement", "solve", "demonstrate", "execute", "calculate", "compute", "construct", "use", "employ", "perform", "generate", "prepare", "sketch", "model", "simulate", "train")),
    ("Understanding", ("explain", "describe", "summarize", "discuss", "classify", "illustrate", "interpret", "understand", "paraphrase", "outline", "recognize", "review")),
    ("Remembering", ("remember", "recall", "define", "list", "state", "identify", "name", "memorize", "label", "enumerate")),
]

_BLOOM_NORMALIZE = {
    "remember": "Remembering",
    "remembering": "Remembering",
    "understand": "Understanding",
    "understanding": "Understanding",
    "apply": "Applying",
    "applying": "Applying",
    "analyze": "Analysing",
    "analyse": "Analysing",
    "analyzing": "Analysing",
    "analysing": "Analysing",
    "evaluate": "Evaluating",
    "evaluating": "Evaluating",
    "create": "Creating",
    "creating": "Creating",
}


def classify_bloom_from_verb(statement: str, fallback: str = "") -> str:
    """Classifies Bloom's cognitive level (Remembering/Understanding/Applying/Analysing/Evaluating/Creating)
    strictly from the CO action verb(s) in `statement`, NOT from the CO number.
    """
    text = (statement or "").strip()
    if text:
        # Strip leading boilerplates like "Students will be able to " / "Learner will be able to "
        cleaned = re.sub(
            r"^(?:on\s+completion[^,:]*[,:]\s*)?(?:students?|learners?|the\s+learner)\s+(?:will\s+be\s+able\s+to|will|can)\s+",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip()
        words = [w.lower() for w in re.findall(r"[A-Za-z]+", cleaned)[:6]]
        # Prioritize opening action verb (first 2 words), then check first 6 words
        for window in (words[:2], words[:6]):
            for level, verbs in _BLOOM_VERB_MAP:
                for w in window:
                    if w in verbs or any(w.startswith(v) and len(w) <= len(v) + 3 for v in verbs if len(v) >= 5):
                        return level
    fb_low = (fallback or "").strip().lower()
    if fb_low in _BLOOM_NORMALIZE:
        return _BLOOM_NORMALIZE[fb_low]
    return "Applying"


def normalize_vertical_subvertical(raw_vertical: Any, course_code: str = "") -> str:
    """Returns a valid VIT Vertical/Sub-Vertical code (e.g. PC_PCC, PE_PEC, OE, VSEC).
    Never returns a degree/programme name like 'B.Tech in Computer Engineering'.
    """
    v = str(raw_vertical or "").strip()
    v_low = v.lower()
    is_programme_name = any(
        tok in v_low
        for tok in ("b.tech", "btech", "m.tech", "mtech", "bachelor", "master", "information technology", "computer engineering", "engineering", "program core", "programme core")
    )
    if v and not is_programme_name and v_low not in ("na", "none", "-"):
        return v
    code_up = (course_code or "").strip().upper()
    if code_up.startswith(("PC", "PCC")):
        return "PC_PCC"
    if code_up.startswith(("PE", "PEC")):
        return "PE_PEC"
    if code_up.startswith(("OE", "OEC")):
        return "OE"
    if code_up.startswith(("VSEC", "VSC", "SEC")):
        return "VSEC"
    if code_up.startswith(("AEC", "IKS", "VEC")):
        return code_up[:3]
    # Standard VIT Programme Core default when raw_vertical was 'Program Core' or programme name
    return "PC_PCC"


def format_course_code_name_list(items: Any, field_label: str, *, empty_default: str = "--") -> str:
    """Formats prerequisites / future courses strictly as 'CODE (Course Name)'.
    Returns `empty_default` (default '--') when missing.
    """
    formatted: List[str] = []

    def _fmt_one(raw: str) -> Optional[str]:
        s = (raw or "").strip()
        if not s or s.lower() in ("na", "none", "n/a", "-", "nil"):
            return None
        # Already "CODE (Course Name)"?
        m1 = re.match(r"^([A-Z]{2,6}\d{2,5}[A-Z]?)\s*\(([^)]+)\)$", s)
        if m1:
            return f"{m1.group(1)} ({m1.group(2).strip()})"
        # "Course Name (CODE)" -> invert to "CODE (Course Name)"!
        m2 = re.match(r"^(.+?)\s*\(([A-Z]{2,6}\d{2,5}[A-Z]?)\)$", s)
        if m2:
            return f"{m2.group(2)} ({m2.group(1).strip()})"
        # "CODE - Course Name" or "CODE: Course Name"
        m3 = re.match(r"^([A-Z]{2,6}\d{2,5}[A-Z]?)\s*[\-–—:]\s*(.+)$", s)
        if m3:
            return f"{m3.group(1)} ({m3.group(2).strip()})"
        return s

    if isinstance(items, list):
        for it in items:
            if isinstance(it, dict):
                code = str(it.get("course_code") or it.get("code") or "").strip()
                name = str(it.get("course_name") or it.get("name") or it.get("title") or "").strip()
                if code and name and code not in name:
                    formatted.append(f"{code} ({name})")
                elif name:
                    cand = _fmt_one(name)
                    if cand:
                        formatted.append(cand)
            elif isinstance(it, str):
                cand = _fmt_one(it)
                if cand:
                    formatted.append(cand)
    elif isinstance(items, str) and items.strip():
        # Split on comma/semicolon only outside parentheses
        parts = [p.strip() for p in re.split(r"[;,]\s*(?![^()]*\))", items) if p.strip()]
        for p in parts:
            cand = _fmt_one(p)
            if cand:
                formatted.append(cand)

    # Deduplicate preserving order
    seen: set = set()
    uniq: List[str] = []
    for x in formatted:
        if x.lower() not in seen:
            seen.add(x.lower())
            uniq.append(x)
    return ", ".join(uniq) if uniq else empty_default


def replace_in_paragraph(
    paragraph: Paragraph,
    placeholder: str,
    replacement: str,
    *,
    whole_token: bool = False,
) -> bool:
    """Replaces placeholder in paragraph while keeping styles AND preserving <w:hyperlink> elements."""
    pat = (
        re.compile(r"(?<![A-Za-z0-9])" + re.escape(placeholder) + r"(?![A-Za-z0-9])")
        if whole_token
        else None
    )

    def _sub(s: str) -> str:
        return pat.sub(replacement, s) if pat is not None else s.replace(placeholder, replacement)

    def _matches(s: str) -> bool:
        return bool(pat.search(s)) if pat is not None else (placeholder in s)

    has_hyperlink = any(child.tag.endswith("hyperlink") for child in paragraph._element)
    if has_hyperlink:
        replaced_any = False
        for t_el in paragraph._element.xpath(".//w:t"):
            if t_el.text and _matches(t_el.text):
                t_el.text = _sub(t_el.text)
                replaced_any = True
        return replaced_any

    if not _matches(paragraph.text):
        return False
    replaced_any = False
    for run in paragraph.runs:
        if _matches(run.text):
            run.text = _sub(run.text)
            replaced_any = True
    if _matches(paragraph.text):
        full_text = _sub(paragraph.text)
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
        ("IT41P", (course_code[:-1] + "P") if (course_code and course_code.endswith("T") and len(course_code) >= 4 and course_code[-2].isdigit()) else (f"{course_code}P" if course_code else "")),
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

    _TOKEN_BOUNDARY_OLDS = {
        "TWSMA", "IT41P", "IT41T", "PE-6", "PEIT33T&P", "INFT",
        "Semester VII", "Semester-VII", "Sem. VII", "Sem VII", "Sem-VII", "SEM VII",
        "E 105", "NKR", "33 Students",
    }

    def _scrub_paragraphs(paragraphs_iter) -> None:
        for p in paragraphs_iter:
            p_text = p.text
            if not p_text:
                continue
            for old, new in replacements:
                if old in p_text:
                    replace_in_paragraph(p, old, new, whole_token=(old in _TOKEN_BOUNDARY_OLDS))
                    p_text = p.text

    def _scrub_tables(tables_iter) -> None:
        seen_tcs: set[int] = set()
        for tbl in tables_iter:
            for row in tbl.rows:
                for cell in row.cells:
                    tc_id = id(cell._tc)
                    if tc_id in seen_tcs:
                        continue
                    seen_tcs.add(tc_id)
                    c_text = cell.text
                    if not c_text or not any(old in c_text for old, _ in replacements):
                        continue
                    _scrub_paragraphs(cell.paragraphs)

    # Paragraphs and Tables in body (deduplicating merged XML cells!)
    _scrub_paragraphs(doc.paragraphs)
    _scrub_tables(doc.tables)

    # Headers and Footers
    for section in doc.sections:
        headers = [section.header]
        if hasattr(section, "first_page_header") and section.first_page_header:
            headers.append(section.first_page_header)
        if hasattr(section, "even_page_header") and section.even_page_header:
            headers.append(section.even_page_header)
        for h in headers:
            _scrub_paragraphs(h.paragraphs)
            _scrub_tables(h.tables)

        footers = [section.footer]
        if hasattr(section, "first_page_footer") and section.first_page_footer:
            footers.append(section.first_page_footer)
        if hasattr(section, "even_page_footer") and section.even_page_footer:
            footers.append(section.even_page_footer)
        for f in footers:
            _scrub_paragraphs(f.paragraphs)
            _scrub_tables(f.tables)


def coerce_topics_list(topics_val: Any) -> List[str]:
    """Safely coerces module topics (list or comma/semicolon-delimited string) into a flat list of strings.
    Prevents iterating characters when a module stores 'topics' as a raw string.
    """
    if isinstance(topics_val, (list, tuple)):
        return [str(t).strip() for t in topics_val if str(t).strip()]
    if isinstance(topics_val, str) and topics_val.strip():
        return [t.strip() for t in re.split(r"[,;\n]+", topics_val) if t.strip()]
    return []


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
        topics_list = coerce_topics_list(item.get("topics"))

        content_val = item.get("content") or ""
        if not content_val and topics_list:
            content_val = ", ".join(topics_list)
        elif not content_val:
            content_val = "NA"

        self_learning = str(
            item.get("self_learning_topics") or item.get("self_learning") or ""
        ).strip()

        canonical.append({
            "module_no": m_num,
            "title": clean_title,
            "raw_title": raw_title,
            "hours": hrs,
            "topics": topics_list,
            "content": content_val,
            "self_learning_topics": self_learning,
        })

    # If course explicitly declares theory contact hours/credits (e.g. 2 credits -> 30 hrs = 2*15),
    # align module hours ONLY when raw hours don't already sum to target_hours and credits were explicitly set.
    course_meta = context.get("course", {}) if isinstance(context, dict) else {}
    raw_theory_hrs_wk = course_meta.get("theory_hours_per_week") or course_meta.get("theory_contact_hours")
    raw_credits = course_meta.get("theory_credits") or course_meta.get("credits")
    target_total_hrs = None
    if raw_theory_hrs_wk is not None:
        try:
            tw = int(float(str(raw_theory_hrs_wk).strip()))
            if 1 <= tw <= 6:
                target_total_hrs = tw * 15
        except Exception:
            pass
    elif raw_credits is not None:
        try:
            cr = int(float(str(raw_credits).strip()))
            # For 2-credit or 3-credit theory courses, theory contact hours * 15 = credits * 15
            if cr in (1, 2, 3):
                target_total_hrs = cr * 15
        except Exception:
            pass

    if canonical and target_total_hrs:
        cur_sum = sum(m["hours"] for m in canonical)
        if cur_sum > 0 and cur_sum != target_total_hrs:
            scaled_hrs: List[int] = []
            acc = 0
            for idx_m, m in enumerate(canonical):
                if idx_m == len(canonical) - 1:
                    h_new = max(1, target_total_hrs - acc)
                else:
                    h_new = max(1, int(round((m["hours"] / cur_sum) * target_total_hrs)))
                    acc += h_new
                scaled_hrs.append(h_new)
            # Final exactness guard
            diff = target_total_hrs - sum(scaled_hrs)
            if diff != 0 and scaled_hrs:
                scaled_hrs[-1] = max(1, scaled_hrs[-1] + diff)
            for m, h_new in zip(canonical, scaled_hrs):
                m["hours"] = h_new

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

    s = re.sub(r"\(cid:\d+\)\s*", "", str(item or "").replace("\u2011", "-")).strip()
    s = re.sub(r"^[•\-\*]\s+", "", s).strip()
    if not s or s.lower() == "na":
        return {"title": "NA", "authors": "NA", "publisher": "NA", "edition": "NA", "year": "NA"}

    authors, title, publisher, edition, year = "NA", "NA", "NA", "NA", "NA"

    # Handle VIT standard quoted-title citations first:
    # e.g. 'Hearn & Baker, “Computer Graphics C version”, 2nd Edition, Pearson Publication'
    # e.g. 'F. S. Hill, “Computer Graphics using OpenGL”, Third edition, Pearson Publications.'
    qm = re.search(r'[“"]([^”"]{3,})[”"]', s)
    if qm:
        before_q = s[:qm.start()].strip().rstrip(",;:-")
        quoted_title = qm.group(1).strip().rstrip(",.")
        after_q = s[qm.end():].strip().lstrip(",;:-").rstrip(".")
        if before_q:
            authors = before_q
        if quoted_title:
            title = quoted_title
        rem_after = after_q
        ym = re.search(r"[\s,]+(19\d\d|20\d\d)$", rem_after)
        if ym:
            year = ym.group(1)
            rem_after = rem_after[:ym.start()].strip().rstrip(",")
        em = re.search(
            r"(?:^|[\s,]+)((?:\d+(?:st|nd|rd|th)?|first|second|third|fourth|fifth|sixth|seventh|eighth)\s+ed(?:\.|ition)?)",
            rem_after,
            re.I,
        )
        if em:
            edition = em.group(1).strip()
            rem_after = (rem_after[:em.start()] + " " + rem_after[em.end():]).strip()
            rem_after = re.sub(r"^[\s,]+|[\s,]+$", "", re.sub(r",\s*,", ",", rem_after))
        if rem_after:
            publisher = rem_after.strip().rstrip(".")
        return {
            "title": title if title else "NA",
            "authors": authors if authors else "NA",
            "publisher": publisher if publisher else "NA",
            "edition": edition if edition else "NA",
            "year": year if year else "NA",
        }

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

    # Edition (e.g. 2nd Ed., 3rd Edition, Third edition)
    em = re.search(
        r"[\s,]+((?:\d+(?:st|nd|rd|th)?|first|second|third|fourth|fifth|sixth)\s+ed(?:\.|ition)?)",
        rem,
        re.I,
    )
    if em:
        edition = em.group(1).strip()
        rem = rem[:em.start()] + rem[em.end():]
        rem = re.sub(r",\s*,", ",", rem).strip().rstrip(",")

    if "," in rem:
        sub_parts = [p.strip() for p in rem.split(",") if p.strip()]
        if authors == "NA" and len(sub_parts) == 3:
            # Standard comma bibliography: "Author, Book Title, Publisher"
            authors = sub_parts[0]
            title = sub_parts[1]
            publisher = sub_parts[2]
        elif len(sub_parts) >= 2:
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
    """Detects whether an entry corresponds to an uploaded raw test/notes PDF OR
    an interview-question page (e.g. GeeksforGeeks interview questions) rather than
    a legitimate textbook, reference book, or academic online reference.
    """
    s = str(entry or "").lower()
    if draft_files:
        for df in draft_files:
            if df and str(df).lower() in s:
                return True
    bad_tokens = (
        "notes.pdf", "syllabus.pdf", "sample.pdf", "scanned_sample",
        "interview questions", "interview-questions", "interview_questions",
        "geeksforgeeks.org/machine-learning/machine-learning-interview",
        "top-50-interview", "top-interview-questions",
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
        if clean_t:
            # Collapse accidentally duplicated leading prefix e.g. PEPEPEIT41T -> PEIT41T
            clean_t = re.sub(r"^([A-Z]{2,4})\1+([A-Z]*\d+[A-Z]*)$", r"\1\2", clean_t)
        if clean_t and clean_t.upper() not in seen:
            seen.add(clean_t.upper())
            cleaned.append(clean_t)
    if not cleaned:
        return "NA"
    base_codes = [c for c in cleaned if not re.search(r"P+$", c, re.I)]
    if base_codes:
        return base_codes[0]
    return cleaned[0]


def format_course_name_with_code(course_name: Any, course_code: Any) -> str:
    """Idempotently formats '<Course Name> (<code>)' without ever repeating prefixes or parenthesized codes."""
    name = str(course_name or "").strip()
    code = deduplicate_course_code(course_code)
    if not code or code == "NA":
        return name or "NA"
    # Strip trailing '(CODE)' or duplicated code suffixes already inside course_name
    escaped_code = re.escape(code)
    name = re.sub(rf"\s*\((?:[A-Z]{{2,4}})*{escaped_code}\)\s*$", "", name, flags=re.I).strip()
    name = re.sub(rf"\s*\([A-Z]{{2,6}}\d{{2,5}}[A-Z]?\)\s*$", "", name).strip()
    return f"{name} ({code})" if name else code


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
                    if is_uploaded_notes_or_test_file(it):
                        continue
                    if any(k in it.lower() for k in ("http://", "https://", "www.", "geeksforgeeks")):
                        extracted_online.append(it)
                    else:
                        extracted_ref.append(it)
        except Exception:
            pass

    if not extracted_tb:
        raw_tb = context.get("textbooks") or (context.get("parsed_syllabus") or {}).get("textbooks") or []
        raw_ref = context.get("reference_books") or context.get("references") or (context.get("parsed_syllabus") or {}).get("references") or []
        # If raw_ref came from plain strings while context.get("reference_books") has verified dicts, prefer dicts
        vb_refs = [x for x in (context.get("reference_books") or []) if isinstance(x, dict) and x.get("url")]
        if vb_refs and raw_ref and not any(isinstance(x, dict) and x.get("url") for x in raw_ref):
            raw_ref = context.get("reference_books") or raw_ref
        for b in raw_tb:
            if isinstance(b, dict):
                b_title = str(b.get("title") or "").strip()
                b_url = strip_tracking_params(b.get("url") or "")
                if not b_title or is_uploaded_notes_or_test_file(f"{b_title} {b_url}"):
                    continue
                if b_url and is_valid_http_url(b_url) and not b.get("authors") and not b.get("author"):
                    extracted_online.append(f"{b_title}: {b_url}")
                else:
                    clean_b = dict(b)
                    if b_url:
                        clean_b["url"] = b_url
                    extracted_tb.append(clean_b)
            else:
                b_str = str(b).strip()
                if b_str and not is_uploaded_notes_or_test_file(b_str):
                    if any(k in b_str.lower() for k in ("http://", "https://", "www.")) and parse_textbook_citation(b_str).get("authors") in ("", "NA", None):
                        extracted_online.append(b_str)
                    else:
                        extracted_tb.append(b_str)

        for r in raw_ref:
            if isinstance(r, dict):
                r_title = str(r.get("title") or "").strip()
                r_url = strip_tracking_params(r.get("url") or "")
                if is_uploaded_notes_or_test_file(f"{r_title} {r_url}"):
                    continue
                if r_url and is_valid_http_url(r_url) and not r.get("authors") and not r.get("author"):
                    extracted_online.append(f"{r_title}: {r_url}" if r_title else r_url)
                elif r_title:
                    clean_r = dict(r)
                    if r_url:
                        clean_r["url"] = r_url
                    extracted_ref.append(clean_r)
            else:
                r_str = str(r).strip()
                if not r_str or is_uploaded_notes_or_test_file(r_str):
                    continue
                if any(k in r_str.lower() for k in ("http://", "https://", "www.")):
                    extracted_online.append(r_str)
                else:
                    extracted_ref.append(r_str)

    # Also keep explicit verified reference_books / ebooks when context["references"] wasn't merged
    if not extracted_ref:
        for r in (context.get("reference_books") or []):
            if isinstance(r, dict) and str(r.get("title") or "").strip():
                clean_r = dict(r)
                if clean_r.get("url"):
                    clean_r["url"] = strip_tracking_params(clean_r["url"])
                extracted_ref.append(clean_r)
            elif isinstance(r, str) and r.strip() and not is_uploaded_notes_or_test_file(r):
                extracted_ref.append(r.strip())

    # Filter out any interview-question pages from online references as well
    extracted_online = [x for x in extracted_online if not is_uploaded_notes_or_test_file(x)]

    return {
        "textbooks": extracted_tb,
        "reference_books": extracted_ref,
        "online_references": extracted_online,
    }


def format_book_citation(book: Any) -> Tuple[str, str, Optional[str]]:
    """Returns (title, formatted_citation, clean_url) for a dict or string book entry."""
    if isinstance(book, dict):
        title = re.sub(r"\s*\(suggested\)\s*$", "", str(book.get("title") or "").strip(), flags=re.IGNORECASE)
        authors = str(book.get("authors") or book.get("author") or "").strip()
        edition = str(book.get("edition") or "").strip()
        publisher = str(book.get("publisher") or "").strip()
        year = str(book.get("year") or "").strip()
        url = strip_tracking_params(book.get("url") or "")
        parts = [p for p in [authors, title, edition, publisher, year] if p and p.upper() != "NA" and p != "--"]
        citation = ", ".join(parts) if parts else title
        return title, citation, (url if is_valid_http_url(url) else None)
    raw = re.sub(r"^[•\-\*\s\d\.]+", "", str(book or "")).strip()
    url = extract_first_url(raw)
    parsed = parse_textbook_citation(raw)
    title = re.sub(r"\s*\(suggested\)\s*$", "", str(parsed.get("title") or raw).strip(), flags=re.IGNORECASE)
    return title, raw, url


def get_verified_online_references(context: Dict[str, Any], target_count: int = 3) -> List[Dict[str, str]]:
    """Collects up to `target_count` clean academic online references with valid http(s) URLs.
    Strictly excludes interview-question pages (e.g. GeeksforGeeks interview questions)
    and never fabricates URLs.
    """
    candidates: List[Dict[str, str]] = []
    seen_urls: set = set()

    def _add(title: str, url: str) -> None:
        u = (url or "").strip()
        if not is_valid_http_url(u):
            return
        if is_uploaded_notes_or_test_file(f"{title} {u}"):
            return
        u_key = u.lower().rstrip("/")
        if u_key in seen_urls:
            return
        seen_urls.add(u_key)
        candidates.append({
            "title": friendly_link_label(title, u, fallback_prefix="Online Course Resource"),
            "url": u,
        })

    # 1. Syllabus / canonical non-interview online references with valid URLs
    books = get_canonical_course_books(context)
    for item in books.get("online_references") or []:
        u = extract_first_url(str(item))
        if u:
            _add(str(item), u)

    # 2. Verified MOOCs / web_links / top_university_courses from external verifier (exclude book/ebook suggestions)
    for key in ("mooc_courses", "web_links", "top_university_courses"):
        for item in context.get(key) or []:
            if isinstance(item, dict):
                # Prefer explicitly HTTP-verified links when status metadata exists
                if item.get("verified") is False and item.get("http_status") not in (200, 301, 302):
                    continue
                u = str(item.get("url") or item.get("link") or item.get("course_url") or "").strip()
                t = str(item.get("title") or item.get("name") or item.get("course_name") or item.get("platform") or "").strip()
                t = re.sub(r"\s*\(suggested\)\s*$", "", t, flags=re.IGNORECASE).strip()
                if u:
                    _add(t, u)
            elif isinstance(item, str):
                u = extract_first_url(item)
                if u:
                    _add(item, u)

    return candidates[:target_count]


def _parse_iso_or_date(raw_date: Any) -> Optional[Any]:
    """Parses a date string (YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY) into datetime.date or returns None."""
    from datetime import datetime
    s = str(raw_date or "").strip()
    if not s or s.lower() in ("na", "none", "as per academic calendar", "-"):
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            continue
    return None


def _week_date_label(start_date: Optional[Any], week_num: int) -> str:
    """Formats a weekly schedule label using real calendar date when semester start date is known,
    else 'Week <n>'."""
    from datetime import timedelta
    if start_date is not None:
        d = start_date + timedelta(days=max(0, week_num - 1) * 7)
        return f"Week {week_num} ({d.strftime('%d %b %Y')})"
    return f"Week {week_num}"


def _resolve_mse_weeks(context: Dict[str, Any]) -> Tuple[int, int]:
    """Resolves MSE-1 and MSE-2 week numbers consistently across Section 5 (Lesson Plan) and Section 8."""
    schedule = context.get("assessment_schedule") or {}
    if not isinstance(schedule, dict):
        schedule = {}
    m1_w, m2_w = 6, 11
    for key, default_val in (("mse1_week", 6), ("mse2_week", 11)):
        raw = str(schedule.get(key) or "").strip()
        m = re.search(r"(\d+)", raw)
        if m:
            w_val = int(m.group(1))
            if 1 <= w_val <= 15:
                if key == "mse1_week":
                    m1_w = w_val
                else:
                    m2_w = w_val
    return m1_w, m2_w


def _format_theory_lec_range(week_idx_1based: int, theory_hrs_wk: int) -> str:
    """Formats lecture range + theory hours for a weekly Consolidated Lesson Plan row."""
    hrs = max(1, int(theory_hrs_wk or 1))
    start_l = ((week_idx_1based - 1) * hrs) + 1
    end_l = week_idx_1based * hrs
    if hrs == 1:
        return f"{start_l} (1 hr)"
    return f"{start_l}-{end_l} ({hrs} hrs)"


def _is_non_theory_lesson_row(item: Dict[str, Any]) -> bool:
    """Returns True if a lesson plan row represents a lab session or practical experiment."""
    if item.get("is_lab"):
        return True
    lec_low = str(item.get("lec") or "").strip().lower()
    topic_low = str(item.get("topic") or "").strip().lower()
    read_low = str(item.get("reading") or "").strip().lower()
    if re.match(r"^(?:lab|practical|experiment)\b", lec_low):
        return True
    if re.match(r"^(?:lab|practical)\s*(?:\d+|session|manual)\s*:", topic_low):
        return True
    if read_low == "lab manual" or read_low.startswith("lab manual /"):
        return True
    return False


def generate_consolidated_lesson_plan_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates a theory-only Consolidated Lesson Plan (Section 5, Table 69) grounded in actual modules
    and actual Programme Structure theory hours (never includes laboratory sessions, practical experiments, or lab hours):
    - Theory lectures distributed across 15 weeks weighted by module hours (total = theory_hrs_wk * 15).
    - Inserts MSE-1 and MSE-2 rows in the exact Section 8 weeks (with NO module/CO/Bloom/LMS/Ref in MSE rows).
    - Uses 'T1 Ch <x>' ONLY when chapter numbers explicitly exist in uploaded syllabus, else 'T1' (no invented page numbers).
    - LMS column defaults to '--' unless an explicit LMS lecture number is supplied.
    """
    scheme = resolve_course_assessment_scheme(context)
    course = context.get("course") or {}
    sf_course = (context.get("confirmed_structure_facts") or {}).get("course") or {}

    raw_struct_th = sf_course.get("theory_hours")
    if raw_struct_th is None:
        raw_struct_th = (
            course.get("theory_hours_per_week")
            if course.get("theory_hours_per_week") is not None
            else (
                course.get("theory_hours")
                if course.get("theory_hours") is not None
                else course.get("theory_credits")
            )
        )
    if not scheme.get("has_theory"):
        return []
    if raw_struct_th is not None:
        try:
            if float(str(raw_struct_th).strip()) <= 0:
                return []
        except Exception:
            pass

    weekly_plan = context.get("weekly_plan")
    if isinstance(weekly_plan, dict) and weekly_plan.get("weekly_lectures"):
        out_rows: List[Dict[str, Any]] = []
        mse1_wk, mse2_wk = _resolve_mse_weeks(context)
        try:
            wp_hrs = int(round(float(weekly_plan.get("theory_hours_per_week") or raw_struct_th or 2)))
        except Exception:
            wp_hrs = 2
        wp_hrs = max(1, wp_hrs)
        lec_rows_only = [w for w in weekly_plan["weekly_lectures"] if isinstance(w, dict) and not _is_non_theory_lesson_row(w)]
        for wk_idx, wk_row in enumerate(lec_rows_only, start=1):
            row_copy = dict(wk_row)
            row_copy["is_lab"] = False
            wk_str = str(row_copy.get("week") or wk_idx)
            try:
                wk_int = int(wk_str)
            except Exception:
                wk_int = wk_idx
            row_hrs = int(row_copy.get("hours") or wp_hrs)
            row_copy["hours"] = row_hrs
            row_copy["lec"] = _format_theory_lec_range(wk_int, row_hrs)
            if str(row_copy.get("reading") or "").strip().lower().startswith("lab manual"):
                row_copy["reading"] = "T1"
            out_rows.append(row_copy)
            if wk_str == str(mse1_wk):
                out_rows.append({"week": wk_str, "lec": "MSE-1", "mod": "", "topic": "Mid-Semester Examination 1 (MSE-1)", "co": "", "bloom": "", "lms": "", "reading": "", "is_mse": True, "is_lab": False})
            elif wk_str == str(mse2_wk):
                out_rows.append({"week": wk_str, "lec": "MSE-2", "mod": "", "topic": "Mid-Semester Examination 2 (MSE-2)", "co": "", "bloom": "", "lms": "", "reading": "", "is_mse": True, "is_lab": False})
        return out_rows

    can_mods = get_canonical_modules(context)
    cos = context.get("course_outcomes") or []
    derived = get_shared_mapping_data(context) or {}
    co_to_mods = derived.get("co_to_modules") or {}
    co_mod_map = derived.get("co_module_map") or {}
    mse1_week, mse2_week = _resolve_mse_weeks(context)

    # Build module_no -> CO & verb-based Bloom lookup
    mod_to_co: Dict[int, str] = {}
    co_bloom_by_id: Dict[str, str] = {}
    for idx, co in enumerate(cos):
        if isinstance(co, dict):
            cid = str(co.get("co_id") or co.get("code") or f"CO{idx + 1}").strip().upper()
            stmt = str(co.get("statement") or co.get("text") or "").strip()
            fb = str(co.get("blooms_level") or co.get("bloom_level") or "").strip()
            co_bloom_by_id[cid] = classify_bloom_from_verb(stmt, fb)
    for cid, m_nums in co_mod_map.items():
        for mn in m_nums:
            mod_to_co.setdefault(int(mn), cid)
    for cid, m_str in co_to_mods.items():
        for m_match in re.findall(r"\d+", str(m_str)):
            mod_to_co.setdefault(int(m_match), cid)

    if not can_mods:
        raw_lp = context.get("lesson_plan") or []
        plan: List[Dict[str, Any]] = []
        for idx, item in enumerate(raw_lp):
            if isinstance(item, dict) and not _is_non_theory_lesson_row(item):
                co_tags = item.get("co_tags")
                co_str = ", ".join(co_tags) if isinstance(co_tags, list) and co_tags else str(item.get("co") or f"CO{min((idx // 3) + 1, max(1, len(cos)))}")
                plan.append({
                    "week": str(item.get("week") or ((idx // 3) + 1)),
                    "lec": str(item.get("lec") or (idx + 1)),
                    "mod": str(item.get("mod") or f"M{(idx // 3) + 1}"),
                    "topic": str(item.get("topic") or "--"),
                    "co": co_str,
                    "bloom": str(item.get("bloom") or "Applying"),
                    "lms": str(item.get("lms_lecture") or "--"),
                    "reading": "T1",
                    "is_mse": False,
                    "is_lab": False,
                })
        return plan

    total_hours = sum(max(1, int(m.get("hours") or 6)) for m in can_mods)
    fb_cr = course.get("credits")
    raw_tw = raw_struct_th if raw_struct_th is not None else fb_cr
    try:
        theory_hrs_wk = max(1, int(round(float(str(raw_tw).strip())))) if raw_tw is not None else max(1, round(total_hours / 15))
    except Exception:
        theory_hrs_wk = max(1, round(total_hours / 15))

    # Expand ordered theory module topics proportionally across 15 weeks by module theory hours
    from app.services.aap_deterministic_hydrator import allocate_sequential_weekly_module_chunks

    total_weeks = 15
    allocated_weeks = allocate_sequential_weekly_module_chunks(can_mods, total_weeks=total_weeks)
    mod_meta: Dict[int, Dict[str, str]] = {}
    for m_idx, m in enumerate(can_mods):
        m_num = int(m.get("module_no") or m.get("module_number") or (m_idx + 1))
        co_mapped = mod_to_co.get(m_num) or f"CO{min(m_num, max(1, len(cos) or 6))}"
        bloom_lvl = co_bloom_by_id.get(co_mapped, "Applying")
        ch_num = str(m.get("chapter") or m.get("textbook_chapter") or "").strip()
        ref_str = f"T1 Ch {ch_num}" if (ch_num and re.search(r"\d+", ch_num)) else "T1"
        mod_meta[m_num] = {"co": co_mapped, "bloom": bloom_lvl, "reading": ref_str}

    # Theory lectures only — practical/lab sessions are NEVER included in Table 5
    plan_rows: List[Dict[str, Any]] = []
    for slot in allocated_weeks:
        w = int(slot["week"])
        m_num = int(slot["module_no"])
        mm = mod_meta.get(m_num, {"co": "CO1", "bloom": "Applying", "reading": "T1"})
        plan_rows.append({
            "week": str(w),
            "lec": _format_theory_lec_range(w, theory_hrs_wk),
            "hours": theory_hrs_wk,
            "mod": f"M{m_num}",
            "topic": slot["topic"],
            "co": mm["co"],
            "bloom": mm["bloom"],
            "lms": "--",
            "reading": mm["reading"],
            "is_mse": False,
            "is_lab": False,
        })

        # Add MSE row in Section 8 weeks — NO module/CO/Bloom/LMS/Reference in MSE rows!
        if w == mse1_week and scheme.get("has_theory"):
            plan_rows.append({
                "week": str(w),
                "lec": "MSE-1",
                "mod": "",
                "topic": f"Mid-Semester Examination 1 (MSE-1) — Scheduled in Week {mse1_week}",
                "co": "",
                "bloom": "",
                "lms": "",
                "reading": "",
                "is_mse": True,
                "is_lab": False,
            })
        elif w == mse2_week and scheme.get("has_theory"):
            plan_rows.append({
                "week": str(w),
                "lec": "MSE-2",
                "mod": "",
                "topic": f"Mid-Semester Examination 2 (MSE-2) — Scheduled in Week {mse2_week}",
                "co": "",
                "bloom": "",
                "lms": "",
                "reading": "",
                "is_mse": True,
                "is_lab": False,
            })

    return plan_rows


def _build_real_assessment_criterion(lo_statement: str) -> str:
    """Converts an LO statement into an observable assessment criterion in VIT reference style:
    '<Action verb> <topic/concept> correctly in a given problem/scenario' (never a verbatim
    'The Learner can <lo>' paraphrase and zero mapping-rule text).
    """
    clean = re.sub(r"\s*\((?:PI|CO|PSO)[^)]*\)", "", lo_statement or "", flags=re.IGNORECASE).strip()
    clean = re.sub(r"^LO\s*[\d\.]+[\s:\-\–]+", "", clean, flags=re.IGNORECASE).strip()
    clean = re.sub(r"\s+to\s+solve\s+domain-specific\s+engineering\s+problems\.?$", "", clean, flags=re.IGNORECASE).strip()
    clean = clean.rstrip(".")
    if not clean:
        return "Demonstrate and apply the module concepts correctly in a given problem."

    words = clean.split()
    first = words[0].lower()
    rest = " ".join(words[1:]).strip() if len(words) > 1 else clean

    # Map LO verb to observable assessment task phrasing (distinct from bare LO paraphrase)
    verb_action = {
        "explain": f"Explain and illustrate {rest} with clear examples in a given scenario.",
        "describe": f"Describe and contrast key aspects of {rest} accurately in a given problem.",
        "distinguish": f"Distinguish between {rest} and justify the right choice for a given scenario.",
        "illustrate": f"Illustrate {rest} using step-by-step worked examples for a given problem.",
        "summarize": f"Summarize and interpret {rest} accurately for a given engineering task.",
        "discuss": f"Discuss trade-offs and applicability of {rest} in a given engineering scenario.",
        "apply": f"Apply {rest} step-by-step and compute accurate results in a given problem.",
        "implement": f"Implement and test {rest} correctly on a given problem input.",
        "construct": f"Construct and verify {rest} accurately for a given specification.",
        "solve": f"Solve numerical and practical problems involving {rest} correctly.",
        "demonstrate": f"Demonstrate correct execution of {rest} on a given problem.",
        "analyze": f"Analyze {rest} and interpret performance metrics accurately in a given case study.",
        "analyse": f"Analyse {rest} and interpret performance metrics accurately in a given case study.",
        "compare": f"Compare {rest} on efficiency, accuracy, and constraints in a given problem.",
        "differentiate": f"Differentiate between {rest} and identify suitable use cases in a given problem.",
        "deconstruct": f"Deconstruct {rest} into core components and trace behavior on a given problem.",
        "examine": f"Examine {rest} critically to diagnose issues in a given problem.",
        "evaluate": f"Evaluate {rest} quantitatively and justify selection criteria for a given problem.",
        "assess": f"Assess strengths and limitations of {rest} accurately in a given problem.",
        "validate": f"Validate outputs and assumptions of {rest} correctly in a given experiment.",
        "critique": f"Critique {rest} and recommend justified improvements for a given problem.",
        "design": f"Design and verify a complete solution using {rest} for a given problem specification.",
        "formulate": f"Formulate mathematical or algorithmic models for {rest} correctly in a given problem.",
        "develop": f"Develop and evaluate a working solution applying {rest} to a given problem.",
        "synthesize": f"Synthesize {rest} into an integrated solution for a given engineering problem.",
    }
    if first in verb_action:
        return verb_action[first]
    return f"Apply and verify {clean[0].lower() + clean[1:] if len(clean) > 1 else clean} correctly in a given problem."


def generate_annexure_lo_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates the shared Annexure table data used IDENTICALLY in BOTH Detailed Syllabus (Table 8)
    and AAP (Table 88), following R24NEP_PCIT03T Table 7:
    - ONE ROW PER MODULE.
    - Col 1 (`lo`): all LOs of that module, one per line ('LOx.y <statement>').
    - Col 2 (`criteria`): bulleted observable assessment criteria per LO ('• <verb> ... correctly in a given problem.').
    - Col 3 (`evaluated_in`): ISA/MSE/ESE/LAB per module based on course scheme & exam plan.
    Zero mapping-rule text ever appears in Assessment Criteria.
    """
    approved_annex = context.get("approved_annexure")
    if isinstance(approved_annex, list) and approved_annex:
        return [
            {
                "module_no": item.get("module_no", idx + 1),
                "lo": str(item.get("lo") or ""),
                "criteria": str(item.get("criteria") or ""),
                "evaluated_in": str(item.get("evaluated_in") or "ISA/MSE/ESE"),
            }
            for idx, item in enumerate(approved_annex)
            if isinstance(item, dict)
        ]

    derived = get_shared_mapping_data(context)
    scheme = resolve_course_assessment_scheme(context)
    modules = get_canonical_modules(context)
    has_lab = bool(scheme.get("has_practical"))
    n_mods = len(modules) or 6
    mse_cutoff = 4 if n_mods >= 6 else max(2, n_mods)

    module_los = (derived.get("module_los") or {}) if derived else {}
    rows: List[Dict[str, Any]] = []

    if modules and module_los:
        for idx, mod in enumerate(modules):
            m_num = int(mod.get("module_no") or mod.get("module_number") or (idx + 1))
            m_los = module_los.get(m_num) or module_los.get(str(m_num)) or []
            if not m_los:
                continue
            lo_lines: List[str] = []
            crit_lines: List[str] = []
            for entry in m_los:
                lid = str(entry.get("lo_id") or "").replace("LO ", "").strip()
                stmt = str(entry.get("statement") or "").strip()
                lo_lines.append(f"LO{lid} {stmt}")
                crit_lines.append(f"• {_build_real_assessment_criterion(stmt)}")

            parts = ["ISA"]
            if scheme.get("has_theory"):
                if m_num <= mse_cutoff:
                    parts.append("MSE")
                parts.append("ESE")
            if has_lab:
                parts.append("LAB")
            rows.append({
                "module_no": m_num,
                "lo": "\n".join(lo_lines),
                "criteria": "\n".join(crit_lines),
                "evaluated_in": "/".join(parts),
            })
        if rows:
            return rows

    # Fallback when modules absent but derived annexure_criteria exists
    raw_los = (derived.get("annexure_criteria") if derived else None) or context.get("annexure") or []
    for idx, item in enumerate(raw_los):
        if isinstance(item, dict):
            lo_txt = str(item.get("lo") or f"LO {idx+1}").strip()
            c_txt = _build_real_assessment_criterion(lo_txt)
            e_txt = "ISA/MSE/ESE/LAB" if has_lab else "ISA/MSE/ESE"
            rows.append({"module_no": idx + 1, "lo": lo_txt, "criteria": f"• {c_txt}", "evaluated_in": e_txt})
    return rows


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

    confirmed_sf = context.get("confirmed_structure_facts") if isinstance(context, dict) else None
    if isinstance(confirmed_sf, dict) and confirmed_sf.get("confirmed"):
        sf_course = confirmed_sf.get("course") or {}
        sf_lab = confirmed_sf.get("paired_lab_course")
        sf_assess = confirmed_sf.get("assessment") or {}
        th_a = sf_assess.get("theory") or {}
        pr_a = sf_assess.get("practical") or {}
        has_th = bool((sf_course.get("theory_hours") or 0) > 0 or th_a)
        has_pr = bool(sf_lab or (sf_course.get("practical_hours") or 0) > 0 or pr_a)
        t_isa = th_a.get("isa") if has_th else None
        t_mse = th_a.get("mse") if has_th else None
        t_ese = th_a.get("ese") if has_th else None
        t_tot = th_a.get("total") if has_th else None
        p_isa = pr_a.get("isa") if has_pr else None
        p_ese = pr_a.get("ese") if has_pr else None
        p_tot = pr_a.get("total") if has_pr else None
        return {
            "course_type": "theory_and_practical" if (has_th and has_pr) else ("practical" if has_pr else "theory"),
            "has_theory": has_th,
            "has_practical": has_pr,
            "is_practical_only": has_pr and not has_th,
            "uses_vit_reference_75": bool(has_th and t_isa == 15 and t_mse == 20 and t_ese == 40 and t_tot == 75),
            "theory_isa_marks": t_isa,
            "mse1_marks": t_mse,
            "mse2_marks": t_mse,
            "mse_effective_marks": t_mse,
            "ese_marks": t_ese,
            "theory_total_marks": t_tot,
            "practical_isa_marks": p_isa,
            "practical_oral_marks": p_ese,
            "practical_total_marks": p_tot,
            "total_marks": (t_tot or 0) + (p_tot or 0) if (t_tot or p_tot) else None,
            "scheme_total_marks": t_tot if has_th else p_tot,
            "scheme_components": [],
        }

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
        # Integrated theory+lab scheme: keep Theory ISA separate from Practical ISA so no marks are double-counted
        combined_isa = eff_isa
        eff_total = eff_isa + eff_mse + eff_ese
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
        if scheme["uses_vit_reference_75"]:
            theory_components = list(THEORY_ISA_COMPONENTS)
            theory_total = str(THEORY_ISA_TOTAL)
            theory_header = f"Theory (ISA = {THEORY_ISA_TOTAL}M)"
        else:
            # Build Theory ISA breakdown directly from marking scheme components summing EXACTLY to theory_isa_marks
            t_isa_target = int(scheme.get("theory_isa_marks") or THEORY_ISA_TOTAL)
            scheme_isa_rows: List[Tuple[str, Any]] = []
            for comp in scheme.get("scheme_components") or []:
                if not isinstance(comp, dict):
                    continue
                cn = str(comp.get("name") or comp.get("component") or "").strip()
                cn_low = cn.lower()
                if any(k in cn_low for k in ("end-semester", "end semester", "ese", "mid-semester", "mid semester", "mse", "practical", "lab", "oral", "viva")):
                    continue
                w_raw = comp.get("weight") if comp.get("weight") is not None else comp.get("marks")
                try:
                    w_int = int(round(float(w_raw)))
                except Exception:
                    continue
                if w_int > 0:
                    scheme_isa_rows.append((cn, w_int))
            if scheme_isa_rows and sum(w for _, w in scheme_isa_rows) == t_isa_target:
                theory_components = scheme_isa_rows
            else:
                # Scale standard VIT components proportionally to sum strictly to t_isa_target
                theory_components = list(THEORY_ISA_COMPONENTS)
                if t_isa_target != THEORY_ISA_TOTAL:
                    scaled: List[Tuple[str, int]] = []
                    acc = 0
                    for idx_c, (lbl, m_v) in enumerate(THEORY_ISA_COMPONENTS):
                        if idx_c == len(THEORY_ISA_COMPONENTS) - 1:
                            val = max(0, t_isa_target - acc)
                        else:
                            val = max(1, round((m_v / THEORY_ISA_TOTAL) * t_isa_target))
                            acc += val
                        scaled.append((lbl, val))
                    theory_components = scaled
            theory_total = str(t_isa_target)
            theory_header = f"Theory (ISA = {t_isa_target}M)"
    else:
        theory_components = [(name, "-") for name, _ in THEORY_ISA_COMPONENTS]
        theory_total = "NA"
        theory_header = "Theory (ISA = NA — Practical Course)"

    if has_practical:
        p_isa_target = int(scheme.get("practical_isa_marks") or PRACTICAL_ISA_TOTAL)
        prac_lab_count = PRACTICAL_ISA_LAB_COUNT
        if p_isa_target == PRACTICAL_ISA_TOTAL:
            prac_cp = str(PRACTICAL_ISA_CLASS_PARTICIPATION)
            prac_lab_mark = str(PRACTICAL_ISA_MARK_PER_LAB)
        elif p_isa_target >= prac_lab_count + 5 and (p_isa_target - 5) % prac_lab_count == 0:
            prac_cp = "5"
            prac_lab_mark = str((p_isa_target - 5) // prac_lab_count)
        elif p_isa_target >= prac_lab_count and p_isa_target % prac_lab_count == 0:
            prac_cp = "0"
            prac_lab_mark = str(p_isa_target // prac_lab_count)
        else:
            # Adjust Lab count n so Lab-1..Lab-n (plus CP if remainder) sums EXACTLY to p_isa_target
            prac_lab_count = max(1, min(PRACTICAL_ISA_LAB_COUNT, p_isa_target))
            per_lab = max(1, p_isa_target // prac_lab_count)
            cp_rem = max(0, p_isa_target - (per_lab * prac_lab_count))
            prac_cp = str(cp_rem)
            prac_lab_mark = str(per_lab)
        prac_total = str(p_isa_target)
        prac_header = f"Practical (ISA = {p_isa_target}M)"
    else:
        prac_lab_count = PRACTICAL_ISA_LAB_COUNT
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
        "practical_lab_count": prac_lab_count,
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

    # Extract Bloom's taxonomy levels strictly from CO action verbs + compute Bloom % split summing to 100%
    bloom_by_co: Dict[str, str] = {}
    for idx, c in enumerate(cos):
        if isinstance(c, dict):
            cid = str(c.get("co_id") or c.get("code") or f"CO{idx + 1}").strip().upper()
            stmt = str(c.get("statement") or c.get("text") or "").strip()
            fb = str(c.get("blooms_level") or c.get("bloom_level") or "").strip()
            bloom_by_co[cid] = classify_bloom_from_verb(stmt, fb)

    # Weight each Bloom level by module hours of the modules mapped to COs at that Bloom level
    bloom_weights: Dict[str, int] = {}
    for mn, pct in zip(mod_nums, pcts):
        mod_cos_here = [
            cid for cid, m_str in co_to_mods.items()
            if mn in {int(x) for x in re.findall(r"\d+", str(m_str))}
        ]
        if not mod_cos_here and cos:
            idx_c = min(mn - 1, len(cos) - 1)
            c_obj = cos[idx_c]
            cid = str(c_obj.get("co_id") or c_obj.get("code") or f"CO{idx_c + 1}").strip().upper() if isinstance(c_obj, dict) else f"CO{idx_c + 1}"
            mod_cos_here = [cid]
        bl = bloom_by_co.get(mod_cos_here[0], "Applying") if mod_cos_here else "Applying"
        bloom_weights[bl] = bloom_weights.get(bl, 0) + pct

    if bloom_weights:
        blooms_str = ", ".join(f"{bl}: {wt}%" for bl, wt in bloom_weights.items())
    else:
        blooms_str = "Understanding: 40%, Applying: 60%"

    return {
        "mod_nums": mod_nums,
        "mod_label": mod_label,
        "pct_distribution": pct_distribution,
        "cos_str": ", ".join(mapped_cos) if mapped_cos else "NA",
        "blooms_str": blooms_str,
    }


def generate_module_real_life_scenarios(
    modules: List[Dict[str, Any]],
    course_name: str,
    existing_scenarios: Optional[List[Any]] = None,
) -> List[Dict[str, str]]:
    """Returns ONE module-specific real-life scenario (1-2 sentences) per module,
    strictly grounded in each module's actual title and syllabus topics.
    Zero ML-specific hardcoding; works for any engineering course.
    """
    existing = existing_scenarios if isinstance(existing_scenarios, list) else []
    out: List[Dict[str, str]] = []
    for idx, m in enumerate(modules or []):
        m_num = int(m.get("module_no") or m.get("module_number") or (idx + 1))
        m_title = str(m.get("title") or f"Module {m_num}").strip()
        topics = coerce_topics_list(m.get("topics"))
        if not topics and m.get("content") and str(m.get("content")).strip() != "NA":
            topics = [t.strip() for t in re.split(r"[;,\n]+", str(m["content"])) if t.strip()]
        key_topics = ", ".join(topics[:3]) if topics else m_title

        # Reuse existing scenario only if genuinely module-specific and not boilerplate leak
        reused = None
        if idx < len(existing):
            sc = existing[idx]
            if isinstance(sc, dict):
                s_txt = str(sc.get("scenario") or "").strip()
                c_txt = str(sc.get("concept") or "").strip()
                is_banned = "applied engineering analysis and decision-making using" in s_txt.lower()
                if len(s_txt) >= 30 and s_txt.lower() != "na" and not is_banned:
                    reused = {
                        "scenario": s_txt,
                        "concept": c_txt if (c_txt and c_txt.lower() != "na") else f"Module {m_num}: {m_title} ({key_topics})",
                    }
        if reused:
            out.append(reused)
        else:
            scenario_txt = (
                f"In professional {course_name} settings, practitioners apply {m_title} concepts "
                f"({key_topics}) to resolve concrete real-world communication or system challenges. "
                f"Learners evaluate trade-offs and execute structured solutions tailored to the audience or workload requirements."
            )
            out.append({
                "scenario": scenario_txt,
                "concept": f"Module {m_num}: {m_title} ({key_topics})",
            })
    return out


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
    """Generates assignment rows (Table 75) and synced analysis matrix (Table 76):
    - One row per assignment from marking scheme / syllabus / modules (not 5 of 12).
    - Verb-based Bloom's level, given-on & submit-on dates spaced weekly from semester start.
    - Analysis table (Table 76) derived 1-to-1 from the exact same assignment rows.
    """
    raw_assignments = context.get("assignments") or []
    modules = get_canonical_modules(context)
    cos = context.get("course_outcomes") or []
    derived = get_shared_mapping_data(context) or {}
    co_mod_map = derived.get("co_module_map") or {}
    mod_to_co: Dict[int, str] = {}
    for cid, m_nums in co_mod_map.items():
        for mn in m_nums:
            mod_to_co.setdefault(int(mn), cid)

    sem_dur = context.get("semester_duration") or {}
    start_dt = _parse_iso_or_date(sem_dur.get("from_date"))

    # Determine expected assignment count from marking scheme / course config / modules
    marking = context.get("parsed_marking_scheme") or {}
    target_assign_count = None
    if isinstance(marking, dict) and marking.get("assignment_count"):
        try:
            target_assign_count = max(1, int(marking["assignment_count"]))
        except Exception:
            target_assign_count = None
    if target_assign_count is None:
        target_assign_count = min(12, max(len(raw_assignments), len(modules) * 2)) if modules else max(1, len(raw_assignments))

    books = get_canonical_course_books(context)
    n_tb = max(1, len(books.get("textbooks") or []))
    n_rb = max(1, len(books.get("reference_books") or []))

    assignments_t75: List[Dict[str, Any]] = []
    if raw_assignments and isinstance(raw_assignments, list):
        for i, a in enumerate(raw_assignments[:target_assign_count]):
            if not isinstance(a, dict):
                continue
            title_s = str(a.get("title") or f"Assignment {i+1}").strip()
            co_tags = a.get("co_tags")
            co_val = ", ".join(co_tags) if isinstance(co_tags, list) and co_tags else str(a.get("co") or f"CO{min((i // 2) + 1, max(1, len(cos) or 6))}")
            mod_no = a.get("module_no") or a.get("module")
            if mod_no is None:
                m_match = re.search(r"CO(\d+)", co_val, re.I)
                mod_no = int(m_match.group(1)) if m_match else ((i // 2) % max(1, len(modules)) + 1)
            given_w = min(13, i + 1)
            submit_w = min(14, given_w + 1)
            bloom_lbl = classify_bloom_from_verb(title_s, str(a.get("bloom") or a.get("blooms_level") or "Applying"))
            assignments_t75.append({
                "no": str(a.get("no", i + 1)),
                "title": title_s,
                "co": co_val,
                "module_no": int(mod_no),
                "bloom": bloom_lbl,
                "given_week": str(a.get("given_week") or _week_date_label(start_dt, given_w)),
                "submit_week": str(a.get("submit_week") or _week_date_label(start_dt, submit_w)),
                "submit_week_num": submit_w,
            })

    if modules:
        while len(assignments_t75) < target_assign_count:
            idx = len(assignments_t75)
            m_idx = (idx * len(modules)) // max(1, target_assign_count)
            m_idx = min(m_idx, len(modules) - 1)
            mod = modules[m_idx]
            m_num = int(mod.get("module_no") or (m_idx + 1))
            m_title = str(mod.get("title") or f"Module {m_num}").strip()
            co_code = mod_to_co.get(m_num) or f"CO{min(m_num, max(1, len(cos) or 6))}"
            if idx % 2 == 0:
                title_s = f"Analyze core concepts and mathematical foundations of {m_title}"
            else:
                title_s = f"Apply and implement problem-solving methods for {m_title}"
            bloom_lbl = classify_bloom_from_verb(title_s, "Applying")
            given_w = min(13, idx + 1)
            submit_w = min(14, given_w + 1)
            assignments_t75.append({
                "no": str(idx + 1),
                "title": title_s,
                "co": co_code,
                "module_no": m_num,
                "bloom": bloom_lbl,
                "given_week": _week_date_label(start_dt, given_w),
                "submit_week": _week_date_label(start_dt, submit_w),
                "submit_week_num": submit_w,
            })

    analysis_t76: List[Dict[str, Any]] = []
    for i, a in enumerate(assignments_t75):
        mod_num = str(a.get("module_no") or ((i // 2) % max(1, len(modules)) + 1))
        wk_num = int(a.get("submit_week_num") or min(14, i + 2))
        tb_num = f"T{(i % n_tb) + 1}"
        rb_num = f"R{(i % n_rb) + 1}"
        analysis_t76.append({
            "no": str(a["no"]),
            "week": f"{wk_num:02d}",
            "ot": "✔" if i % 2 == 0 else "",
            "cs": "✔" if i % 4 == 3 else "",
            "dtp": "✔" if i % 2 == 1 else "",
            "mod": mod_num,
            "tb": tb_num,
            "rb": rb_num,
            "other": "✔",
            "real_life": "✔",
            "thought": "✔",
        })

    return assignments_t75, analysis_t76


def generate_tests_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates In-Semester Assessment (Section 8, Table 78) rows synced with Section 5 Lesson Plan:
    - MSE-1 (Week 6 or form date), MSE-2 (Week 11 or form date), Pop Quiz (Week 4), Crossword (Week 9).
    - Exact module coverage, CO map, and mark-split paper pattern from marking scheme.
    """
    spec = generate_mse_ese_tables_data(context)
    scheme = spec["scheme"]
    schedule = context.get("assessment_schedule") or {}
    if not isinstance(schedule, dict):
        schedule = {}
    sem_dur = context.get("semester_duration") or {}
    start_dt = _parse_iso_or_date(sem_dur.get("from_date"))
    mse1_w, mse2_w = _resolve_mse_weeks(context)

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

    mse1_date = str(schedule.get("mse1_date") or schedule.get("mse1_week") or "").strip() or _week_date_label(start_dt, mse1_w)
    mse2_date = str(schedule.get("mse2_date") or schedule.get("mse2_week") or "").strip() or _week_date_label(start_dt, mse2_w)
    pq_date = str(schedule.get("pop_quiz_date") or "").strip() or _week_date_label(start_dt, max(2, mse1_w - 2))
    cw_date = str(schedule.get("crossword_date") or "").strip() or _week_date_label(start_dt, max(mse1_w + 2, mse2_w - 2))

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
            "modules": mse1.get("mod_label", "Module 1, Module 2"),
            "cos": mse1.get("cos_str", "CO1, CO2"),
            "pattern": f"Total {m1_marks} Marks — Q.1 ({m1_q1} Marks) & Q.2 ({m1_q2} Marks); {mse1.get('pct_distribution', 'As per syllabus')}",
            "policy": mse_policy,
        },
        {
            "name": f"MSE-2 ({m2_marks} Marks)",
            "dates": mse2_date,
            "modules": mse2.get("mod_label", "Module 3, Module 4"),
            "cos": mse2.get("cos_str", "CO3, CO4"),
            "pattern": f"Total {m2_marks} Marks — Q.1 ({m2_q1} Marks) & Q.2 ({m2_q2} Marks); {mse2.get('pct_distribution', 'As per syllabus')}",
            "policy": mse_policy,
        },
        {
            "name": "Pop Quiz",
            "dates": pq_date,
            "modules": mse1.get("mod_label", "Module 1, Module 2"),
            "cos": mse1.get("cos_str", "CO1, CO2"),
            "pattern": "Part of Theory ISA (Pop Quiz / Crossword)",
            "policy": "Conducted during regular class hours",
        },
        {
            "name": "Crossword",
            "dates": cw_date,
            "modules": mse2.get("mod_label", "Module 3, Module 4"),
            "cos": mse2.get("cos_str", "CO3, CO4"),
            "pattern": "Part of Theory ISA (Pop Quiz / Crossword)",
            "policy": "Conducted during regular class hours",
        },
        {"name": "Open Book Test", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
        {"name": "Take Home Test", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
        {"name": "Any other test/exams", "dates": "NA", "modules": "NA", "cos": "NA", "pattern": "NA", "policy": "NA"},
    ]


def _match_practical_to_module(
    practical_text: str,
    modules: List[Dict[str, Any]],
    fallback_idx: int = 0,
    preferred_module_no: Optional[int] = None,
) -> int:
    """Matches a practical/experiment strictly to the best-matching module via shared scorer."""
    if not modules:
        return fallback_idx + 1
    from app.services.aap_deterministic_hydrator import score_item_against_modules

    fb_mod = int(modules[min(fallback_idx, len(modules) - 1)].get("module_no") or (min(fallback_idx, len(modules) - 1) + 1))
    best_mod_no, _, _ = score_item_against_modules(
        practical_text,
        modules,
        preferred_module_no=preferred_module_no if preferred_module_no is not None else fb_mod,
        use_embeddings=True,
    )
    return best_mod_no


def ensure_pbl_experiment_title(raw_title: str, topic: str = "", module_title: str = "", idx: int = 0) -> str:
    """Frames any lab/practical title as a PBL (Problem-Based Learning) task solving a defined problem."""
    clean = re.sub(r"^(?:pbl(?:\s+problem|\s+task)?\s*[:\-–]\s*|lab\s*\d+\s*[:\-–]\s*)", "", re.sub(r"\s+", " ", str(raw_title or "")).strip(), flags=re.IGNORECASE).strip()
    t_ref = re.sub(r"\s+", " ", str(topic or module_title or "course concepts")).strip()
    if not clean:
        clean = t_ref
    low = clean.lower()
    # Already explicitly problem-based (states a problem/challenge to solve + solution action)
    has_problem_framing = (
        any(c in low for c in ("problem", "solve", "challenge", "real-world", "case study", "scenario", "troubleshoot", "diagnose"))
        and len(clean.split()) >= 6
    )
    if has_problem_framing:
        return clean
    ctx_ref = re.sub(r"\s+", " ", str(module_title or "")).strip()
    if not ctx_ref or ctx_ref.lower() in low or low in ctx_ref.lower():
        ctx_ref = t_ref if (t_ref and t_ref.lower() not in low and low not in t_ref.lower()) else "subject-specific"
    connector = "by" if re.match(r"^(?:implementing|building|training|evaluating|analyzing|simulating)\b", low) else "through"
    templates = (
        f"Solve a real-world {ctx_ref} problem: {clean}",
        f"Formulate and solve a practical {ctx_ref} problem {connector} {clean}",
        f"Investigate and solve a real-world {ctx_ref} challenge: {clean}",
        f"Design and validate a problem-based solution for {clean}",
    )
    return templates[idx % len(templates)]


def generate_practicals_data(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Generates PBL-only (Problem-Based Learning) lab practicals (Section 9, Table 80) mapped
    to modules strictly by TOPIC MATCHING and assigned that module's owning CO.
    All practical activities are exclusively PBL ('Yes') and problem-solving oriented.
    """
    modules = get_canonical_modules(context)
    cos = context.get("course_outcomes") or []
    derived = get_shared_mapping_data(context) or {}
    co_mod_map = derived.get("co_module_map") or {}
    mod_to_co: Dict[int, str] = {}
    for cid, m_nums in co_mod_map.items():
        for mn in m_nums:
            mod_to_co.setdefault(int(mn), cid)
    mod_by_no = {int(m.get("module_no") or (idx + 1)): m for idx, m in enumerate(modules)}

    ds_pracs = (context.get("detailed_syllabus_sections") or {}).get("practicals") or []
    raw_practicals = (
        context.get("practicals")
        or context.get("lab_practicals")
        or context.get("lab_experiments")
        or context.get("experiments")
        or ds_pracs
        or []
    )

    def _is_newly_added(raw_new: Any) -> str:
        s = str(raw_new or "").strip().lower()
        return "Yes" if s in ("yes", "y", "true", "✔") else "No"

    res: List[Dict[str, Any]] = []
    if raw_practicals and isinstance(raw_practicals, list):
        for i, p in enumerate(raw_practicals[:12]):
            if isinstance(p, dict):
                raw_t = str(p.get("title") or p.get("name") or p.get("experiment_name") or p.get("topic") or f"Lab Experiment {i+1}").strip()
                p_topic = str(p.get("topic") or raw_t).strip()
                p_extra = str(p.get("objective") or "").strip()
                pref_m = p.get("module_no")
                try:
                    pref_m_int = int(pref_m) if pref_m is not None else None
                except (TypeError, ValueError):
                    pref_m_int = None
                matched_mod = _match_practical_to_module(
                    f"{raw_t} {p_topic} {p_extra}".strip(),
                    modules,
                    fallback_idx=i % max(1, len(modules)),
                    preferred_module_no=pref_m_int,
                )
                mod_obj = mod_by_no.get(matched_mod) or {}
                m_title = str(mod_obj.get("title") or f"Module {matched_mod}").strip()
                p_title = ensure_pbl_experiment_title(raw_t, p_topic, m_title, idx=i)
                mod_co = mod_to_co.get(matched_mod) or f"CO{min(matched_mod, max(1, len(cos) or 6))}"
                res.append({
                    "no": str(i + 1),
                    "mod": str(matched_mod),
                    "title": p_title,
                    "pbl": "Yes",
                    "newly_added": _is_newly_added(p.get("newly_added")),
                    "topic": p_topic,
                    "co": mod_co,
                })
            elif isinstance(p, str) and p.strip():
                raw_t = p.strip()
                matched_mod = _match_practical_to_module(raw_t, modules, fallback_idx=i % max(1, len(modules)))
                mod_obj = mod_by_no.get(matched_mod) or {}
                m_title = str(mod_obj.get("title") or f"Module {matched_mod}").strip()
                p_title = ensure_pbl_experiment_title(raw_t, raw_t, m_title, idx=i)
                mod_co = mod_to_co.get(matched_mod) or f"CO{min(matched_mod, max(1, len(cos) or 6))}"
                res.append({
                    "no": str(i + 1),
                    "mod": str(matched_mod),
                    "title": p_title,
                    "pbl": "Yes",
                    "newly_added": "No",
                    "topic": raw_t,
                    "co": mod_co,
                })
        if res:
            return res

    # Fallback when no practical list was uploaded: derive module-grounded PBL problems (all PBL=Yes)
    if modules:
        target_labs = min(10, max(len(modules), 6))
        for i in range(target_labs):
            mod = modules[i % len(modules)]
            m_num = int(mod.get("module_no") or ((i % len(modules)) + 1))
            m_title = str(mod.get("title") or f"Module {m_num}").strip()
            topics = coerce_topics_list(mod.get("topics"))
            pick_topic = topics[(i // len(modules)) % len(topics)] if topics else m_title
            p_title = ensure_pbl_experiment_title(f"Build and evaluate {pick_topic}", pick_topic, m_title, idx=i)
            mod_co = mod_to_co.get(m_num) or f"CO{min(m_num, max(1, len(cos) or 6))}"
            res.append({
                "no": str(i + 1),
                "mod": str(m_num),
                "title": p_title,
                "pbl": "Yes",
                "newly_added": "No",
                "topic": pick_topic,
                "co": mod_co,
            })
    return res


def generate_pedagogical_activities_data(
    context: Dict[str, Any],
    assignments: List[Dict[str, Any]],
    tests: List[Dict[str, Any]],
    practicals: List[Dict[str, Any]],
    papers: List[Dict[str, Any]],
    moocs: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    """Generates Section 10 (Table 82) pedagogical activities with one-line details drawn directly
    from the course's actual assessment, practical, research-paper, and MOOC plan.
    """
    existing = context.get("pedagogical_activities") or []
    clean_existing: List[Dict[str, str]] = []
    for pa in existing:
        if isinstance(pa, dict):
            act = str(pa.get("activity") or "").strip()
            if act and act.lower() not in ("na", "none", "-"):
                clean_existing.append({
                    "type": str(pa.get("type") or "Active Learning").strip(),
                    "activity": act,
                    "beneficiaries": str(pa.get("beneficiaries") or "All enrolled students").strip(),
                    "remarks": str(pa.get("remarks") or "Planned in AAP").strip(),
                })
    if clean_existing:
        return clean_existing

    rows: List[Dict[str, str]] = []
    if assignments:
        rows.append({
            "type": "✔ Assignments / Problem Sets",
            "activity": f"{len(assignments)} weekly assignments covering Modules 1–{len(get_canonical_modules(context)) or 6} (Section 7).",
            "beneficiaries": "All enrolled students",
            "remarks": f"Spaced weekly ({assignments[0].get('given_week', 'Week 1')} to {assignments[-1].get('submit_week', 'Week 13')})",
        })
    pq = next((t for t in tests if t.get("name") == "Pop Quiz" and t.get("dates") != "NA"), None)
    cw = next((t for t in tests if t.get("name") == "Crossword" and t.get("dates") != "NA"), None)
    if pq or cw:
        rows.append({
            "type": "✔ Pop Quiz & Technical Crossword",
            "activity": f"In-class Pop Quiz ({pq['dates'] if pq else 'Planned'}) and Technical Crossword ({cw['dates'] if cw else 'Planned'}) (Section 8).",
            "beneficiaries": "All enrolled students",
            "remarks": "Part of Theory ISA evaluation",
        })
    if practicals:
        rows.append({
            "type": "✔ Problem-Based Learning (PBL) Laboratory",
            "activity": f"{len(practicals)} PBL problem-solving lab experiments aligned with module COs (Section 9).",
            "beneficiaries": "All enrolled lab batches",
            "remarks": "Assessed under Practical ISA",
        })
    if papers:
        rows.append({
            "type": "✔ Research Paper Reading & Summary",
            "activity": f"Guided critique and problem-statement derivation from {len(papers)} verified research papers (Sections 4.d–4.e).",
            "beneficiaries": "All enrolled students",
            "remarks": "Mapped to assignments / mini-project",
        })
    if moocs:
        rows.append({
            "type": "✔ Self-Learning via MOOCs",
            "activity": f"Curated online course reinforcement across {len(moocs)} verified MOOC platform links (Section 4.p).",
            "beneficiaries": "All enrolled students",
            "remarks": "Supports self-learning & lifelong learning",
        })
    return rows


def sanitize_document_text(doc: docx.Document) -> None:
    """Universal anti-leak sanitizer: scans every paragraph, table cell, header, and footer.
    Strips raw Python dicts/lists, {'...', [{...}], and stray 'None' tokens.
    """
    def _clean_paragraph(p: Paragraph) -> None:
        # Never destroy clickable <w:hyperlink> elements during sanitization
        if any(child.tag.endswith("hyperlink") for child in p._element):
            for t_el in p._element.xpath(".//w:t"):
                if t_el.text and re.search(r"\bNone\b(?!\s*\(first-semester)", t_el.text):
                    t_el.text = re.sub(r"\bNone\b(?!\s*\(first-semester)", "--", t_el.text)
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

        # Clean stray standalone 'None' (except "None (first-semester course)")
        if re.search(r"\bNone\b(?!\s*\(first-semester)", txt):
            txt = re.sub(r"\bNone\b(?!\s*\(first-semester)", "--", txt)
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

    # Prune orphan external hyperlink rels left over from overwritten template cells/rows
    # and strip any tracking parameters from every surviving hyperlink target.
    try:
        referenced_rids = {
            h.get(qn("r:id"))
            for h in doc.element.xpath(".//w:hyperlink")
            if h.get(qn("r:id"))
        }
        to_delete = []
        for r_id, rel in list(doc.part.rels.items()):
            if getattr(rel, "is_external", False) and getattr(rel, "reltype", None) == RELATIONSHIP_TYPE.HYPERLINK:
                if r_id not in referenced_rids:
                    to_delete.append(r_id)
                else:
                    target = str(getattr(rel, "_target", "") or "")
                    if target:
                        rel._target = strip_tracking_params(target)
        for r_id in to_delete:
            del doc.part.rels[r_id]
    except Exception:
        pass


_ROMAN_SEMS = {
    "1": "I", "2": "II", "3": "III", "4": "IV",
    "5": "V", "6": "VI", "7": "VII", "8": "VIII",
}

_PROGRAM_ABBREV = {
    "b.tech in information technology": "B.Tech IT",
    "information technology": "IT",
    "b.tech in computer engineering": "B.Tech CE",
    "computer engineering": "CE",
    "b.tech in electronics and computer science": "B.Tech ECS",
    "b.tech in electronics and telecommunication": "B.Tech EXTC",
    "b.tech in biomedical engineering": "B.Tech BioMed",
}


def to_roman_semester(sem: Any) -> str:
    s = str(sem or "").strip()
    return _ROMAN_SEMS.get(s, s or "I")


def shorten_program_name(program: Any, max_len: int = 24) -> str:
    raw = str(program or "").strip()
    if not raw:
        return "B.Tech"
    mapped = _PROGRAM_ABBREV.get(raw.lower())
    if mapped:
        return mapped
    short = re.sub(r"\bB\.Tech\.?\s+in\s+", "B.Tech ", raw, flags=re.IGNORECASE).strip()
    return short if len(short) <= max_len else (short[: max_len - 1].rstrip() + "…")


def append_word_field(
    paragraph: Paragraph,
    field_name: str,
    *,
    font_name: str = "Calibri",
    font_size_pt: float = 8.5,
    color_hex: str = "475569",
    default_display: str = "1",
) -> None:
    """Appends a real dynamic Word OOXML field (e.g., PAGE, NUMPAGES) to a paragraph."""
    sz_half_pt = str(int(round(font_size_pt * 2)))

    def _styled_run() -> OxmlElement:
        r = OxmlElement("w:r")
        rPr = OxmlElement("w:rPr")
        rFonts = OxmlElement("w:rFonts")
        rFonts.set(qn("w:ascii"), font_name)
        rFonts.set(qn("w:hAnsi"), font_name)
        rFonts.set(qn("w:cs"), font_name)
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), sz_half_pt)
        szCs = OxmlElement("w:szCs")
        szCs.set(qn("w:val"), sz_half_pt)
        rPr.append(rFonts)
        rPr.append(sz)
        rPr.append(szCs)
        if color_hex:
            c = OxmlElement("w:color")
            c.set(qn("w:val"), color_hex)
            rPr.append(c)
        r.append(rPr)
        return r

    r_begin = _styled_run()
    fc_begin = OxmlElement("w:fldChar")
    fc_begin.set(qn("w:fldCharType"), "begin")
    r_begin.append(fc_begin)

    r_instr = _styled_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    r_instr.append(instr)

    r_sep = _styled_run()
    fc_sep = OxmlElement("w:fldChar")
    fc_sep.set(qn("w:fldCharType"), "separate")
    r_sep.append(fc_sep)

    r_val = _styled_run()
    t = OxmlElement("w:t")
    t.text = default_display
    r_val.append(t)

    r_end = _styled_run()
    fc_end = OxmlElement("w:fldChar")
    fc_end.set(qn("w:fldCharType"), "end")
    r_end.append(fc_end)

    for r in (r_begin, r_instr, r_sep, r_val, r_end):
        paragraph._p.append(r)


def _clear_header_footer_contents(part) -> None:
    if part is None:
        return
    try:
        for p in list(part.paragraphs):
            for child in list(p._p):
                if child.tag != qn("w:pPr"):
                    p._p.remove(child)
        for p in list(part.paragraphs[1:]):
            p._p.getparent().remove(p._p)
        for tbl in list(part.tables):
            tbl._tbl.getparent().remove(tbl._tbl)
    except Exception:
        pass


def apply_standard_footer(
    doc: docx.Document,
    left_text: str,
    *,
    include_numpages: bool = False,
    respect_template_first_page: bool = True,
    font_name: str = "Calibri",
    font_size_pt: float = 8.5,
    color_hex: str = "475569",
    max_left_chars: int = 84,
) -> None:
    """Applies a clean single-line right-tab-aligned footer with real Word PAGE fields
    across every section (sections > 0 linked to previous; continuous page numbering).
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.shared import Pt, RGBColor

    sections = list(doc.sections)
    if not sections:
        return

    clean_left = " ".join(str(left_text or "").split()).strip()
    if len(clean_left) > max_left_chars:
        clean_left = clean_left[: max_left_chars - 1].rstrip(" –-,") + "…"

    # Ensure odd/even footers never split page numbering across parity
    try:
        doc.settings.odd_and_even_pages_header_footer = False
    except Exception:
        pass

    # Remove mid-document pgNumType restarts (e.g. w:start="0" or w:start="1") so numbering is 1..N
    for sp in doc.element.xpath(".//w:sectPr"):
        pg_num = sp.find(qn("w:pgNumType"))
        if pg_num is not None:
            pg_num.attrib.pop(qn("w:start"), None)
            if not pg_num.attrib:
                sp.remove(pg_num)

    first_sec_title_pg = bool(sections[0].different_first_page_header_footer)
    keep_first_empty = bool(respect_template_first_page and first_sec_title_pg)

    rgb = RGBColor(int(color_hex[0:2], 16), int(color_hex[2:4], 16), int(color_hex[4:6], 16))

    for sec_idx, sec in enumerate(sections):
        if sec_idx > 0:
            sec.different_first_page_header_footer = False
            _clear_header_footer_contents(sec.footer)
            sec.footer.is_linked_to_previous = True
            if getattr(sec, "first_page_footer", None) is not None:
                _clear_header_footer_contents(sec.first_page_footer)
                sec.first_page_footer.is_linked_to_previous = True
            if getattr(sec, "even_page_footer", None) is not None:
                _clear_header_footer_contents(sec.even_page_footer)
                sec.even_page_footer.is_linked_to_previous = True
            continue

        sec.different_first_page_header_footer = keep_first_empty
        if keep_first_empty and getattr(sec, "first_page_footer", None) is not None:
            _clear_header_footer_contents(sec.first_page_footer)

        sec.footer.is_linked_to_previous = False
        for tbl in list(sec.footer.tables):
            tbl._tbl.getparent().remove(tbl._tbl)
        paras = list(sec.footer.paragraphs)
        p = paras[0] if paras else sec.footer.add_paragraph()
        for extra in paras[1:]:
            extra._p.getparent().remove(extra._p)
        for child in list(p._p):
            if child.tag != qn("w:pPr"):
                p._p.remove(child)

        pPr = p._p.get_or_add_pPr()
        old_tabs = pPr.find(qn("w:tabs"))
        if old_tabs is not None:
            pPr.remove(old_tabs)
        # Detach from built-in Footer style (which carries a mid-page center tab stop at 3.1")
        try:
            if "Normal" in doc.styles:
                p.style = doc.styles["Normal"]
        except Exception:
            pass

        try:
            usable_emu = int(sec.page_width) - int(sec.left_margin) - int(sec.right_margin)
            if usable_emu <= 0:
                usable_emu = 5700000
        except Exception:
            usable_emu = 5700000

        p.paragraph_format.tab_stops.clear_all()
        p.paragraph_format.tab_stops.add_tab_stop(usable_emu, WD_TAB_ALIGNMENT.RIGHT)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT

        def _style(run) -> None:
            run.font.name = font_name
            run.font.size = Pt(font_size_pt)
            run.font.color.rgb = rgb

        safe_left = strip_xml_control_chars(clean_left)
        if safe_left:
            _style(p.add_run(safe_left))
        _style(p.add_run("\tPage | "))
        append_word_field(p, "PAGE", font_name=font_name, font_size_pt=font_size_pt, color_hex=color_hex)
        if include_numpages:
            _style(p.add_run(" of "))
            append_word_field(p, "NUMPAGES", font_name=font_name, font_size_pt=font_size_pt, color_hex=color_hex)


def render_docx_to_pdf(docx_path: Union[str, Path], pdf_path: Optional[Union[str, Path]] = None, timeout_s: int = 60) -> Optional[Path]:
    """Renders a DOCX to PDF using LibreOffice `soffice` (when available) or Microsoft Word COM on Windows.
    Returns the rendered PDF path on success, or None if no renderer is available.
    """
    import subprocess

    src = Path(docx_path).resolve()
    if not src.exists():
        return None
    out_pdf = Path(pdf_path).resolve() if pdf_path else src.with_suffix(".pdf")
    out_pdf.parent.mkdir(parents=True, exist_ok=True)

    # 1. Try LibreOffice headless first (Linux/macOS/Windows when installed)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice and os.name == "nt":
        for cand in (
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ):
            if os.path.exists(cand):
                soffice = cand
                break
    if soffice:
        try:
            subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_pdf.parent), str(src)],
                check=True,
                timeout=timeout_s,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            generated = out_pdf.parent / f"{src.stem}.pdf"
            if generated.exists():
                if generated != out_pdf:
                    shutil.move(str(generated), str(out_pdf))
                return out_pdf
        except Exception:
            pass

    # 2. Fallback to Microsoft Word COM automation on Windows when available
    if os.name == "nt":
        winword_candidates = (
            r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
            r"C:\Program Files (x86)\Microsoft Office\root\Office16\WINWORD.EXE",
        )
        if shutil.which("winword") or any(os.path.exists(p) for p in winword_candidates):
            src_esc = str(src).replace("'", "''")
            out_esc = str(out_pdf).replace("'", "''")
            ps_script = (
                "$ErrorActionPreference = 'Stop'\n"
                "$word = $null\n"
                "$doc = $null\n"
                "try {\n"
                "  $word = New-Object -ComObject Word.Application\n"
                "  $word.Visible = $false\n"
                "  $word.DisplayAlerts = 0\n"
                f"  $doc = $word.Documents.Open('{src_esc}', $false, $true)\n"
                f"  $doc.ExportAsFixedFormat('{out_esc}', 17)\n"
                "} finally {\n"
                "  if ($doc -ne $null) { try { $doc.Close([ref]$false) } catch {} }\n"
                "  if ($word -ne $null) { try { $word.Quit([ref]$false) } catch {} }\n"
                "}\n"
            )
            try:
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_script],
                    check=True,
                    timeout=timeout_s,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if out_pdf.exists() and out_pdf.stat().st_size > 0:
                    return out_pdf
            except Exception:
                pass

    return None



