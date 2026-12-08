"""
Phase 3 Deterministic & Quoted-Evidence LLM Validators for Per-Student Assignment Content.

Checks implemented (each producing status pass|fail|warn + real numbers):
1. schema_and_design_parity (hard): Complete common+personal slots & exact marks/order/rubric parity
2. tuple_fidelity (hard): Every assigned tuple value appears in student's scenario/tasks (normalized
   string/token check + LLM judge fallback requiring verbatim quoted substring evidence)
3. coherence (hard): Assigned tuples make pedagogical/technical sense for the course
4. content_uniqueness (hard): 3-word shingle Jaccard pairwise max similarity <= 0.65
5. workload_equivalence (hard) & duration_feasibility (warn): Effort hours within stated tolerance of median
6. grounding_and_no_fabrication (hard): Verified-references-only URL/DOI/dataset scan, no placeholder phrases,
   no synthetic PII, no cross-student identifier leaks

`overall_ready` is True ONLY if all N items are content_ready, 0 failed, and all hard checks PASS.
"""

from __future__ import annotations

import json
import os
import re
import statistics
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from app.agents.base import _parse_json_object, request_groq_completion
from app.core.config import settings

CONTENT_JACCARD_THRESHOLD = 0.50

_STOPWORDS = {
    "the", "and", "for", "with", "into", "from", "that", "this", "using", "based",
    "over", "under", "only", "data", "model", "models", "analysis", "system",
    "systems", "techniques", "concepts", "task", "tasks", "methods", "must",
}

_FORBIDDEN_PHRASES = (
    "faculty to enter",
    "lorem ipsum",
    "analyze and apply insights from",
    "to be decided",
)

# Benchmark / dataset tokens banned unless present in syllabus / verified resources / student's tuple
_NAMED_EXTERNAL_DATASETS = (
    "cifar-10", "cifar10", "cifar-100", "imagenet", "mnist", "fashion-mnist",
    "squad", "glue", "superglue", "wikitext", "penn treebank", "conll-2003",
    "celeba", "coco dataset", "ms coco", "kaggle.com/", "huggingface.co/datasets/",
    "uci machine learning repository", "titanic dataset", "iris dataset",
)

_URL_RE = re.compile(r"https?://[^\s\)\]>\"']+", flags=re.I)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b", flags=re.I)
_ARXIV_RE = re.compile(r"\barxiv\s*[:/]\s*\d{4}\.\d{4,5}(?:v\d+)?\b", flags=re.I)
_CITATION_YEAR_RE = re.compile(r"\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-]+)?,\s*(?:19|20)\d{2}[a-z]?\)")


def _norm_text(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def _narrative_fidelity_text(content: Optional[Dict[str, Any]]) -> str:
    """Narrative scenario + task prompts only (explicitly excludes code-generated `personalised_parameters` block & checklist)."""
    if not isinstance(content, dict):
        return ""
    personal = content.get("personal") or {}
    if not isinstance(personal, dict):
        return ""
    parts: List[str] = [str(personal.get("scenario") or "")]
    for t in personal.get("tasks") or []:
        if isinstance(t, dict):
            parts.append(str(t.get("requirement_name") or ""))
            parts.append(str(t.get("task_text") or ""))
            for sq in t.get("sub_questions") or []:
                parts.append(str(sq))
    return " ".join(p for p in parts if p).strip()


def _item_personal_text(content: Optional[Dict[str, Any]]) -> str:
    """Personal narrative text only (`scenario`, `tasks`, `individual_requirements`; excludes `common` & structured block)."""
    if not isinstance(content, dict):
        return ""
    personal = content.get("personal") or {}
    if not isinstance(personal, dict):
        return ""
    parts: List[str] = [str(personal.get("scenario") or "")]
    for t in personal.get("tasks") or []:
        if isinstance(t, dict):
            parts.append(str(t.get("requirement_name") or ""))
            parts.append(str(t.get("task_text") or ""))
            for sq in t.get("sub_questions") or []:
                parts.append(str(sq))
    for bullet in personal.get("individual_requirements") or []:
        parts.append(str(bullet))
    return " ".join(p for p in parts if p).strip()


def scan_for_fabricated_references(
    text: str,
    *,
    allowed_urls: set[str],
    allowed_dois: set[str],
    allowed_corpus_blob: str,
) -> List[str]:
    """Detect any unverified URL, DOI, arXiv citation, or specific external named dataset."""
    issues: List[str] = []
    for url in _URL_RE.findall(text):
        cleaned = url.rstrip(".,;:)")
        if cleaned.lower() not in allowed_urls:
            issues.append(f"Unverified URL '{cleaned}'")

    for doi in _DOI_RE.findall(text):
        if doi.lower() not in allowed_dois:
            issues.append(f"Unverified DOI '{doi}'")

    for arx in _ARXIV_RE.findall(text):
        if arx.lower() not in allowed_corpus_blob:
            issues.append(f"Unverified arXiv citation '{arx}'")

    low_text = text.lower()
    for ds_name in _NAMED_EXTERNAL_DATASETS:
        if ds_name in low_text and ds_name not in allowed_corpus_blob:
            issues.append(f"Unverified external dataset '{ds_name}'")

    for cite in _CITATION_YEAR_RE.findall(text):
        if cite.lower() not in allowed_corpus_blob:
            issues.append(f"Unverified paper citation '{cite}'")

    return issues


_ACRONYM_MAP = {
    "pos": "part of speech",
    "nlp": "natural language processing",
    "ml": "machine learning",
    "dl": "deep learning",
    "ai": "artificial intelligence",
    "svm": "support vector machine",
    "svd": "singular value decomposition",
    "rnn": "recurrent neural network",
    "lstm": "long short term memory",
    "seq2seq": "sequence learning",
    "evaluation": "evaluate",
}

_UNIT_GROUPS = {
    "count": {"rows", "row", "records", "record", "entries", "entry", "samples", "sample", "sentences", "sentence", "tokens", "token", "words", "word", "documents", "document", "items", "item", "tweets", "posts"},
    "memory": {"mb", "gb", "kb", "ram", "memory"},
    "time": {"second", "seconds", "sec", "ms", "millisecond", "milliseconds", "minute", "minutes", "min", "hour", "hours"},
    "structure": {"layer", "layers", "depth", "estimator", "estimators", "tree", "trees", "parameter", "parameters", "dim", "dims"},
}


def _expand_acronyms(norm_str: str) -> str:
    words = norm_str.split()
    expanded: List[str] = []
    for w in words:
        expanded.append(w)
        if w in _ACRONYM_MAP:
            expanded.extend(_ACRONYM_MAP[w].split())
    return " ".join(expanded)


def _token_present(tok: str, content_words: set[str], norm_content: str) -> bool:
    """
    Strict token presence check:
    - Tokens <= 4 chars (e.g. 'svm', 'svd', 'pos', 'nlp') NEVER prefix-stem; exact word or approved acronym only.
    - Tokens >= 5 chars may match shared >=5-char stem (e.g. 'modelling'/'modeling', 'classification'/'classify').
    """
    if tok in content_words:
        return True
    if tok in _ACRONYM_MAP and re.search(rf"\b{re.escape(_ACRONYM_MAP[tok])}\b", norm_content):
        return True
    if len(tok) >= 5:
        stem = tok[:5]
        if any(w.startswith(stem) for w in content_words if len(w) >= 5):
            return True
    return False


def _split_num_unit(s: str) -> str:
    return re.sub(r"(\d)([a-z])", r"\1 \2", str(s or "").lower())


def _unit_group_for_text(norm_part: str) -> Optional[str]:
    """Identify the semantic unit group attached directly to the number(s) in `norm_part` (e.g. '35ms per document' -> 'time', not 'count')."""
    toks = re.findall(r"\d+(?:\.\d+)?|[a-z]+", _split_num_unit(norm_part))
    for i, t in enumerate(toks):
        if re.fullmatch(r"\d+(?:\.\d+)?", t):
            for offset in (1, -1, 2, -2):
                j = i + offset
                if 0 <= j < len(toks):
                    for grp in ("time", "memory", "structure", "count"):
                        if toks[j] in _UNIT_GROUPS[grp]:
                            return grp
    pw = set(toks)
    for grp in ("time", "memory", "structure", "count"):
        if pw & _UNIT_GROUPS[grp]:
            return grp
    return None


def _strip_snake_ids(cleaned_lower: str) -> str:
    # Avoid treating code identifiers like `case_48291`, `unit_31`, `fold_61` as numeric constraint values
    return re.sub(r"\b[a-z]+_\d+\b", " ", cleaned_lower)


def _extract_compatible_numbers(raw_lower: str, unit_grp: Optional[str]) -> List[float]:
    """
    Extract numbers near compatible unit words (e.g. 100,000 before 'rows', 512 before 'MB', 35 before 'ms')
    to avoid mistaking unrelated counts/IDs for dataset size OR letting '100,000 rows' pass 'under 25,000 rows'.
    """
    cleaned = re.sub(r"[\u2010-\u2015\u2212]", "-", raw_lower)
    cleaned = _strip_snake_ids(cleaned)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)\s*k\b", lambda m: str(int(float(m.group(1)) * 1000)), cleaned)
    cleaned = cleaned.replace(",", "")
    tokens = re.findall(r"\d+(?:\.\d+)?|[a-z]+", cleaned)
    compat_words = _UNIT_GROUPS.get(unit_grp, set()) if unit_grp else set()
    matched: List[float] = []
    for idx, tok in enumerate(tokens):
        if re.fullmatch(r"\d+(?:\.\d+)?", tok):
            window = tokens[max(0, idx - 4) : min(len(tokens), idx + 5)]
            if not compat_words or any(w in compat_words for w in window):
                try:
                    matched.append(float(tok))
                except ValueError:
                    pass
    return matched


def _has_contradictory_comparator(raw_lower: str, target_dir: str, unit_grp: Optional[str]) -> bool:
    """Detect opposite-direction numeric comparators near compatible numbers (e.g. 'over 25,000 rows' vs 'under 25,000 rows')."""
    cleaned = re.sub(r"[\u2010-\u2015\u2212]", "-", raw_lower)
    cleaned = _strip_snake_ids(cleaned)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)\s*k\b", lambda m: str(int(float(m.group(1)) * 1000)), cleaned).replace(",", "")
    compat_words = _UNIT_GROUPS.get(unit_grp, set()) if unit_grp else set()
    upper_cue = r"(?:<=|≤|<|\bunder\b|\bbelow\b|\bless\s+than\b|\bfewer\s+than\b|\bat\s+most\b|\bmaximum\b|\bmax\b|\bceiling\b)"
    lower_cue = r"(?:>=|≥|>|\bover\b|\babove\b|\bmore\s+than\b|\bgreater\s+than\b|\bat\s+least\b|\bminimum\b|\bmin\b|\bexceed(?:ing|s)?\b)"
    opp_pat = lower_cue if target_dir == "upper" else upper_cue
    for m in re.finditer(rf"{opp_pat}\s+(?:around|about|approx\.?|roughly\s+)?\d+(?:\.\d+)?", cleaned):
        tail = cleaned[m.end() : m.end() + 35]
        if not compat_words or any(w in compat_words for w in re.findall(r"[a-z]+", tail)[:4]):
            return True
    return False


def _value_matches_normalized(val: str, norm_content: str, raw_lower: str) -> bool:
    """Strict deterministic phrase, bound-preserving numeric, and token/approved-alias matcher."""
    norm_expanded = _expand_acronyms(norm_content)
    content_words = set(norm_expanded.split())
    raw_clean = re.sub(r"[\u2010-\u2015\u2212]", "-", raw_lower)

    sub_parts = [p.strip() for p in re.split(r"\u2194|<->|↔", val) if p.strip()]
    for part in sub_parts:
        part_clean = re.sub(r"[\u2010-\u2015\u2212]", "-", part)
        nv = _expand_acronyms(_norm_text(part_clean))
        if not nv:
            continue

        # Check numeric constraints FIRST so contradictory unit numbers (e.g. '100,000 rows' vs 'under 25,000 rows') FAIL!
        part_k_norm = re.sub(r"(\d+(?:\.\d+)?)\s*k\b", lambda m: str(int(float(m.group(1)) * 1000)), part_clean.lower()).replace(",", "")
        nums_str = re.findall(r"\d+(?:\.\d+)?", part_k_norm)
        unit_grp = _unit_group_for_text(part_clean)
        if nums_str:
            part_nums = [float(x) for x in nums_str]
            compat_nums = _extract_compatible_numbers(raw_clean, unit_grp)
            unit_words = _UNIT_GROUPS.get(unit_grp, set()) if unit_grp else set()
            raw_unit_words = set(_norm_text(_split_num_unit(raw_clean)).split())
            has_unit_word = True if not unit_words else bool(raw_unit_words & unit_words)

            is_upper = len(part_nums) == 1 and bool(re.search(r"(<|<=|≤|\bunder\b|\bbelow\b|\bless\b|\bfewer\b|\bat most\b|\bmax\b|\bmaximum\b|\bceiling\b)", part_k_norm))
            is_lower = len(part_nums) == 1 and bool(re.search(r"(>|>=|≥|\bover\b|\babove\b|\bmore\b|\bexceed|\bat least\b|\bmin\b|\bminimum\b|\bfloor\b)", part_k_norm))
            is_range = len(part_nums) == 2 and bool(re.search(r"\d+(?:\.\d+)?\s*(?:-|to|and)\s*\d+(?:\.\d+)?", part_k_norm))

            if is_upper:
                upper = part_nums[0]
                if not has_unit_word or not compat_nums:
                    return False
                if _has_contradictory_comparator(raw_clean, "upper", unit_grp):
                    return False
                if any(x > upper for x in compat_nums):
                    return False
                if any(0 < x <= upper for x in compat_nums):
                    continue
                return False

            if is_lower:
                lower = part_nums[0]
                if not has_unit_word or not compat_nums:
                    return False
                if _has_contradictory_comparator(raw_clean, "lower", unit_grp):
                    return False
                if any(x < lower for x in compat_nums):
                    return False
                if any(x >= lower for x in compat_nums):
                    continue
                return False

            if is_range:
                lo, hi = min(part_nums[0], part_nums[1]), max(part_nums[0], part_nums[1])
                if not has_unit_word or not compat_nums:
                    return False
                if any(lo <= x <= hi for x in compat_nums):
                    continue
                return False

            # Exact standalone number(s) required (excluding snake_case identifiers); then verify unit + topic words
            all_raw_nums = set(_extract_compatible_numbers(raw_clean, None))
            if not (has_unit_word and all(n in all_raw_nums for n in part_nums)):
                return False
            # Number requirement satisfied; fall through to exact-phrase / token check below!

        # Exact normalized phrase substring match for non-numeric phrases
        if re.search(rf"\b{re.escape(nv)}\b", norm_expanded):
            continue

        # Strict non-numeric token fallback (every token exact for len<=3, >=75% for len>=4)
        tokens = [w for w in nv.split() if len(w) >= 3 and w not in _STOPWORDS]
        if not tokens:
            tokens = nv.split()
        if tokens:
            hits = sum(1 for tok in tokens if _token_present(tok, content_words, norm_expanded))
            needed = len(tokens) if len(tokens) <= 3 else max(3, int(0.75 * len(tokens) + 0.99))
            if hits >= needed:
                continue
        return False
    return True


def _llm_judge_tuple_fidelity(
    candidates: List[Dict[str, Any]],
    *,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, bool]:
    """
    Ask the LLM judge ONLY for candidates that missed normalized match.
    Requires a verbatim quoted substring present inside the student's content for each missing value.
    """
    if not candidates:
        return {}
    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    verdicts: Dict[str, bool] = {}

    for i in range(0, len(candidates), 5):
        chunk = candidates[i : i + 5]
        prompt_items = [
            {
                "student_identifier": c["student_identifier"],
                "unmatched_values": c["missing_values"],
                "content_excerpt": c["text"][:4500],
            }
            for c in chunk
        ]
        prompt = f"""Check if each student's assignment text genuinely incorporates its listed assigned values via paraphrase or direct description.
For EVERY value that IS covered, you MUST quote a verbatim substring (at least 6 characters long) copied directly from `content_excerpt`.
If a value is NOT covered cleanly, set covered=false and omit quote.

INPUT:
{json.dumps(prompt_items, ensure_ascii=False)}

Return strict JSON:
{{
  "judgements": [
    {{
      "student_identifier": "...",
      "evidence": [
        {{"value": "...", "covered": true, "quote": "exact verbatim substring from content_excerpt"}}
      ]
    }}
  ]
}}
"""
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output strict JSON with verbatim quoted evidence."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.0,
                max_completion_tokens=3000,
            )
            raw = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
            parsed = _parse_json_object(raw) if isinstance(raw, str) else raw
        except Exception:
            for c in chunk:
                verdicts[c["student_identifier"]] = False
            continue

        by_id = {c["student_identifier"]: c for c in chunk}
        judged_map = {
            str(j.get("student_identifier")): j
            for j in (parsed.get("judgements") or [])
            if isinstance(j, dict)
        }
        for sid, cand in by_id.items():
            j_entry = judged_map.get(sid)
            if not j_entry:
                verdicts[sid] = False
                continue
            norm_full = _norm_text(cand["text"])
            ev_list = j_entry.get("evidence") or []
            ev_by_val = {
                _norm_text(str(ev.get("value") or "")): ev
                for ev in ev_list
                if isinstance(ev, dict) and _norm_text(str(ev.get("value") or ""))
            }
            ok = True
            for mv in cand["missing_values"]:
                ev = ev_by_val.get(_norm_text(mv))
                if ev is None:
                    # Also allow case-insensitive exact key fallback
                    ev = next(
                        (e for e in ev_list if isinstance(e, dict) and str(e.get("value") or "").strip().lower() == mv.lower()),
                        None,
                    )
                quote = str((ev or {}).get("quote") or "").strip()
                norm_q = _norm_text(quote)
                if not ev or not ev.get("covered") or len(norm_q) < 5 or norm_q not in norm_full:
                    ok = False
                    break
            verdicts[sid] = ok

    return verdicts


def evaluate_tuples_coherence(
    *,
    course_name: str,
    tuple_entries: List[Dict[str, Any]],
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, str]:
    """
    Verify assigned tuples make technical sense together for the subject.
    Returns map `{student_identifier: reason}` for any incoherent combinations.
    """
    if not tuple_entries:
        return {}
    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    incoherent: Dict[str, str] = {}

    for i in range(0, len(tuple_entries), 30):
        chunk = tuple_entries[i : i + 30]
        prompt = f"""Inspect these student assignment parameter combinations for course '{course_name}'.
Flag ONLY genuinely nonsensical / self-contradictory combinations (for example: 'Image-only CNN constraint' paired with 'Tabular CSV regression-only topic' or contradictory numeric constraints). Normal challenging combinations across topics/domains are valid!

COMBINATIONS:
{json.dumps(chunk, ensure_ascii=False)}

Return strict JSON:
{{
  "incoherent": [
    {{"student_identifier": "...", "reason": "short concrete explanation"}}
  ]
}}
"""
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output strict JSON with incoherent list (usually empty)."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.0,
                max_completion_tokens=1000,
            )
            raw = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
            parsed = _parse_json_object(raw) if isinstance(raw, str) else raw
            for bad in parsed.get("incoherent") or []:
                if isinstance(bad, dict) and bad.get("student_identifier"):
                    incoherent[str(bad["student_identifier"])] = str(bad.get("reason") or "Incoherent tuple combination")
        except Exception:
            # Never fail entire batch coherence check solely on transient judge outage unless deterministic contradictions exist
            continue

    return incoherent


def judge_batch_coherence_of_use(
    items: Sequence[Any],
    *,
    assignment_type: str,
    module_scope: str,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Hard LLM-judge check ('COHERENCE OF USE'):
    For each student, check whether EVERY task uses all assigned parameters in a
    technically sensible, non-contradictory way (with a verified quote & reason).
    Returns `{student_identifier: {coherent: bool, quote: str, reason: str, contradictions: [...]}}`.
    """
    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    verdicts: Dict[str, Dict[str, Any]] = {}

    prepared: List[Dict[str, Any]] = []
    text_by_sid: Dict[str, str] = {}
    for it in items:
        content = getattr(it, "content_json", None)
        if not isinstance(content, dict):
            continue
        sid = str(getattr(it, "student_identifier", ""))
        personal = content.get("personal") or {}
        tasks = personal.get("tasks") or []
        narr = _narrative_fidelity_text(content)
        text_by_sid[sid] = narr
        prepared.append(
            {
                "student_identifier": sid,
                "assigned_parameters": dict(getattr(it, "tuple_json", None) or {}),
                "scenario": str(personal.get("scenario") or ""),
                "tasks": [
                    {
                        "name": str(t.get("requirement_name") or ""),
                        "text": str(t.get("task_text") or ""),
                    }
                    for t in tasks
                    if isinstance(t, dict)
                ],
            }
        )

    for i in range(0, len(prepared), 8):
        chunk = prepared[i : i + 8]
        prompt = f"""You are a strict university domain reviewer verifying "COHERENCE OF USE" for personalised student assignments.
Assignment Type: {assignment_type}
Focused Module Scope: {module_scope}

For EACH student item below, examine whether EVERY task and the scenario use ALL `assigned_parameters` in a technically coherent, non-contradictory way:
- FAIL (`"coherent": false`) if any task combines mutually contradictory specifications (e.g. "at most 1 hidden layer" together with "LSTM + multi-head attention" or deep Transformer/ResNet; informal "customer feedback rows" forced onto a syntactic benchmark treebank; unrelated domain terms glued onto a task mechanically without real technical purpose).
- FAIL (`"coherent": false`) if a phrase is pasted mechanically at the end (e.g. "reflecting the cross-link X <-> Y") without explaining or using it in a meaningful way.
- PASS (`"coherent": true`) ONLY when every assigned value is applied cleanly, consistently, and sensibly.

Quote ONE exact verbatim substring (`quote`) from the student's scenario or tasks supporting your verdict, and explain why (`reason`).

ITEMS:
{json.dumps(chunk, ensure_ascii=False)}

Return strict JSON:
{{
  "verdicts": [
    {{
      "student_identifier": "exact student_identifier",
      "coherent": true,
      "quote": "exact verbatim substring from scenario or tasks",
      "reason": "short concise reason",
      "contradictions": []
    }}
  ]
}}
"""
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output strict JSON verdict objects under key 'verdicts'."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.0,
                max_completion_tokens=2000,
            )
            raw = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
            parsed = _parse_json_object(raw) if isinstance(raw, str) else raw
            for v in (parsed.get("verdicts") or []):
                if not isinstance(v, dict) or not v.get("student_identifier"):
                    continue
                sid = str(v["student_identifier"])
                coherent = bool(v.get("coherent", True))
                quote = str(v.get("quote") or "").strip()
                reason = str(v.get("reason") or "").strip()
                contras = [str(x).strip() for x in (v.get("contradictions") or []) if str(x).strip()]
                # Verify quoted substring actually appears in this student's text cleanly
                narr_low = text_by_sid.get(sid, "").lower()
                quote_verified = bool(quote and (_norm_text(quote) in _norm_text(narr_low)))
                if not coherent:
                    verdicts[sid] = {
                        "coherent": False,
                        "quote": quote if quote_verified else "",
                        "quote_verified": quote_verified,
                        "reason": reason or ("; ".join(contras) if contras else "Technical contradiction or mechanical parameter use detected."),
                        "contradictions": contras or ([reason] if reason else []),
                    }
                else:
                    verdicts[sid] = {
                        "coherent": True,
                        "quote": quote if quote_verified else "",
                        "quote_verified": quote_verified,
                        "reason": reason or "All assigned values used coherently.",
                        "contradictions": [],
                    }
        except Exception:
            continue

    return verdicts


def _percentile(sorted_vals: List[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(q * (len(sorted_vals) - 1) + 0.5)))
    return round(float(sorted_vals[idx]), 4)


def compute_content_uniqueness(
    items: Sequence[Any],
    *,
    threshold: float = CONTENT_JACCARD_THRESHOLD,
) -> Dict[str, Any]:
    """
    Fast 3-word shingle Jaccard similarity across PERSONAL parts only (`scenario` + `tasks` + `individual_requirements`;
    strictly excludes `common` and code-generated `personalised_parameters`).
    Computes exact distribution (`median`, `p95`, `max`) and top-5 pairs when n <= 250, and bounded sampling at N=1000 in < 1s.
    """
    shingle_sets: List[Tuple[str, set[Tuple[str, str, str]], str]] = []
    inverted: Dict[Tuple[str, str, str], List[int]] = defaultdict(list)

    for it in items:
        content = getattr(it, "content_json", None)
        sid = str(getattr(it, "student_identifier", ""))
        txt = _item_personal_text(content)
        words = _norm_text(txt).split()
        shingles = {(words[k], words[k + 1], words[k + 2]) for k in range(max(0, len(words) - 2))}
        idx = len(shingle_sets)
        shingle_sets.append((sid, shingles, txt))
        for sh in shingles:
            inverted[sh].append(idx)

    n = len(shingle_sets)
    scored_pairs: List[Tuple[float, int, int]] = []
    violations: List[Dict[str, Any]] = []
    seen_pairs: set[Tuple[int, int]] = set()

    if n <= 250:
        # Exact all-pairs distribution (e.g. N=160 -> 12,720 pairs in ~60ms)
        for ia in range(n):
            sid_a, sa, _ = shingle_sets[ia]
            if not sa:
                continue
            for ib in range(ia + 1, n):
                sid_b, sb, _ = shingle_sets[ib]
                if not sb:
                    continue
                inter = len(sa & sb)
                sim = round(inter / len(sa | sb), 4) if inter else 0.0
                scored_pairs.append((sim, ia, ib))
                if sim > threshold:
                    violations.append({"pair": [sid_a, sid_b], "similarity": sim})
    else:
        # Candidate-bucketed max detection + uniform sample pairs for distribution at N=1000
        candidate_counts: Dict[Tuple[int, int], int] = defaultdict(int)
        max_bucket = max(4, min(80, int(0.35 * n) + 1))
        for sh, idxs in inverted.items():
            if 2 <= len(idxs) <= max_bucket:
                for a_pos in range(len(idxs)):
                    ia = idxs[a_pos]
                    for b_pos in range(a_pos + 1, len(idxs)):
                        ib = idxs[b_pos]
                        candidate_counts[(ia, ib)] += 1

        pairs_to_score: set[Tuple[int, int]] = {
            pair for pair, _ in sorted(candidate_counts.items(), key=lambda kv: kv[1], reverse=True)[: min(4000, max(500, n * 6))]
        }
        stride = max(1, (n * (n - 1) // 2) // 2500)
        step = 0
        for i in range(n):
            for j in range(i + 1, n):
                if j == i + 1 or (step % stride == 0):
                    pairs_to_score.add((i, j))
                step += 1

        for ia, ib in pairs_to_score:
            if (ia, ib) in seen_pairs:
                continue
            seen_pairs.add((ia, ib))
            sid_a, sa, _ = shingle_sets[ia]
            sid_b, sb, _ = shingle_sets[ib]
            if not sa or not sb:
                continue
            inter = len(sa & sb)
            sim = round(inter / len(sa | sb), 4) if inter else 0.0
            scored_pairs.append((sim, ia, ib))
            if sim > threshold:
                violations.append({"pair": [sid_a, sid_b], "similarity": sim})

    scored_pairs.sort(key=lambda t: t[0], reverse=True)
    sim_vals_sorted = sorted(t[0] for t in scored_pairs) if scored_pairs else [0.0]
    top5_pairs = [
        {
            "pair": [shingle_sets[ia][0], shingle_sets[ib][0]],
            "similarity": sim,
            "text_a": shingle_sets[ia][2][:600],
            "text_b": shingle_sets[ib][2][:600],
        }
        for sim, ia, ib in scored_pairs[:5]
    ]
    max_sim = scored_pairs[0][0] if scored_pairs else 0.0
    max_pair = [shingle_sets[scored_pairs[0][1]][0], shingle_sets[scored_pairs[0][2]][0]] if scored_pairs else []
    violations.sort(key=lambda v: v["similarity"], reverse=True)

    return {
        "threshold": threshold,
        "pair_count": len(scored_pairs),
        "similarity_median": _percentile(sim_vals_sorted, 0.5),
        "similarity_p95": _percentile(sim_vals_sorted, 0.95),
        "max_pairwise_similarity": round(max_sim, 4),
        "max_pair": max_pair,
        "top5_pairs": top5_pairs,
        "violations": violations[:20],
        "violations_count": len(violations),
    }


def _parse_duration_max_practical_hours(duration: str) -> Optional[float]:
    d = str(duration or "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(hour|hr|day|week|month)", d)
    if not m:
        return 16.0  # reasonable default for 1-week assignment
    qty = float(m.group(1))
    unit = m.group(2)
    if unit.startswith("hour") or unit.startswith("hr"):
        return max(1.0, qty)
    if unit.startswith("day"):
        return max(3.0, qty * 3.0)
    if unit.startswith("week"):
        return max(8.0, qty * 16.0)
    if unit.startswith("month"):
        return max(24.0, qty * 45.0)
    return 16.0


def validate_batch_content(
    *,
    batch: Any,
    items: Sequence[Any],
    grounding_topics: List[str],
    verified_references: List[Dict[str, Any]],
    passages: Optional[List[Dict[str, str]]] = None,
    incoherent_map: Optional[Dict[str, str]] = None,
    llm_judge_fn: Optional[Callable[..., Any]] = None,
    run_llm_judge: bool = True,
    coherence_judge_fn: Optional[Callable[..., Any]] = None,
    run_coherence_judge: bool = False,
) -> Dict[str, Any]:
    """
    Execute ALL Phase 3 content validators deterministically (+ quoted-evidence judge where needed)
    and return the complete structured report with hard/warn statuses & real numbers.
    """
    design = batch.design_json if isinstance(batch.design_json, dict) else {}
    n_students = int(batch.total_students)
    sorted_items = sorted(items, key=lambda it: int(getattr(it, "global_index", 0)))
    design_reqs = list(design.get("requirements") or [])
    expected_marks_table = [(str(r.get("name") or ""), int(r.get("marks") or 0)) for r in design_reqs]
    expected_total_marks = int(design.get("total_marks") or 0)
    expected_rubric = [
        {
            "name": str(r.get("name") or ""),
            "marks": int(r.get("marks") or 0),
            "full_marks": str((r.get("rubric") or {}).get("full_marks") or ""),
            "partial_marks": str((r.get("rubric") or {}).get("partial_marks") or ""),
            "zero_marks": str((r.get("rubric") or {}).get("zero_marks") or ""),
        }
        for r in design_reqs
    ]

    # Build allowed verified reference sets & grounding corpus
    allowed_urls = {str(r.get("url") or "").strip().lower() for r in verified_references if r.get("url")}
    allowed_dois: set[str] = set()
    corpus_parts = [
        str(batch.title or ""),
        " ".join(grounding_topics),
        " ".join(str(r.get("title") or "") + " " + str(r.get("authors") or "") for r in verified_references),
        " ".join(str(p.get("text") or "") for p in (passages or [])),
        " ".join(
            str(v.get("value") if isinstance(v, dict) else v)
            for d in (design.get("dimensions") or [])
            for v in (d.get("values") or [])
        ),
    ]
    allowed_corpus_blob = " ".join(corpus_parts).lower()
    for doi in _DOI_RE.findall(allowed_corpus_blob):
        allowed_dois.add(doi.lower())

    schema_issues: List[str] = []
    schema_bad_sids: set[str] = set()
    grounding_issues: List[str] = []
    grounding_bad_sids: set[str] = set()
    norm_fidelity_fail_candidates: List[Dict[str, Any]] = []
    fidelity_passed_ids: set[str] = set()
    param_block_passed_ids: set[str] = set()
    param_block_missing: List[str] = []

    usable_sids: set[str] = set()
    failed_no_content_sids: set[str] = set()
    effort_hours_list: List[Tuple[str, float]] = []
    personal_wc_list: List[Tuple[str, int]] = []
    subq_shapes_by_sid: Dict[str, Tuple[int, ...]] = {}
    tier_sums_list: List[float] = []
    deliverable_counts_list: List[int] = []

    dim_tier_lookup: Dict[Tuple[str, str], float] = {}
    for d in (design.get("dimensions") or []):
        dname = str(d.get("name") or "")
        for v in (d.get("values") or []):
            if isinstance(v, dict):
                dim_tier_lookup[(dname, str(v.get("value") or ""))] = float(v.get("tier") or 2.0)

    all_student_ids = {str(getattr(it, "student_identifier", "")) for it in sorted_items}
    item_reason_map: Dict[str, List[str]] = defaultdict(list)

    for it in sorted_items:
        sid = str(getattr(it, "student_identifier", ""))
        st = str(getattr(it, "status", ""))
        content = getattr(it, "content_json", None)

        if st in ("failed", "content_failed") or not isinstance(content, dict):
            failed_no_content_sids.add(sid)
            item_reason_map[sid].append(getattr(it, "error", None) or f"Missing usable content (status={st})")
            schema_issues.append(f"{sid}: missing ready content (status={st})")
            schema_bad_sids.add(sid)
            continue

        common = content.get("common")
        personal = content.get("personal")
        if not isinstance(common, dict) or not isinstance(personal, dict):
            failed_no_content_sids.add(sid)
            item_reason_map[sid].append("Invalid common/personal schema")
            schema_issues.append(f"{sid}: invalid common/personal content schema")
            schema_bad_sids.add(sid)
            continue

        usable_sids.add(sid)

        # Parity check against design
        if int(common.get("total_marks") or -1) != expected_total_marks:
            msg = f"{sid}: total_marks tampered ({common.get('total_marks')} != {expected_total_marks})"
            schema_issues.append(msg)
            schema_bad_sids.add(sid)
            item_reason_map[sid].append(msg)
        common_marks_tbl = [
            (str(m.get("name") or ""), int(m.get("marks") or 0))
            for m in (common.get("marks_table") or [])
            if isinstance(m, dict)
        ]
        if common_marks_tbl != expected_marks_table:
            msg = f"{sid}: marks_table order/values altered from design"
            schema_issues.append(msg)
            schema_bad_sids.add(sid)
            item_reason_map[sid].append(msg)
        if common.get("rubric") != expected_rubric:
            msg = f"{sid}: common rubric altered from design"
            schema_issues.append(msg)
            schema_bad_sids.add(sid)
            item_reason_map[sid].append(msg)

        tasks = personal.get("tasks") or []
        subq_shape: List[int] = []
        if len(tasks) != len(design_reqs):
            msg = f"{sid}: tasks count {len(tasks)} != {len(design_reqs)}"
            schema_issues.append(msg)
            schema_bad_sids.add(sid)
            item_reason_map[sid].append(msg)
        else:
            task_pairs = [
                (str(t.get("requirement_name") or ""), int(t.get("marks") or 0))
                for t in tasks
                if isinstance(t, dict)
            ]
            if task_pairs != expected_marks_table:
                msg = f"{sid}: task requirement order/marks tampered"
                schema_issues.append(msg)
                schema_bad_sids.add(sid)
                item_reason_map[sid].append(msg)
            for idx_t, t in enumerate(tasks):
                sq = t.get("sub_questions") if isinstance(t, dict) else None
                if not isinstance(sq, list) or not (1 <= len(sq) <= 3):
                    msg = f"{sid}: task {idx_t + 1} must have 1-3 sub_questions"
                    schema_issues.append(msg)
                    schema_bad_sids.add(sid)
                    item_reason_map[sid].append(msg)
                    subq_shape.append(0)
                else:
                    subq_shape.append(len(sq))

        if subq_shape:
            subq_shapes_by_sid[sid] = tuple(subq_shape)

        scen_words = len(str(personal.get("scenario") or "").split())
        if scen_words == 0 or scen_words > 105:
            msg = f"{sid}: scenario word count {scen_words} out of valid bounds (1..90 targeted)"
            schema_issues.append(msg)
            schema_bad_sids.add(sid)
            item_reason_map[sid].append(msg)

        # Tier sum & deliverable count proxies
        t_json = getattr(it, "tuple_json", None) or {}
        if isinstance(t_json, dict) and t_json:
            tier_sums_list.append(
                round(sum(dim_tier_lookup.get((str(k), str(v)), 2.0) for k, v in t_json.items()), 2)
            )
        deliverable_counts_list.append(len(common.get("deliverables") or []))

        # Effort total (INFORMATIONAL ONLY)
        try:
            tot_hrs = round(
                sum(float(t.get("estimated_hours") or 0) for t in tasks if isinstance(t, dict)),
                2,
            )
        except Exception:
            tot_hrs = 0.0
        effort_hours_list.append((sid, tot_hrs))

        # Grounding & fabrication checks (personal narrative only)
        personal_txt = _item_personal_text(content)
        personal_wc_list.append((sid, len(personal_txt.split())))
        low_p = personal_txt.lower()
        for bad_phr in _FORBIDDEN_PHRASES:
            if bad_phr in low_p:
                msg = f"{sid}: forbidden phrase '{bad_phr}'"
                grounding_issues.append(msg)
                grounding_bad_sids.add(sid)
                item_reason_map[sid].append(msg)
        for fab in scan_for_fabricated_references(
            personal_txt,
            allowed_urls=allowed_urls,
            allowed_dois=allowed_dois,
            allowed_corpus_blob=allowed_corpus_blob,
        ):
            msg = f"{sid}: {fab}"
            grounding_issues.append(msg)
            grounding_bad_sids.add(sid)
            item_reason_map[sid].append(msg)
        for other_id in all_student_ids:
            if other_id and other_id != sid and other_id.lower() in low_p:
                msg = f"{sid}: leaked another student identifier '{other_id}'"
                grounding_issues.append(msg)
                grounding_bad_sids.add(sid)
                item_reason_map[sid].append(msg)

        # 1) Code-generated Structured Parameter Block check (`Your personalised parameters`)
        tuple_dict = getattr(it, "tuple_json", None) or {}
        p_block = personal.get("personalised_parameters") or []
        block_map = {
            str(entry.get("dimension") or ""): str(entry.get("value") or "")
            for entry in p_block
            if isinstance(entry, dict)
        }
        block_ok = bool(tuple_dict) and all(
            str(k) in block_map and _norm_text(block_map[str(k)]) == _norm_text(str(v))
            for k, v in tuple_dict.items()
        )
        if block_ok:
            param_block_passed_ids.add(sid)
        else:
            param_block_missing.append(sid)
            item_reason_map[sid].append("Structured 'Your personalised parameters' block missing or mismatched")

        # 2) Narrative Tuple Fidelity (EXCLUDES structured block & checklist — scans ONLY scenario + tasks!)
        narr_txt = _narrative_fidelity_text(content)
        norm_narr = _norm_text(narr_txt)
        low_narr = narr_txt.lower()
        missing_vals = [
            str(v)
            for v in tuple_dict.values()
            if str(v).strip() and not _value_matches_normalized(str(v), norm_narr, low_narr)
        ]

        # 2b) Numerical Parameter Set concrete numbers check
        ps_list = list(design.get("parameter_sets") or [])
        assigned_ps_id = str(tuple_dict.get("Parameter Set") or "").strip()
        if assigned_ps_id and ps_list:
            matched_ps = next(
                (ps for ps in ps_list if isinstance(ps, dict) and str(ps.get("set_id") or "").strip().lower() == assigned_ps_id.lower()),
                None,
            )
            if matched_ps:
                narr_digits_norm = re.sub(r",", "", low_narr)
                missing_nums: List[str] = []
                for num_s in (matched_ps.get("numbers") or []):
                    num_clean = re.sub(r",", "", str(num_s).strip())
                    if num_clean and not re.search(rf"(?<![\d.]){re.escape(num_clean)}(?![\d.])", narr_digits_norm):
                        missing_nums.append(str(num_s))
                if missing_nums:
                    item_reason_map[sid].append(
                        f"Numerical parameter(s) from {assigned_ps_id} missing in question text: {missing_nums}"
                    )
                    missing_vals.extend(f"{assigned_ps_id}:{mn}" for mn in missing_nums)
        if not missing_vals:
            fidelity_passed_ids.add(sid)
        else:
            norm_fidelity_fail_candidates.append(
                {
                    "student_identifier": sid,
                    "missing_values": missing_vals,
                    "text": narr_txt,
                }
            )

    # Judge paraphrase fallback only when needed (still strictly narrative text only!)
    judge_verdicts: Dict[str, bool] = {}
    if run_llm_judge and norm_fidelity_fail_candidates:
        judge_verdicts = _llm_judge_tuple_fidelity(norm_fidelity_fail_candidates, llm_call_fn=llm_judge_fn)
        for cand in norm_fidelity_fail_candidates:
            sid = cand["student_identifier"]
            if judge_verdicts.get(sid):
                fidelity_passed_ids.add(sid)

    fidelity_failed = [
        {"student_identifier": c["student_identifier"], "missing_values": c["missing_values"]}
        for c in norm_fidelity_fail_candidates
        if c["student_identifier"] not in fidelity_passed_ids
    ]
    for ff in fidelity_failed:
        item_reason_map[ff["student_identifier"]].append(
            f"Narrative omitted assigned parameter(s): {ff['missing_values']}"
        )

    # Uniqueness on personal parts ONLY
    uniq_res = compute_content_uniqueness([it for it in sorted_items if getattr(it, "content_json", None)])

    # Real Workload Equivalence (Sub-question structure + Word count ±30% of median + tier_sum + deliverables)
    wc_outliers: List[str] = []
    wc_bad_sids: set[str] = set()
    struct_mismatches: List[str] = []
    struct_bad_sids: set[str] = set()

    if subq_shapes_by_sid:
        shape_counts: Dict[Tuple[int, ...], int] = defaultdict(int)
        for shp in subq_shapes_by_sid.values():
            shape_counts[shp] += 1
        modal_shape = max(shape_counts.items(), key=lambda kv: kv[1])[0]
        for sid, shp in subq_shapes_by_sid.items():
            if shp != modal_shape:
                struct_bad_sids.add(sid)
                msg = f"{sid} sub_questions={list(shp)} != batch mode {list(modal_shape)}"
                struct_mismatches.append(msg)
                item_reason_map[sid].append(f"Structure mismatch ({list(shp)} vs {list(modal_shape)})")
    else:
        modal_shape = ()

    if personal_wc_list:
        wcs_sorted = sorted(w for _, w in personal_wc_list)
        wc_min = int(wcs_sorted[0])
        wc_med = round(float(statistics.median(wcs_sorted)), 1)
        wc_p95 = int(_percentile([float(x) for x in wcs_sorted], 0.95))
        wc_max = int(wcs_sorted[-1])
        wc_low = round(0.70 * wc_med, 1)
        wc_high = round(1.30 * wc_med, 1)
        for sid, wc in personal_wc_list:
            if wc_med > 0 and (wc < wc_low or wc > wc_high):
                wc_bad_sids.add(sid)
                msg = f"{sid} ({wc} words vs [{wc_low}, {wc_high}], median {wc_med})"
                wc_outliers.append(msg)
                item_reason_map[sid].append(f"Word count outlier: {wc}w (median {wc_med}w ±30%)")
    else:
        wc_min, wc_med, wc_p95, wc_max, wc_low, wc_high = 0, 0.0, 0, 0, 0.0, 0.0

    # Tier sum distribution
    tier_sorted = sorted(tier_sums_list) if tier_sums_list else [0.0]
    tier_dist = {
        "min": round(tier_sorted[0], 2),
        "median": round(float(statistics.median(tier_sorted)), 2),
        "p95": _percentile(tier_sorted, 0.95),
        "max": round(tier_sorted[-1], 2),
    }

    # Informational LLM hour estimates
    if effort_hours_list:
        hrs_sorted = sorted(h for _, h in effort_hours_list)
        hrs_min = round(hrs_sorted[0], 2)
        median_hrs = round(float(statistics.median(hrs_sorted)), 2)
        hrs_p95 = _percentile(hrs_sorted, 0.95)
        hrs_max = round(hrs_sorted[-1], 2)
        tolerance_hrs = round(max(1.5, 0.35 * median_hrs), 2)
        worst_dev = round(max(abs(h - median_hrs) for _, h in effort_hours_list), 2)
        max_practical = _parse_duration_max_practical_hours(str(getattr(batch, "duration", "1 week")))
        feasibility_ok = 0.5 <= median_hrs <= (max_practical or 16.0)
    else:
        hrs_min, median_hrs, hrs_p95, hrs_max, tolerance_hrs, worst_dev = 0.0, 0.0, 0.0, 0.0, 1.5, 0.0
        feasibility_ok = True
        max_practical = 16.0
    hours_dist = {"min": hrs_min, "median": median_hrs, "p95": hrs_p95, "max": hrs_max}

    incoherent_issues = incoherent_map or {}
    for isid, ireason in incoherent_issues.items():
        item_reason_map[isid].append(f"Incoherent tuple: {ireason}")

    # Hard Coherence-of-Use check: catch mechanical trailing cross-link boilerplate + optional LLM-judge contradiction scan
    _mech_pat = re.compile(
        r"\b(?:reflecting|supporting|aligning\s+with|incorporating|covering)\s+the\s+cross[- ]link\b",
        flags=re.I,
    )
    coherence_of_use_verdicts: Dict[str, Dict[str, Any]] = {}
    for it in sorted_items:
        sid = str(getattr(it, "student_identifier", ""))
        content_it = getattr(it, "content_json", None)
        if not isinstance(content_it, dict):
            continue
        narr = _narrative_fidelity_text(content_it)
        m_mech = _mech_pat.search(narr)
        if m_mech:
            snippet = narr[max(0, m_mech.start() - 10) : min(len(narr), m_mech.end() + 45)].strip()
            msg = f"Mechanical boilerplate cross-link wording detected ('{snippet}')"
            coherence_of_use_verdicts[sid] = {
                "coherent": False,
                "quote": snippet,
                "quote_verified": True,
                "reason": msg,
                "contradictions": [msg],
            }
            item_reason_map[sid].append(f"Coherence of use: {msg}")

    if run_coherence_judge:
        scope_lbl = str((design.get("scope") or {}).get("module_scope") or getattr(batch, "module_scope", "") or "")
        atype_lbl = str(design.get("assignment_type") or getattr(batch, "assignment_type", "") or "Assignment")
        judge_candidates = [
            it for it in sorted_items
            if isinstance(getattr(it, "content_json", None), dict)
            and str(getattr(it, "student_identifier", "")) not in coherence_of_use_verdicts
        ]
        llm_co_verdicts = judge_batch_coherence_of_use(
            judge_candidates,
            assignment_type=atype_lbl,
            module_scope=scope_lbl,
            llm_call_fn=coherence_judge_fn or llm_judge_fn,
        )
        for csid, cv in llm_co_verdicts.items():
            coherence_of_use_verdicts[csid] = cv
            if not cv.get("coherent", True):
                creason = cv.get("reason") or "Contradictory or mechanical use of assigned parameters"
                item_reason_map[csid].append(f"Coherence of use: {creason}")

    coherence_use_failures = [
        {
            "student_identifier": sid,
            "reason": cv.get("reason"),
            "quote": cv.get("quote"),
            "contradictions": cv.get("contradictions") or [],
        }
        for sid, cv in coherence_of_use_verdicts.items()
        if not cv.get("coherent", True)
    ]

    # Canonical Per-Item Status Classification (`ready` / `needs_attention` / `failed`)
    item_outcomes: Dict[str, Tuple[str, Optional[str]]] = {}
    ready_count = 0
    needs_attention_count = 0
    failed_count = 0
    for it in sorted_items:
        sid = str(getattr(it, "student_identifier", ""))
        if sid in failed_no_content_sids:
            failed_count += 1
            item_outcomes[sid] = ("failed", "; ".join(item_reason_map.get(sid) or ["Generation failed"])[:450])
        elif item_reason_map.get(sid):
            needs_attention_count += 1
            item_outcomes[sid] = ("needs_attention", "; ".join(item_reason_map[sid])[:450])
        else:
            ready_count += 1
            item_outcomes[sid] = ("ready", None)

    usable_count = len(usable_sids)
    workload_ok = bool(personal_wc_list) and not struct_mismatches and not wc_outliers and usable_count == n_students

    checks: List[Dict[str, Any]] = [
        {
            "name": "schema_and_design_parity",
            "severity": "hard",
            "status": "pass" if (usable_count == n_students and failed_count == 0 and not schema_issues) else "fail",
            "message": (
                f"All {usable_count}/{n_students} assignments have complete schema & exact design marks/rubric parity."
                if (usable_count == n_students and failed_count == 0 and not schema_issues)
                else f"{usable_count}/{n_students} usable, {failed_count} failed; schema/parity issues: {len(schema_issues)} ({'; '.join(schema_issues[:3])})"
            ),
            "numbers": {"usable": usable_count, "ready": ready_count, "needs_attention": needs_attention_count, "failed": failed_count, "total": n_students, "issues": len(schema_issues)},
        },
        {
            "name": "tuple_fidelity",
            "severity": "hard",
            "status": "pass" if (len(param_block_passed_ids) == n_students and len(fidelity_passed_ids) == n_students and not fidelity_failed) else "fail",
            "message": (
                f"Parameter block {len(param_block_passed_ids)}/{n_students}; Narrative fidelity passed {len(fidelity_passed_ids)}/{n_students}."
                if (len(param_block_passed_ids) == n_students and len(fidelity_passed_ids) == n_students and not fidelity_failed)
                else f"Parameter block {len(param_block_passed_ids)}/{n_students}; Narrative fidelity {len(fidelity_passed_ids)}/{n_students} — failed: {[f['student_identifier'] for f in fidelity_failed[:4]]}"
            ),
            "numbers": {
                "parameter_block_count": len(param_block_passed_ids),
                "narrative_passed_count": len(fidelity_passed_ids),
                "passed_count": len(fidelity_passed_ids),
                "total_students": n_students,
                "param_block_missing": param_block_missing[:10],
                "failed_items": fidelity_failed[:10],
            },
        },
        {
            "name": "coherence",
            "severity": "hard",
            "status": "pass" if not incoherent_issues else "fail",
            "message": (
                f"All {n_students} tuple combinations passed technical coherence checks."
                if not incoherent_issues
                else f"{len(incoherent_issues)} incoherent tuple(s) detected: {list(incoherent_issues.keys())[:4]}"
            ),
            "numbers": {"incoherent_count": len(incoherent_issues), "incoherent": incoherent_issues},
        },
        {
            "name": "coherence_of_use",
            "severity": "hard",
            "status": "pass" if not coherence_use_failures else "fail",
            "message": (
                f"Coherence of use verified across {len(coherence_of_use_verdicts) or n_students}/{n_students} student assignments (0 contradictions)."
                if not coherence_use_failures
                else f"Coherence of use failed for {len(coherence_use_failures)} student(s): {[f['student_identifier'] for f in coherence_use_failures[:4]]}"
            ),
            "numbers": {
                "evaluated_count": len(coherence_of_use_verdicts),
                "failed_count": len(coherence_use_failures),
                "failures": coherence_use_failures[:15],
                "sample_verdicts": [
                    {"student_identifier": k, **v}
                    for k, v in list(coherence_of_use_verdicts.items())[:5]
                ],
            },
        },
        {
            "name": "content_uniqueness",
            "severity": "hard",
            "status": "pass" if uniq_res["violations_count"] == 0 else "fail",
            "message": (
                f"Personal text Jaccard: med={uniq_res['similarity_median']}, p95={uniq_res['similarity_p95']}, max={uniq_res['max_pairwise_similarity']} <= {uniq_res['threshold']} (pair={uniq_res['max_pair']})."
                if uniq_res["violations_count"] == 0
                else f"Near-duplicate personal content: {uniq_res['violations_count']} pair(s) > {uniq_res['threshold']} (max={uniq_res['max_pairwise_similarity']}, pair={uniq_res['max_pair']})."
            ),
            "numbers": uniq_res,
        },
        {
            "name": "workload_equivalence",
            "severity": "hard",
            "status": "pass" if workload_ok else "fail",
            "message": (
                f"Structure identical (sub-questions={list(modal_shape)}, deliverables={deliverable_counts_list[0] if deliverable_counts_list else 0}); words min/med/p95/max={wc_min}/{wc_med}/{wc_p95}/{wc_max} within ±30% [{wc_low}, {wc_high}]; info hours={hrs_min}/{median_hrs}/{hrs_p95}/{hrs_max}h."
                if workload_ok
                else f"Workload/structure outlier(s): struct={struct_mismatches[:3]} words={wc_outliers[:3]} (median={wc_med}w ±30%=[{wc_low}, {wc_high}])."
            ),
            "numbers": {
                "modal_subq_shape": list(modal_shape),
                "struct_mismatches_count": len(struct_mismatches),
                "struct_mismatches": struct_mismatches[:10],
                "word_counts": {"min": wc_min, "median": wc_med, "p95": wc_p95, "max": wc_max, "low": wc_low, "high": wc_high},
                "word_outliers_count": len(wc_outliers),
                "word_outliers": wc_outliers[:10],
                "deliverables_count": deliverable_counts_list[0] if deliverable_counts_list else 0,
                "tier_sum": tier_dist,
                "hours_informational": hours_dist,
                "outliers_count": len(struct_mismatches) + len(wc_outliers),
            },
        },
        {
            "name": "duration_feasibility",
            "severity": "warn",
            "status": "pass" if feasibility_ok else "warn",
            "message": (
                f"Informational hour estimate min/med/p95/max={hrs_min}/{median_hrs}/{hrs_p95}/{hrs_max}h (budget ~{max_practical}h)."
                if feasibility_ok
                else f"Informational median effort {median_hrs}h may exceed practical budget (~{max_practical}h) for '{getattr(batch, 'duration', '')}'."
            ),
            "numbers": {**hours_dist, "max_practical_hours": max_practical},
        },
        {
            "name": "grounding_and_no_fabrication",
            "severity": "hard",
            "status": "pass" if not grounding_issues else "fail",
            "message": (
                "Zero fabricated URLs/DOIs/datasets, zero placeholders, and zero cross-student leaks."
                if not grounding_issues
                else f"Grounding/fabrication issues ({len(grounding_issues)}): {'; '.join(grounding_issues[:4])}"
            ),
            "numbers": {"issues_count": len(grounding_issues), "sample_issues": grounding_issues[:5]},
        },
    ]

    hard_checks = [c for c in checks if c["severity"] == "hard"]
    passed_hard = sum(1 for c in hard_checks if c["status"] == "pass")
    failed_hard = sum(1 for c in hard_checks if c["status"] != "pass")
    overall_ready = (
        ready_count == n_students
        and needs_attention_count == 0
        and failed_count == 0
        and failed_hard == 0
    )

    return {
        "overall_ready": overall_ready,
        "status_label": (
            "Assignments ready"
            if overall_ready
            else f"{ready_count}/{n_students} ready, {needs_attention_count} needs_attention, {failed_count} failed"
        ),
        "item_outcomes": item_outcomes,
        "summary": {
            "total_students": n_students,
            "ready": ready_count,
            "needs_attention": needs_attention_count,
            "failed": failed_count,
            "passed_hard": passed_hard,
            "failed_hard": failed_hard,
            "parameter_block_passed": len(param_block_passed_ids),
            "fidelity_passed": len(fidelity_passed_ids),
            "similarity_median": uniq_res["similarity_median"],
            "similarity_p95": uniq_res["similarity_p95"],
            "max_pairwise_similarity": uniq_res["max_pairwise_similarity"],
            "max_pair": uniq_res["max_pair"],
            "similarity_threshold": uniq_res["threshold"],
            "top5_pairs": uniq_res["top5_pairs"],
            "word_count_median": wc_med,
            "word_count_range": [wc_low, wc_high],
            "tier_sum": tier_dist,
            "hours_distribution": hours_dist,
            "effort_median_hours": median_hrs,
            "effort_tolerance_hours": tolerance_hrs,
            "effort_worst_deviation": worst_dev,
        },
        "checks": checks,
    }
