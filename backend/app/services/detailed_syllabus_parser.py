"""
Input syllabus parser, module-hours validator, and existing Detailed Syllabus (.docx) importer.

Supports:
1. Parsing faculty-supplied syllabus content (.docx, .pdf, .txt, or pasted text) into
   structured modules (number, title, topics, hours, self-learning topics) plus optional
   books, online links, practicals, and prerequisite codes.
2. Strict module-hours validation: total hours MUST equal `theory_hours_per_week * 15`
   (e.g., 2 -> 30, 3 -> 45). Offers an exact integer proportional fix on mismatch, or
   distributes equally by topic count ("proposed - please confirm") when hours are absent.
3. Importing an existing VIT Detailed Syllabus (.docx) into the Studio JSON schema,
   extracting header, scheme, COs, modules/hours, CO->LO->PI rows, books, links, and
   annexure, recomputing CO-PO / CO-PSO matrices from LO-PI tags via `compute_mappings`,
   and emitting cell-level warnings whenever recomputed matrices differ from the document.
"""

from __future__ import annotations

import hashlib
import io
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import docx
import pdfplumber
from docx.oxml.ns import qn

from app.services.catalogue_service import get_catalogue
from app.services.generators.base_generator import classify_bloom_from_verb
from app.services.mapping_engine import compute_mappings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clean_text(s: Any) -> str:
    if s is None:
        return ""
    return re.sub(r"[ \t]+", " ", str(s).replace("\r", "")).strip()


def _clean_line(s: Any) -> str:
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s)).strip()


_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def _roman_or_int(val: Any) -> Optional[int]:
    """Convert Arabic digit string or Roman numeral (I..XC) to int."""
    s = _clean_line(val).upper()
    if not s:
        return None
    if s.isdigit():
        n = int(s)
        return n if n > 0 else None
    if not re.match(r"^[IVXL]+$", s):
        return None
    total = 0
    prev = 0
    for ch in reversed(s):
        v = _ROMAN_VALUES.get(ch, 0)
        if v < prev:
            total -= v
        else:
            total += v
            prev = v
    return total if 1 <= total <= 50 else None


def _parse_int(val: Any) -> Optional[int]:
    s = _clean_line(val)
    if not s or s in ("-", "--", "—", "–", "NA", "N/A", "NIL"):
        return None
    m = re.search(r"\d+", s)
    if m:
        return int(m.group(0))
    return _roman_or_int(s)


def _split_topics(content: str) -> List[str]:
    """Split module content text into individual topic items (handles both uppercase and lowercase topics)."""
    if not content:
        return []
    body = re.split(r"(?i)\bself[-\s]*learning\s+topics?\s*:", content)[0]
    body = re.split(r"(?i)\blearning\s+outcomes?\s*:", body)[0]
    raw_parts = re.split(r"[\n;•]+|\s*,\s*", body)
    topics: List[str] = []
    for part in raw_parts:
        t = re.sub(r"^[\-\*\d\.\)\s]+", "", part).strip(" .,:;")
        if len(t) >= 2 and not is_syllabus_metadata_line(t):
            topics.append(t)
    return topics


_METADATA_OR_FOOTER_PATTERNS = [
    re.compile(r"\bcourse\s*(?:code|name|title)\s*:", re.IGNORECASE),
    re.compile(r"\b(?:total\s*)?(?:theory|practical|tutorial|contact)?\s*hours?\s*:\s*\d+", re.IGNORECASE),
    re.compile(r"\bl[-\s]*t[-\s]*p\s*:", re.IGNORECASE),
    re.compile(r"\bpre-?requisites?\s*:", re.IGNORECASE),
    re.compile(r"^\s*credits?\s*:\s*\d+", re.IGNORECASE),
    re.compile(r"^\s*semester\s*:\s*[0-9IVX]+", re.IGNORECASE),
    re.compile(r"\bcredits?\b.*\|\s*(?:theory|practical|tutorial)", re.IGNORECASE),
    re.compile(r"\|\s*(?:theory|practical|tutorial)\s*\|", re.IGNORECASE),
    re.compile(r"\bsource\s*:\s*vit\b", re.IGNORECASE),
    re.compile(r"\bvit\s+official\b.*\bsyllabus\b", re.IGNORECASE),
    re.compile(r"^(?:first|second|third|fourth)\s+year\s+b\.?tech\b", re.IGNORECASE),
    re.compile(r"^\s*(?:detailed\s+)?syllabus\s*$", re.IGNORECASE),
    re.compile(r"^\s*programme\s+structure\b", re.IGNORECASE),
    re.compile(r"^\s*department\s+of\b", re.IGNORECASE),
    re.compile(r"^\s*page\s+\d+(?:\s+of\s+\d+)?\s*$", re.IGNORECASE),
    re.compile(r"^\s*[A-Z]{2,6}\d{2,4}[A-Z]?\s*$"),
]


def is_syllabus_metadata_line(line: str) -> bool:
    """True when a line is a document header, course metadata bar, or page footer rather than module content."""
    s = _clean_line(line)
    if not s:
        return False
    # Handle merged inline header+source strings such as "Course Code: PEIT29T | Theory | 2 Credits Source: VIT..."
    if any(p.search(s) for p in _METADATA_OR_FOOTER_PATTERNS):
        return True
    if "|" in s and ("credit" in s.lower() or "theory" in s.lower() or "code" in s.lower()):
        return True
    return False


def sanitize_module_text(raw_content: str) -> str:
    """Strip document headers/footers/course-code banners from module content strings."""
    if not raw_content:
        return ""
    kept: List[str] = []
    # Split on newlines and before inline metadata banners like "Course Code: ..."
    normalized = re.sub(r"(?i)\s+(?=Course\s+Code\s*:|Source\s*:\s*VIT)", "\n", str(raw_content))
    for seg in normalized.splitlines():
        s = _clean_line(seg)
        if not s or is_syllabus_metadata_line(s):
            continue
        kept.append(s)
    return "\n".join(kept).strip()


def _extract_self_learning(content: str) -> str:
    m = re.search(
        r"(?is)self[-\s]*learning\s+topics?\s*:\s*(.+?)(?=\n\s*learning\s+outcomes?\s*:|\Z)",
        content or "",
    )
    if not m:
        return ""
    return _clean_line(m.group(1))


def _strip_self_learning_and_los(content: str) -> str:
    body = re.split(r"(?i)\bself[-\s]*learning\s+topics?\s*:", content or "")[0]
    body = re.split(r"(?i)\blearning\s+outcomes?\s*:", body)[0]
    return _clean_line(body)


def _extract_hyperlinks_from_paragraph(para: docx.text.paragraph.Paragraph) -> List[Tuple[str, str]]:
    """Return list of (display_text, url) for all Word hyperlinks in a paragraph."""
    results: List[Tuple[str, str]] = []
    part = para.part
    for hlink in para._p.findall(qn("w:hyperlink")):
        r_id = hlink.get(qn("r:id"))
        url = ""
        if r_id and r_id in part.rels:
            url = str(part.rels[r_id].target_ref or "").strip()
        text = "".join(t.text or "" for t in hlink.findall(".//" + qn("w:t"))).strip()
        if url:
            results.append((text or url, url))
    return results


def _normalize_fraction(val: str) -> str:
    s = _clean_line(val)
    if not s or s in ("-", "--", "—", "–", "NA", "0"):
        return ""
    if s.startswith("0/"):
        return ""
    return s


# ---------------------------------------------------------------------------
# 1. Strict Module Hours Validation & Proportional Fix
# ---------------------------------------------------------------------------


def _largest_remainder_allocate(weights: List[float], target_total: int, min_each: int = 1) -> List[int]:
    """Allocate integer hours summing EXACTLY to `target_total`, each >= min_each."""
    n = len(weights)
    if n == 0:
        return []
    if target_total <= 0:
        return [0] * n
    if target_total < n * min_each:
        # Edge case: more modules than target hours
        out = [0] * n
        for i in range(target_total):
            out[i % n] += 1
        return out

    safe_weights = [max(0.001, float(w)) for w in weights]
    w_sum = sum(safe_weights)
    remaining = target_total - n * min_each
    exact = [remaining * (w / w_sum) for w in safe_weights]
    floors = [int(math.floor(x)) for x in exact]
    rem = remaining - sum(floors)
    order = sorted(range(n), key=lambda i: (-(exact[i] - floors[i]), i))
    for i in order[:rem]:
        floors[i] += 1
    return [min_each + f for f in floors]


def validate_and_propose_module_hours(
    modules: List[Dict[str, Any]],
    theory_hours_per_week: float | int,
) -> Dict[str, Any]:
    """
    Validate that module hours sum to `theory_hours_per_week * 15` (2 -> 30, 3 -> 45).

    - If valid: returns `status="valid", valid=True, requires_confirmation=False`.
    - If syllabus has no hours (all None/0): distributes `target_hours` by topic count
      and returns `status="proposed", valid=False, requires_confirmation=True`,
      marking modules `"proposed - please confirm"`.
    - If total != target_hours: returns `status="mismatch", valid=False, requires_confirmation=True`
      with a clear error message and an exact integer proportional fix in `proposed_modules`.
    """
    target_hours = int(round(float(theory_hours_per_week) * 15))
    cleaned_mods = [dict(m) for m in (modules or [])]
    if not cleaned_mods:
        return {
            "status": "empty",
            "valid": False,
            "requires_confirmation": False,
            "target_hours": target_hours,
            "current_hours": 0,
            "error": None,
            "message": None,
            "proposed_modules": [],
        }

    parsed_hours: List[Optional[int]] = []
    for m in cleaned_mods:
        h = m.get("hours")
        if h is None or str(h).strip() == "":
            parsed_hours.append(None)
        else:
            try:
                val = int(round(float(h)))
                parsed_hours.append(val if val > 0 else 0)
            except (TypeError, ValueError):
                parsed_hours.append(None)

    all_missing = all(h is None or h == 0 for h in parsed_hours)
    current_total = sum(h or 0 for h in parsed_hours)

    if all_missing:
        weights = [max(1, len(m.get("topics") or _split_topics(m.get("content", "")))) for m in cleaned_mods]
        allocated = _largest_remainder_allocate(weights, target_hours, min_each=1)
        proposed: List[Dict[str, Any]] = []
        for m, hrs in zip(cleaned_mods, allocated):
            mc = dict(m)
            mc["hours"] = hrs
            mc["hours_status"] = "proposed - please confirm"
            proposed.append(mc)
        return {
            "status": "proposed",
            "valid": False,
            "requires_confirmation": True,
            "target_hours": target_hours,
            "current_hours": 0,
            "message": (
                f"Uploaded syllabus had no module hours. Proposed hours summing to {target_hours} "
                f"({theory_hours_per_week} theory hrs/wk × 15) distributed by topic count — proposed - please confirm."
            ),
            "error": None,
            "proposed_modules": proposed,
        }

    if current_total != target_hours or any(h is None or h <= 0 for h in parsed_hours):
        # Compute exact proportional fix
        weights = [
            float(h) if (h is not None and h > 0) else max(1.0, float(len(m.get("topics") or [])))
            for m, h in zip(cleaned_mods, parsed_hours)
        ]
        fixed = _largest_remainder_allocate(weights, target_hours, min_each=1)
        proposed = []
        for m, hrs in zip(cleaned_mods, fixed):
            mc = dict(m)
            mc["hours"] = hrs
            mc["hours_status"] = "proportional fix - please confirm"
            proposed.append(mc)
        return {
            "status": "mismatch",
            "valid": False,
            "requires_confirmation": True,
            "target_hours": target_hours,
            "current_hours": current_total,
            "error": (
                f"Module hours total {current_total}, but must equal {target_hours} "
                f"({theory_hours_per_week:g} theory hrs/wk × 15). Review the proportional fix and confirm."
            ),
            "message": f"Proportional fix scales {current_total} hrs → {target_hours} hrs.",
            "proposed_modules": proposed,
        }

    confirmed_mods = []
    for m, hrs in zip(cleaned_mods, parsed_hours):
        mc = dict(m)
        mc["hours"] = int(hrs or 0)
        mc["hours_status"] = "confirmed"
        confirmed_mods.append(mc)

    return {
        "status": "valid",
        "valid": True,
        "requires_confirmation": False,
        "target_hours": target_hours,
        "current_hours": current_total,
        "error": None,
        "message": f"Module hours total {current_total} (matches {theory_hours_per_week:g} × 15 = {target_hours}).",
        "proposed_modules": confirmed_mods,
    }


# ---------------------------------------------------------------------------
# 2. Input Syllabus Parser (DOCX / PDF / TXT / Pasted Text)
# ---------------------------------------------------------------------------


_TRAILING_HOURS_PATTERNS = [
    # "(5 hrs)", "(5 hours)", "[5]", "[5 hrs]"
    re.compile(r"\s*[\(\[]\s*(\d{1,2})\s*(?:hrs?|hours?)?\s*[\)\]]\s*$", re.IGNORECASE),
    # "- 5 Hrs", "– 5 hours", ", 5 hrs", "5 Hrs"
    re.compile(r"(?:\s*[\-\u2013\u2014,;:]\s*|\s+)(\d{1,2})\s*(?:hrs?|hours?)\s*$", re.IGNORECASE),
]


def _strip_trailing_hours(text: str) -> Tuple[str, Optional[int]]:
    """Strip trailing hours annotations like '(5 hrs)', '[5]', '- 5 Hrs', '5 hrs'."""
    s = (text or "").strip()
    for pat in _TRAILING_HOURS_PATTERNS:
        m = pat.search(s)
        if m:
            hrs = int(m.group(1))
            if 0 < hrs <= 60:
                cleaned = s[: m.start()].strip(" \t-\u2013\u2014:.,;")
                return cleaned, hrs
    return s.strip(" \t-\u2013\u2014:."), None


def _split_inline_title_and_topics(raw_title: str) -> Tuple[str, Optional[str]]:
    """Split one-line module like 'Title - topic1, topic2' when RHS looks like topic list."""
    for sep in (" - ", " \u2013 ", " \u2014 ", ": "):
        if sep in raw_title:
            lhs, rhs = raw_title.split(sep, 1)
            lhs_c = lhs.strip(" -–—:.")
            rhs_c = rhs.strip()
            if 3 <= len(lhs_c) <= 70 and ("," in rhs_c or ";" in rhs_c or (len(rhs_c) >= 24 and len(rhs_c.split()) >= 3)):
                return lhs_c, rhs_c
    return raw_title.strip(" -–—:."), None


def _parse_modules_from_plain_text(text: str) -> Dict[str, Any]:
    """Parse plain text / PDF / TXT syllabus into modules, books, practicals, and prereqs.

    Supports:
    - 'Module 1 – Title', '1. Module 1 – Title', 'Module 1: Title', 'Module I - Title'
    - 'Unit 1: Title', 'Unit I - Title', 'Chapter 1: Title'
    - Bare numbered headings '1. Title', '1) Title' (including trailing '(5 hrs)', '[5]', '5 Hrs')
    - One-line modules 'Module 1: Title - topic, topic'
    - Pipe/tab table rows 'Module | Content | Hours'
    """
    lines = [ln.rstrip() for ln in (text or "").splitlines()]
    modules: List[Dict[str, Any]] = []
    textbooks: List[str] = []
    reference_books: List[str] = []
    online_references: List[Dict[str, str]] = []
    practicals: List[Dict[str, Any]] = []

    section = "body"
    current_mod: Optional[Dict[str, Any]] = None

    # Keyword header with optional leading "1. " / "1) ", Arabic or Roman numeral
    kw_mod_re = re.compile(
        r"^\s*(?:\d{1,2}\s*[\.\)]\s*)?(?:module|unit|chapter)\s*(?:no\.?\s*)?(\d{1,2}|[IVXL]{1,5})\b\s*[:\.\-\u2013\u2014]?\s*(.*)$",
        re.IGNORECASE,
    )
    bare_num_re = re.compile(
        r"^\s*(\d{1,2})\s*[\.\)]\s+([A-Za-z][^\n]{2,110})\s*$"
    )
    hours_inline_re = re.compile(r"[\(\[]?\s*(\d+)\s*(?:hrs?|hours?)\s*[\)\]]?", re.IGNORECASE)

    # Pre-scan to decide if bare numbered lines ("1. Title" / "1) Title") should act as module headings
    non_empty_trimmed = [ln.strip() for ln in lines if ln.strip() and not is_syllabus_metadata_line(ln.strip())]
    has_keyword_headings = any(kw_mod_re.match(ln) for ln in non_empty_trimmed)
    bare_num_candidates = [
        ln for ln in non_empty_trimmed
        if bare_num_re.match(ln) and not re.match(r"^\s*\d+\.\d+", ln)
    ]
    allow_bare_numbered = (not has_keyword_headings and len(bare_num_candidates) >= 2)

    def _flush_mod():
        nonlocal current_mod
        if current_mod:
            raw_content = "\n".join(current_mod.pop("_lines", [])).strip()
            raw_content = sanitize_module_text(raw_content)
            sl = _extract_self_learning(raw_content)
            clean_content = _strip_self_learning_and_los(raw_content)
            clean_content = sanitize_module_text(clean_content)
            current_mod["content"] = clean_content
            current_mod["topics"] = [t for t in _split_topics(clean_content) if not is_syllabus_metadata_line(t)]
            if sl and not current_mod.get("self_learning_topics"):
                current_mod["self_learning_topics"] = sl
            modules.append(current_mod)
            current_mod = None

    for raw_ln in lines:
        ln = raw_ln.strip()
        if not ln:
            continue
        if is_syllabus_metadata_line(ln):
            continue
        low = ln.lower().rstrip(":")

        if re.match(r"^text\s*books?$", low):
            _flush_mod()
            section = "textbooks"
            continue
        if re.match(r"^reference\s*books?$|^references\s*books?$", low):
            _flush_mod()
            section = "reference_books"
            continue
        if re.match(r"^online\s+reference|^online\s+resources|^web\s+references", low):
            _flush_mod()
            section = "online_references"
            continue
        if re.match(r"^(?:suggested\s+list\s+of\s+)?(?:practicals?|lab\s+experiments?|laboratory)", low):
            _flush_mod()
            section = "practicals"
            continue
        if re.match(r"^(?:course\s+outcomes?|co\s+to\s+lo|co\s+to\s+po|annexure)", low):
            _flush_mod()
            section = "other"
            continue

        if section == "textbooks":
            cleaned = re.sub(r"\(cid:\d+\)\s*", "", ln)
            cleaned = re.sub(r"^[\d\.\)\-\*•\s]+", "", cleaned).strip()
            if len(cleaned) >= 6:
                textbooks.append(cleaned)
            continue
        if section == "reference_books":
            cleaned = re.sub(r"\(cid:\d+\)\s*", "", ln)
            cleaned = re.sub(r"^[\d\.\)\-\*•\s]+", "", cleaned).strip()
            if len(cleaned) >= 6:
                reference_books.append(cleaned)
            continue
        if section == "online_references":
            ln_clean = re.sub(r"\(cid:\d+\)\s*", "", ln).strip()
            urls = re.findall(r"https?://\S+", ln_clean)
            if urls:
                u = urls[0].rstrip(".,;)")
                title = ln_clean.replace(urls[0], "").strip(" -:|•0123456789.")
                if not title and online_references and not online_references[-1].get("url"):
                    online_references[-1]["url"] = u
                else:
                    online_references.append({"title": title or u, "url": u})
            else:
                cleaned = re.sub(r"^[\d\.\)\-\*•\s]+", "", ln_clean).strip()
                if len(cleaned) >= 3:
                    online_references.append({"title": cleaned, "url": ""})
            continue
        if section == "practicals":
            cleaned = re.sub(r"^[\d\.\)\-\*•\s]+", "", ln).strip()
            if len(cleaned) >= 4:
                practicals.append({"sr_no": len(practicals) + 1, "title": cleaned})
            continue
        if section == "other":
            continue

        # Table-style row: "Module | Content | Hours" or tab-delimited columns
        sep_used = "|" if "|" in ln else ("\t" if "\t" in ln else None)
        if sep_used:
            cells = [_clean_line(c) for c in ln.split(sep_used)]
            non_empty_cells = [c for c in cells if c != ""]
            if len(non_empty_cells) >= 2:
                first_low = non_empty_cells[0].lower()
                row_low = " ".join(c.lower() for c in non_empty_cells)
                if ("module" in first_low or "unit" in first_low or "sr" in first_low) and (
                    "content" in row_low or "topic" in row_low or "hour" in row_low or "title" in row_low
                ):
                    continue
                if first_low.startswith("total"):
                    _flush_mod()
                    continue

                c0 = non_empty_cells[0]
                m_c0 = kw_mod_re.match(c0)
                mod_no = None
                mod_title = ""
                if m_c0:
                    mod_no = _roman_or_int(m_c0.group(1))
                    mod_title = m_c0.group(2).strip(" -–—:.")
                elif re.match(r"^\d{1,2}$", c0) or _roman_or_int(c0):
                    mod_no = _roman_or_int(c0)
                if mod_no is not None:
                    _flush_mod()
                    hrs = None
                    last_cell = non_empty_cells[-1]
                    if re.match(r"^\d{1,2}\s*(?:hrs?|hours?)?$", last_cell, re.IGNORECASE) and len(non_empty_cells) >= 3:
                        hrs = _parse_int(last_cell)
                        mid_cells = non_empty_cells[1:-1]
                    else:
                        mid_cells = non_empty_cells[1:]

                    inline_topics = ""
                    if mod_title and len(mid_cells) >= 1:
                        inline_topics = "; ".join(mid_cells)
                    elif len(mid_cells) >= 2:
                        mod_title = mid_cells[0]
                        inline_topics = "; ".join(mid_cells[1:])
                    elif len(mid_cells) == 1:
                        mod_title, maybe_inline = _split_inline_title_and_topics(mid_cells[0])
                        if maybe_inline:
                            inline_topics = maybe_inline
                        else:
                            mod_title = mid_cells[0]
                    if hrs is None:
                        mod_title, hrs = _strip_trailing_hours(mod_title)
                    current_mod = {
                        "module_no": mod_no,
                        "title": mod_title or f"Module {mod_no}",
                        "hours": hrs,
                        "self_learning_topics": "",
                        "_lines": [inline_topics] if inline_topics else [],
                    }
                    continue

        # Detect Keyword Module Heading ("1. Module 1 – Title", "Module I: Title", "Unit 1 - Title")
        m_kw = kw_mod_re.match(ln)
        if m_kw and _roman_or_int(m_kw.group(1)) is not None:
            _flush_mod()
            mod_no = int(_roman_or_int(m_kw.group(1)) or (len(modules) + 1))
            rest_no_hrs, hrs = _strip_trailing_hours(m_kw.group(2))
            clean_title, inline_topics = _split_inline_title_and_topics(rest_no_hrs)
            current_mod = {
                "module_no": mod_no,
                "title": clean_title or f"Module {mod_no}",
                "hours": hrs,
                "self_learning_topics": "",
                "_lines": [inline_topics] if inline_topics else [],
            }
            continue

        # Detect Numbered Heading ("1. Title (5 hrs)", "1) Title - 5 Hrs", "1. Title [5]", or multi-item numbered headings)
        m_num = bare_num_re.match(ln) if not re.match(r"^\s*\d+\.\d+", ln) else None
        if m_num:
            num_rest = m_num.group(2)
            rest_no_hrs, hrs = _strip_trailing_hours(num_rest)
            has_explicit_hrs = hrs is not None
            looks_like_heading = (
                len(rest_no_hrs) <= 85
                and not rest_no_hrs.endswith(",")
                and (allow_bare_numbered or has_explicit_hrs)
            )
            if looks_like_heading:
                _flush_mod()
                mod_no = int(m_num.group(1))
                clean_title, inline_topics = _split_inline_title_and_topics(rest_no_hrs)
                current_mod = {
                    "module_no": mod_no,
                    "title": clean_title or f"Module {mod_no}",
                    "hours": hrs,
                    "self_learning_topics": "",
                    "_lines": [inline_topics] if inline_topics else [],
                }
                continue

        if current_mod is not None:
            # Check standalone "Hours: 6" line
            if re.match(r"^(?:no\.?\s*of\s*)?hours?\s*[:\-]\s*\d+", ln, re.IGNORECASE) and current_mod["hours"] is None:
                hm = hours_inline_re.search(ln)
                if hm:
                    current_mod["hours"] = int(hm.group(1))
                    continue
            current_mod["_lines"].append(ln)

    _flush_mod()

    # Keep only valid online refs with URLs
    online_references = [r for r in online_references if r.get("url")]

    return {
        "modules": modules,
        "textbooks": textbooks,
        "reference_books": reference_books,
        "online_references": online_references,
        "practicals": practicals,
    }


def _extract_modules_from_docx_tables(doc: docx.Document) -> List[Dict[str, Any]]:
    """Extract modules from a Word syllabus table if one exists."""
    for table in doc.tables:
        if not table.rows:
            continue
        hdr = " ".join(_clean_line(c.text).lower() for c in table.rows[0].cells)
        if "module" in hdr and ("content" in hdr or "topic" in hdr or "hour" in hdr):
            modules: List[Dict[str, Any]] = []
            for r_idx in range(1, len(table.rows)):
                cells = [c.text for c in table.rows[r_idx].cells]
                c0 = _clean_line(cells[0]) if len(cells) > 0 else ""
                if not c0 or "total" in c0.lower():
                    continue
                mod_no = _parse_int(c0) or (len(modules) + 1)
                title = _clean_line(cells[1]) if len(cells) > 1 else f"Module {mod_no}"
                raw_content = cells[2] if len(cells) > 2 else ""
                hrs = _parse_int(cells[3]) if len(cells) > 3 else None
                mapped_cos_raw = _clean_line(cells[4]) if len(cells) > 4 else ""
                mapped_cos = re.findall(r"CO\s*\d+", mapped_cos_raw.upper())
                mapped_cos = [c.replace(" ", "") for c in mapped_cos]
                sl = _extract_self_learning(raw_content)
                clean_content = _strip_self_learning_and_los(sanitize_module_text(raw_content))
                topics = [t for t in _split_topics(clean_content) if not is_syllabus_metadata_line(t)]
                modules.append({
                    "module_no": mod_no,
                    "title": title,
                    "content": clean_content,
                    "topics": topics,
                    "hours": hrs,
                    "self_learning_topics": sl,
                    "mapped_cos": mapped_cos,
                })
            if modules:
                return modules
    return []


_ROMAN_SEM_MAP = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8,
}
_YEAR_SEM_HINTS = {
    "first year": 1,
    "second year": 3,
    "third year": 5,
    "final year": 7,
    "fourth year": 7,
}
_HEADER_NOISE_RE = re.compile(
    r"(?:vidyalankar|vit\b|department\s+of|course\s+syllabus|module[-\s]*wise\s+syllabus|"
    r"module\s+\d+|unit\s+\d+|prerequisites|credits?\b|course\s+code|program\b|r-\d{4}|semester\b)",
    re.IGNORECASE,
)


def _normalize_extracted_code(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"[\s\-_]+", "", str(raw).strip().upper())


def _extract_syllabus_metadata(
    full_text: str,
    modules: List[Dict[str, Any]],
    *,
    explicit_code: str = "",
    explicit_name: str = "",
    header_footer_extra: str = "",
) -> Dict[str, Any]:
    """
    Extract deterministic metadata hints (code, title, semester, credits,
    header/footer lines, module titles, and a stable fingerprint) from raw syllabus text.
    """
    lines = [_clean_line(ln) for ln in (full_text or "").splitlines() if _clean_line(ln)]
    extra_lines = [_clean_line(ln) for ln in (header_footer_extra or "").splitlines() if _clean_line(ln)]
    header_lines = (lines[:8] + extra_lines)[:10]
    footer_lines = lines[-6:] if len(lines) > 8 else lines[:]

    # Ignore prerequisite lines when scanning for the syllabus's own course code
    non_prereq_lines = [
        ln for ln in (lines + extra_lines)
        if not re.match(r"^\s*pre[-\s]?requisites?\b", ln, re.IGNORECASE)
    ]
    searchable = "\n".join(non_prereq_lines)

    code = _normalize_extracted_code(explicit_code)
    if not code:
        # 1. Explicit "Course Code" label (supports spaces/dashes like "PE IT 41 T" or "PCIT-05T")
        m_code = re.search(
            r"Course\s*Code\s*[:\-]?\s*((?:[A-Za-z]{2,5}[\s\-]*){1,3}\d{1,4}(?:[\s\-]*[A-Za-z])?)\b",
            searchable,
            re.IGNORECASE,
        )
        if m_code:
            cand = _normalize_extracted_code(m_code.group(1))
            if re.match(r"^[A-Z]{2,8}\d{1,4}[A-Z]?$", cand):
                code = cand

    if not code:
        # 2. Trailing/parenthesized code in header or footer lines (e.g., "(AEC01T)", "Detailed Syllabus, PEIT29T.")
        hf_text = "\n".join(header_lines + footer_lines)
        for m in re.finditer(r"(?:\(|,\s*|\b)((?:[A-Za-z]{2,5}[\s\-]?){1,3}\d{2,4}(?:[\s\-]?[A-Za-z])?)(?:\)|\.|\b)", hf_text):
            cand = _normalize_extracted_code(m.group(1))
            if (
                re.match(r"^[A-Z]{2,8}\d{2,4}[A-Z]?$", cand)
                and not cand.startswith("R20")
                and not re.match(r"^(?:CO|PO|LO|PI|PSO|MODULE|UNIT|SEM|SEMESTER)\d+$", cand)
            ):
                code = cand
                break

    title = str(explicit_name or "").strip()
    if not title:
        mn = re.search(r"Course\s*(?:Name|Title)\s*[:\-]\s*([^\n\|]+)", searchable, re.IGNORECASE)
        if mn:
            title = mn.group(1).strip()

    if not title:
        # Take clean top header lines before the first Module/Unit heading
        for ln in lines[:6]:
            if re.match(r"^(?:\d+\.\s*)?(?:Module|Unit)\s+(?:\d+|[IVX]+)\b", ln, re.IGNORECASE):
                break
            if len(ln) < 3 or len(ln) > 90:
                continue
            if _HEADER_NOISE_RE.search(ln):
                continue
            # Clean trailing acronym parentheticals like "Natural Language Processing (NLP)" -> keep full or cleaned
            cleaned_t = re.sub(r"\s*\([A-Z]{2,8}\)\s*$", "", ln).strip()
            title = cleaned_t or ln
            break

    semester: Optional[int] = None
    m_sem = re.search(r"\bSem(?:ester)?\s*[:\-]?\s*(\d{1,2}|VIII|VII|VI|IV|V|III|II|I)\b", searchable, re.IGNORECASE)
    if m_sem:
        tok = m_sem.group(1).upper()
        if tok.isdigit():
            val = int(tok)
            if 1 <= val <= 8:
                semester = val
        elif tok in _ROMAN_SEM_MAP:
            semester = _ROMAN_SEM_MAP[tok]

    credits: Optional[float] = None
    m_cr = re.search(r"\bCredits?\s*[:\-]?\s*(\d+(?:\.\d+)?)\b|\b(\d+(?:\.\d+)?)\s*Credits?\b", searchable, re.IGNORECASE)
    if m_cr:
        raw_cr = m_cr.group(1) or m_cr.group(2)
        try:
            credits = float(raw_cr)
        except Exception:
            credits = None

    module_titles = [str(m.get("title") or "").strip() for m in (modules or []) if str(m.get("title") or "").strip()]
    fp_src = "|".join([code, title.lower(), str(semester or ""), *module_titles[:8]]).strip()
    if not fp_src:
        fp_src = (full_text or "")[:500]
    fingerprint = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()[:16]

    return {
        "course_code": code,
        "course_title": title,
        "semester": semester,
        "credits": credits,
        "header_lines": header_lines[:6],
        "footer_lines": footer_lines[-4:],
        "header_text": " | ".join(header_lines[:6]),
        "footer_text": " | ".join(footer_lines[-4:]),
        "module_titles": module_titles,
        "syllabus_fingerprint": fingerprint,
    }


def _finalize_parsed_modules_and_practicals(
    parsed: Dict[str, Any],
    *,
    course_name: str = "",
    course_code: str = "",
    allow_llm: bool = False,
    full_text: str = "",
    header_footer_extra: str = "",
) -> Dict[str, Any]:
    """Scrub header/footer leakage from parsed modules and surface parse diagnostics."""
    from app.services.detailed_syllabus_agents import ensure_module_topics_and_content

    meta = _extract_syllabus_metadata(
        full_text or parsed.get("raw_text_preview") or "",
        parsed.get("modules") or [],
        explicit_code=course_code,
        explicit_name=course_name,
        header_footer_extra=header_footer_extra,
    )
    eff_name = course_name or meta.get("course_title") or ""
    eff_code = course_code or meta.get("course_code") or ""

    mods = parsed.get("modules") or []
    if mods:
        parsed["modules"] = ensure_module_topics_and_content(
            mods,
            course_name=eff_name,
            course_code=eff_code,
            allow_llm=allow_llm,
        )
        parsed["parse_hint"] = None
    else:
        parsed["parse_hint"] = (
            "No module headings were matched. Try one of these supported formats:\n"
            "• Module 1 – Title  (or 1. Module 1 – Title / Module I: Title)\n"
            "• Unit 1 - Title (5 hrs)  (or Unit I: Title [5])\n"
            "• 1. Title / 1) Title (followed by comma-separated topics)\n"
            "• Table rows: Module | Content | Hours"
        )
    meta["module_titles"] = [str(m.get("title") or "").strip() for m in (parsed.get("modules") or []) if str(m.get("title") or "").strip()]
    parsed["extracted_metadata"] = meta
    return parsed


def parse_syllabus_input(
    *,
    file_bytes: Optional[bytes] = None,
    filename: Optional[str] = None,
    raw_text: Optional[str] = None,
    course_name: Optional[str] = None,
    course_code: Optional[str] = None,
    allow_llm: bool = False,
) -> Dict[str, Any]:
    """
    Parse syllabus input from uploaded .docx / .pdf / .txt or pasted text into
    modules, textbooks, reference_books, online_references, and practicals.
    """
    ext = Path(filename or "").suffix.lower() if filename else ""
    c_name = str(course_name or "").strip()
    c_code = str(course_code or "").strip()
    # Extract course name/code hint from header text if not supplied explicitly
    hint_text = raw_text or ""
    if not hint_text and file_bytes and ext not in (".docx", ".pdf"):
        hint_text = file_bytes.decode("utf-8", errors="replace")
    if not c_code and hint_text:
        mc = re.search(r"Course\s*Code\s*:\s*([A-Z0-9]+)", hint_text, re.IGNORECASE)
        if mc:
            c_code = mc.group(1).strip()
    if not c_name and hint_text:
        mn = re.search(r"Course\s*Name\s*:\s*([^\n\|]+)", hint_text, re.IGNORECASE)
        if mn:
            c_name = mn.group(1).strip()

    parsed: Dict[str, Any] = {
        "modules": [],
        "textbooks": [],
        "reference_books": [],
        "online_references": [],
        "practicals": [],
        "raw_text_preview": "",
    }

    if file_bytes and ext == ".docx":
        doc = docx.Document(io.BytesIO(file_bytes))
        table_mods = _extract_modules_from_docx_tables(doc)
        full_text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        text_parsed = _parse_modules_from_plain_text(full_text)
        parsed["modules"] = table_mods or text_parsed["modules"]
        parsed["textbooks"] = text_parsed["textbooks"]
        parsed["reference_books"] = text_parsed["reference_books"]
        parsed["online_references"] = text_parsed["online_references"]
        parsed["practicals"] = text_parsed["practicals"]
        # Also look for practicals table in DOCX
        if not parsed["practicals"]:
            for t in doc.tables:
                hdr = " ".join(_clean_line(c.text).lower() for c in t.rows[0].cells) if t.rows else ""
                if ("sr" in hdr or "exp" in hdr) and ("topic" in hdr or "practical" in hdr or "experiment" in hdr or "title" in hdr):
                    for r in t.rows[1:]:
                        txt = _clean_line(r.cells[1].text) if len(r.cells) > 1 else ""
                        if txt and not txt.lower().startswith("na"):
                            parsed["practicals"].append({"sr_no": len(parsed["practicals"]) + 1, "title": txt})
                    break
        hf_parts: List[str] = []
        for sec in doc.sections:
            for p in sec.header.paragraphs:
                if p.text.strip():
                    hf_parts.append(p.text.strip())
            for p in sec.footer.paragraphs:
                if p.text.strip():
                    hf_parts.append(p.text.strip())
        parsed["raw_text_preview"] = full_text[:1500]
        return _finalize_parsed_modules_and_practicals(
            parsed,
            course_name=c_name,
            course_code=c_code,
            allow_llm=allow_llm,
            full_text=full_text,
            header_footer_extra="\n".join(hf_parts),
        )

    if file_bytes and ext == ".pdf":
        pdf_text_parts: List[str] = []
        pdf_table_mods: List[Dict[str, Any]] = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                ptxt = page.extract_text() or ""
                if ptxt.strip():
                    pdf_text_parts.append(ptxt)
                for tbl in (page.extract_tables() or []):
                    if not tbl or len(tbl) < 2:
                        continue
                    hdr = " ".join(_clean_line(c).lower() for c in (tbl[0] or []))
                    if "module" in hdr and ("content" in hdr or "hour" in hdr or "topic" in hdr):
                        for row in tbl[1:]:
                            cells = [_clean_text(c) for c in (row or [])]
                            if not cells or not cells[0] or "total" in cells[0].lower():
                                continue
                            m_no = _parse_int(cells[0]) or (len(pdf_table_mods) + 1)
                            m_title = _clean_line(cells[1]) if len(cells) > 1 else f"Module {m_no}"
                            m_raw = cells[2] if len(cells) > 2 else ""
                            m_hrs = _parse_int(cells[3]) if len(cells) > 3 else None
                            sl = _extract_self_learning(m_raw)
                            clean_c = _strip_self_learning_and_los(sanitize_module_text(m_raw))
                            pdf_table_mods.append({
                                "module_no": m_no,
                                "title": m_title,
                                "content": clean_c,
                                "topics": [t for t in _split_topics(clean_c) if not is_syllabus_metadata_line(t)],
                                "hours": m_hrs,
                                "self_learning_topics": sl,
                            })
        full_text = "\n".join(pdf_text_parts)
        text_parsed = _parse_modules_from_plain_text(full_text)
        parsed["modules"] = pdf_table_mods or text_parsed["modules"]
        parsed["textbooks"] = text_parsed["textbooks"]
        parsed["reference_books"] = text_parsed["reference_books"]
        parsed["online_references"] = text_parsed["online_references"]
        parsed["practicals"] = text_parsed["practicals"]
        parsed["raw_text_preview"] = full_text[:1500]
        return _finalize_parsed_modules_and_practicals(
            parsed,
            course_name=c_name,
            course_code=c_code,
            allow_llm=allow_llm,
            full_text=full_text,
        )

    # TXT file or pasted text
    text_source = raw_text or ""
    if file_bytes and not text_source:
        text_source = file_bytes.decode("utf-8", errors="replace")
    text_parsed = _parse_modules_from_plain_text(text_source)
    parsed.update(text_parsed)
    parsed["raw_text_preview"] = text_source[:1500]
    return _finalize_parsed_modules_and_practicals(
        parsed,
        course_name=c_name,
        course_code=c_code,
        allow_llm=allow_llm,
        full_text=text_source,
    )


# ---------------------------------------------------------------------------
# 3. Existing Detailed Syllabus (.docx) Importer + Matrix Recomputation Diff
# ---------------------------------------------------------------------------


_LO_LINE_RE = re.compile(
    r"^\s*LO\s*(\d+)\.(\d+)\s+(.+?)\s+((?:\d{1,2}\.\d+\.\d+(?:\s*[,;/]\s*)?)+)\s*$"
)
_LO_LINE_NO_PI_RE = re.compile(r"^\s*LO\s*(\d+)\.(\d+)\s+(.+?)\s*$")


def _parse_lo_pi_lines(raw_text: str, co_id: str) -> List[Dict[str, Any]]:
    """Parse 'LOx.y <statement> <PI code(s)>' lines from a CO->LO cell."""
    out: List[Dict[str, Any]] = []
    for raw_ln in (raw_text or "").splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        # Normalize tabs to spaces for regex matching
        norm = re.sub(r"\t+", "  ", ln)
        m = _LO_LINE_RE.match(norm)
        if m:
            mod_no = int(m.group(1))
            lo_sub = int(m.group(2))
            stmt = _clean_line(m.group(3))
            pi_codes = re.findall(r"\b\d{1,2}\.\d+\.\d+\b", m.group(4))
            out.append({
                "id": f"LO{mod_no}.{lo_sub}",
                "lo_id": f"{mod_no}.{lo_sub}",
                "module_num": mod_no,
                "text": stmt,
                "co_ids": [co_id],
                "co_tags": [co_id],
                "pi_ids": pi_codes,
                "pi_tags": pi_codes,
                "primary_pi_id": pi_codes[0] if pi_codes else None,
            })
            continue
        m2 = _LO_LINE_NO_PI_RE.match(norm)
        if m2:
            mod_no = int(m2.group(1))
            lo_sub = int(m2.group(2))
            stmt = _clean_line(m2.group(3))
            pi_codes = re.findall(r"\b\d{1,2}\.\d+\.\d+\b", stmt)
            for p in pi_codes:
                stmt = stmt.replace(p, "").strip()
            out.append({
                "id": f"LO{mod_no}.{lo_sub}",
                "lo_id": f"{mod_no}.{lo_sub}",
                "module_num": mod_no,
                "text": stmt,
                "co_ids": [co_id],
                "co_tags": [co_id],
                "pi_ids": pi_codes,
                "pi_tags": pi_codes,
                "primary_pi_id": pi_codes[0] if pi_codes else None,
            })
    return out


def _parse_document_co_po_table(table: docx.table.Table) -> Dict[str, Dict[str, str]]:
    """Parse a Word CO-PO matrix table (handles 13-col CG format and 14-col BDA format)."""
    po_col_map: Dict[int, str] = {}
    header_end = 0
    for r_idx in range(min(4, len(table.rows))):
        row_texts = [_clean_line(c.text) for c in table.rows[r_idx].cells]
        found_po = False
        for c_idx, txt in enumerate(row_texts):
            m = re.match(r"^PO\s*(\d{1,2})$", txt, re.IGNORECASE)
            if m:
                po_key = f"PO{int(m.group(1))}"
                # Keep first column index if a duplicate header like BDA's double PO11 occurs
                if po_key not in po_col_map.values():
                    po_col_map[c_idx] = po_key
                found_po = True
        if found_po:
            header_end = r_idx + 1
            break

    matrix: Dict[str, Dict[str, str]] = {}
    for r_idx in range(header_end, len(table.rows)):
        row_texts = [_clean_line(c.text) for c in table.rows[r_idx].cells]
        if not row_texts:
            continue
        m_co = re.match(r"^CO\s*(\d+)$", row_texts[0], re.IGNORECASE)
        if not m_co:
            continue
        co_key = f"CO{int(m_co.group(1))}"
        row_dict: Dict[str, str] = {f"PO{p}": "" for p in range(1, 13)}
        for c_idx, po_key in po_col_map.items():
            if c_idx < len(row_texts):
                row_dict[po_key] = _normalize_fraction(row_texts[c_idx])
        matrix[co_key] = row_dict
    return matrix


def _parse_document_co_pso_table(table: docx.table.Table) -> Dict[str, Dict[str, str]]:
    """Parse a Word CO-PSO matrix table (PSO 1..3)."""
    pso_col_map: Dict[int, str] = {}
    header_end = 0
    for r_idx in range(min(3, len(table.rows))):
        row_texts = [_clean_line(c.text) for c in table.rows[r_idx].cells]
        found = False
        for c_idx, txt in enumerate(row_texts):
            m = re.match(r"^PSO\s*(\d+)$", txt, re.IGNORECASE)
            if m and int(m.group(1)) in (1, 2, 3):
                pso_col_map[c_idx] = f"PSO{int(m.group(1))}"
                found = True
        if found:
            header_end = r_idx + 1
            break

    matrix: Dict[str, Dict[str, str]] = {}
    for r_idx in range(header_end, len(table.rows)):
        row_texts = [_clean_line(c.text) for c in table.rows[r_idx].cells]
        if not row_texts:
            continue
        m_co = re.match(r"^CO\s*(\d+)$", row_texts[0], re.IGNORECASE)
        if not m_co:
            continue
        co_key = f"CO{int(m_co.group(1))}"
        row_dict: Dict[str, str] = {f"PSO{p}": "" for p in range(1, 4)}
        for c_idx, pso_key in pso_col_map.items():
            if c_idx < len(row_texts):
                row_dict[pso_key] = _normalize_fraction(row_texts[c_idx])
        matrix[co_key] = row_dict
    return matrix


def _recompute_co_po_from_lo_pi_tags(
    learning_outcomes: List[Dict[str, Any]],
    co_keys: List[str],
) -> Tuple[Dict[str, Dict[str, str]], int]:
    """
    Deterministic CO-PO matrix directly from LO -> PI tags:
    - Denominator N = total number of LOs in the course.
    - For each CO, count LO-PI tags belonging to each PO (1..12) and format 'n/N' (blank if 0).
    """
    total_los = len(learning_outcomes)
    matrix: Dict[str, Dict[str, str]] = {co: {f"PO{p}": "" for p in range(1, 13)} for co in co_keys}
    if total_los == 0:
        return matrix, 0

    counts: Dict[str, Dict[str, int]] = {co: {} for co in co_keys}
    for lo in learning_outcomes:
        lo_cos = [str(c).strip().upper() for c in (lo.get("co_ids") or lo.get("co_tags") or []) if str(c).strip()]
        pi_ids = [str(p).strip() for p in (lo.get("pi_ids") or lo.get("pi_tags") or []) if str(p).strip()]
        pos_hit: List[int] = []
        for pid in pi_ids:
            m = re.match(r"^(\d{1,2})\.", pid)
            if m:
                po_num = int(m.group(1))
                if 1 <= po_num <= 12 and po_num not in pos_hit:
                    pos_hit.append(po_num)
        for co in lo_cos:
            counts.setdefault(co, {})
            for po_num in pos_hit:
                po_key = f"PO{po_num}"
                counts[co][po_key] = counts[co].get(po_key, 0) + 1

    for co in co_keys:
        for po_num in range(1, 13):
            po_key = f"PO{po_num}"
            cnt = counts.get(co, {}).get(po_key, 0)
            matrix[co][po_key] = f"{cnt}/{total_los}" if cnt > 0 else ""

    return matrix, total_los


def _diff_matrices(
    recomputed: Dict[str, Dict[str, str]],
    document: Dict[str, Dict[str, str]],
    columns: List[str],
    label: str,
) -> Tuple[List[Dict[str, str]], List[str]]:
    """Compare two CO matrices cell-by-cell and return (diffs, human_warnings)."""
    diffs: List[Dict[str, str]] = []
    warnings: List[str] = []
    all_cos = sorted(
        set(recomputed.keys()) | set(document.keys()),
        key=lambda c: int(re.sub(r"\D", "", c) or 99),
    )
    for co in all_cos:
        r_row = recomputed.get(co, {})
        d_row = document.get(co, {})
        for col in columns:
            r_val = _normalize_fraction(r_row.get(col, ""))
            d_val = _normalize_fraction(d_row.get(col, ""))
            if r_val != d_val:
                diffs.append({
                    "matrix": label,
                    "co": co,
                    "column": col,
                    "recomputed": r_val or "-",
                    "document": d_val or "-",
                })
                warnings.append(
                    f"{label} mismatch at ({co}, {col}): recomputed from LO-PI tags = '{r_val or '-'}' "
                    f"vs document table = '{d_val or '-'}'."
                )
    return diffs, warnings


def import_existing_detailed_syllabus_docx(
    docx_input: bytes | str | Path,
    *,
    filename: Optional[str] = None,
    program: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Parse an existing VIT Detailed Syllabus (.docx) into the Studio JSON structure,
    recompute CO-PO / CO-PSO matrices from its LO-PI tags, and warn on any differences
    from the matrices embedded in the document.
    """
    if isinstance(docx_input, (str, Path)):
        p = Path(docx_input)
        raw_bytes = p.read_bytes()
        filename = filename or p.name
    else:
        raw_bytes = docx_input

    doc = docx.Document(io.BytesIO(raw_bytes))

    # 1. Header fields from top paragraphs
    header: Dict[str, Any] = {
        "course_name": "",
        "course_code": "",
        "vertical": "",
        "ksa_mapping": "",
        "prerequisites": "",
        "prerequisite_for": "",
        "recommended_semester": "",
    }
    preamble_lines: List[str] = []
    objectives: List[str] = []
    textbooks: List[str] = []
    reference_books: List[str] = []
    online_references: List[Dict[str, str]] = []

    section = "header"
    pending_online_title = ""

    for para in doc.paragraphs:
        txt = _clean_line(para.text)
        hlinks = _extract_hyperlinks_from_paragraph(para)
        if not txt and not hlinks:
            continue
        low = txt.lower().rstrip(":")

        # Header key-value lines
        if low.startswith("course name"):
            header["course_name"] = re.sub(r"(?i)^course\s+name\s*:\s*", "", txt).strip()
            continue
        if low.startswith("course code"):
            header["course_code"] = re.sub(r"(?i)^course\s+code\s*:\s*", "", txt).strip()
            continue
        if low.startswith("vertical"):
            header["vertical"] = re.sub(r"(?i)^vertical\s*/?\s*sub[-\s]*vertical\s*:\s*", "", txt).strip()
            continue
        if low.startswith("k-s-a") or low.startswith("ksa"):
            header["ksa_mapping"] = re.sub(r"(?i)^k-?s-?a\s+mapping\s*:\s*", "", txt).strip()
            continue
        if low.startswith("pre-requisite required") or low.startswith("prerequisite required"):
            header["prerequisites"] = re.sub(r"(?i)^pre-?requisite\s+required\s*:\s*", "", txt).strip()
            continue
        if low.startswith("pre-requisite for") or low.startswith("prerequisite for"):
            header["prerequisite_for"] = re.sub(r"(?i)^pre-?requisite\s+for\s*:\s*", "", txt).strip()
            continue
        if low.startswith("recommended semester"):
            header["recommended_semester"] = re.sub(r"(?i)^recommended\s+semester\s*:\s*", "", txt).strip()
            continue

        # Section switches
        if low == "preamble":
            section = "preamble"
            continue
        if low in ("course objectives", "course objective"):
            section = "objectives"
            continue
        if low in ("course outcomes", "course outcome", "detailed syllabus", "course scheme", "assessment guidelines"):
            section = "skip"
            continue
        if low in ("textbooks", "textbook"):
            section = "textbooks"
            continue
        if low in ("reference books", "references books", "reference book"):
            section = "reference_books"
            continue
        if low.startswith("online reference"):
            section = "online_references"
            pending_online_title = ""
            continue
        if low.startswith("co to lo") or low.startswith("co to po") or low.startswith("co to pso") or low.startswith("annexure"):
            section = "skip"
            continue

        if section == "preamble":
            preamble_lines.append(txt)
        elif section == "objectives":
            obj = re.sub(r"^[•\-\*\d\.\)\s]+", "", re.sub(r"\(cid:\d+\)\s*", "", txt)).strip()
            if obj:
                objectives.append(obj)
        elif section == "textbooks":
            tb = re.sub(r"^[•\-\*\d\.\)\s]+", "", re.sub(r"\(cid:\d+\)\s*", "", txt)).strip()
            if tb:
                textbooks.append(tb)
        elif section == "reference_books":
            rb = re.sub(r"^[•\-\*\d\.\)\s]+", "", re.sub(r"\(cid:\d+\)\s*", "", txt)).strip()
            if rb:
                reference_books.append(rb)
        elif section == "online_references":
            if hlinks:
                for disp, url in hlinks:
                    title = pending_online_title or (disp if disp != url else txt.replace(url, "").strip(" -:|•0123456789."))
                    online_references.append({"title": title or url, "url": url})
                    pending_online_title = ""
            else:
                urls = re.findall(r"https?://\S+", txt)
                if urls:
                    u = urls[0].rstrip(".,;)")
                    inline_title = txt.replace(urls[0], "").strip(" -:|•0123456789.")
                    online_references.append({"title": inline_title or pending_online_title or u, "url": u})
                    pending_online_title = ""
                else:
                    pending_online_title = re.sub(r"^[•\-\*\d\.\)\s]+", "", txt).strip()

    # 2. Parse all tables by header signature
    scheme_course: Dict[str, Any] = {}
    paired_lab_scheme: Optional[Dict[str, Any]] = None
    assessment: Dict[str, Any] = {"theory": None, "practical": None}
    course_outcomes: List[Dict[str, Any]] = []
    modules: List[Dict[str, Any]] = []
    learning_outcomes: List[Dict[str, Any]] = []
    document_co_po: Dict[str, Dict[str, str]] = {}
    document_co_pso: Dict[str, Dict[str, str]] = {}
    annexure: List[Dict[str, Any]] = []
    practicals: List[Dict[str, Any]] = []

    for table in doc.tables:
        if not table.rows:
            continue
        r0 = " ".join(_clean_line(c.text).lower() for c in table.rows[0].cells)
        r1 = " ".join(_clean_line(c.text).lower() for c in table.rows[1].cells) if len(table.rows) > 1 else ""
        top2 = f"{r0} {r1}"

        # Course Scheme table
        if "contact hours" in top2 and "credits" in top2:
            for ri in range(2, len(table.rows)):
                vals = [_clean_line(c.text) for c in table.rows[ri].cells]
                if len(vals) >= 5 and vals[0]:
                    th_h = _parse_int(vals[1]) or 0
                    pr_h = _parse_int(vals[2]) or 0
                    th_c = _parse_int(vals[3]) or 0
                    pr_c = _parse_int(vals[4]) or 0
                    if not scheme_course:
                        scheme_course = {
                            "code": vals[0],
                            "theory_hours": th_h,
                            "practical_hours": pr_h,
                            "tutorial_hours": 0,
                            "credits": th_c or pr_c,
                        }
                    else:
                        paired_lab_scheme = {
                            "code": vals[0],
                            "theory_hours": th_h,
                            "practical_hours": pr_h,
                            "tutorial_hours": 0,
                            "credits": pr_c or th_c,
                        }
            continue

        # Assessment table (exclude Annexure table whose col 3 mentions "ISA/MSE/ESE/LAB")
        if (
            "isa" in r0
            and "mse" in r0
            and "ese" in r0
            and len(table.columns) >= 5
            and "assessment criteria" not in r0
        ):
            for ri in range(1, len(table.rows)):
                vals = [_clean_line(c.text) for c in table.rows[ri].cells]
                if len(vals) >= 5:
                    head = vals[0].lower()
                    item = {
                        "isa": _parse_int(vals[1]),
                        "mse": _parse_int(vals[2]),
                        "ese": _parse_int(vals[3]),
                        "total": _parse_int(vals[4]),
                    }
                    if "practical" in head or "lab" in head:
                        assessment["practical"] = item
                    else:
                        assessment["theory"] = item
            continue

        # Course Outcomes table
        if "course outcome" in r0 and ("bloom" in r0 or "statement" in r0):
            for ri in range(1, len(table.rows)):
                vals = [_clean_line(c.text) for c in table.rows[ri].cells]
                if len(vals) >= 2 and re.match(r"^CO\s*\d+$", vals[0], re.IGNORECASE):
                    co_id = vals[0].replace(" ", "").upper()
                    stmt = vals[1]
                    bloom = vals[2] if len(vals) >= 3 and vals[2] else classify_bloom_from_verb(stmt)
                    course_outcomes.append({
                        "co_id": co_id,
                        "statement": stmt,
                        "blooms_level": bloom,
                    })
            continue

        # Detailed Syllabus modules table
        if "module no" in r0 and ("content" in r0 or "module name" in r0):
            for ri in range(1, len(table.rows)):
                cells = [c.text for c in table.rows[ri].cells]
                c0 = _clean_line(cells[0]) if cells else ""
                if not c0 or "total" in c0.lower():
                    continue
                mod_no = _parse_int(c0) or (len(modules) + 1)
                m_name = _clean_line(cells[1]) if len(cells) > 1 else f"Module {mod_no}"
                raw_content = cells[2] if len(cells) > 2 else ""
                hrs = _parse_int(cells[3]) if len(cells) > 3 else 0
                co_cell = _clean_line(cells[4]) if len(cells) > 4 else ""
                mapped_cos = [c.replace(" ", "").upper() for c in re.findall(r"CO\s*\d+", co_cell, re.IGNORECASE)]
                sl = _extract_self_learning(raw_content)
                clean_content = _strip_self_learning_and_los(raw_content)
                modules.append({
                    "module_no": mod_no,
                    "title": m_name,
                    "content": clean_content,
                    "topics": _split_topics(clean_content),
                    "self_learning_topics": sl,
                    "hours": hrs or 0,
                    "mapped_cos": mapped_cos,
                })
            continue

        # CO to LO Mapping table
        if ("mapped to learning outcomes" in r0 or ("co" in r0 and "learning outcome" in r0)) and len(table.columns) == 2:
            for ri in range(1, len(table.rows)):
                co_raw = _clean_line(table.rows[ri].cells[0].text)
                if not re.match(r"^CO\s*\d+$", co_raw, re.IGNORECASE):
                    continue
                co_id = co_raw.replace(" ", "").upper()
                lo_cell = table.rows[ri].cells[1].text
                learning_outcomes.extend(_parse_lo_pi_lines(lo_cell, co_id))
            continue

        # CO to PO matrix table
        if "po 1" in top2 or "po1" in top2 or "mapping of cos with pos" in top2:
            document_co_po = _parse_document_co_po_table(table)
            continue

        # CO to PSO matrix table
        if "pso 1" in top2 or "pso1" in top2:
            document_co_pso = _parse_document_co_pso_table(table)
            continue

        # Annexure Assessment Criteria table
        if "assessment criteria" in r0 and "learning outcomes" in r0:
            for ri in range(1, len(table.rows)):
                vals = [c.text.strip() for c in table.rows[ri].cells]
                if len(vals) >= 3 and any(vals):
                    annexure.append({
                        "lo": vals[0],
                        "criteria": vals[1],
                        "evaluated_in": _clean_line(vals[2]),
                    })
            continue

        # Suggested Practicals table
        if ("sr" in r0 or "exp" in r0) and ("topic" in r0 or "practical" in r0 or "experiment" in r0):
            for ri in range(1, len(table.rows)):
                vals = [_clean_line(c.text) for c in table.rows[ri].cells]
                if len(vals) >= 2 and vals[1] and not vals[1].lower().startswith("na"):
                    practicals.append({"sr_no": len(practicals) + 1, "title": vals[1]})
            continue

    # 3. Recompute matrices from LO-PI tags and compare against document's own matrices
    co_keys = [c["co_id"] for c in course_outcomes] or sorted(
        set(document_co_po.keys()) | set(document_co_pso.keys()),
        key=lambda c: int(re.sub(r"\D", "", c) or 99),
    )

    import_warnings: List[str] = []
    matrix_diffs: List[Dict[str, str]] = []
    recomputed_co_po: Dict[str, Dict[str, str]] = {}
    recomputed_co_pso: Dict[str, Dict[str, str]] = {}
    co_lo_pi_text: Dict[str, str] = {}
    denominator = len(learning_outcomes)

    if learning_outcomes:
        # Build CO -> LO text lines
        for co in co_keys:
            co_los = [lo for lo in learning_outcomes if co in (lo.get("co_ids") or [])]
            co_lo_pi_text[co] = "\n".join(
                f"{lo['id']}\t{lo['text']}\t{', '.join(lo.get('pi_ids') or [])}".rstrip()
                for lo in co_los
            )

        # Direct exact recomputation from the document's explicit LO->PI tags
        recomputed_co_po, denominator = _recompute_co_po_from_lo_pi_tags(learning_outcomes, co_keys)

        # Also run canonical compute_mappings to get PSO mapping + catalogue PI validation
        catalogue = get_catalogue(program or "B.Tech in Information Technology")
        ctx_for_mapping = {
            "course": {
                "course_name": header["course_name"],
                "course_code": header["course_code"],
                "program": program or "B.Tech in Information Technology",
            },
            "modules": modules,
            "course_outcomes": course_outcomes,
            "curriculum_mapping": {
                "status": "faculty_edited",
                "faculty_edited": True,
                "learning_outcomes": [dict(lo) for lo in learning_outcomes],
            },
        }
        derived = compute_mappings(ctx_for_mapping, catalogue)
        if derived:
            recomputed_co_pso = derived.get("co_pso") or {}
        else:
            recomputed_co_pso = {co: {"PSO1": "", "PSO2": "", "PSO3": ""} for co in co_keys}

        # Diff recomputed CO-PO against document CO-PO
        if document_co_po:
            po_diffs, po_warns = _diff_matrices(
                recomputed_co_po,
                document_co_po,
                [f"PO{i}" for i in range(1, 13)],
                "CO-PO",
            )
            matrix_diffs.extend(po_diffs)
            import_warnings.extend(po_warns)

        # Diff recomputed CO-PSO against document CO-PSO
        if document_co_pso:
            pso_diffs, pso_warns = _diff_matrices(
                recomputed_co_pso,
                document_co_pso,
                ["PSO1", "PSO2", "PSO3"],
                "CO-PSO",
            )
            matrix_diffs.extend(pso_diffs)
            import_warnings.extend(pso_warns)
    else:
        import_warnings.append(
            "Uploaded Detailed Syllabus DOCX does not contain a 'CO to LO Mapping' table with LO-PI tags; "
            "matrices could not be recomputed from LO-PI tags and document tables were preserved for review."
        )
        recomputed_co_po = document_co_po
        recomputed_co_pso = document_co_pso
        # Also detect malformed denominators in document tables (e.g. BDA's typo '2/26' alongside '/36')
        denoms = set()
        for mat in (document_co_po, document_co_pso):
            for row in mat.values():
                for val in row.values():
                    if "/" in val:
                        d = val.split("/")[-1].strip()
                        if d.isdigit():
                            denoms.add(int(d))
        if len(denoms) > 1:
            import_warnings.append(
                f"Inconsistent fraction denominators found inside document matrices: {sorted(denoms)}."
            )

    # Assemble confirmed_structure_facts-compatible snapshot from imported DOCX scheme
    imported_structure_facts = {
        "confirmed": False,
        "source_filename": filename,
        "course": {
            "code": header["course_code"] or scheme_course.get("code") or "",
            "title": header["course_name"],
            "vertical": header["vertical"] or None,
            "theory_hours": scheme_course.get("theory_hours", 0),
            "practical_hours": scheme_course.get("practical_hours", 0),
            "tutorial_hours": scheme_course.get("tutorial_hours", 0),
            "credits": scheme_course.get("credits"),
            "preferred_semester": _parse_int(header["recommended_semester"]),
        },
        "paired_lab_course": paired_lab_scheme,
        "assessment": assessment,
        "prerequisites_resolved": {"prerequisites": [], "prerequisite_for": []},
        "source_pages": [],
        "warnings": [],
        "validation": {},
    }

    module_co_map = {str(m["module_no"]): m.get("mapped_cos") or [] for m in modules}

    return {
        "source_type": "imported",
        "source_filename": filename,
        "header": header,
        "confirmed_structure_facts": imported_structure_facts,
        "preamble": "\n".join(preamble_lines).strip(),
        "objectives": objectives,
        "course_outcomes": course_outcomes,
        "modules": modules,
        "module_co_map": module_co_map,
        "learning_outcomes": learning_outcomes,
        "matrices": {
            "co_keys": co_keys,
            "co_lo_pi_text": co_lo_pi_text,
            "co_po": recomputed_co_po,
            "co_pso": recomputed_co_pso,
            "denominator": denominator,
        },
        "assessment_criteria": annexure,
        "textbooks": textbooks,
        "reference_books": reference_books,
        "online_references": online_references,
        "practicals": practicals,
        "import_audit": {
            "lo_count": len(learning_outcomes),
            "module_count": len(modules),
            "total_module_hours": sum(int(m.get("hours") or 0) for m in modules),
            "document_co_po": document_co_po,
            "document_co_pso": document_co_pso,
            "recomputed_co_po": recomputed_co_po,
            "recomputed_co_pso": recomputed_co_pso,
            "matrix_diffs": matrix_diffs,
            "warnings": import_warnings,
        },
        "section_approvals": {
            "preamble": False,
            "objectives": False,
            "course_outcomes": False,
            "modules": False,
            "learning_outcomes": False,
            "matrices": False,
            "assessment_criteria": False,
            "resources": False,
        },
    }
