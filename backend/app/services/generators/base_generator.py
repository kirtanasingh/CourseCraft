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


