"""
Per-run Programme Structure PDF scanner & validator (Phase 1).

Design rules:
- No master database tables and no admin upload flow. The Programme Structure PDF
  is supplied per run (Detailed Syllabus Studio or AAP generation).
- Reads every page with `pdfplumber`; falls back to an LLM ONLY for pages that
  `pdfplumber` cannot parse into tables/rows, and marks any LLM-parsed rows with
  `needs_review: True`.
- Builds an in-memory index of:
    1. Course catalogue tables (hours per week: Theory / Practical / Tutorial,
       Credits, Preferred Semester).
    2. Semester-wise assessment tables (NEP-Vertical, Head of Learning, Credits,
       ISA / MSE / ESE / Total marks, and semester "Total Credits" rows).
- Caches the parsed index by PDF SHA-256 hash in memory and in a disposable JSON
  file under `STRUCTURE_CACHE_DIR` (outside `backend/` so uvicorn --reload is
  never triggered).
"""

from __future__ import annotations

import difflib
import hashlib
import io
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, BinaryIO

import pdfplumber

from app.core.paths import STRUCTURE_CACHE_DIR

logger = logging.getLogger(__name__)

PARSER_SCHEMA_VERSION = 2

# Disposable in-memory index cache keyed by PDF SHA-256 hash
_INDEX_CACHE: dict[str, dict[str, Any]] = {}

# Roman numeral helper for semester headers ("Preferred Semester: V" -> 5)
_ROMAN_MAP: dict[str, int] = {
    "I": 1,
    "II": 2,
    "III": 3,
    "IV": 4,
    "V": 5,
    "VI": 6,
    "VII": 7,
    "VIII": 8,
    "IX": 9,
    "X": 10,
}

# Course code patterns: e.g., PCIT15T, PCIT09, BSC01*, OEC01$, MDMBI01, VSEC01P, CEP01#
_COURSE_CODE_RE = re.compile(r"^[A-Z]{2,7}\d{1,3}[A-Z]?(?:[*#$])?$")
_PLACEHOLDER_CODE_RE = re.compile(r"^[A-Z]{2,6}XX[TP]?(?:[*#$])?$")

# Known NEP vertical heading abbreviations in catalogue section titles
_CATALOGUE_VERTICAL_HINTS: list[tuple[str, str]] = [
    ("basic science", "BSC"),
    ("engineering science", "ESC"),
    ("programme core", "PC_PCC"),
    ("program core", "PC_PCC"),
    ("programme elective", "PC_PEC"),
    ("program elective", "PC_PEC"),
    ("multidisciplinary minor", "MDC_MDM"),
    ("open elective", "MDC_OEC"),
    ("vocational and skill", "SC_VSEC"),
    ("vocational & skill", "SC_VSEC"),
    ("ability enhancement", "HSSM_AEC"),
    ("entrepreneurship", "HSSM_EEMC"),
    ("indian knowledge", "HSSM_IKS"),
    ("value education", "HSSM_VEC"),
    ("research methodology", "ELC_RM"),
    ("community engagement", "CEP/FP"),
    ("project", "ELC"),
    ("on job training", "ELC_OJT"),
    ("internship", "ELC_OJT"),
    ("liberal learning", "LLC_CC"),
    ("co-curricular", "LLC_CC"),
]


# ---------------------------------------------------------------------------
# Low-level normalization helpers
# ---------------------------------------------------------------------------


def _clean_cell(val: Any) -> str:
    if val is None:
        return ""
    text = str(val).replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", text).strip()


def clean_course_code(raw: str | None) -> str:
    """Strip footnote markers (*, #, $), spaces, hyphens, and underscores, returning uppercase code."""
    if not raw:
        return ""
    s = re.sub(r"[\s\-_]+", "", str(raw).strip().upper())
    return re.sub(r"[*#$]+$", "", s)


_TITLE_STOPWORDS = frozenset({
    "and", "or", "of", "the", "for", "in", "to", "a", "an", "with", "using", "on",
    "introduction", "overview", "fundamentals", "fundamental", "basic", "basics",
    "principles", "concepts", "applications", "application", "special", "purpose",
    "module", "unit", "course", "syllabus", "techniques", "method", "methods",
})


def _stem_token(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("ses"):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _meaningful_tokens(norm_text: str) -> set[str]:
    return {
        _stem_token(t)
        for t in norm_text.split()
        if t and len(t) > 1 and t not in _TITLE_STOPWORDS
    }


def extract_candidate_codes_from_text(text: str | None) -> list[str]:
    """Extract tolerant course-code candidates (e.g. 'PE IT 41 T', 'PCIT-05T', 'AEC01T') ignoring prerequisites."""
    if not text:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw_ln in str(text).splitlines():
        ln = raw_ln.strip()
        if not ln or re.match(r"^\s*pre[-\s]?requisites?\b", ln, re.IGNORECASE):
            continue
        # Explicit labelled codes first (supports spaces/dashes like "PE IT 41 T" or "PCIT-05T")
        labelled_spans: list[tuple[int, int]] = []
        for m in re.finditer(
            r"Course\s*Code\s*[:\-]?\s*((?:[A-Za-z]{2,5}[\s\-]*){1,3}\d{1,4}(?:[\s\-]*[A-Za-z])?)\b",
            ln,
            re.IGNORECASE,
        ):
            c = clean_course_code(m.group(1))
            if re.match(r"^[A-Z]{2,8}\d{1,4}[A-Z]?$", c) and not c.startswith("R20") and c not in seen:
                seen.add(c)
                out.append(c)
                labelled_spans.append(m.span(1))
        # Standalone / parenthesized codes like (AEC01T) or PE IT 41 T
        for m in re.finditer(r"\b((?:[A-Za-z]{2,5}[\s\-]?){1,3}\d{2,4}(?:[\s\-]?[A-Za-z])?)\b", ln):
            # Skip sub-matches inside an already-captured labelled Course Code span
            if any(m.start() >= s and m.end() <= e for s, e in labelled_spans):
                continue
            c = clean_course_code(m.group(1))
            if (
                re.match(r"^[A-Z]{2,8}\d{2,4}[A-Z]?$", c)
                and not re.match(r"^R20\d{2}$", c)
                and not re.match(r"^(?:CO|PO|LO|PI|PSO|MODULE|UNIT|SEM|SEMESTER)\d+$", c)
                and c not in seen
            ):
                seen.add(c)
                out.append(c)
    return out


def strip_tp_suffix(code: str) -> str:
    """Strip trailing T or P suffix from a course code (e.g., PCIT15T -> PCIT15)."""
    c = clean_course_code(code)
    if len(c) >= 4 and c[-1] in ("T", "P") and c[-2].isdigit():
        return c[:-1]
    return c


def normalize_title(title: str | None) -> str:
    """Normalize a course title for deterministic fuzzy comparison."""
    if not title:
        return ""
    s = str(title).lower().strip()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _clean_vertical(raw: str | None) -> str:
    """Clean PDF line-wrap artifacts inside NEP-Vertical labels (e.g., 'MDC_MD M' -> 'MDC_MDM')."""
    s = _clean_cell(raw)
    if not s:
        return ""
    # Rejoin broken underscore tokens like "MDC_MD M" or "HSSM_EE MC"
    s = re.sub(r"([A-Za-z0-9_])\s+([A-Za-z]{1,3})\b", r"\1\2", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Fix common line-break artifacts
    replacements = {
        "MDC_MD M": "MDC_MDM",
        "HSSM_EE MC": "HSSM_EEMC",
        "HSSM_AE C": "HSSM_AEC",
        "HSSM_VE C": "HSSM_VEC",
        "HSSM_IK S": "HSSM_IKS",
        "PC_PC C": "PC_PCC",
        "PC_PE C": "PC_PEC",
        "SC_VSE C": "SC_VSEC",
        "LLC_C C": "LLC_CC",
        "ELC_OJ T": "ELC_OJT",
    }
    for bad, good in replacements.items():
        if s.upper() == bad.upper():
            return good
    return s


def _parse_number(raw: Any) -> float | None:
    """Parse an integer/float from a PDF table cell; returns None for '-', '', or non-numeric strings."""
    s = _clean_cell(raw)
    if not s or s in ("-", "—", "–", "NA", "N/A", "nil", "Nil"):
        return None
    m = re.fullmatch(r"0*(\d+(?:\.\d+)?)", s)
    if m:
        val = float(m.group(1))
        return int(val) if val.is_integer() else val
    return None


def _parse_int(raw: Any) -> int | None:
    num = _parse_number(raw)
    if num is None:
        return None
    return int(round(num))


def _parse_semester_number(raw: Any) -> int | None:
    """Extract an integer semester (1..10) from strings like '5', 'V', 'Sem 5', 'Preferred Semester: V'."""
    s = _clean_cell(raw)
    if not s:
        return None
    # Single integer or Roman numeral
    if re.fullmatch(r"\d{1,2}", s):
        val = int(s)
        return val if 1 <= val <= 10 else None
    up = s.upper()
    if up in _ROMAN_MAP:
        return _ROMAN_MAP[up]
    # "Preferred Semester: V" or "Semester IV" or "Sem 5"
    m_rom = re.search(r"\bsem(?:ester)?\.?\s*[:\-]?\s*(VIII|VII|VI|IV|III|II|IX|I|V|X)\b", up)
    if m_rom and m_rom.group(1) in _ROMAN_MAP:
        return _ROMAN_MAP[m_rom.group(1)]
    m_dig = re.search(r"\bsem(?:ester)?\.?\s*[:\-]?\s*(\d{1,2})\b", up)
    if m_dig:
        val = int(m_dig.group(1))
        return val if 1 <= val <= 10 else None
    return None


def _is_course_code(val: str) -> bool:
    s = re.sub(r"\s+", "", val.strip().upper())
    return bool(_COURSE_CODE_RE.match(s) or _PLACEHOLDER_CODE_RE.match(s))


def _is_placeholder_code(code: str) -> bool:
    return bool(_PLACEHOLDER_CODE_RE.match(clean_course_code(code)))


def _read_pdf_bytes(pdf: str | Path | bytes | BinaryIO) -> bytes:
    if isinstance(pdf, bytes):
        return pdf
    if isinstance(pdf, (str, Path)):
        return Path(pdf).read_bytes()
    if hasattr(pdf, "read"):
        pos = None
        if hasattr(pdf, "tell"):
            try:
                pos = pdf.tell()
            except Exception:
                pos = None
        data = pdf.read()
        if pos is not None and hasattr(pdf, "seek"):
            try:
                pdf.seek(pos)
            except Exception:
                pass
        return data
    raise TypeError(f"Unsupported pdf input type: {type(pdf).__name__}")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Table classification & parsing (pdfplumber)
# ---------------------------------------------------------------------------


def _detect_catalogue_vertical_from_text(page_text: str, table_idx: int) -> str | None:
    """Best-effort detection of the vertical heading above a catalogue table."""
    matches: list[str] = []
    for line in (page_text or "").splitlines():
        low = line.strip().lower()
        if not low:
            continue
        # Match roman-numbered section headers like "iii. Programme Core Courses (PCC)"
        if re.match(r"^[ivx]+\.\s+", low) or "courses (" in low or low.endswith("courses"):
            for kw, code in _CATALOGUE_VERTICAL_HINTS:
                if kw in low:
                    matches.append(code)
                    break
    if not matches:
        return None
    if table_idx < len(matches):
        return matches[table_idx]
    return matches[-1]


def _is_summary_or_appendix_page(page_text: str) -> bool:
    low = (page_text or "").lower()
    if "vertical based credit allotment" in low:
        return True
    if "illustrative semester wise" in low and "credit distribution" in low:
        return True
    if "sub-category" in low and "credits /audit" in low:
        return True
    if "appendix-a" in low or "appendix-b" in low:
        return True
    if "guidelines for award of honours" in low or "guidelines for programme elective" in low:
        return True
    if "track: courses to be chosen" in low or "courses to be completed successfully" in low:
        return True
    return False


def _is_catalogue_header_rows(rows: list[list[str]]) -> tuple[bool, int, dict[str, int]]:
    """
    Detect a course catalogue table header and return (is_catalogue, data_start_row, col_map).
    Handles both 8-column standard tables and 9-column MDM tables (with 'Title of MDM').
    """
    if not rows:
        return False, 0, {}

    ncols = max(len(r) for r in rows)
    if ncols < 7 or ncols > 12:
        return False, 0, {}

    # Inspect the first up to 6 rows to locate header tokens
    header_end = 0
    combined_by_col = [""] * ncols
    saw_hours = False
    saw_credits = False
    saw_code_or_title = False

    for r_idx, row in enumerate(rows[:7]):
        joined = " ".join(row).lower()
        # Stop scanning header rows as soon as we see a real course row
        if any(_is_course_code(c) for c in row[1:4] if c):
            break
        if any(tok in joined for tok in ("hours per week", "theory", "practical", "tutorial")):
            saw_hours = True
        if "credit" in joined:
            saw_credits = True
        if "course" in joined or "code" in joined or "title" in joined or "name" in joined:
            saw_code_or_title = True
        for ci, val in enumerate(row):
            if val:
                combined_by_col[ci] = (combined_by_col[ci] + " " + val).strip()
        header_end = r_idx + 1

    if not (saw_hours and saw_credits and saw_code_or_title):
        return False, 0, {}

    # Map column indices from combined header text
    col_map: dict[str, int] = {}
    for ci, h in enumerate(combined_by_col):
        hl = re.sub(r"\s+", " ", h.lower())
        if "mdm" in hl or "title of" in hl:
            col_map["mdm_track"] = ci
        elif "code" in hl:
            col_map["code"] = ci
        elif "title" in hl or "course name" in hl or ("name" in hl and "mdm" not in hl):
            col_map["title"] = ci
        elif "theor" in hl:
            col_map["theory"] = ci
        elif "practic" in hl:
            col_map["practical"] = ci
        elif "tutor" in hl:
            col_map["tutorial"] = ci
        elif "credit" in hl:
            col_map["credits"] = ci
        elif "semest" in hl or "preferr" in hl:
            col_map["semester"] = ci

    # Fill standard defaults if a merged header cell obscured one sub-column
    if ncols == 8:
        col_map.setdefault("code", 1)
        col_map.setdefault("title", 2)
        col_map.setdefault("theory", 3)
        col_map.setdefault("practical", 4)
        col_map.setdefault("tutorial", 5)
        col_map.setdefault("credits", 6)
        col_map.setdefault("semester", 7)
    elif ncols == 9 and "mdm_track" in col_map:
        col_map.setdefault("code", 2)
        col_map.setdefault("title", 3)
        col_map.setdefault("theory", 4)
        col_map.setdefault("practical", 5)
        col_map.setdefault("tutorial", 6)
        col_map.setdefault("credits", 7)
        col_map.setdefault("semester", 8)

    if "code" in col_map and "credits" in col_map:
        return True, header_end, col_map
    return False, 0, {}


def _is_continuation_catalogue_table(rows: list[list[str]]) -> tuple[bool, dict[str, int]]:
    """Detect a headerless continuation catalogue table (e.g. Page 8 continuing Page 7)."""
    if not rows:
        return False, {}
    ncols = len(rows[0])
    if ncols not in (8, 9):
        return False, {}
    first = rows[0]
    # Standard 8-col continuation: [sr_no, code, title, theory, practical, tutorial, credits, sem]
    if ncols == 8 and re.fullmatch(r"\d+\.?", first[0]) and _is_course_code(first[1]):
        return True, {
            "code": 1,
            "title": 2,
            "theory": 3,
            "practical": 4,
            "tutorial": 5,
            "credits": 6,
            "semester": 7,
        }
    if ncols == 9 and _is_course_code(first[2]):
        return True, {
            "mdm_track": 1,
            "code": 2,
            "title": 3,
            "theory": 4,
            "practical": 5,
            "tutorial": 6,
            "credits": 7,
            "semester": 8,
        }
    return False, {}


def _is_wide_catalogue_table(rows: list[list[str]]) -> tuple[bool, int]:
    """Detect wide split-border catalogue tables (e.g. 22-column CC tables on Pages 17 & 19)."""
    if not rows:
        return False, 0
    ncols = max(len(r) for r in rows)
    if ncols <= 12:
        return False, 0
    header_joined = " ".join(" ".join(r) for r in rows[:4]).lower()
    if ("hours per week" in header_joined or "theor" in header_joined) and "credit" in header_joined:
        for r_idx, row in enumerate(rows[:6]):
            if any(_is_course_code(c) for c in row[:5] if c):
                return True, r_idx
        return True, 2
    return False, 0


def _parse_wide_catalogue_table(
    rows: list[list[str]],
    start_idx: int,
    page_no: int,
    catalogue_vertical: str | None,
) -> list[dict[str, Any]]:
    """Parse wide split-border catalogue tables by extracting ordered non-empty cells per row."""
    entries: list[dict[str, Any]] = []
    for row in rows[start_idx:]:
        non_empty = [c for c in row if c]
        if not non_empty:
            continue
        code_pos = next((i for i, c in enumerate(non_empty[:4]) if _is_course_code(c)), None)
        if code_pos is None:
            # Wrapped title continuation line
            if entries and len(non_empty) == 1 and not _parse_number(non_empty[0]):
                entries[-1]["title"] = (entries[-1]["title"] + " " + non_empty[0]).strip()
            continue
        rest = non_empty[code_pos:]
        if len(rest) < 6:
            continue
        raw_code = rest[0]
        code = clean_course_code(raw_code)
        title = rest[1]
        th = _parse_number(rest[2])
        pr = _parse_number(rest[3])
        tu = _parse_number(rest[4])
        cr = _parse_number(rest[5])
        sem_raw = rest[6] if len(rest) > 6 else ""
        entries.append({
            "code": code,
            "raw_code": raw_code,
            "title": title,
            "theory_hours": th if th is not None else 0,
            "practical_hours": pr if pr is not None else 0,
            "tutorial_hours": tu if tu is not None else 0,
            "practical_hours_note": None,
            "credits": cr,
            "preferred_semester": _parse_semester_number(sem_raw),
            "preferred_semester_raw": sem_raw,
            "catalogue_vertical": catalogue_vertical,
            "mdm_track": None,
            "source_page": page_no,
            "needs_review": False,
        })
    return entries


def _parse_catalogue_table(
    raw_table: list[list[Any]],
    page_no: int,
    catalogue_vertical: str | None,
    allow_continuation: bool,
) -> tuple[bool, list[dict[str, Any]]]:
    rows = [[_clean_cell(c) for c in (r or [])] for r in raw_table if r]
    if not rows:
        return False, []

    is_wide, wide_start = _is_wide_catalogue_table(rows)
    if is_wide:
        return True, _parse_wide_catalogue_table(rows, wide_start, page_no, catalogue_vertical)

    is_cat, start_idx, col_map = _is_catalogue_header_rows(rows)
    if not is_cat and allow_continuation:
        is_cont, cont_map = _is_continuation_catalogue_table(rows)
        if is_cont:
            is_cat, start_idx, col_map = True, 0, cont_map

    if not is_cat:
        return False, []

    entries: list[dict[str, Any]] = []
    current_mdm_track = ""

    for r_idx in range(start_idx, len(rows)):
        row = rows[r_idx]
        if not any(row):
            continue

        def _get(key: str) -> str:
            ci = col_map.get(key)
            if ci is None or ci >= len(row):
                return ""
            return row[ci]

        if "mdm_track" in col_map and _get("mdm_track"):
            current_mdm_track = _get("mdm_track")

        raw_code = _get("code")
        code = clean_course_code(raw_code)
        title = _get("title")
        if not code or not _is_course_code(raw_code):
            # Continuation of previous row's wrapped title if code is empty
            if entries and not raw_code and title and not _get("credits"):
                entries[-1]["title"] = (entries[-1]["title"] + " " + title).strip()
            continue

        th_raw = _get("theory")
        pr_raw = _get("practical")
        tu_raw = _get("tutorial")
        cr_raw = _get("credits")
        sem_raw = _get("semester")

        th = _parse_number(th_raw)
        pr = _parse_number(pr_raw)
        tu = _parse_number(tu_raw)
        cr = _parse_number(cr_raw)
        sem_num = _parse_semester_number(sem_raw)

        # Preserve raw hours string when non-weekly (e.g., "150 hrs (Total)")
        practical_hours_note = None
        if pr is None and pr_raw and pr_raw not in ("-", "—", "–", ""):
            practical_hours_note = pr_raw

        entries.append({
            "code": code,
            "raw_code": raw_code,
            "title": title,
            "theory_hours": th if th is not None else 0,
            "practical_hours": pr if pr is not None else 0,
            "tutorial_hours": tu if tu is not None else 0,
            "practical_hours_note": practical_hours_note,
            "credits": cr,
            "preferred_semester": sem_num,
            "preferred_semester_raw": sem_raw,
            "catalogue_vertical": catalogue_vertical,
            "mdm_track": current_mdm_track or None,
            "source_page": page_no,
            "needs_review": False,
        })

    return True, entries


def _is_assessment_table(rows: list[list[str]]) -> tuple[bool, int]:
    """
    Detect a semester/supplementary assessment table and return (is_assessment, data_start_row).
    Looks for 'Assessment' / 'ISA' / 'MSE' / 'ESE' / 'Total marks' / 'Head of Learning'.
    """
    if not rows:
        return False, 0

    saw_assessment = False
    saw_marks_cols = False
    saw_head_or_credits = False
    data_start = 0

    for r_idx, row in enumerate(rows[:9]):
        joined = " ".join(row).lower()
        # Stop as soon as we hit a course row
        if any(_is_course_code(c) for c in row[:5] if c):
            data_start = r_idx
            break
        if "assessment" in joined or "guidelines" in joined:
            saw_assessment = True
        if "isa" in joined and ("mse" in joined or "ese" in joined):
            saw_marks_cols = True
        if "head of" in joined or "learning" in joined or "credits" in joined or "nep-" in joined:
            saw_head_or_credits = True
        data_start = r_idx + 1

    if saw_marks_cols and (saw_assessment or saw_head_or_credits):
        return True, data_start
    return False, 0


def _collapse_wide_assessment_rows(
    data_rows: list[list[str]],
) -> tuple[list[list[str]], bool]:
    """
    For wide/split-border PDF tables (e.g., 20–22 columns on Pages 17, 19, 23, 24),
    keep only the active column indices that hold course/assessment data so every row
    aligns cleanly into its canonical 8 or 9 columns while preserving empty cells.
    Returns (normalized_rows, has_vertical_col).
    """
    if not data_rows:
        return [], False

    ncols = max(len(r) for r in data_rows)

    # Identify course rows (excluding Total Credits and note rows)
    course_rows = [
        r for r in data_rows
        if any(_is_course_code(c) for c in r[:5] if c)
        and "total credits" not in " ".join(r).lower()
    ]
    if not course_rows:
        return data_rows, ncols >= 9

    if ncols <= 10:
        # Check whether column 0 is NEP-Vertical or Course Code
        has_vertical = any(_is_course_code(r[1]) for r in course_rows if len(r) > 1 and r[1])
        return data_rows, has_vertical

    # Wide table: find all column indices that are non-empty in at least one course row
    active_cols = [
        ci for ci in range(ncols)
        if any(ci < len(r) and r[ci] != "" for r in course_rows)
    ]

    # Map every row (including Total Credits & note rows) onto active_cols
    collapsed: list[list[str]] = []
    for r in data_rows:
        joined_low = " ".join(r).lower()
        if "total credits" in joined_low:
            # Preserve label + numeric total cleanly
            nums = [c for c in r if _parse_number(c) is not None]
            collapsed.append(["Total Credits", nums[0] if nums else ""])
            continue
        if "inter-semester break" in joined_low or "marksheet" in joined_low:
            collapsed.append(["__NOTE__", " ".join(c for c in r if c)])
            continue
        collapsed.append([r[ci] if ci < len(r) else "" for ci in active_cols])

    # Determine if column 0 in collapsed course rows is NEP-Vertical
    collapsed_courses = [
        r for r in collapsed
        if r and r[0] not in ("Total Credits", "__NOTE__")
        and any(_is_course_code(c) for c in r[:3] if c)
    ]
    has_vertical = False
    if collapsed_courses:
        code_in_col0 = sum(1 for r in collapsed_courses if len(r) > 0 and _is_course_code(r[0]))
        code_in_col1 = sum(1 for r in collapsed_courses if len(r) > 1 and _is_course_code(r[1]))
        has_vertical = code_in_col1 > code_in_col0

    return collapsed, has_vertical


def _extract_semester_context(page_text: str) -> tuple[str, int | None, str]:
    """
    Inspect page text and return (table_kind, semester_number, semester_label).
    table_kind is one of: 'semester_main', 'summer_break', 'supplementary_assessment'.
    """
    txt = page_text or ""
    low = txt.lower()

    if "list of liberal learning" in low or "list of open elective" in low:
        return "supplementary_assessment", None, "Supplementary Course List"

    if "summer break" in low:
        if "second year" in low:
            return "summer_break", None, "Second Year - Summer Break (After Sem IV)"
        if "third year" in low:
            return "summer_break", None, "Third Year - Summer Break (After Sem VI)"
        return "summer_break", None, "Summer Break"

    m = re.search(r"Preferred\s+Semester\s*:\s*(VIII|VII|VI|IV|III|II|IX|I|V|X|\d{1,2})", txt, re.IGNORECASE)
    if m:
        raw_sem = m.group(1).upper()
        sem_num = _ROMAN_MAP.get(raw_sem) or (int(raw_sem) if raw_sem.isdigit() else None)
        return "semester_main", sem_num, f"Semester {raw_sem} ({sem_num})" if sem_num else f"Semester {raw_sem}"

    return "supplementary_assessment", None, "Assessment Table"


def _parse_assessment_table(
    raw_table: list[list[Any]],
    page_no: int,
    page_text: str,
) -> tuple[bool, dict[str, Any] | None]:
    rows = [[_clean_cell(c) for c in (r or [])] for r in raw_table if r]
    is_assess, data_start = _is_assessment_table(rows)
    if not is_assess:
        return False, None

    table_kind, sem_num, sem_label = _extract_semester_context(page_text)
    raw_data_rows = [r for r in rows[data_start:] if any(r)]
    norm_rows, has_vertical = _collapse_wide_assessment_rows(raw_data_rows)

    courses: list[dict[str, Any]] = []
    post_total_courses: list[dict[str, Any]] = []
    declared_total_credits: float | None = None
    after_total = False
    current_vertical = ""

    for row in norm_rows:
        if not row or not any(row):
            continue
        joined_low = " ".join(row).lower()

        if row[0] == "__NOTE__" or "inter-semester break" in joined_low or "marksheet" in joined_low:
            current_vertical = ""
            continue

        if "total credits" in joined_low:
            nums = [_parse_number(c) for c in row if _parse_number(c) is not None]
            if nums:
                declared_total_credits = nums[0]
            after_total = True
            current_vertical = ""
            continue

        # Parse course row
        if has_vertical:
            # Expected: [vertical, code, name, head, credits, isa, mse, ese, total]
            if len(row) < 8:
                continue
            v_cell = _clean_vertical(row[0])
            if v_cell:
                current_vertical = v_cell
            raw_code = row[1]
            name = row[2]
            head = row[3]
            cr_cell = row[4]
            isa_cell = row[5] if len(row) > 5 else ""
            mse_cell = row[6] if len(row) > 6 else ""
            ese_cell = row[7] if len(row) > 7 else ""
            tot_cell = row[8] if len(row) > 8 else ""
            # Handle rare 8-col row where vertical was omitted and code shifted to col 0
            if not _is_course_code(raw_code) and _is_course_code(row[0]):
                raw_code = row[0]
                name = row[1]
                head = row[2]
                cr_cell = row[3]
                isa_cell = row[4] if len(row) > 4 else ""
                mse_cell = row[5] if len(row) > 5 else ""
                ese_cell = row[6] if len(row) > 6 else ""
                tot_cell = row[7] if len(row) > 7 else ""
        else:
            # Expected 8 cols: [code, name, head, credits, isa, mse, ese, total]
            if len(row) < 7:
                continue
            raw_code = row[0]
            name = row[1]
            head = row[2]
            cr_cell = row[3]
            isa_cell = row[4] if len(row) > 4 else ""
            mse_cell = row[5] if len(row) > 5 else ""
            ese_cell = row[6] if len(row) > 6 else ""
            tot_cell = row[7] if len(row) > 7 else ""

        if not _is_course_code(raw_code):
            continue

        code = clean_course_code(raw_code)
        entry = {
            "code": code,
            "raw_code": raw_code,
            "title": name,
            "vertical": current_vertical or None,
            "head_of_learning": head,
            "credits": _parse_number(cr_cell),
            "isa": _parse_int(isa_cell),
            "mse": _parse_int(mse_cell),
            "ese": _parse_int(ese_cell),
            "total": _parse_int(tot_cell),
            "semester": sem_num,
            "semester_label": sem_label,
            "table_kind": table_kind,
            "is_placeholder": _is_placeholder_code(code),
            "post_total": after_total,
            "source_page": page_no,
            "needs_review": False,
        }

        if after_total:
            post_total_courses.append(entry)
        else:
            courses.append(entry)

    computed_credits = sum(float(c["credits"] or 0) for c in courses)
    if computed_credits.is_integer():
        computed_credits = int(computed_credits)

    matches = None
    if declared_total_credits is not None:
        matches = abs(float(computed_credits) - float(declared_total_credits)) < 1e-6

    return True, {
        "table_kind": table_kind,
        "semester": sem_num,
        "semester_label": sem_label,
        "page": page_no,
        "courses": courses,
        "post_total_courses": post_total_courses,
        "computed_credits": computed_credits,
        "declared_credits": declared_total_credits,
        "matches": matches,
    }


def _parse_elective_track_table(
    raw_table: list[list[Any]],
    page_no: int,
    last_seen_semester: int | None,
) -> list[dict[str, Any]]:
    """Parse 3-column elective/MDM list tables (Pages 25, 28, 31, 32) to associate electives with a semester."""
    rows = [[_clean_cell(c) for c in (r or [])] for r in raw_table if r]
    if not rows or max(len(r) for r in rows) != 3:
        return []
    header_text = " ".join(" ".join(r) for r in rows[:4]).lower()
    if "code" not in header_text and "specialization" not in header_text and "multidisciplinary" not in header_text:
        return []

    items: list[dict[str, Any]] = []
    current_track = ""
    for row in rows:
        if len(row) < 3:
            continue
        if row[2] and not any(k in row[2].lower() for k in ("specialization track", "multidisciplinary minor")):
            current_track = row[2]
        if _is_course_code(row[0]):
            items.append({
                "code": clean_course_code(row[0]),
                "title": row[1],
                "track": current_track or None,
                "semester": last_seen_semester,
                "source_page": page_no,
            })
    return items


# ---------------------------------------------------------------------------
# Optional LLM fallback (ONLY for pages pdfplumber cannot parse)
# ---------------------------------------------------------------------------


def _page_looks_like_course_table(page_text: str) -> bool:
    """Return True if a page appears to contain course catalogue or semester assessment data."""
    if not page_text or len(page_text.strip()) < 40:
        # Very low text might be a scanned image page
        return False
    if _is_summary_or_appendix_page(page_text):
        return False
    low = page_text.lower()
    if any(k in low for k in ("preamble", "table of contents", "vidyalankar institute of technology")):
        if "hours per week" not in low and "assessment" not in low:
            return False
    has_table_keywords = (
        ("hours per week" in low and "credits" in low)
        or ("course structure and assessment" in low)
        or ("isa" in low and "ese" in low and "credits" in low)
    )
    return has_table_keywords


def _llm_fallback_parse_page(page_text: str, page_no: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    """
    Fallback LLM extractor invoked ONLY when pdfplumber fails to extract tables from a
    page that appears to contain course catalogue or semester assessment tables.
    Every returned row is marked `needs_review = True`.
    Returns (catalogue_rows, assessment_rows, error_message).
    """
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        return [], [], "LLM fallback skipped (GROQ_API_KEY not configured)"

    try:
        from groq import Groq

        client = Groq(api_key=api_key)
        prompt = (
            "Extract all university course rows from the following Programme Structure PDF page text.\n"
            "Return STRICT JSON with keys `catalogue_rows` and `assessment_rows`.\n"
            "- Each `catalogue_rows` item: {code, title, theory_hours, practical_hours, tutorial_hours, credits, preferred_semester}.\n"
            "- Each `assessment_rows` item: {code, title, vertical, head_of_learning, credits, isa, mse, ese, total, semester}.\n"
            "Use null for missing numbers. Do NOT invent rows not present in the text.\n\n"
            f"PAGE {page_no} TEXT:\n{page_text[:6000]}"
        )
        resp = client.chat.completions.create(
            model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        raw = resp.choices[0].message.content or "{}"
        parsed = json.loads(raw)
        cat_out: list[dict[str, Any]] = []
        sem_out: list[dict[str, Any]] = []

        for item in parsed.get("catalogue_rows") or []:
            code = clean_course_code(item.get("code"))
            if not code:
                continue
            cat_out.append({
                "code": code,
                "raw_code": str(item.get("code") or code),
                "title": _clean_cell(item.get("title")),
                "theory_hours": _parse_number(item.get("theory_hours")) or 0,
                "practical_hours": _parse_number(item.get("practical_hours")) or 0,
                "tutorial_hours": _parse_number(item.get("tutorial_hours")) or 0,
                "practical_hours_note": None,
                "credits": _parse_number(item.get("credits")),
                "preferred_semester": _parse_semester_number(item.get("preferred_semester")),
                "preferred_semester_raw": str(item.get("preferred_semester") or ""),
                "catalogue_vertical": None,
                "mdm_track": None,
                "source_page": page_no,
                "needs_review": True,
            })

        for item in parsed.get("assessment_rows") or []:
            code = clean_course_code(item.get("code"))
            if not code:
                continue
            sem_out.append({
                "code": code,
                "raw_code": str(item.get("code") or code),
                "title": _clean_cell(item.get("title")),
                "vertical": _clean_vertical(item.get("vertical")) or None,
                "head_of_learning": _clean_cell(item.get("head_of_learning")),
                "credits": _parse_number(item.get("credits")),
                "isa": _parse_int(item.get("isa")),
                "mse": _parse_int(item.get("mse")),
                "ese": _parse_int(item.get("ese")),
                "total": _parse_int(item.get("total")),
                "semester": _parse_semester_number(item.get("semester")),
                "semester_label": f"Semester {item.get('semester')}" if item.get("semester") else "LLM Fallback",
                "table_kind": "semester_main",
                "is_placeholder": _is_placeholder_code(code),
                "post_total": False,
                "source_page": page_no,
                "needs_review": True,
            })

        return cat_out, sem_out, None
    except Exception as exc:
        logger.warning("LLM fallback failed on page %s: %s", page_no, exc)
        return [], [], f"LLM fallback error: {exc}"


# ---------------------------------------------------------------------------
# Index builder & disposable hash cache
# ---------------------------------------------------------------------------


def _cache_file_path(file_hash: str) -> Path:
    STRUCTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return STRUCTURE_CACHE_DIR / f"{file_hash}.json"


def load_cached_index(file_hash: str) -> dict[str, Any] | None:
    """Load a previously scanned index by PDF SHA-256 hash (memory first, then disposable disk cache)."""
    if not file_hash or not re.fullmatch(r"[0-9a-f]{64}", file_hash.lower()):
        return None
    key = file_hash.lower()
    cached = _INDEX_CACHE.get(key)
    if cached and cached.get("schema_version") == PARSER_SCHEMA_VERSION:
        return cached

    disk_path = _cache_file_path(key)
    if disk_path.exists():
        try:
            data = json.loads(disk_path.read_text(encoding="utf-8"))
            if data.get("schema_version") == PARSER_SCHEMA_VERSION:
                _INDEX_CACHE[key] = data
                return data
        except Exception as exc:
            logger.warning("Failed to read structure cache %s: %s", disk_path, exc)
    return None


def _save_cached_index(file_hash: str, index: dict[str, Any]) -> None:
    key = file_hash.lower()
    _INDEX_CACHE[key] = index
    try:
        _cache_file_path(key).write_text(json.dumps(index, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("Failed to persist disposable structure cache %s: %s", key, exc)


def build_structure_index(
    pdf: str | Path | bytes | BinaryIO,
    *,
    allow_llm_fallback: bool = True,
    use_cache: bool = True,
) -> tuple[dict[str, Any], bool]:
    """
    Parse every page of a Programme Structure PDF with `pdfplumber` and return
    `(index, was_cached)`.
    """
    pdf_bytes = _read_pdf_bytes(pdf)
    file_hash = _sha256_bytes(pdf_bytes)

    if use_cache:
        existing = load_cached_index(file_hash)
        if existing is not None:
            return existing, True

    catalogue_by_code: dict[str, dict[str, Any]] = {}
    semester_by_code: dict[str, dict[str, Any]] = {}
    supplementary_by_code: dict[str, dict[str, Any]] = {}
    placeholder_templates: dict[str, list[dict[str, Any]]] = {}
    elective_tracks_by_code: dict[str, dict[str, Any]] = {}
    semester_tables: list[dict[str, Any]] = []
    parse_failures: list[dict[str, Any]] = []
    llm_pages_used: list[int] = []

    last_catalogue_vertical: str | None = None
    last_was_catalogue = False
    last_main_semester: int | None = None
    total_pages = 0

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as doc:
        total_pages = len(doc.pages)
        for pno, page in enumerate(doc.pages, start=1):
            page_text = page.extract_text() or ""
            if _is_summary_or_appendix_page(page_text):
                last_was_catalogue = False
                continue

            raw_tables = page.extract_tables() or []
            page_extracted_any = False
            page_had_catalogue = False

            for t_idx, raw_table in enumerate(raw_tables):
                if not raw_table:
                    continue

                # 1. Try semester / supplementary assessment table first
                is_assess, sem_table = _parse_assessment_table(raw_table, pno, page_text)
                if is_assess and sem_table:
                    page_extracted_any = True
                    last_was_catalogue = False
                    if sem_table["table_kind"] in ("semester_main", "summer_break"):
                        semester_tables.append(sem_table)
                        if sem_table["semester"] is not None:
                            last_main_semester = sem_table["semester"]
                        for row in sem_table["courses"]:
                            if row["is_placeholder"]:
                                placeholder_templates.setdefault(row["code"], []).append(row)
                            elif row["code"] not in semester_by_code:
                                semester_by_code[row["code"]] = row
                        for row in sem_table["post_total_courses"]:
                            if not row["is_placeholder"] and row["code"] not in semester_by_code:
                                semester_by_code[row["code"]] = row
                    else:
                        for row in sem_table["courses"]:
                            if not row["is_placeholder"] and row["code"] not in supplementary_by_code:
                                supplementary_by_code[row["code"]] = row
                    continue

                # 2. Try course catalogue table
                cat_vert = _detect_catalogue_vertical_from_text(page_text, t_idx) or (
                    last_catalogue_vertical if last_was_catalogue else None
                )
                is_cat, cat_rows = _parse_catalogue_table(
                    raw_table,
                    pno,
                    catalogue_vertical=cat_vert,
                    allow_continuation=last_was_catalogue,
                )
                if is_cat:
                    page_extracted_any = True
                    page_had_catalogue = True
                    if cat_vert:
                        last_catalogue_vertical = cat_vert
                    for row in cat_rows:
                        # Keep first occurrence from the primary catalogue section (Pages 5-13)
                        if row["code"] not in catalogue_by_code:
                            catalogue_by_code[row["code"]] = row
                    continue

                # 3. Try elective track / MDM list table
                track_rows = _parse_elective_track_table(raw_table, pno, last_main_semester)
                if track_rows:
                    page_extracted_any = True
                    for item in track_rows:
                        elective_tracks_by_code.setdefault(item["code"], item)

            last_was_catalogue = page_had_catalogue

            # 4. If pdfplumber couldn't extract anything from a page that clearly looks like a
            #    course/semester table (or is a blank/scanned page after page 2), record a
            #    parse failure and optionally try LLM fallback (marking rows needs_review=True).
            is_scanned_suspect = (pno >= 3 and len(page_text.strip()) < 25 and not raw_tables)
            if (not page_extracted_any) and (_page_looks_like_course_table(page_text) or is_scanned_suspect):
                reason = (
                    "Scanned or image-only page (no extractable text/tables)"
                    if is_scanned_suspect
                    else "pdfplumber could not parse course/assessment table on page"
                )
                llm_attempted = False
                llm_used = False
                llm_error = None
                if allow_llm_fallback and page_text.strip():
                    llm_attempted = True
                    cat_llm, sem_llm, llm_error = _llm_fallback_parse_page(page_text, pno)
                    if cat_llm or sem_llm:
                        llm_used = True
                        llm_pages_used.append(pno)
                        for row in cat_llm:
                            catalogue_by_code.setdefault(row["code"], row)
                        for row in sem_llm:
                            semester_by_code.setdefault(row["code"], row)
                parse_failures.append({
                    "page": pno,
                    "reason": reason,
                    "llm_fallback_attempted": llm_attempted,
                    "llm_fallback_used": llm_used,
                    "llm_error": llm_error,
                })

    # Build unified searchable catalogue list merging catalogue + semester + supplementary entries
    all_codes = sorted(set(catalogue_by_code) | set(semester_by_code) | set(supplementary_by_code))
    unified_courses: dict[str, dict[str, Any]] = {}

    for code in all_codes:
        cat = catalogue_by_code.get(code)
        sem = semester_by_code.get(code) or supplementary_by_code.get(code)
        track = elective_tracks_by_code.get(code)

        # If elective/MDM course has no direct row in semester_by_code, match its placeholder template
        inferred_template = None
        if sem is None:
            inferred_template = _match_placeholder_template(code, cat, track, placeholder_templates)

        title = (
            (sem.get("title") if sem and sem.get("title") else None)
            or (cat.get("title") if cat and cat.get("title") else None)
            or (track.get("title") if track else "")
        )
        # Prefer semester table's NEP-Vertical (e.g. PC_PCC), else placeholder template, else catalogue heading
        vertical = (
            (sem.get("vertical") if sem and sem.get("vertical") else None)
            or (inferred_template.get("vertical") if inferred_template else None)
            or (cat.get("catalogue_vertical") if cat else None)
        )
        preferred_semester = (
            (sem.get("semester") if sem and sem.get("semester") is not None else None)
            or (cat.get("preferred_semester") if cat and cat.get("preferred_semester") is not None else None)
            or (track.get("semester") if track else None)
        )
        credits = (
            sem.get("credits")
            if (sem and sem.get("credits") is not None)
            else (cat.get("credits") if cat else None)
        )

        pages = sorted({
            p for p in [
                cat.get("source_page") if cat else None,
                sem.get("source_page") if sem else None,
                inferred_template.get("source_page") if inferred_template else None,
            ]
            if isinstance(p, int)
        })

        needs_review = bool((cat and cat.get("needs_review")) or (sem and sem.get("needs_review")))

        unified_courses[code] = {
            "code": code,
            "title": title,
            "normalized_title": normalize_title(title),
            "vertical": vertical,
            "theory_hours": cat.get("theory_hours") if cat else None,
            "practical_hours": cat.get("practical_hours") if cat else None,
            "tutorial_hours": cat.get("tutorial_hours") if cat else None,
            "practical_hours_note": cat.get("practical_hours_note") if cat else None,
            "credits": credits,
            "preferred_semester": preferred_semester,
            "preferred_semester_raw": cat.get("preferred_semester_raw") if cat else None,
            "head_of_learning": (sem or inferred_template or {}).get("head_of_learning"),
            "assessment": {
                "isa": (sem or inferred_template).get("isa"),
                "mse": (sem or inferred_template).get("mse"),
                "ese": (sem or inferred_template).get("ese"),
                "total": (sem or inferred_template).get("total"),
            } if (sem or inferred_template) else None,
            "assessment_inferred_from_template": bool(sem is None and inferred_template is not None),
            "catalogue_entry": cat,
            "semester_entry": sem,
            "source_pages": pages,
            "needs_review": needs_review,
        }

    semester_totals_summary = [
        {
            "semester": st["semester"],
            "semester_label": st["semester_label"],
            "table_kind": st["table_kind"],
            "page": st["page"],
            "computed_credits": st["computed_credits"],
            "declared_credits": st["declared_credits"],
            "matches": st["matches"],
            "course_count": len(st["courses"]),
            "post_total_courses": [
                {"code": c["code"], "title": c["title"], "credits": c["credits"]}
                for c in st["post_total_courses"]
            ],
        }
        for st in semester_tables
    ]

    index = {
        "schema_version": PARSER_SCHEMA_VERSION,
        "file_hash": file_hash,
        "total_pages": total_pages,
        "courses": unified_courses,
        "semester_totals": semester_totals_summary,
        "parse_failures": parse_failures,
        "llm_pages_used": llm_pages_used,
    }

    if use_cache:
        _save_cached_index(file_hash, index)

    return index, False


def _match_placeholder_template(
    code: str,
    cat: dict[str, Any] | None,
    track: dict[str, Any] | None,
    placeholder_templates: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    """Link concrete elective/MDM/CC/IKS/OEC codes to their semester placeholder template row."""
    c = clean_course_code(code)
    candidates: list[dict[str, Any]] = []
    if c.startswith("PEIT") and c.endswith("T"):
        candidates = placeholder_templates.get("PEITXXT", [])
    elif c.startswith("PEIT") and c.endswith("P"):
        candidates = placeholder_templates.get("PEITXXP", [])
    elif c.startswith("MDM") and not re.fullmatch(r"MDM0\d", c):
        candidates = placeholder_templates.get("MDMXX", [])
    elif c.startswith("OEC"):
        candidates = placeholder_templates.get("OECXX", [])
    elif c.startswith("IKS"):
        candidates = placeholder_templates.get("IKSXX", [])
    elif c.startswith("CC"):
        candidates = placeholder_templates.get("CCXX", [])

    if not candidates:
        return None
    target_sem = (track.get("semester") if track else None) or (cat.get("preferred_semester") if cat else None)
    if target_sem is not None:
        for row in candidates:
            if row.get("semester") == target_sem:
                return row
    return candidates[0]


# ---------------------------------------------------------------------------
# Course matching, paired lab discovery, prerequisite resolution & validation
# ---------------------------------------------------------------------------


AUTO_SELECT_SCORE_THRESHOLD = 0.78
AUTO_SELECT_MARGIN_THRESHOLD = 0.08


def _score_title_match(query_norm: str, candidate_norm: str, candidate_code: str, query_wants_lab: bool) -> float:
    if not query_norm or not candidate_norm:
        return 0.0
    # Strip short parenthetical acronyms like "(nlp)" if present
    cleaned_q = re.sub(r"\b[a-z]{2,6}$", "", query_norm).strip()
    if query_norm == candidate_norm or (cleaned_q and cleaned_q == candidate_norm):
        is_lab = candidate_code.endswith("P") or candidate_norm.endswith(" lab")
        if is_lab and not query_wants_lab:
            return 0.90
        return 1.0

    best_seq = difflib.SequenceMatcher(None, query_norm, candidate_norm).ratio()
    if cleaned_q and cleaned_q != query_norm:
        best_seq = max(best_seq, difflib.SequenceMatcher(None, cleaned_q, candidate_norm).ratio())

    q_tokens = set(query_norm.split())
    c_tokens = set(candidate_norm.split())
    inter = len(q_tokens & c_tokens)
    union = len(q_tokens | c_tokens) or 1
    jaccard = inter / union
    containment = (inter / len(q_tokens)) if q_tokens else 0.0

    # Stemmed / stopword-filtered comparison helps "Overview of Operating System" -> "Operating Systems"
    q_stem = _meaningful_tokens(query_norm)
    c_stem = _meaningful_tokens(candidate_norm)
    stem_score = 0.0
    if q_stem and c_stem:
        s_inter = len(q_stem & c_stem)
        s_cov_c = s_inter / len(c_stem)
        s_cov_q = s_inter / len(q_stem)
        stem_score = 0.60 * s_cov_c + 0.40 * s_cov_q

    score = max(
        0.45 * best_seq + 0.35 * jaccard + 0.20 * containment,
        0.35 * best_seq + 0.65 * stem_score if stem_score > 0 else 0.0,
    )
    # Boost exact substring containment of whole words
    if candidate_norm in query_norm or (cleaned_q and cleaned_q in candidate_norm):
        score = max(score, 0.92 if len(candidate_norm) >= 6 else 0.80)
    elif query_norm in candidate_norm:
        score = max(score, 0.80)
    # Penalty for Lab/Practical variants when query didn't ask for a lab
    is_lab = candidate_code.endswith("P") or candidate_norm.endswith(" lab")
    if is_lab and not query_wants_lab:
        score -= 0.14
    elif (not is_lab) and query_wants_lab:
        score -= 0.06
    return max(0.0, min(0.99, round(score, 4)))


def _candidate_summary(
    entry: dict[str, Any],
    score: float,
    signals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = {
        "code": entry["code"],
        "title": entry["title"],
        "vertical": entry.get("vertical"),
        "credits": entry.get("credits"),
        "preferred_semester": entry.get("preferred_semester"),
        "source_pages": entry.get("source_pages", []),
        "score": round(float(score), 4),
    }
    if signals:
        out["signals"] = signals
    return out


def _score_candidate_multisignal(
    entry: dict[str, Any],
    *,
    code_q: str,
    extracted_codes: list[str],
    title_queries: list[str],
    module_titles: list[str],
    semester_hint: int | None,
    credits_hint: float | None,
    wants_lab: bool,
    has_explicit_code_mismatch: bool,
) -> tuple[float, dict[str, Any]]:
    code = entry["code"]
    cand_norm = entry.get("normalized_title") or normalize_title(entry.get("title"))
    cand_stems = _meaningful_tokens(cand_norm)
    is_lab = code.endswith("P") or cand_norm.endswith(" lab")

    # 1. Code signal
    code_score = 0.0
    code_reason = None
    all_codes = ([code_q] if code_q else []) + [c for c in extracted_codes if c != code_q]
    for idx_c, cq in enumerate(all_codes):
        weight = 1.0 if idx_c == 0 and cq == code_q else 0.97
        base_q = strip_tp_suffix(cq)
        if code == cq:
            code_score = max(code_score, weight)
            code_reason = "exact_code"
        elif base_q and strip_tp_suffix(code) == base_q:
            if cq.endswith(("T", "P")) and code.endswith(("T", "P")) and cq[-1] != code[-1]:
                sc = 0.85 * weight  # clear margin under exact T/P code match
            else:
                sc = (0.94 if (not cq.endswith("P") and code.endswith("T")) else 0.88) * weight
            if sc > code_score:
                code_score = sc
                code_reason = "base_code"

    # 2. Title signal (explicit title & cleaned header lines)
    title_score = 0.0
    for t_idx, tq in enumerate(title_queries):
        if not tq:
            continue
        t_weight = 1.0 if t_idx == 0 else 0.92
        ts = _score_title_match(tq, cand_norm, code, wants_lab) * t_weight
        if ts > title_score:
            title_score = ts

    # 3. Module-titles signal (crucial when syllabus has no course header, e.g. os-syllabus.pdf)
    module_score = 0.0
    if module_titles and cand_stems:
        best_mod_cov = 0.0
        matched_stems_across_mods: set[str] = set()
        for m_norm in module_titles:
            m_stems = _meaningful_tokens(m_norm)
            if not m_stems:
                continue
            overlap = m_stems & cand_stems
            if overlap:
                matched_stems_across_mods |= overlap
                best_mod_cov = max(best_mod_cov, len(overlap) / len(cand_stems))
        total_cov = len(matched_stems_across_mods) / len(cand_stems)
        if total_cov > 0:
            raw_mod = 0.55 * total_cov + 0.45 * best_mod_cov
            # Scale into [0.0, 0.74] so module-only inferences trigger confirmation cards below 0.78
            module_score = round(min(0.74, raw_mod * 0.74), 4)
            if is_lab and not wants_lab:
                module_score = max(0.0, round(module_score - 0.14, 4))

    # 4. Semester & credits hints (+ theory bias)
    hint_bonus = 0.0
    sem_match = False
    cr_match = False
    if semester_hint is not None and entry.get("preferred_semester") is not None:
        if int(entry["preferred_semester"]) == int(semester_hint):
            hint_bonus += 0.03
            sem_match = True
    if credits_hint is not None and entry.get("credits") is not None:
        if abs(float(entry["credits"]) - float(credits_hint)) <= 0.1:
            hint_bonus += 0.02
            cr_match = True

    combined = max(code_score, title_score, module_score)
    if code_score > 0 and title_score > 0:
        combined = max(combined, min(1.0, combined + 0.02))
    if combined > 0:
        combined = min(1.0, combined + hint_bonus)

    # If syllabus carried an explicit non-matching course code (e.g. CE3051 vs PCIT15T),
    # scale below auto-select threshold while preserving relative candidate ordering.
    if has_explicit_code_mismatch and code_score < 0.80:
        combined = round(combined * 0.74, 4)

    signals = {
        "code": round(code_score, 4),
        "title": round(title_score, 4),
        "modules": round(module_score, 4),
        "semester_match": sem_match,
        "credits_match": cr_match,
        "code_mismatch": bool(has_explicit_code_mismatch and code_score < 0.80),
        "code_reason": code_reason,
    }
    return round(max(0.0, min(1.0, combined)), 4), signals


def _rank_candidates(
    courses: dict[str, dict[str, Any]],
    course_code: str | None,
    course_title: str | None,
    limit: int = 3,
    exclude_code: str | None = None,
    *,
    semester_hint: int | None = None,
    credits_hint: float | None = None,
    header_text: str | None = None,
    footer_text: str | None = None,
    module_titles: list[str] | None = None,
) -> list[tuple[float, dict[str, Any], dict[str, Any]]]:
    code_q = clean_course_code(course_code)
    extracted_codes = extract_candidate_codes_from_text("\n".join(filter(None, [header_text, footer_text])))

    explicit_code_in_catalogue = False
    for c_cand in ([code_q] if code_q else []) + extracted_codes:
        b = strip_tp_suffix(c_cand)
        if c_cand in courses or any(strip_tp_suffix(k) == b for k in courses):
            explicit_code_in_catalogue = True
            break
    has_explicit_code_mismatch = bool((code_q or extracted_codes) and not explicit_code_in_catalogue)

    raw_titles = [course_title or ""]
    if header_text:
        for ln in re.split(r"[\n|]+", header_text):
            ln_c = ln.strip()
            if ln_c and len(ln_c) >= 4:
                raw_titles.append(ln_c)
    title_queries = []
    seen_tq: set[str] = set()
    for t in raw_titles:
        nt = normalize_title(t)
        if nt and nt not in seen_tq:
            seen_tq.add(nt)
            title_queries.append(nt)

    mod_norms = [normalize_title(m) for m in (module_titles or []) if normalize_title(m)]
    all_text_check = " ".join(title_queries + mod_norms)
    wants_lab = bool("lab" in all_text_check.split() or "practical" in all_text_check.split())

    scored: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
    for code, entry in courses.items():
        if exclude_code and code == exclude_code:
            continue
        score, signals = _score_candidate_multisignal(
            entry,
            code_q=code_q,
            extracted_codes=extracted_codes,
            title_queries=title_queries,
            module_titles=mod_norms,
            semester_hint=semester_hint,
            credits_hint=credits_hint,
            wants_lab=wants_lab,
            has_explicit_code_mismatch=has_explicit_code_mismatch,
        )
        scored.append((score, signals, entry))

    scored.sort(key=lambda item: (-item[0], -item[1]["code"], -item[1]["title"], -item[1]["modules"], item[2]["code"]))
    return scored[:limit]


def _find_paired_lab(courses: dict[str, dict[str, Any]], matched: dict[str, Any]) -> dict[str, Any] | None:
    """For a theory course ending in T (e.g. PCIT15T), find its paired practical course (PCIT15P)."""
    code = matched["code"]
    if len(code) >= 4 and code.endswith("T") and code[-2].isdigit():
        lab_code = code[:-1] + "P"
        return courses.get(lab_code)
    return None


def _public_course_dict(entry: dict[str, Any] | None) -> dict[str, Any] | None:
    if not entry:
        return None
    return {
        "code": entry["code"],
        "title": entry["title"],
        "vertical": entry.get("vertical"),
        "theory_hours": entry.get("theory_hours"),
        "practical_hours": entry.get("practical_hours"),
        "tutorial_hours": entry.get("tutorial_hours"),
        "practical_hours_note": entry.get("practical_hours_note"),
        "credits": entry.get("credits"),
        "preferred_semester": entry.get("preferred_semester"),
        "preferred_semester_raw": entry.get("preferred_semester_raw"),
        "head_of_learning": entry.get("head_of_learning"),
        "source_pages": entry.get("source_pages", []),
        "needs_review": bool(entry.get("needs_review", False)),
    }


def _parse_code_list(raw: list[str] | str | None) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
    else:
        # Extract either comma/semicolon-separated items or embedded course codes
        parts = [p.strip() for p in re.split(r"[,;\n]+", str(raw)) if p.strip()]
        items = parts
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        # Check if item itself is a code, or contains a course code like "VSEC01T (Structured Programming)"
        m = re.search(r"\b([A-Z]{2,7}\d{1,3}[TP]?)\b", item.upper())
        token = clean_course_code(m.group(1)) if m else item.strip()
        key = token.upper()
        if key and key not in seen:
            seen.add(key)
            out.append(token)
    return out


def _resolve_prerequisite_list(
    codes_or_titles: list[str] | str | None,
    courses: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    resolved: list[dict[str, Any]] = []
    for item in _parse_code_list(codes_or_titles):
        cleaned = clean_course_code(item)
        matched = courses.get(cleaned)
        if not matched:
            # Try ignoring T/P suffix (preferring theory)
            base = strip_tp_suffix(cleaned)
            matched = courses.get(base + "T") or courses.get(base) or courses.get(base + "P")
        if not matched:
            # Try exact normalized title match
            q_norm = normalize_title(item)
            for entry in courses.values():
                if entry.get("normalized_title") == q_norm:
                    matched = entry
                    break
        if matched:
            resolved.append({
                "input": item,
                "code": matched["code"],
                "title": matched["title"],
                "semester": matched.get("preferred_semester"),
                "credits": matched.get("credits"),
                "vertical": matched.get("vertical"),
                "source_pages": matched.get("source_pages", []),
                "found": True,
            })
        else:
            resolved.append({
                "input": item,
                "code": cleaned if _is_course_code(cleaned) else item,
                "title": None,
                "semester": None,
                "credits": None,
                "vertical": None,
                "source_pages": [],
                "found": False,
            })
    return resolved


def validate_extracted_course(
    course: dict[str, Any] | None,
    paired_lab: dict[str, Any] | None,
    assessment: dict[str, Any],
    *,
    catalogue_entry: dict[str, Any] | None = None,
    semester_entry: dict[str, Any] | None = None,
    paired_catalogue_entry: dict[str, Any] | None = None,
    paired_semester_entry: dict[str, Any] | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """
    Validate extracted (or faculty-edited) course facts:
      1. credits == theory + tutorial + 0.5 * practical
      2. ISA + MSE + ESE == total (for theory and paired practical)
      3. catalogue credits == semester table credits
    Returns `(warnings, validation_details)`.
    """
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []

    if not course:
        return warnings, {
            "credit_formula_ok": None,
            "assessment_sum_ok": None,
            "catalogue_semester_credits_ok": None,
            "checks": [],
        }

    credit_ok = True
    assess_ok = True
    cat_sem_ok = True

    def _check_credit_formula(c_obj: dict[str, Any], label: str) -> None:
        nonlocal credit_ok
        th = c_obj.get("theory_hours")
        pr = c_obj.get("practical_hours")
        tu = c_obj.get("tutorial_hours")
        cr = c_obj.get("credits")
        if c_obj.get("practical_hours_note"):
            checks.append({
                "check": f"credit_formula:{label}",
                "ok": True,
                "detail": f"Non-weekly hours ({c_obj['practical_hours_note']}); weekly credit formula skipped.",
            })
            return
        if cr is None or (th is None and pr is None and tu is None):
            return
        expected = float(th or 0) + float(tu or 0) + 0.5 * float(pr or 0)
        ok = abs(expected - float(cr)) < 1e-6
        checks.append({
            "check": f"credit_formula:{label}",
            "ok": ok,
            "expected": expected,
            "actual": cr,
        })
        if not ok:
            credit_ok = False
            warnings.append(
                f"Credit formula mismatch for {c_obj.get('code', label)}: "
                f"theory ({th or 0}) + tutorial ({tu or 0}) + 0.5 × practical ({pr or 0}) = {expected:g}, "
                f"but credits = {cr}."
            )

    def _check_assessment_sum(a_obj: dict[str, Any] | None, label: str) -> None:
        nonlocal assess_ok
        if not a_obj:
            return
        total = a_obj.get("total")
        if total is None:
            return
        isa = a_obj.get("isa") or 0
        mse = a_obj.get("mse") or 0
        ese = a_obj.get("ese") or 0
        computed = isa + mse + ese
        ok = computed == total
        checks.append({
            "check": f"assessment_sum:{label}",
            "ok": ok,
            "expected": total,
            "actual": computed,
        })
        if not ok:
            assess_ok = False
            warnings.append(
                f"Assessment total mismatch for {label}: "
                f"ISA ({isa}) + MSE ({mse}) + ESE ({ese}) = {computed}, but Total = {total}."
            )

    def _check_cat_vs_sem(cat_e: dict[str, Any] | None, sem_e: dict[str, Any] | None, label: str) -> None:
        nonlocal cat_sem_ok
        if not cat_e or not sem_e:
            return
        cat_cr = cat_e.get("credits")
        sem_cr = sem_e.get("credits")
        if cat_cr is not None and sem_cr is not None:
            ok = abs(float(cat_cr) - float(sem_cr)) < 1e-6
            checks.append({
                "check": f"catalogue_vs_semester_credits:{label}",
                "ok": ok,
                "catalogue_credits": cat_cr,
                "semester_credits": sem_cr,
            })
            if not ok:
                cat_sem_ok = False
                warnings.append(
                    f"Catalogue vs semester credit mismatch for {label}: "
                    f"catalogue lists {cat_cr} credits (p.{cat_e.get('source_page')}), "
                    f"semester table lists {sem_cr} credits (p.{sem_e.get('source_page')})."
                )
        cat_sem = cat_e.get("preferred_semester")
        sem_sem = sem_e.get("semester")
        if cat_sem is not None and sem_sem is not None and cat_sem != sem_sem:
            warnings.append(
                f"Preferred semester discrepancy for {label}: "
                f"catalogue lists Sem {cat_sem} (p.{cat_e.get('source_page')}), "
                f"but course appears in Semester {sem_sem} table (p.{sem_e.get('source_page')})."
            )

    _check_credit_formula(course, course.get("code") or "course")
    if paired_lab:
        _check_credit_formula(paired_lab, paired_lab.get("code") or "paired_lab")

    _check_assessment_sum(assessment.get("theory"), f"{course.get('code', 'course')} (Theory)")
    if paired_lab or assessment.get("practical"):
        lab_label = f"{paired_lab.get('code', 'Lab')} (Practical)" if paired_lab else "Practical"
        _check_assessment_sum(assessment.get("practical"), lab_label)

    _check_cat_vs_sem(catalogue_entry, semester_entry, course.get("code") or "course")
    if paired_lab:
        _check_cat_vs_sem(paired_catalogue_entry, paired_semester_entry, paired_lab.get("code") or "paired_lab")

    if course.get("needs_review") or (paired_lab and paired_lab.get("needs_review")):
        warnings.append("One or more rows were extracted via LLM fallback and are marked 'needs review'.")

    return warnings, {
        "credit_formula_ok": credit_ok,
        "assessment_sum_ok": assess_ok,
        "catalogue_semester_credits_ok": cat_sem_ok,
        "checks": checks,
    }


def _assemble_scan_result(
    index: dict[str, Any],
    *,
    matched: dict[str, Any] | None,
    confidence: str,
    match_score: float,
    candidates: list[dict[str, Any]],
    was_cached: bool,
    prerequisite_codes: list[str] | str | None = None,
    prerequisite_for_codes: list[str] | str | None = None,
) -> dict[str, Any]:
    courses = index["courses"]
    paired_raw = _find_paired_lab(courses, matched) if matched else None

    course_pub = _public_course_dict(matched)
    paired_pub = _public_course_dict(paired_raw)

    # Build assessment dict: theory + practical
    theory_assess = None
    practical_assess = None
    if matched:
        is_practical_only = (
            matched["code"].endswith("P")
            or (matched.get("head_of_learning") or "").strip().lower() == "practical"
        )
        if is_practical_only and not paired_raw:
            practical_assess = matched.get("assessment")
        else:
            theory_assess = matched.get("assessment")
    if paired_raw:
        practical_assess = paired_raw.get("assessment")

    assessment = {
        "theory": theory_assess,
        "practical": practical_assess,
    }

    prereqs_resolved = {
        "prerequisites": _resolve_prerequisite_list(prerequisite_codes, courses),
        "prerequisite_for": _resolve_prerequisite_list(prerequisite_for_codes, courses),
    }

    source_pages: set[int] = set()
    if course_pub:
        source_pages.update(course_pub.get("source_pages") or [])
    if paired_pub:
        source_pages.update(paired_pub.get("source_pages") or [])
    for bucket in ("prerequisites", "prerequisite_for"):
        for pr in prereqs_resolved[bucket]:
            source_pages.update(pr.get("source_pages") or [])

    warnings, validation = validate_extracted_course(
        course_pub,
        paired_pub,
        assessment,
        catalogue_entry=matched.get("catalogue_entry") if matched else None,
        semester_entry=matched.get("semester_entry") if matched else None,
        paired_catalogue_entry=paired_raw.get("catalogue_entry") if paired_raw else None,
        paired_semester_entry=paired_raw.get("semester_entry") if paired_raw else None,
    )

    if matched and matched.get("assessment_inferred_from_template"):
        warnings.append(
            f"Assessment marks for {matched['code']} were inferred from the semester elective/MDM placeholder table."
        )
    if confidence == "not_found":
        warnings.append("Course was not found in the uploaded Programme Structure PDF. Review candidates or search manually.")
    elif confidence == "ambiguous":
        warnings.append("Course could not be matched with high certainty. Confirm one of the top candidates below.")
    elif confidence in ("base_code", "fuzzy_title", "multi_signal"):
        warnings.append(
            f"Matched via {confidence.replace('_', ' ')} (score {match_score:.2f}). Please verify it is the right course."
        )

    return {
        "file_hash": index["file_hash"],
        "cached": was_cached,
        "course": course_pub,
        "paired_lab_course": paired_pub,
        "assessment": assessment,
        "prerequisites_resolved": prereqs_resolved,
        "source_pages": sorted(source_pages),
        "confidence": confidence,
        "match_score": round(float(match_score), 4),
        "match_threshold": AUTO_SELECT_SCORE_THRESHOLD,
        "match_margin": AUTO_SELECT_MARGIN_THRESHOLD,
        "candidates": candidates,
        "warnings": warnings,
        "validation": validation,
        "semester_totals": index.get("semester_totals", []),
        "parse_failures": index.get("parse_failures", []),
        "catalogue_count": len(courses),
        "needs_review": bool(
            (course_pub and course_pub.get("needs_review"))
            or (paired_pub and paired_pub.get("needs_review"))
            or confidence != "exact_code"
        ),
    }


# ---------------------------------------------------------------------------
# Public Scanner API
# ---------------------------------------------------------------------------


def scan_structure(
    pdf: str | Path | bytes | BinaryIO,
    course_code: str | None = None,
    course_title: str | None = None,
    *,
    prerequisite_codes: list[str] | str | None = None,
    prerequisite_for_codes: list[str] | str | None = None,
    semester_hint: int | None = None,
    credits_hint: float | None = None,
    header_text: str | None = None,
    footer_text: str | None = None,
    module_titles: list[str] | None = None,
    allow_llm_fallback: bool = True,
    use_cache: bool = True,
) -> dict[str, Any]:
    """
    Scan a Programme Structure PDF and extract structured course, paired lab,
    assessment, resolved prerequisite, source page, validation, and candidate facts.
    """
    index, was_cached = build_structure_index(
        pdf,
        allow_llm_fallback=allow_llm_fallback,
        use_cache=use_cache,
    )
    return match_course_in_index(
        index,
        course_code=course_code,
        course_title=course_title,
        prerequisite_codes=prerequisite_codes,
        prerequisite_for_codes=prerequisite_for_codes,
        semester_hint=semester_hint,
        credits_hint=credits_hint,
        header_text=header_text,
        footer_text=footer_text,
        module_titles=module_titles,
        was_cached=was_cached,
    )


def match_course_in_index(
    index: dict[str, Any],
    *,
    course_code: str | None = None,
    course_title: str | None = None,
    prerequisite_codes: list[str] | str | None = None,
    prerequisite_for_codes: list[str] | str | None = None,
    semester_hint: int | None = None,
    credits_hint: float | None = None,
    header_text: str | None = None,
    footer_text: str | None = None,
    module_titles: list[str] | None = None,
    was_cached: bool = True,
) -> dict[str, Any]:
    """
    Match a course inside an already-parsed structure index using multi-signal scoring:
      - tolerant course code (explicit code, spaced/dashed forms, header/footer extraction)
      - normalized + stemmed title fuzzy match
      - module-title stem overlap
      - semester & credit hints
    Auto-selects when `best_score >= AUTO_SELECT_SCORE_THRESHOLD (0.78)` AND
    `(best_score - second_score) >= AUTO_SELECT_MARGIN_THRESHOLD (0.08)` (or exact code hit).
    """
    courses: dict[str, dict[str, Any]] = index.get("courses") or {}
    code_q = clean_course_code(course_code)

    matched: dict[str, Any] | None = None
    confidence = "not_found"
    match_score = 0.0
    candidates: list[dict[str, Any]] = []

    ranked = _rank_candidates(
        courses,
        course_code,
        course_title,
        limit=3,
        semester_hint=semester_hint,
        credits_hint=credits_hint,
        header_text=header_text,
        footer_text=footer_text,
        module_titles=module_titles,
    )
    candidates = [_candidate_summary(e, s, sig) for s, sig, e in ranked]

    # 1. Exact explicit code match
    if code_q and code_q in courses:
        matched = courses[code_q]
        confidence = "exact_code"
        match_score = 1.0
    else:
        # 2. Explicit base code T/P match when theory vs lab is clear
        if code_q:
            base_q = strip_tp_suffix(code_q)
            base_matches = [
                entry for c, entry in courses.items()
                if strip_tp_suffix(c) == base_q
            ]
            if base_matches:
                base_matches.sort(
                    key=lambda e: (
                        0 if e["code"] == base_q else (1 if e["code"].endswith("T") else 2),
                        e["code"],
                    )
                )
                matched = base_matches[0]
                confidence = "base_code"
                match_score = 0.94

    # 3. Multi-signal auto-selection check (score >= threshold AND clear margin over runner-up)
    if matched is None and ranked:
        top_score, top_sig, top_entry = ranked[0]
        second_score = ranked[1][0] if len(ranked) > 1 else 0.0
        margin = top_score - second_score
        if top_score >= AUTO_SELECT_SCORE_THRESHOLD and (len(ranked) == 1 or margin >= AUTO_SELECT_MARGIN_THRESHOLD):
            matched = top_entry
            match_score = top_score
            if top_sig.get("code", 0.0) >= 0.96:
                confidence = "exact_code"
            elif top_sig.get("code_reason") == "base_code" and top_sig.get("code", 0.0) >= 0.85:
                confidence = "base_code"
            elif top_sig.get("title", 0.0) >= 0.999:
                confidence = "exact_title"
            elif top_sig.get("title", 0.0) > 0:
                confidence = "fuzzy_title"
            else:
                confidence = "multi_signal"
        else:
            confidence = "ambiguous" if top_score >= 0.45 else "not_found"
            match_score = top_score

    return _assemble_scan_result(
        index,
        matched=matched,
        confidence=confidence,
        match_score=match_score,
        candidates=candidates,
        was_cached=was_cached,
        prerequisite_codes=prerequisite_codes,
        prerequisite_for_codes=prerequisite_for_codes,
    )


def search_scanned_catalogue(
    file_hash: str,
    query: str = "",
    limit: int = 15,
    *,
    course_code: str | None = None,
    course_title: str | None = None,
    semester_hint: int | None = None,
    credits_hint: float | None = None,
    header_text: str | None = None,
    footer_text: str | None = None,
    module_titles: list[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Search the cached scanned catalogue by code or title sorted by relevance
    (never alphabetically when query or syllabus hints are present).
    """
    index = load_cached_index(file_hash)
    if not index:
        return []
    courses: dict[str, dict[str, Any]] = index.get("courses") or {}
    q_raw = (query or "").strip()
    has_hints = any([course_code, course_title, header_text, footer_text, module_titles])
    if not q_raw:
        if has_hints:
            ranked = _rank_candidates(
                courses,
                course_code,
                course_title,
                limit=limit,
                semester_hint=semester_hint,
                credits_hint=credits_hint,
                header_text=header_text,
                footer_text=footer_text,
                module_titles=module_titles,
            )
            return [_candidate_summary(e, s, sig) for s, sig, e in ranked if s > 0.0][:limit] or [
                _candidate_summary(e, s, sig) for s, sig, e in ranked
            ]
        ordered = sorted(
            courses.values(),
            key=lambda e: (e.get("preferred_semester") or 99, e["code"]),
        )
        return [_candidate_summary(e, 0.0) for e in ordered[:limit]]

    q_code = clean_course_code(q_raw)
    q_norm = normalize_title(q_raw)
    wants_lab = ("lab" in q_norm.split() or "practical" in q_norm.split())

    scored: list[tuple[float, dict[str, Any]]] = []
    for code, entry in courses.items():
        score = 0.0
        if q_code and q_code == code:
            score = 1.0
        elif q_code and code.startswith(q_code):
            score = 0.95
        elif q_code and q_code in code:
            score = 0.88
        t_score = _score_title_match(q_norm, entry.get("normalized_title", ""), code, wants_lab)
        if q_norm and q_norm in entry.get("normalized_title", ""):
            t_score = max(t_score, 0.90)
        best = max(score, t_score)
        if best >= 0.25:
            scored.append((best, entry))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["code"]))
    return [_candidate_summary(e, s) for s, e in scored[:limit]]


def select_course_from_cached_structure(
    file_hash: str,
    course_code: str,
    *,
    prerequisite_codes: list[str] | str | None = None,
    prerequisite_for_codes: list[str] | str | None = None,
) -> dict[str, Any] | None:
    """Select an exact course from the cached index without re-parsing the PDF."""
    index = load_cached_index(file_hash)
    if not index:
        return None
    return match_course_in_index(
        index,
        course_code=course_code,
        prerequisite_codes=prerequisite_codes,
        prerequisite_for_codes=prerequisite_for_codes,
        was_cached=True,
    )
