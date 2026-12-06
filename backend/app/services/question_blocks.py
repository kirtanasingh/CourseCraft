"""
Structured Question Content Blocks & Deterministic Fallback Converter.

Supports structured exam question blocks:
  - {"type": "paragraph", "text": "..."}
  - {"type": "list", "ordered": bool, "items": ["...", ...]}
  - {"type": "table", "headers": ["...", ...], "rows": [["...", ...], ...], "caption": "..."}
  - {"type": "formula", "text": "..."}
  - {"type": "subpart", "label": "(a)", "text": "...", "marks": "2"}

Also converts already-saved plain-text questions containing inline text-tables
(markdown pipes, tabs, repeated spacing columns, edge weights, heuristic key-values,
transition/emission matrices), bulleted/numbered lists, and sub-parts into blocks.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple, Union


_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _strip_xml_ctrl(s: Any) -> str:
    txt = str(s or "")
    if "\x08" in txt:
        txt = txt.replace("\x08eta", "β").replace("\x08ar", "bar").replace("\x08egin", "begin")
    if "\x0c" in txt:
        txt = txt.replace("\x0crac", "frac")
    return _XML_CTRL_RE.sub("", txt)


def _collapse_spaces(s: str) -> str:
    return re.sub(r"[ \t]{2,}", " ", _strip_xml_ctrl(s)).strip()


# Patterns for sub-parts on their own lines (never match inline prose without marks unless Part (a))
_PART_PREFIX_RE = re.compile(
    r"^\s*(?:Part\s+)?\(\s*([a-z]|[ivx]{1,4})\s*\)\s*(?:\(\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)?\s*\)|\[\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)?\s*\])?\s*[:.\-]?\s*(.+?)\s*$",
    re.IGNORECASE,
)
_TRAILING_MARKS_RE = re.compile(
    r"(?:\(\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)\s*\)|\[\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)?\s*\])\s*[.]?\s*$",
    re.IGNORECASE,
)

# List item patterns
_ORDERED_ITEM_RE = re.compile(r"^\s*(\d+)[.)]\s+(.+)$")
_BULLET_ITEM_RE = re.compile(r"^\s*[-•*]\s+(.+)$")

# Edge-weight pattern: "- A->B = 4" or "A → B : 4"
_EDGE_RE = re.compile(
    r"^\s*(?:[-•*]\s+)?([A-Za-z0-9_]+)\s*(?:->|→|—>|to|-)\s*([A-Za-z0-9_]+)\s*(?:=|:|,)\s*([-+]?\d+(?:\.\d+)?|[A-Za-z0-9_.]+)\s*$",
    re.IGNORECASE,
)

# Single key-value heuristic line: "- A: 10" or "A = 10" or "A -> 10"
_KV_RE = re.compile(
    r"^\s*(?:[-•*]\s+)?([A-Za-z0-9_()+/-]{1,24})\s*(?::|=|→|->)\s*([-+]?\d+(?:\.\d+)?(?:\s*[a-zA-Z%/]+)?)\s*$"
)

# Multi-pair transition row: "Sunny -> Sunny: 0.8, Sunny -> Rainy: 0.2"
_TRANSITION_PAIR_RE = re.compile(
    r"([A-Za-z0-9_]+)\s*(?:->|→)\s*([A-Za-z0-9_]+)\s*[:=]\s*([-+]?\d+(?:\.\d+)?)"
)

# Emission row: "Sunny emits L with 0.1, M with 0.6, H with 0.3."
_EMISSION_LINE_RE = re.compile(
    r"^\s*(?:[-•*]\s+)?([A-Za-z0-9_]+)\s+emits\s+(.+?)[.]?\s*$",
    re.IGNORECASE,
)
_EMISSION_PAIR_RE = re.compile(
    r"([A-Za-z0-9_]+)\s+(?:with|=|:)\s*([-+]?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_PIPE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")


def _try_parse_pipe_table(lines: List[str], start: int) -> Optional[Tuple[Dict[str, Any], int]]:
    """Parses consecutive markdown/unbordered pipe lines ('| c1 | c2 |' or 'c1 | c2') starting at start."""
    if start >= len(lines) or "|" not in lines[start]:
        return None
    first = lines[start].strip()
    if "|" not in first or len([c for c in first.strip("|").split("|")]) < 2:
        return None
    expected_cols = len(first.strip("|").split("|"))
    has_outer_pipes = first.startswith("|")
    pipe_lines: List[str] = []
    idx = start
    while idx < len(lines):
        ln = lines[idx].strip()
        if not ln or "|" not in ln:
            break
        parts = ln.strip("|").split("|")
        if len(parts) < 2:
            break
        if not has_outer_pipes and not ln.startswith("|") and not _PIPE_SEP_RE.match(ln):
            # Require consistent column count for unbordered pipe rows to avoid prose false positives
            if abs(len(parts) - expected_cols) > 0:
                break
        pipe_lines.append(ln)
        idx += 1
    if len(pipe_lines) < 2:
        return None

    parsed_rows: List[List[str]] = []
    for ln in pipe_lines:
        if _PIPE_SEP_RE.match(ln):
            continue
        cells = [_collapse_spaces(c) for c in ln.strip("|").split("|")]
        if cells:
            parsed_rows.append(cells)

    if len(parsed_rows) < 2:
        return None
    col_count = max(len(r) for r in parsed_rows)
    if col_count < 2:
        return None
    norm_rows = [r + [""] * (col_count - len(r)) for r in parsed_rows]
    return {
        "type": "table",
        "headers": norm_rows[0],
        "rows": norm_rows[1:],
    }, idx


def _try_parse_spaced_table(lines: List[str], start: int) -> Optional[Tuple[Dict[str, Any], int]]:
    """Parses aligned tabular lines delimited by tabs or 2+ consecutive spaces."""
    rows: List[List[str]] = []
    idx = start
    while idx < len(lines):
        raw = lines[idx].rstrip()
        if not raw.strip():
            break
        if "\t" in raw:
            parts = [_collapse_spaces(p) for p in re.split(r"\t+", raw.strip()) if p.strip()]
        else:
            parts = [_collapse_spaces(p) for p in re.split(r" {2,}", raw.strip()) if p.strip()]
        # Skip single-column narrative lines
        if len(parts) < 2:
            break
        rows.append(parts)
        idx += 1

    if len(rows) < 2:
        return None
    # Verify consistent column count (>= 2) across rows so prose doesn't accidentally convert
    col_counts = [len(r) for r in rows]
    target_cols = col_counts[0]
    if target_cols < 2 or any(c != target_cols for c in col_counts):
        return None
    return {
        "type": "table",
        "headers": rows[0],
        "rows": rows[1:],
    }, idx


def _try_parse_edge_table(lines: List[str], start: int, caption: str = "") -> Optional[Tuple[Dict[str, Any], int]]:
    edges: List[List[str]] = []
    idx = start
    while idx < len(lines):
        ln = lines[idx].strip()
        if not ln:
            break
        m = _EDGE_RE.match(ln)
        if not m:
            break
        src, dst, w = m.group(1), m.group(2), m.group(3)
        edges.append([f"{src} → {dst}", w])
        idx += 1
    if len(edges) < 2:
        return None
    return {
        "type": "table",
        "caption": caption,
        "headers": ["Edge", "Weight / Cost"],
        "rows": edges,
    }, idx


def _try_parse_kv_table(lines: List[str], start: int, caption: str = "") -> Optional[Tuple[Dict[str, Any], int]]:
    pairs: List[Tuple[str, str]] = []
    idx = start
    while idx < len(lines):
        ln = lines[idx].strip()
        if not ln:
            break
        # Don't swallow long formula definitions like "- Low: μ_low(x) = 1 for x <= 30..."
        if "μ" in ln or "for " in ln.lower() or "≤" in ln or "≥" in ln or len(ln) > 48:
            break
        m = _KV_RE.match(ln)
        if not m:
            break
        pairs.append((m.group(1).strip(), m.group(2).strip()))
        idx += 1
    if len(pairs) < 2:
        return None

    # Compact horizontal table when keys and values are short and fit cleanly on one row
    if len(pairs) <= 8 and all(len(k) <= 10 and len(v) <= 10 for k, v in pairs):
        val_label = "Value"
        cap_low = caption.lower()
        if "heuristic" in cap_low or "h(" in cap_low:
            val_label = "h(n)"
        return {
            "type": "table",
            "caption": caption,
            "headers": ["Node / Item"] + [k for k, _ in pairs],
            "rows": [[val_label] + [v for _, v in pairs]],
        }, idx

    return {
        "type": "table",
        "caption": caption,
        "headers": ["Item", "Value"],
        "rows": [[k, v] for k, v in pairs],
    }, idx


def _try_parse_transition_matrix(lines: List[str], start: int, caption: str = "") -> Optional[Tuple[Dict[str, Any], int]]:
    row_map: Dict[str, Dict[str, str]] = {}
    row_order: List[str] = []
    col_order: List[str] = []
    idx = start
    while idx < len(lines):
        ln = lines[idx].strip()
        if not ln:
            break
        matches = _TRANSITION_PAIR_RE.findall(ln)
        if len(matches) < 2:
            break
        for src, dst, val in matches:
            if src not in row_map:
                row_map[src] = {}
                row_order.append(src)
            row_map[src][dst] = val
            if dst not in col_order:
                col_order.append(dst)
        idx += 1
    if len(row_order) < 2 or len(col_order) < 2:
        return None

    headers = ["From \\ To"] + col_order
    rows = [[r] + [row_map[r].get(c, "--") for c in col_order] for r in row_order]
    return {
        "type": "table",
        "caption": caption,
        "headers": headers,
        "rows": rows,
    }, idx


def _try_parse_emission_matrix(lines: List[str], start: int, caption: str = "") -> Optional[Tuple[Dict[str, Any], int]]:
    """Detects emission matrix rows like 'Sunny emits L with 0.1, M with 0.6, H with 0.3.'"""
    idx = start
    sub_notes: List[str] = []
    while idx < len(lines) and lines[idx].strip().lower().startswith("observation values"):
        sub_notes.append(_collapse_spaces(lines[idx]))
        idx += 1

    row_map: Dict[str, Dict[str, str]] = {}
    row_order: List[str] = []
    col_order: List[str] = []
    scan = idx
    while scan < len(lines):
        ln = lines[scan].strip()
        if not ln:
            break
        m = _EMISSION_LINE_RE.match(ln)
        if not m:
            break
        state = m.group(1)
        pairs = _EMISSION_PAIR_RE.findall(m.group(2))
        if not pairs:
            break
        if state not in row_map:
            row_map[state] = {}
            row_order.append(state)
        for obs, val in pairs:
            row_map[state][obs] = val
            if obs not in col_order:
                col_order.append(obs)
        scan += 1

    if len(row_order) < 2 or len(col_order) < 2:
        return None

    full_caption = caption
    if sub_notes:
        cap_clean = caption.rstrip(": ").strip()
        full_caption = f"{cap_clean} ({' '.join(sub_notes)})" if cap_clean else " ".join(sub_notes)
    return {
        "type": "table",
        "caption": full_caption,
        "headers": ["State \\ Obs"] + col_order,
        "rows": [[r] + [row_map[r].get(c, "--") for c in col_order] for r in row_order],
    }, scan


def _try_parse_subpart_line(line: str) -> Optional[Dict[str, Any]]:
    stripped = line.strip()
    if not stripped:
        return None
    m = _PART_PREFIX_RE.match(stripped)
    if not m:
        return None

    is_explicit_part = stripped.lower().startswith("part ")
    lead_marks = m.group(2) or m.group(3)
    tail_match = _TRAILING_MARKS_RE.search(stripped)

    # Guard against accidental inline "(a)" in plain prose when no marks & no "Part"
    if not is_explicit_part and not lead_marks and not tail_match:
        return None

    letter = m.group(1).lower()
    body = m.group(4).strip()
    marks = lead_marks

    if tail_match:
        marks = marks or tail_match.group(1) or tail_match.group(2)
        body = _TRAILING_MARKS_RE.sub("", body).strip()

    body = re.sub(r"^[:.\-]\s*", "", _collapse_spaces(body))
    marks = str(marks or "").strip()
    if marks == "0":
        marks = ""
    return {
        "type": "subpart",
        "label": f"({letter})",
        "text": body,
        "marks": marks,
    }


def parse_question_text_to_blocks(text: str) -> List[Dict[str, Any]]:
    """Converts saved raw question text into structured blocks (paragraphs, lists, tables, subparts)."""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return [{"type": "paragraph", "text": ""}]

    lines = raw.split("\n")
    blocks: List[Dict[str, Any]] = []
    i = 0
    n = len(lines)

    while i < n:
        ln = lines[i].strip()
        if not ln:
            i += 1
            continue

        # 1. Check sub-part line
        sp = _try_parse_subpart_line(ln)
        if sp:
            blocks.append(sp)
            i += 1
            continue

        # 2. Check pipe or spaced table directly at current line
        pipe_res = _try_parse_pipe_table(lines, i)
        if pipe_res:
            blocks.append(pipe_res[0])
            i = pipe_res[1]
            continue

        spaced_res = _try_parse_spaced_table(lines, i)
        if spaced_res:
            blocks.append(spaced_res[0])
            i = spaced_res[1]
            continue

        # 3. Check caption line ending with ':' followed immediately by structured table (edge/kv/transition/emission)
        if ln.endswith(":") and i + 1 < n:
            next_start = i + 1
            while next_start < n and not lines[next_start].strip():
                next_start += 1
            if next_start < n:
                cap = _collapse_spaces(ln)
                for fn in (_try_parse_transition_matrix, _try_parse_emission_matrix, _try_parse_edge_table, _try_parse_kv_table):
                    t_res = fn(lines, next_start, caption=cap)
                    if t_res:
                        blocks.append(t_res[0])
                        i = t_res[1]
                        break
                else:
                    t_res = None
                if t_res:
                    continue

        # 4. Check headerless edge / transition / emission / kv block starting right here
        for fn in (_try_parse_transition_matrix, _try_parse_emission_matrix, _try_parse_edge_table, _try_parse_kv_table):
            t_res = fn(lines, i, caption="")
            if t_res:
                blocks.append(t_res[0])
                i = t_res[1]
                break
        else:
            t_res = None
        if t_res:
            continue

        # 5. Check ordered list (1. ..., 2. ...)
        if _ORDERED_ITEM_RE.match(ln):
            items: List[str] = []
            while i < n:
                cur = lines[i].strip()
                m_ord = _ORDERED_ITEM_RE.match(cur)
                if not m_ord:
                    break
                items.append(_collapse_spaces(m_ord.group(2)))
                i += 1
            blocks.append({"type": "list", "ordered": True, "items": items})
            continue

        # 6. Check unordered bullet list (- ..., • ...)
        if _BULLET_ITEM_RE.match(ln):
            items = []
            while i < n:
                cur = lines[i].strip()
                m_bul = _BULLET_ITEM_RE.match(cur)
                if not m_bul:
                    break
                items.append(_collapse_spaces(m_bul.group(1)))
                i += 1
            blocks.append({"type": "list", "ordered": False, "items": items})
            continue

        # 7. Standard paragraph (join wrapped prose lines until blank line or structural delimiter)
        para_parts = [_collapse_spaces(ln)]
        if not ln.endswith(":"):
            j = i + 1
            while j < n:
                nxt = lines[j].strip()
                if not nxt:
                    break
                if (
                    nxt.endswith(":")
                    or "|" in nxt and nxt.startswith("|")
                    or _ORDERED_ITEM_RE.match(nxt)
                    or _BULLET_ITEM_RE.match(nxt)
                    or _try_parse_subpart_line(nxt)
                    or _EDGE_RE.match(nxt)
                    or _TRANSITION_PAIR_RE.findall(nxt)
                    or _EMISSION_LINE_RE.match(nxt)
                ):
                    break
                if len(re.split(r" {2,}|\t+", nxt)) >= 2 and j + 1 < n and len(re.split(r" {2,}|\t+", lines[j + 1].strip())) >= 2:
                    break
                para_parts.append(_collapse_spaces(nxt))
                j += 1
            i = j
        else:
            i += 1

        blocks.append({"type": "paragraph", "text": " ".join(para_parts).strip()})

    return blocks or [{"type": "paragraph", "text": _collapse_spaces(raw)}]


_META_RUBRIC_RE = re.compile(
    r"^\s*(?:the question requires|this question requires|the student must|students must|"
    r"the student is expected|the engineer should first|to answer this|model solution|"
    r"solution outline|marking scheme)\b",
    re.IGNORECASE,
)


def _should_fallback_to_plain_text(cleaned: List[Dict[str, Any]], q_text: str) -> bool:
    """Detects defective LLM block arrays (duplicate subparts, rubric meta-text, dropped stems)."""
    if not q_text:
        return False

    seen_subparts = set()
    block_texts: List[str] = []
    has_table = False

    for blk in cleaned:
        btype = str(blk.get("type") or "").lower()
        if btype == "table":
            has_table = True
            headers = [str(h) for h in (blk.get("headers") or [])]
            rows = blk.get("rows") or []
            block_texts.append(" ".join(headers + [str(c) for r in rows for c in r]))
        elif btype == "list":
            block_texts.extend(str(it) for it in (blk.get("items") or []))
        elif btype == "subpart":
            lbl = str(blk.get("label") or "").strip().lower()
            if lbl in seen_subparts:
                return True
            seen_subparts.add(lbl)
            block_texts.append(str(blk.get("text") or ""))
        else:
            txt = str(blk.get("text") or "")
            if _META_RUBRIC_RE.match(txt) and not _META_RUBRIC_RE.search(q_text):
                return True
            if txt.count("|") >= 4 and "\n" in q_text and q_text.count("|") >= 4:
                return True
            block_texts.append(txt)

    combined = " ".join(block_texts).strip()
    q_low = q_text.lower()
    comb_low = combined.lower()

    if len(q_text) >= 80:
        # Check whether the opening scenario/stem words were dropped from blocks
        lead_words = [w for w in re.findall(r"[a-z0-9]{3,}", q_low[:160])][:6]
        if len(lead_words) >= 4:
            hits = sum(1 for w in lead_words if w in comb_low)
            if hits < 2 and not has_table:
                return True
        # Check severe truncation when text subparts were collapsed into a short summary
        if not has_table and len(combined) < 0.52 * len(q_text):
            return True

    # If raw text clearly contains "(a)" / "(b)" subparts or "Part (a)" that were omitted
    if re.search(r"(?:^|\n)\s*(?:Part\s+)?\(\s*[ab]\s*\)", q_text, re.IGNORECASE) and not seen_subparts:
        return True

    return False


def normalize_question_blocks(q_or_text: Union[Dict[str, Any], str]) -> List[Dict[str, Any]]:
    """Returns normalized render blocks for either a Question dict (with optional 'blocks') or plain text."""
    if isinstance(q_or_text, dict):
        q_text = str(q_or_text.get("question_text") or q_or_text.get("text") or "").strip()
        raw_blocks = q_or_text.get("blocks")
        if isinstance(raw_blocks, list) and raw_blocks:
            cleaned: List[Dict[str, Any]] = []
            for blk in raw_blocks:
                if not isinstance(blk, dict):
                    continue
                btype = str(blk.get("type") or "paragraph").strip().lower()
                if btype == "table":
                    raw_rows = blk.get("rows") or []
                    headers = [_collapse_spaces(str(h)) for h in (blk.get("headers") or [])]
                    rows = [[_collapse_spaces(str(c)) for c in r] for r in raw_rows if isinstance(r, (list, tuple))]
                    if not headers and rows:
                        headers = rows[0]
                        rows = rows[1:]
                    if headers or rows:
                        cleaned.append({
                            "type": "table",
                            "caption": _collapse_spaces(str(blk.get("caption") or "")),
                            "headers": headers,
                            "rows": rows,
                        })
                elif btype == "list":
                    items = [_collapse_spaces(str(it)) for it in (blk.get("items") or []) if str(it).strip()]
                    if items:
                        cleaned.append({
                            "type": "list",
                            "ordered": bool(blk.get("ordered")),
                            "items": items,
                        })
                elif btype == "subpart":
                    label = _collapse_spaces(str(blk.get("label") or "(a)"))
                    if not label.startswith("("):
                        label = f"({label.strip('() ')})"
                    body = _collapse_spaces(str(blk.get("text") or ""))
                    marks = _collapse_spaces(str(blk.get("marks") or ""))
                    if marks == "0":
                        marks = ""
                    if body:
                        cleaned.append({"type": "subpart", "label": label, "text": body, "marks": marks})
                elif btype == "formula":
                    ftxt = _collapse_spaces(str(blk.get("text") or ""))
                    if ftxt:
                        cleaned.append({"type": "formula", "text": ftxt})
                else:
                    ptxt = _collapse_spaces(str(blk.get("text") or ""))
                    if ptxt:
                        # Check if a single paragraph block actually holds subparts or text tables
                        parsed_sub = parse_question_text_to_blocks(ptxt)
                        cleaned.extend(parsed_sub)
            if cleaned and not _should_fallback_to_plain_text(cleaned, q_text):
                return cleaned
        return parse_question_text_to_blocks(q_text)
    return parse_question_text_to_blocks(str(q_or_text or ""))


def blocks_to_plain_text(blocks: List[Dict[str, Any]]) -> str:
    """Converts structured blocks back to readable plain text (used for UI cards and verification)."""
    parts: List[str] = []
    for blk in blocks:
        btype = str(blk.get("type") or "paragraph").lower()
        if btype == "table":
            cap = str(blk.get("caption") or "").strip()
            if cap:
                parts.append(cap)
            headers = [str(h) for h in (blk.get("headers") or [])]
            if headers:
                parts.append("| " + " | ".join(headers) + " |")
                parts.append("| " + " | ".join("---" for _ in headers) + " |")
            for row in blk.get("rows") or []:
                parts.append("| " + " | ".join(str(c) for c in row) + " |")
        elif btype == "list":
            ordered = bool(blk.get("ordered"))
            for idx, it in enumerate(blk.get("items") or [], 1):
                prefix = f"{idx}." if ordered else "-"
                parts.append(f"{prefix} {it}")
        elif btype == "subpart":
            lbl = blk.get("label") or "(a)"
            txt = blk.get("text") or ""
            mks = blk.get("marks") or ""
            suffix = f" ({mks} marks)" if mks else ""
            parts.append(f"{lbl} {txt}{suffix}".strip())
        elif btype == "formula":
            parts.append(str(blk.get("text") or "").strip())
        else:
            txt = str(blk.get("text") or "").strip()
            if txt:
                parts.append(txt)
    return "\n\n".join(p for p in parts if p)
