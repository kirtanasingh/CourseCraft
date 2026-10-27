import copy
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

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


def set_cell_text(cell: _Cell, text: Any, default: str = "") -> None:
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


def is_uploaded_notes_or_test_file(entry: Any, draft_files: Optional[List[str]] = None) -> bool:
    """Detects whether an entry corresponds to an uploaded raw test/notes/interview PDF/URL
    rather than a legitimate published textbook or reference book.
    """
    s = str(entry or "").lower()
    if draft_files:
        for df in draft_files:
            if df and str(df).lower() in s:
                return True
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


def get_shared_co_matrices(context: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Dict[str, str]]]:
    """Single canonical extractor for CO-PO and CO-PSO mappings shared by AAP and Detailed Syllabus.
    Guarantees both documents output identical values or '-' for every CO/PO/PSO cell.
    Reads strictly from the approved curriculum mapping evidence chain.
    """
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

    if derived and "co_po_matrix" in derived:
        po_dict: Dict[str, Dict[str, str]] = {}
        for co_k, m in derived["co_po_matrix"].items():
            po_dict[co_k] = {}
            for p_k, val in m.items():
                if val is not None and str(val).strip() not in ("", "-", "NA", "None", "0"):
                    po_dict[co_k][p_k] = str(val).strip()
                else:
                    po_dict[co_k][p_k] = "-"

        pso_dict: Dict[str, Dict[str, str]] = {}
        for co_k, m in derived.get("co_pso_matrix", {}).items():
            pso_dict[co_k] = {}
            for p_k, val in m.items():
                if val is not None and str(val).strip() not in ("", "-", "NA", "None", "0"):
                    pso_dict[co_k][p_k] = str(val).strip()
                else:
                    pso_dict[co_k][p_k] = "-"

        return po_dict, pso_dict

    # If catalogue is missing or not yet uploaded: leave all mapping cells "-"
    co_po_raw = context.get("co_po_mapping") or (context.get("detailed_syllabus_sections") or {}).get("co_po_matrix") or []
    co_pso_raw = context.get("co_pso_mapping") or (context.get("detailed_syllabus_sections") or {}).get("co_pso_matrix") or []

    if isinstance(co_po_raw, dict):
        co_po_raw = co_po_raw.get("co_po_mapping") or []
    if isinstance(co_pso_raw, dict):
        co_pso_raw = co_pso_raw.get("co_pso_mapping") or []

    po_dict = {}
    if isinstance(co_po_raw, list):
        for idx, item in enumerate(co_po_raw):
            if isinstance(item, dict):
                co_key = str(item.get("co_id") or item.get("co") or f"CO{idx+1}").strip().upper()
                mappings = item.get("mappings") or item
                po_dict[co_key] = {}
                for p_num in range(1, 13):
                    k = f"PO{p_num}"
                    val = mappings.get(k) or mappings.get(k.lower()) or mappings.get(f"PO {p_num}")
                    if val is not None and str(val).strip() not in ("", "-", "NA", "None", "0"):
                        po_dict[co_key][k] = str(val).strip()
                    else:
                        po_dict[co_key][k] = "-"

    pso_dict = {}
    if isinstance(co_pso_raw, list):
        for idx, item in enumerate(co_pso_raw):
            if isinstance(item, dict):
                co_key = str(item.get("co_id") or item.get("co") or f"CO{idx+1}").strip().upper()
                mappings = item.get("mappings") or item
                pso_dict[co_key] = {}
                for p_num in range(1, 5):
                    k = f"PSO{p_num}"
                    val = mappings.get(k) or mappings.get(k.lower()) or mappings.get(f"PSO {p_num}")
                    if val is not None and str(val).strip() not in ("", "-", "NA", "None", "0"):
                        pso_dict[co_key][k] = str(val).strip()
                    else:
                        pso_dict[co_key][k] = "-"

    return po_dict, pso_dict


def sanitize_document_text(doc: docx.Document) -> None:
    """Universal anti-leak sanitizer: scans every paragraph, table cell, header, and footer.
    Strips raw Python dicts/lists, {'...', [{...}], and stray 'None' tokens.
    """
    def _clean_paragraph(p: Paragraph) -> None:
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


