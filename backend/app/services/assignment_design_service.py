"""
Assignment Generator Phase 2 — Design Step Service.

Produces a validated, course-grounded AssignmentDesign in 1 LLM call:
- Grounded strictly in Course, DetailedSyllabus, COs/LOs, verified references, and Programme Structure
- "syllabus" dimensions built purely in code via build_syllabus_dimensions(...)
- LLM designs subject-adapted "llm" dimensions (+ optional "numeric" parameters),
  deliverables, submission format, and criterion-specific full/partial/none rubrics
- Auto-repair + strict code validation (marks sum, CO coverage, topic coverage,
  deduplicated dimension values, criterion-specific rubrics, verified-only references, relative duration)
- Rate-limit backoff via request_groq_completion + 1 JSON/validation repair attempt
- Zero half-saved designs; API keys never logged
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, Field

from app.agents.base import _parse_json_object, request_groq_completion
from app.core.config import settings
from app.models.assignment import AssignmentBatch, AssignmentItem
from app.services.assignment_grounding_service import (
    CourseGroundingPayload,
    build_syllabus_dimensions,
    is_auto_module_scope,
    select_focused_grounding,
)
from app.services.assignment_type_registry import (
    ORDERED_STYLE_KEYS,
    QUESTION_STYLES_CATALOG,
    auto_distribute_marks_for_styles,
    expand_style_sequence,
    is_auto_assignment_type,
    is_canonical_assignment_type,
    normalize_style_key,
    resolve_assignment_type_spec,
    style_label_for_key,
    validate_question_plan,
)

logger = logging.getLogger(__name__)

DIFFICULTY_WEIGHTS: Dict[str, float] = {
    "easy": 1.0,
    "medium": 2.0,
    "hard": 3.0,
}

_BAD_PLACEHOLDERS = (
    "faculty to enter",
    "to be decided",
    "tbd",
    "n/a",
    "none",
    "unknown",
    "various",
    "lorem ipsum",
)


class DesignGenerationError(RuntimeError):
    """Raised cleanly when Design Step fails validation or LLM retries without half-saving."""


class RubricCriterionSchema(BaseModel):
    full_marks: str
    partial_marks: str
    zero_marks: str


class DesignRequirementSchema(BaseModel):
    name: str
    description: str
    marks: int = Field(..., ge=1)
    co_mapping: List[str] = Field(default_factory=list)
    estimated_hours: Optional[float] = Field(default=None, ge=0.2, le=40.0)
    rubric: RubricCriterionSchema


_BANNED_STUDENT_PATTERNS: List[tuple[str, re.Pattern[str]]] = [
    ("PII", re.compile(r"\bpii\b", re.I)),
    ("tuple", re.compile(r"\btuple\b", re.I)),
    ("allocation", re.compile(r"\ballocator\b|\b(?:student|cohort|parameter|dimension|tuple|seed|batch|slot|group|division|fairness|assigned|unique)\s+allocat(?:ion|ed)\b|\ballocat(?:ion|ed)\s+(?:batch|seed|table|step|fairness|status|version|matrix|report)\b", re.I)),
    ("seed", re.compile(r"\ballocator_seed\b|\bseed\b", re.I)),
    ("Faculty to enter", re.compile(r"\bfaculty to enter\b|\bfaculty to add\b", re.I)),
    ("TODO", re.compile(r"\btodo\b", re.I)),
    ("None placeholder", re.compile(r"(?:^|[:\-]\s*)\bNone\b(?:\s*$|[.,;])")),
]


def scan_banned_student_phrases(text: str) -> List[str]:
    """Detect internal jargon or placeholder strings banned from student-facing sheets & DOCXs."""
    s = str(text or "")
    hits: List[str] = []
    for label, pat in _BANNED_STUDENT_PATTERNS:
        if pat.search(s):
            hits.append(f"Banned internal/placeholder phrase '{label}'")
    return hits


def validate_design_column_parity(
    requirements: Sequence[Dict[str, Any]],
    dimensions: Sequence[Dict[str, Any]],
    *,
    questions: Optional[Sequence[Dict[str, Any]]] = None,
    parameter_sets: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[str]:
    """
    Ensure:
    1. EVERY Personalisation Bank column name is referenced by >= 1 common requirement/question
       so no bank column goes unused.
    2. Zero literal LLM dimension values, literal cross-link pairs ('A <-> B'), or parameter-set summaries
       are hardcoded inside common requirement/question descriptions.
    """
    issues: List[str] = []
    req_texts: List[str] = []
    if questions:
        for q in questions:
            if isinstance(q, dict):
                qtxt = str(q.get("question_text") or "")
                req_texts.append(qtxt)
                if "parameter set" in qtxt.lower():
                    inline_nums = re.findall(r"\b\d{2,}(?:,\d+)*(?:\.\d+)?%?|\b\d+(?:\.\d+)?%", qtxt)
                    if len(inline_nums) >= 2:
                        issues.append(
                            f"Numerical question hardcoded inline sample numbers ({inline_nums[:3]}) alongside 'Parameter Set'; rely ONLY on 'your assigned Parameter Set' so numbers never conflict."
                        )
    else:
        for r in requirements or []:
            if isinstance(r, dict):
                req_texts.append(f"{r.get('name') or ''} {r.get('description') or ''}")

    combined_low = " ".join(req_texts).lower()
    combined_norm = re.sub(r"[^a-z0-9]+", " ", combined_low)

    for d in dimensions or []:
        if not isinstance(d, dict):
            continue
        dname = str(d.get("name") or "").strip()
        if not dname:
            continue
        d_low = dname.lower()
        d_norm = re.sub(r"[^a-z0-9]+", " ", d_low).strip()
        if d_low not in combined_low and d_norm not in combined_norm:
            issues.append(
                f"Unused bank column '{dname}': every bank column must be named explicitly in at least one requirement/question (e.g., 'your assigned {dname}')."
            )

        dkind = str(d.get("kind") or "").lower()
        if dkind in ("llm", "numeric") or "cross-link" in d_low or "pair" in d_low:
            for val_obj in d.get("values") or []:
                v_raw = str(val_obj.get("value") if isinstance(val_obj, dict) else val_obj or "").strip()
                if not v_raw:
                    continue
                # Ignore very short 1-token parameter set IDs only if mentioned generically? No — even "Set 01" shouldn't appear hardcoded in common text!
                if "↔" in v_raw or "<->" in v_raw:
                    parts = [p.strip().lower() for p in re.split(r"↔|<->", v_raw) if p.strip()]
                    if len(parts) == 2 and (v_raw.lower() in combined_low or f"{parts[0]} <-> {parts[1]}" in combined_low):
                        issues.append(
                            f"Common requirement hardcoded literal cross-link pair '{v_raw}'; reference 'your assigned {dname}' instead."
                        )
                elif dkind == "llm":
                    v_low = v_raw.lower()
                    v_norm = re.sub(r"[^a-z0-9]+", " ", v_low).strip()
                    if len(v_norm.split()) >= 2 and (v_low in combined_low or v_norm in combined_norm):
                        issues.append(
                            f"Common requirement hardcoded literal bank value '{v_raw}' from column '{dname}'; reference 'your assigned {dname}' instead."
                        )

    joined_reqs = " ".join(req_texts)
    if parameter_sets:
        for ps in parameter_sets:
            if not isinstance(ps, dict):
                continue
            sid = str(ps.get("set_id") or "").strip()
            if sid and re.search(rf"\b{re.escape(sid)}\b", joined_reqs, flags=re.I):
                issues.append(
                    f"Common question hardcoded literal Parameter Set ID '{sid}'; reference 'your assigned Parameter Set' instead."
                )
        if re.search(r"\b(?:parameter\s+)?set\s*#?\s*\d+\b", joined_reqs, flags=re.I):
            issues.append(
                "Common question hardcoded a numbered parameter set (e.g. 'parameter set 3'); write 'your assigned Parameter Set' instead."
            )

    # Prevent mechanical copying of ALL >=4 bank columns as boilerplate onto every question/requirement
    all_dim_norms = [
        re.sub(r"[^a-z0-9]+", " ", str(d.get("name") or "").lower()).strip()
        for d in (dimensions or [])
        if isinstance(d, dict) and str(d.get("name") or "").strip()
    ]
    if len(all_dim_norms) >= 4 and len(req_texts) >= 3:
        bloated_rows = 0
        for rtxt in req_texts:
            rnorm = re.sub(r"[^a-z0-9]+", " ", rtxt.lower())
            hits_in_row = sum(1 for dn in all_dim_norms if dn in rnorm)
            if hits_in_row >= len(all_dim_norms):
                bloated_rows += 1
        if bloated_rows >= 3:
            issues.append(
                f"Do not append all {len(all_dim_norms)} bank columns to every question/requirement; assign each column naturally to 1-2 fitting items."
            )
    return issues


def validate_question_styles_conformity(
    questions: Sequence[Dict[str, Any]],
    *,
    llm_call_fn: Optional[Callable[..., Any]] = None,
    run_llm_judge: bool = False,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    """
    Validate style conformity per question using structural checks + quoted-evidence LLM judge when live.
    Returns `(issues, verdicts)`.
    """
    issues: List[str] = []
    verdicts: List[Dict[str, Any]] = []
    if not questions:
        return issues, verdicts

    for q in questions:
        qnum = int(q.get("question_number") or 0)
        skey = normalize_style_key(q.get("style_key") or q.get("style"))
        qtxt = str(q.get("question_text") or "")
        qlow = qtxt.lower()

        if skey == "numerical":
            has_calc = any(w in qlow for w in ("compute", "calculate", "find ", "determine", "evaluate the numeric", "obtain the value", "solve"))
            has_param_ref = "parameter set" in qlow or bool(re.search(r"\d", qtxt))
            if not (has_calc and has_param_ref):
                issues.append(
                    f"Question {qnum} (Numerical / Calculation) must instruct quantitative computation and reference 'your assigned Parameter Set' (or numeric values)."
                )
        elif skey == "derivation":
            if not any(w in qlow for w in ("derive", "prove", "show that", "establish", "verify that", "deduce", "formulate")):
                issues.append(
                    f"Question {qnum} (Derivation / Proof) must explicitly ask to derive, prove, or show a formal result."
                )
        elif skey == "thought_provoking":
            if not any(w in qlow for w in ("why", "trade-off", "tradeoff", "justify", "defend", "critique", "fail", "edge case", "prefer", "under what condition", "challenge", "ambiguit", "limitation", "counterexample", "when would", "implication", "which performs better")):
                issues.append(
                    f"Question {qnum} (Thought-Provoking / GATE) must pose an open-ended critique, failure-mode, or trade-off judgment with no single trivial answer."
                )

    if run_llm_judge and not issues:
        call_fn = llm_call_fn or request_groq_completion
        model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
        judge_items = [
            {
                "question_number": q.get("question_number"),
                "declared_style": style_label_for_key(q.get("style_key") or q.get("style")),
                "rule": QUESTION_STYLES_CATALOG[normalize_style_key(q.get("style_key") or q.get("style"))]["conformity_rule"],
                "question_text": q.get("question_text"),
            }
            for q in questions
        ]
        j_prompt = f"""Audit whether each assignment question strictly conforms to its declared pedagogical style.
Return ONLY a strict JSON object with key "verdicts" containing one entry per question:
{json.dumps(judge_items, ensure_ascii=False, indent=2)}

Schema:
{{
  "verdicts": [
    {{
      "question_number": 1,
      "conforms": true,
      "quote": "exact verbatim substring <= 20 words from question_text proving style",
      "reason": "1 concise sentence"
    }}
  ]
}}
"""
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output strictly valid JSON audit verdicts with verbatim quotes."},
                    {"role": "user", "content": j_prompt},
                ],
                json_mode=True,
                temperature=0.0,
                max_completion_tokens=1600,
            )
            raw_s = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
            parsed = _parse_json_object(raw_s)
            v_list = parsed.get("verdicts") if isinstance(parsed, dict) else []
            by_qnum = {int(q.get("question_number") or 0): str(q.get("question_text") or "") for q in questions}
            for v in (v_list if isinstance(v_list, list) else []):
                if not isinstance(v, dict):
                    continue
                qn = int(v.get("question_number") or 0)
                qt = str(v.get("quote") or "").strip()
                qtext = by_qnum.get(qn, "")
                q_ok = bool(qt) and (qt.lower() in qtext.lower() or len(qt) >= 8 and qt[:12].lower() in qtext.lower())
                conforms = bool(v.get("conforms", True))
                entry = {
                    "question_number": qn,
                    "conforms": conforms,
                    "quote": qt,
                    "quote_verified": q_ok,
                    "reason": str(v.get("reason") or ""),
                }
                verdicts.append(entry)
                if not conforms:
                    issues.append(f"Question {qn} failed style conformity judge: {entry['reason']}")
        except Exception as exc:
            logger.debug("Style conformity LLM judge skipped cleanly: %s", _sanitize_error_message(exc))

    return issues, verdicts


def _duration_budget_hours(duration: str) -> float:
    """Map relative assignment duration phrase to a realistic student take-home workload ceiling (hours)."""
    low = (duration or "").strip().lower()
    m_days = re.search(r"(\d+)\s*day", low)
    if m_days:
        d = max(1, int(m_days.group(1)))
        return min(10.0, round(d * 1.25, 1)) if d <= 6 else 8.0
    m_wks = re.search(r"(\d+)\s*week", low)
    if m_wks:
        w = max(1, int(m_wks.group(1)))
        return 8.0 if w == 1 else min(24.0, round(w * 7.0, 1))
    if "month" in low:
        return 20.0
    return 8.0


def validate_dimension_compatibility(
    assignment_type: str,
    dimensions: List[Dict[str, Any]],
    scope_text: str = "",
) -> List[str]:
    """
    Detect technical/pedagogical contradictions across dimension pools or between a dimension value
    and the overall assignment_type so incompatible personalisation bundles cannot reach students.
    """
    issues: List[str] = []
    atype_low = (assignment_type or "").lower()

    all_vals: List[tuple[str, str, str]] = []
    for dim in dimensions or []:
        if not isinstance(dim, dict):
            continue
        dname = str(dim.get("name") or "")
        for val_obj in (dim.get("values") or []):
            vstr = str(val_obj.get("value") if isinstance(val_obj, dict) else val_obj or "").strip()
            if vstr:
                all_vals.append((dname, vstr, vstr.lower()))

    shallow_markers = (
        "at most 1 hidden layer", "at most one hidden layer", "1 hidden layer",
        "single hidden layer", "no hidden layer", "linear model only", "perceptron only",
    )
    deep_arch_markers = (
        "multi-head attention", "multi head attention", "self-attention", "transformer",
        "seq2seq", "sequence-to-sequence", "encoder-decoder", "lstm +", "bilstm +",
        "resnet", "deep neural", "more than 2 hidden", "at least 3 hidden", "bert", "gpt",
    )
    shallow_hits = [(dn, vs) for dn, vs, vl in all_vals if any(m in vl for m in shallow_markers)]
    deep_hits = [(dn, vs) for dn, vs, vl in all_vals if any(m in vl for m in deep_arch_markers)]
    if shallow_hits and deep_hits:
        issues.append(
            f"Incompatible architecture & capacity constraints: '{shallow_hits[0][1]}' ({shallow_hits[0][0]}) "
            f"contradicts '{deep_hits[0][1]}' ({deep_hits[0][0]})."
        )

    non_coding_types = ("mind map", "concept map", "diagram", "flowchart", "analytical brief", "case discussion")
    coding_heavy_markers = ("cuda", "gpu", "hidden layer", "learning rate", "hyperparameter", "batch size", "docker")
    if any(t in atype_low for t in non_coding_types):
        bad_coding = [(dn, vs) for dn, vs, vl in all_vals if any(k in vl for k in coding_heavy_markers)]
        if bad_coding:
            issues.append(
                f"Dimension '{bad_coding[0][1]}' ({bad_coding[0][0]}) contradicts non-coding assignment type '{assignment_type}'."
            )

    treebank_hits = [
        (dn, vs) for dn, vs, vl in all_vals
        if "treebank" in vl or "penn treebank" in vl or ("pos tagger" in vl and "benchmark" in vl)
    ]
    informal_rows_hits = [
        (dn, vs) for dn, vs, vl in all_vals
        if ("customer" in vl and "rows" in vl) or ("product review" in vl and "rows" in vl)
    ]
    if treebank_hits and informal_rows_hits:
        issues.append(
            f"Corpus mismatch: '{informal_rows_hits[0][1]}' ({informal_rows_hits[0][0]}) "
            f"conflicts with benchmark corpus constraint '{treebank_hits[0][1]}' ({treebank_hits[0][0]})."
        )

    tabular_hits = [(dn, vs) for dn, vs, vl in all_vals if "rows" in vl or "csv" in vl]
    vision_audio_hits = [(dn, vs) for dn, vs, vl in all_vals if any(k in vl for k in ("pixel mask", "image segmentation", "spectrogram", "audio waveform"))]
    if tabular_hits and vision_audio_hits:
        issues.append(
            f"Modality conflict: tabular constraint '{tabular_hits[0][1]}' conflicts with '{vision_audio_hits[0][1]}'."
        )

    scope_low = (scope_text or "").lower()
    if scope_low.strip():
        neural_scope_markers = (
            "neural", "mlp", "perceptron", "deep learning", "cnn", "rnn",
            "lstm", "gru", "transformer", "backprop", "autoencoder", "attention",
        )
        neural_dim_markers = ("hidden layer", "dropout", "backprop", "convolutional")
        if not any(m in scope_low for m in neural_scope_markers):
            bad_nn = [(dn, vs) for dn, vs, vl in all_vals if any(k in vl for k in neural_dim_markers)]
            if bad_nn:
                issues.append(
                    f"Neural-architecture dimension '{bad_nn[0][1]}' ({bad_nn[0][0]}) does not apply to selected non-neural module scope."
                )

    return issues


def _sanitize_error_message(exc: Exception | str) -> str:
    msg = str(exc) if not isinstance(exc, str) else exc
    if not msg:
        msg = type(exc).__name__
    msg = re.sub(r"gsk_[A-Za-z0-9_\-]+", "[REDACTED_KEY]", msg)
    msg = re.sub(r"tvly-[A-Za-z0-9_\-]+", "[REDACTED_KEY]", msg)
    msg = re.sub(r"Bearer\s+[A-Za-z0-9._\-]+", "Bearer [REDACTED]", msg, flags=re.I)
    msg = re.sub(r"((?:rediss?|postgres(?:ql)?|amqps?|https?)://[^:\s@/]+:)[^@\s]+(@)", r"\1[REDACTED]\2", msg, flags=re.I)
    msg = re.sub(r"(?i)\b(api[_-]?key|jwt[_-]?secret|password|secret)\s*([:=])\s*['\"]?([^\s'\"`,;]{6,})['\"]?", r"\1\2[REDACTED]", msg)
    return msg[:500]


def _extract_usage_tokens(resp: Any) -> Dict[str, int]:
    """Read token counts cleanly from Groq response.usage (zeros when mocked without usage)."""
    usage = getattr(resp, "usage", None)
    if usage is None and isinstance(resp, dict):
        usage = resp.get("usage")
    if usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    if isinstance(usage, dict):
        p = int(usage.get("prompt_tokens") or 0)
        c = int(usage.get("completion_tokens") or 0)
        t = int(usage.get("total_tokens") or (p + c))
    else:
        p = int(getattr(usage, "prompt_tokens", 0) or 0)
        c = int(getattr(usage, "completion_tokens", 0) or 0)
        t = int(getattr(usage, "total_tokens", 0) or (p + c))
    return {"prompt_tokens": p, "completion_tokens": c, "total_tokens": t}


def _clean_text(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip()


def _is_placeholder(val: str) -> bool:
    low = val.strip().lower()
    if len(low) < 2:
        return True
    return any(tok == low or tok in low for tok in _BAD_PLACEHOLDERS if tok != "none") or low == "none"


def canonicalize_dimension_phrase(val: str) -> str:
    """
    Convert an LLM/numeric dimension value into a short, unambiguous verbatim display phrase:
    - Normalizes Unicode hyphens/dashes (‑, –, —) to ASCII '-'
    - Strips parenthetical example clauses like '(e.g., TensorFlow, PyTorch)'
    - Expands inequality symbols (<, <=, ≤, >, >=, ≥) to explicit English phrases
      ('under ', 'at most ', 'over ', 'at least ') and 'A-B' ranges on large numbers to 'A to B'
    """
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", str(val or ""))
    # Strip parenthetical examples: (e.g., ...), (such as ...), (like ...), (i.e., ...)
    s = re.sub(r"\(\s*(?:e\.g\.|i\.e\.|such as|like|including)(?=\W|$)[^)]*\)", "", s, flags=re.I)
    # Collapse wrapper labels like "Small (<=5k rows)" -> "at most 5,000 rows"
    m_wrap = re.match(r"^(?:small|medium|large|compact|mini)\s*\(([^)]+)\)\s*$", s.strip(), flags=re.I)
    if m_wrap:
        s = m_wrap.group(1)
    # Expand shorthand k counts like 5k -> 5,000
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*k\b", lambda m: f"{int(float(m.group(1)) * 1000):,}", s, flags=re.I)
    # Convert inequality prefixes cleanly
    s = re.sub(r"(?:<=|≤)\s*", "at most ", s)
    s = re.sub(r"<\s*", "under ", s)
    s = re.sub(r"(?:>=|≥)\s*", "at least ", s)
    s = re.sub(r">\s*", "over ", s)
    # Convert numeric range dashes like "5,001-20,000" -> "5,001 to 20,000"
    s = re.sub(r"(\d[\d,]*)\s*-\s*(\d[\d,]*)", r"\1 to \2", s)
    return re.sub(r"\s+", " ", s).strip(" ,;:")


def _fuzzy_dedupe_values(
    raw_values: List[Any],
    *,
    is_numeric: bool = False,
) -> List[Dict[str, Any]]:
    deduped: List[Dict[str, Any]] = []
    norm_seen: List[str] = []

    for item in raw_values:
        if isinstance(item, dict):
            raw_val_str = _clean_text(item.get("value") or item.get("label") or item.get("name"))
            explicit_verb = _clean_text(item.get("verbatim_phrase") or "")
            raw_diff = _clean_text(item.get("difficulty") or "").lower()
            raw_tier = item.get("tier")
        else:
            raw_val_str = _clean_text(item)
            explicit_verb = ""
            raw_diff = "medium"
            raw_tier = None

        val_str = canonicalize_dimension_phrase(explicit_verb or raw_val_str)
        if not val_str or _is_placeholder(val_str):
            continue
        if is_numeric and not re.search(r"\d", val_str):
            continue

        norm = re.sub(r"[^a-z0-9]+", " ", val_str.lower()).strip()
        if not norm:
            continue
        if any(norm == prev or SequenceMatcher(None, norm, prev).ratio() >= 0.88 for prev in norm_seen):
            continue
        norm_seen.append(norm)

        if raw_diff in DIFFICULTY_WEIGHTS:
            diff_label = raw_diff
            tier_val = DIFFICULTY_WEIGHTS[raw_diff]
        elif raw_tier is not None:
            try:
                num_t = float(raw_tier)
            except Exception:
                num_t = 2.0
            if num_t <= 1.3:
                diff_label, tier_val = "easy", 1.0
            elif num_t >= 2.5:
                diff_label, tier_val = "hard", 3.0
            else:
                diff_label, tier_val = "medium", 2.0
        else:
            diff_label, tier_val = "medium", 2.0

        deduped.append(
            {
                "value": val_str,
                "verbatim_phrase": val_str,
                "difficulty": diff_label,
                "tier": tier_val,
            }
        )

    return deduped


def _repair_marks_sum(reqs: List[Dict[str, Any]], target_marks: int) -> None:
    """Deterministically scale/adjust positive integer requirement marks so sum == target_marks."""
    if not reqs or target_marks < len(reqs):
        raise DesignGenerationError(
            f"Cannot distribute {target_marks} marks cleanly across {len(reqs)} positive requirements."
        )
    cur_sum = sum(int(r["marks"]) for r in reqs)
    if cur_sum == target_marks:
        return

    if cur_sum <= 0:
        base, rem = divmod(target_marks, len(reqs))
        for idx, r in enumerate(reqs):
            r["marks"] = base + (1 if idx < rem else 0)
        return

    # Proportional integer scaling + greedy largest-remainder fix
    raw_scaled = [max(1.0, (int(r["marks"]) / cur_sum) * target_marks) for r in reqs]
    ints = [max(1, int(x)) for x in raw_scaled]
    diff = target_marks - sum(ints)

    if diff > 0:
        order = sorted(range(len(reqs)), key=lambda i: raw_scaled[i] - ints[i], reverse=True)
        for k in range(diff):
            ints[order[k % len(order)]] += 1
    elif diff < 0:
        rem_to_cut = -diff
        # Cut largest values first without dropping below 1
        while rem_to_cut > 0:
            reducible = sorted((i for i in range(len(reqs)) if ints[i] > 1), key=lambda i: ints[i], reverse=True)
            if not reducible:
                break
            for idx in reducible:
                if rem_to_cut == 0:
                    break
                ints[idx] -= 1
                rem_to_cut -= 1

    for idx, r in enumerate(reqs):
        r["marks"] = ints[idx]

    if sum(int(r["marks"]) for r in reqs) != target_marks:
        raise DesignGenerationError(
            f"Marks repair failed to converge to target total {target_marks}."
        )


def _check_and_repair_rubrics(reqs: List[Dict[str, Any]]) -> Optional[str]:
    """Ensure every requirement has non-empty, distinct criterion-specific full/partial/zero rubric text."""
    full_texts: List[str] = []
    for idx, r in enumerate(reqs):
        rub = r.get("rubric")
        if not isinstance(rub, dict):
            return f"Requirement '{r.get('name', idx+1)}' is missing structured rubric full/partial/zero descriptors."
        f_txt = _clean_text(rub.get("full_marks") or rub.get("full"))
        p_txt = _clean_text(rub.get("partial_marks") or rub.get("partial"))
        z_txt = _clean_text(rub.get("zero_marks") or rub.get("none") or rub.get("zero"))
        if not f_txt or not p_txt or not z_txt:
            return f"Requirement '{r.get('name', idx+1)}' has empty full/partial/zero rubric text."
        if _is_placeholder(f_txt) or _is_placeholder(p_txt) or _is_placeholder(z_txt):
            return f"Requirement '{r.get('name', idx+1)}' contains placeholder text in rubric."
        r["rubric"] = {"full_marks": f_txt, "partial_marks": p_txt, "zero_marks": z_txt}
        full_texts.append(f_txt.lower())

    for i in range(len(full_texts)):
        for j in range(i + 1, len(full_texts)):
            if full_texts[i] == full_texts[j] or SequenceMatcher(None, full_texts[i], full_texts[j]).ratio() >= 0.85:
                return (
                    f"Requirements '{reqs[i].get('name')}' and '{reqs[j].get('name')}' have nearly identical/generic rubric text. "
                    "Each requirement must specify unique criterion-specific grading standards."
                )
    return None


def _filter_verified_references(
    llm_refs: Any,
    verified_pool: List[Dict[str, str]],
) -> List[Dict[str, str]]:
    """Restrict references strictly to verified entries from Course/DetailedSyllabus."""
    if not verified_pool:
        return []
    if not isinstance(llm_refs, list) or not llm_refs:
        # Include top 3 verified references directly if LLM left them blank
        return [dict(r) for r in verified_pool[:3]]

    by_id = {r["id"].lower(): r for r in verified_pool}
    by_url = {r.get("url", "").lower(): r for r in verified_pool if r.get("url")}
    out: List[Dict[str, str]] = []
    seen_ids: set[str] = set()

    for item in llm_refs:
        matched: Optional[Dict[str, str]] = None
        if isinstance(item, dict):
            rid = _clean_text(item.get("id")).lower()
            rurl = _clean_text(item.get("url")).lower()
            rtitle = _clean_text(item.get("title")).lower()
        else:
            rid = _clean_text(item).lower()
            rurl = rid if rid.startswith("http") else ""
            rtitle = rid

        if rid in by_id:
            matched = by_id[rid]
        elif rurl and rurl in by_url:
            matched = by_url[rurl]
        elif rtitle:
            for cand in verified_pool:
                ct = cand["title"].lower()
                if rtitle in ct or ct in rtitle or SequenceMatcher(None, rtitle, ct).ratio() >= 0.72:
                    matched = cand
                    break

        if matched and matched["id"] not in seen_ids:
            seen_ids.add(matched["id"])
            out.append(dict(matched))

    return out


def _sanitize_relative_duration(raw_duration: str, fallback: str) -> str:
    d = _clean_text(raw_duration) or fallback
    # Strip invented absolute dates (YYYY-MM-DD, DD/MM/YYYY, Month DD, 202x)
    abs_date_pat = re.compile(
        r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
        r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?)\b",
        flags=re.I,
    )
    if abs_date_pat.search(d):
        return fallback or "1 week from date of issue"
    return d


def _normalize_and_validate_design(
    raw: Dict[str, Any],
    *,
    grounding: CourseGroundingPayload,
    syllabus_dims: List[Dict[str, Any]],
    target_marks: int,
    batch_title_hint: Optional[str],
    batch_type_hint: Optional[str],
    batch_module_scope: str,
    batch_co_target: Optional[str],
    batch_duration: str,
    batch_mode: str,
    extra_options: Optional[Dict[str, Any]] = None,
    enforce_phase4c: bool = False,
) -> Dict[str, Any]:
    # Focused auto-scope selection when faculty left module & topic choice to CourseCraft
    extra = dict(extra_options or {})
    has_explicit_scope = bool(extra.get("selected_modules") or grounding.selected_topics)
    auto_scope = is_auto_module_scope(batch_module_scope) and not has_explicit_scope
    selected_mod_nums: List[int] = []
    raw_scope_obj = raw.get("scope") if isinstance(raw.get("scope"), dict) else {}
    raw_sel = extra.get("selected_modules") or raw.get("selected_modules") or raw_scope_obj.get("selected_modules") or []
    if isinstance(raw_sel, list):
        for x in raw_sel:
            try:
                selected_mod_nums.append(int(x))
            except Exception:
                pass
    valid_mod_nums = {int(m["module_number"]) for m in grounding.modules_all if m.get("module_number") is not None}
    selected_mod_nums = [n for n in selected_mod_nums if n in valid_mod_nums]
    module_choice_reason = _clean_text(
        raw.get("module_choice_reason") or raw_scope_obj.get("module_choice_reason") or ""
    )

    if auto_scope and grounding.modules_all:
        if not selected_mod_nums:
            best_fallback = max(
                grounding.modules_all,
                key=lambda m: (len(m.get("subtopics") or []), -int(m.get("module_number") or 0)),
            )
            selected_mod_nums = [int(best_fallback["module_number"])]
        if len(selected_mod_nums) > 2:
            raise DesignGenerationError(
                f"Scope too wide ({len(selected_mod_nums)} modules): pick 1 focused module (2 adjacent modules at most) so the assignment fits {batch_duration}."
            )
        if len(selected_mod_nums) == 2:
            s_sorted = sorted(selected_mod_nums)
            if abs(s_sorted[1] - s_sorted[0]) > 1:
                raise DesignGenerationError(
                    f"Selected modules {s_sorted} are not adjacent. Choose 1 module or 2 adjacent modules at most."
                )
        grounding = select_focused_grounding(grounding, selected_mod_nums, selected_topics=grounding.selected_topics or None)
        syllabus_dims = build_syllabus_dimensions(grounding)
        if len(grounding.modules_in_scope) == 1:
            m0 = grounding.modules_in_scope[0]
            resolved_scope_label = f"Module {m0['module_number']}: {m0['title']}"
            if not module_choice_reason:
                module_choice_reason = f"Selected Module {m0['module_number']} ({m0['title']}) for focused single-module depth within {batch_duration}."
        else:
            m_nums = [str(m["module_number"]) for m in grounding.modules_in_scope]
            resolved_scope_label = f"Modules {' & '.join(m_nums)}: {' / '.join(m['title'] for m in grounding.modules_in_scope)}"
            if not module_choice_reason:
                module_choice_reason = f"Selected adjacent Modules {' & '.join(m_nums)} for cohesive sub-topic breadth within {batch_duration}."
    else:
        scoped_nums = [int(m["module_number"]) for m in grounding.modules_in_scope if m.get("module_number") is not None]
        if scoped_nums:
            grounding = select_focused_grounding(grounding, scoped_nums, selected_topics=grounding.selected_topics or None)
            syllabus_dims = build_syllabus_dimensions(grounding)
        resolved_scope_label = batch_module_scope
        if is_auto_module_scope(resolved_scope_label) and grounding.modules_in_scope:
            if len(grounding.modules_in_scope) == 1:
                m0 = grounding.modules_in_scope[0]
                resolved_scope_label = f"Module {m0['module_number']}: {m0['title']}"
            else:
                m_nums = [str(m["module_number"]) for m in grounding.modules_in_scope]
                resolved_scope_label = f"Modules {' & '.join(m_nums)}: {' / '.join(m['title'] for m in grounding.modules_in_scope)}"
        selected_mod_nums = scoped_nums
        if not module_choice_reason:
            if len(grounding.modules_in_scope) == 1:
                m0 = grounding.modules_in_scope[0]
                module_choice_reason = f"Focused on faculty-selected Module {m0['module_number']}: {m0['title']}."
            else:
                module_choice_reason = f"Scoped to {resolved_scope_label}."

    auto_title_default = ""
    if grounding.modules_in_scope:
        if len(grounding.modules_in_scope) == 1:
            auto_title_default = f"Assignment on {grounding.modules_in_scope[0]['title']}"
        else:
            auto_title_default = f"Assignment on {' & '.join(m['title'] for m in grounding.modules_in_scope[:2])}"
    is_placeholder_course_title = bool(
        batch_title_hint and (
            batch_title_hint.strip() == f"Assignment on {grounding.course_name}"
            or batch_title_hint.strip() == f"Assignment on {grounding.course_code}"
            or batch_title_hint.strip() == f"{grounding.course_code} – {grounding.course_name} Personalised Assignment"
        )
    )
    resolved_title_hint = (
        auto_title_default
        if (auto_title_default and (not batch_title_hint or is_placeholder_course_title))
        else batch_title_hint
    )

    extra = dict(extra_options or {})
    type_opts = dict(extra.get("type_options") or {})
    eff_type_hint = batch_type_hint
    if is_auto_assignment_type(batch_type_hint):
        eff_type_hint = None
    raw_type_str = _clean_text(eff_type_hint or raw.get("assignment_type") or "Written assignment")
    type_spec = resolve_assignment_type_spec(
        raw_type_str,
        other_description=_clean_text(type_opts.get("other_description") or ""),
    )
    assignment_type = (
        type_spec.get("custom_label")
        or type_spec["label"]
        if (batch_type_hint and not is_auto_assignment_type(batch_type_hint) and type_spec["id"] != "other")
        else (raw_type_str if raw_type_str else type_spec["label"])
    )
    title = _clean_text(resolved_title_hint or raw.get("title") or auto_title_default or f"Assignment on {grounding.course_name or grounding.course_code}")
    if _is_placeholder(assignment_type):
        raise DesignGenerationError("LLM returned empty or placeholder assignment_type.")
    if _is_placeholder(title):
        raise DesignGenerationError("LLM returned empty or placeholder title.")

    is_4c_explicit = bool(
        enforce_phase4c
        or extra.get("question_count") is not None
        or extra.get("style_mix")
        or extra.get("selected_topics")
        or extra.get("selected_modules")
        or extra.get("type_options")
        or extra.get("is_group_mode")
        or is_canonical_assignment_type(batch_type_hint)
    )

    learning_intent = _clean_text(raw.get("learning_intent") or "")
    if not learning_intent and grounding.modules_in_scope:
        learning_intent = (
            f"These concepts in {resolved_scope_label} reinforce one another in real engineering practice; "
            "your personalised constraint and cross-link ensure you connect theory with concrete trade-offs rather than memorising isolated definitions."
        )

    duration = _sanitize_relative_duration(str(raw.get("duration") or ""), batch_duration or "1 week from date of issue")

    # Selected COs
    available_co_codes = [c["code"] for c in grounding.course_outcomes]
    if batch_co_target:
        target_cos = [c.strip().upper() for c in re.split(r"[,;\s]+", batch_co_target) if c.strip()]
    else:
        raw_scope = raw.get("scope") if isinstance(raw.get("scope"), dict) else {}
        llm_cos = raw_scope.get("cos_covered") or raw.get("cos_covered") or []
        norm_llm_cos = [str(c).strip().upper() for c in llm_cos if str(c).strip()] if isinstance(llm_cos, list) else []
        if available_co_codes:
            target_cos = [c for c in norm_llm_cos if c in available_co_codes] or available_co_codes[:3]
        else:
            target_cos = norm_llm_cos or ["CO1"]

    # Requirements (auto-synthesize from `questions` when LLM returns only structured questions)
    raw_questions = raw.get("questions") if isinstance(raw.get("questions"), list) else []
    raw_reqs = raw.get("requirements") or raw.get("sections") or raw.get("items")
    if (not isinstance(raw_reqs, list) or len(raw_reqs) == 0) and raw_questions:
        raw_reqs = [
            {
                "name": q.get("title") or q.get("name") or f"Question {i}",
                "description": q.get("question_text") or q.get("description") or q.get("title") or f"Question {i}",
                "marks": q.get("marks", 1),
                "co_mapping": q.get("co_mapping") or [],
                "estimated_hours": q.get("estimated_hours"),
                "rubric": q.get("rubric") or {},
            }
            for i, q in enumerate(raw_questions, start=1)
            if isinstance(q, dict)
        ]
    min_reqs_req = 1 if is_4c_explicit else 2
    if not isinstance(raw_reqs, list) or len(raw_reqs) < min_reqs_req:
        raise DesignGenerationError("Design Step must return at least 2 structured requirements with rubrics.")

    cleaned_reqs: List[Dict[str, Any]] = []
    for idx, req in enumerate(raw_reqs, start=1):
        if not isinstance(req, dict):
            continue
        rname = _clean_text(req.get("name") or f"Requirement {idx}")
        rdesc = _clean_text(req.get("description") or rname)
        if _is_placeholder(rname) or _is_placeholder(rdesc):
            raise DesignGenerationError(f"Requirement {idx} contains placeholder text.")
        try:
            rmarks = max(1, int(req.get("marks", 1)))
        except Exception:
            rmarks = 1
        raw_map = req.get("co_mapping") or req.get("cos") or []
        co_map = [str(c).strip().upper() for c in raw_map if str(c).strip()] if isinstance(raw_map, list) else []
        if available_co_codes:
            co_map = [c for c in co_map if c in available_co_codes] or [available_co_codes[0]]
        raw_est = req.get("estimated_hours")
        est_hrs: Optional[float] = None
        if raw_est is not None:
            try:
                est_hrs = round(max(0.25, min(20.0, float(raw_est))), 2)
            except Exception:
                est_hrs = None
        rub = req.get("rubric") or {}
        cleaned_reqs.append(
            {
                "name": rname,
                "description": rdesc,
                "marks": rmarks,
                "co_mapping": co_map,
                "estimated_hours": est_hrs,
                "rubric": rub,
            }
        )

    if len(cleaned_reqs) < 1 or (not is_4c_explicit and len(cleaned_reqs) < 2):
        raise DesignGenerationError("At least 2 valid requirements are needed after normalization.")

    # Phase 4c Question-based structuring (`questions` table + style mix + exact marks distribution)
    planned_q_count = int(extra.get("question_count")) if extra.get("question_count") is not None else None
    planned_style_mix = dict(extra.get("style_mix") or {}) if not extra.get("style_mix_auto") else {}
    planned_q_marks = list(extra.get("question_marks") or []) if extra.get("question_marks") else None
    raw_questions = raw.get("questions") if isinstance(raw.get("questions"), list) else []
    cleaned_questions: List[Dict[str, Any]] = []
    parameter_sets: List[Dict[str, Any]] = []

    if is_4c_explicit and type_spec.get("question_based"):
        req_count = planned_q_count or (len(raw_questions) if raw_questions else len(cleaned_reqs))
        ok_plan, plan_errs, plan_info = validate_question_plan(
            type_id=type_spec["id"],
            question_count=req_count,
            style_counts=planned_style_mix if planned_style_mix else None,
            total_marks=int(target_marks),
            question_marks=planned_q_marks,
        )
        if not ok_plan:
            raise DesignGenerationError("; ".join(plan_errs))

        target_style_seq = plan_info["style_sequence"]
        target_q_marks = plan_info["question_marks"]
        src_list = raw_questions if raw_questions else cleaned_reqs

        if len(src_list) != req_count:
            raise DesignGenerationError(
                f"Expected exactly {req_count} {type_spec['unit_plural']} matching the requested count, got {len(src_list)}."
            )

        scope_topics_list = list(grounding.selected_topics or grounding.topics_in_scope)
        for q_idx in range(req_count):
            q_obj = src_list[q_idx] if isinstance(src_list[q_idx], dict) else {}
            req_match = cleaned_reqs[q_idx] if q_idx < len(cleaned_reqs) else {}
            raw_style = q_obj.get("style_key") or q_obj.get("style") or target_style_seq[q_idx]
            skey = normalize_style_key(raw_style)
            if planned_style_mix:
                expected_sk = target_style_seq[q_idx]
                if skey != expected_sk:
                    # Allow matching permutation across all returned questions before rejecting
                    pass
            q_text = _clean_text(q_obj.get("question_text") or q_obj.get("description") or req_match.get("description") or "")
            q_title = _clean_text(q_obj.get("title") or q_obj.get("name") or req_match.get("name") or f"Question {q_idx + 1}")
            q_topic = _clean_text(q_obj.get("topic") or (scope_topics_list[q_idx % len(scope_topics_list)] if scope_topics_list else "Course Topic"))
            q_cos = q_obj.get("co_mapping") or req_match.get("co_mapping") or (target_cos[:1] if target_cos else ["CO1"])
            if available_co_codes:
                q_cos = [c for c in [str(x).strip().upper() for x in q_cos] if c in available_co_codes] or [available_co_codes[0]]
            q_marks = int(target_q_marks[q_idx]) if planned_q_marks else max(1, int(q_obj.get("marks") or req_match.get("marks") or target_q_marks[q_idx]))
            q_cols = [_clean_text(c) for c in (q_obj.get("bank_columns") or []) if _clean_text(c)]
            q_rub = q_obj.get("rubric") or req_match.get("rubric") or {}
            q_hrs = q_obj.get("estimated_hours") if q_obj.get("estimated_hours") is not None else req_match.get("estimated_hours")
            try:
                q_hrs_f = round(max(0.25, min(12.0, float(q_hrs))), 2) if q_hrs is not None else 1.2
            except Exception:
                q_hrs_f = 1.2
            cleaned_questions.append(
                {
                    "question_number": q_idx + 1,
                    "title": q_title,
                    "style_key": skey,
                    "style": style_label_for_key(skey),
                    "topic": q_topic,
                    "co_mapping": q_cos,
                    "marks": q_marks,
                    "bank_columns": q_cols,
                    "question_text": q_text,
                    "estimated_hours": q_hrs_f,
                    "rubric": q_rub,
                }
            )

        # Verify exact style mix count parity when faculty specified a mix
        if planned_style_mix:
            actual_cnt: Dict[str, int] = {}
            for q in cleaned_questions:
                actual_cnt[q["style_key"]] = actual_cnt.get(q["style_key"], 0) + 1
            for req_sk, req_n in plan_info["style_counts"].items():
                if actual_cnt.get(req_sk, 0) != req_n:
                    raise DesignGenerationError(
                        f"Question style count mismatch for '{style_label_for_key(req_sk)}': "
                        f"expected {req_n}, got {actual_cnt.get(req_sk, 0)}."
                    )

        # Keep `requirements` synchronized 1:1 with `questions` cleanly
        cleaned_reqs = [
            {
                "name": f"Q{q['question_number']}. {q['title']} [{q['style']} | {q['topic']}]",
                "description": q["question_text"],
                "marks": q["marks"],
                "co_mapping": q["co_mapping"],
                "estimated_hours": q["estimated_hours"],
                "rubric": q["rubric"],
            }
            for q in cleaned_questions
        ]

    # Parse Numerical Parameter Sets ONLY when a Numerical / Calculation question is present
    has_numerical_q = any(q.get("style_key") == "numerical" for q in cleaned_questions)
    raw_param_sets = (
        (raw.get("parameter_sets") if isinstance(raw.get("parameter_sets"), list) else [])
        if has_numerical_q
        else []
    )
    seen_ps_summaries: set[str] = set()
    for ps_idx, ps_obj in enumerate(raw_param_sets, start=1):
        if not isinstance(ps_obj, dict):
            continue
        sid = _clean_text(ps_obj.get("set_id") or f"Set {ps_idx:02d}")
        if not re.match(r"^Set\s+\d+", sid, flags=re.I):
            sid = f"Set {ps_idx:02d}"
        vsum_raw = (
            ps_obj.get("values_summary")
            or ps_obj.get("summary")
            or ps_obj.get("values")
            or ps_obj.get("parameters")
            or ps_obj.get("inputs")
            or ps_obj.get("description")
            or ""
        )
        if not vsum_raw and isinstance(ps_obj.get("numbers"), list) and ps_obj.get("numbers"):
            vsum_raw = ", ".join(str(x) for x in ps_obj["numbers"])
        vsum = canonicalize_dimension_phrase(_clean_text(vsum_raw))
        if not vsum or not re.search(r"\d", vsum):
            continue
        low_vs = vsum.lower()
        if low_vs in seen_ps_summaries:
            continue
        seen_ps_summaries.add(low_vs)
        nums_raw = ps_obj.get("numbers")
        if isinstance(nums_raw, list) and nums_raw:
            nums_clean = [str(x).strip() for x in nums_raw if re.search(r"\d", str(x))]
        else:
            nums_clean = re.findall(r"\d+(?:[.,]\d+)?", vsum)
        if not nums_clean:
            continue
        qnum_ref = int(ps_obj.get("question_number") or next((q["question_number"] for q in cleaned_questions if q["style_key"] == "numerical"), 1))
        parameter_sets.append(
            {
                "set_id": sid,
                "question_number": qnum_ref,
                "values_summary": vsum,
                "numbers": nums_clean,
                "difficulty": _clean_text(ps_obj.get("difficulty") or "medium").lower() or "medium",
            }
        )
    if has_numerical_q and len(parameter_sets) < 4:
        raise DesignGenerationError(
            "Numerical question requires at least 4 distinct Parameter Sets (`parameter_sets`) with concrete numbers so students compute different answers."
        )

    budget_hours = _duration_budget_hours(duration)
    est_total_hours = round(
        sum(float(r["estimated_hours"]) if r.get("estimated_hours") is not None else 1.0 for r in cleaned_reqs),
        2,
    )
    # Allow slightly looser workload ceiling ONLY when faculty explicitly forced a very broad scope or high question count
    eff_budget = budget_hours
    if extra.get("selected_modules") and len(extra.get("selected_modules") or []) >= 3:
        eff_budget = max(budget_hours, budget_hours * 1.6)
    elif planned_q_count and planned_q_count >= 9:
        eff_budget = max(budget_hours, budget_hours * 1.4)
    if est_total_hours > eff_budget:
        raise DesignGenerationError(
            f"Workload gate exceeded: estimated {est_total_hours:.1f}h exceeds {eff_budget:.1f}h budget for '{duration}'. "
            "Keep requirements concise so total effort fits within the deadline."
        )
    logger.info(
        "[WORKLOAD GATE] scope=%s estimated=%.1fh budget=%.1fh req_count=%d status=PASS",
        resolved_scope_label,
        est_total_hours,
        budget_hours,
        len(cleaned_reqs),
    )

    # Marks total resolution & strict repair (respecting exact requested question marks when provided)
    resolved_total_marks = int(target_marks)
    if is_4c_explicit and planned_q_marks and cleaned_questions and len(planned_q_marks) == len(cleaned_reqs):
        for idx_m, r_m in enumerate(cleaned_reqs):
            r_m["marks"] = int(planned_q_marks[idx_m])
    else:
        _repair_marks_sum(cleaned_reqs, resolved_total_marks)
        if cleaned_questions and len(cleaned_questions) == len(cleaned_reqs):
            for idx_q, q_obj in enumerate(cleaned_questions):
                q_obj["marks"] = int(cleaned_reqs[idx_q]["marks"])

    # Validate criterion-specific rubric
    rubric_err = _check_and_repair_rubrics(cleaned_reqs)
    if rubric_err:
        raise DesignGenerationError(rubric_err)

    # Validate Pydantic requirement schema cleanly
    for r in cleaned_reqs:
        DesignRequirementSchema(**r)

    # Ensure every selected CO is mapped onto at least one requirement (deterministic repair if missed)
    mapped_cos = {co for r in cleaned_reqs for co in r["co_mapping"]}
    missing_cos = [co for co in target_cos if co not in mapped_cos]
    for idx, co in enumerate(missing_cos):
        cleaned_reqs[idx % len(cleaned_reqs)]["co_mapping"].append(co)

    # Clean defaults omitting banned internal wording, stringified dicts, or duplicate phrasing
    def _flatten_str_item(val: Any) -> str:
        if isinstance(val, dict):
            val = val.get("description") or val.get("name") or val.get("format") or val.get("text") or val.get("title") or ""
        return re.sub(r"\(\s*zero student PII[^)]*\)", "", _clean_text(val), flags=re.I).strip(" .;:")

    raw_deliv = raw.get("deliverables")
    deliverables = [
        txt for d in (raw_deliv if isinstance(raw_deliv, list) else [])
        for txt in [_flatten_str_item(d)]
        if txt and not _is_placeholder(txt) and not txt.lower().startswith("exact single artifact(s)")
    ]
    if not deliverables:
        deliverables = list(type_spec.get("deliverable_format") or ["Completed individual assignment PDF."])

    raw_fmt = raw.get("submission_format")
    submission_format = [
        txt for s in (raw_fmt if isinstance(raw_fmt, list) else [])
        for txt in [_flatten_str_item(s)]
        if txt and not _is_placeholder(txt)
    ]
    submission_format = [s for s in submission_format if s]
    if not submission_format:
        submission_format = [
            f"Upload to course LMS using filename RollNumber_Name_{grounding.course_code or 'Course'}_{type_spec.get('naming_suffix', 'Assignment.pdf')}.",
        ]

    # Dimensions: keep strictly code-built "syllabus" dimensions first + validate LLM/numeric dimensions
    final_dims: List[Dict[str, Any]] = [dict(d) for d in syllabus_dims]
    seen_dim_names = {d["name"].lower() for d in final_dims}

    raw_dims = raw.get("dimensions") or []
    if not isinstance(raw_dims, list):
        raise DesignGenerationError("Design Step did not return a dimensions array.")

    llm_dim_count = 0
    for dim in raw_dims:
        if not isinstance(dim, dict):
            continue
        dname = _clean_text(dim.get("name"))
        if not dname or _is_placeholder(dname):
            continue
        dkind = _clean_text(dim.get("kind") or "llm").lower()
        if dkind == "syllabus" or dname.lower() in seen_dim_names or dname.lower() == "parameter set":
            # Syllabus dims and Parameter Set dimension are built deterministically in code
            continue
        if dkind not in ("llm", "numeric"):
            dkind = "llm"
        cleaned_vals = _fuzzy_dedupe_values(dim.get("values") or [], is_numeric=(dkind == "numeric"))
        if len(cleaned_vals) < 2:
            continue
        seen_dim_names.add(dname.lower())
        final_dims.append({"name": dname, "kind": dkind, "values": cleaned_vals})
        if dkind == "llm":
            llm_dim_count += 1

    if llm_dim_count < 1:
        raise DesignGenerationError(
            "Design Step must produce at least 1 valid course-specific 'llm' personalisation dimension with >= 2 distinct values."
        )

    if parameter_sets:
        # Inject code-built Parameter Set dimension for DAV-style numeric bank mapping
        final_dims.append(
            {
                "name": "Parameter Set",
                "kind": "numeric",
                "values": [
                    {
                        "value": ps["set_id"],
                        "verbatim_phrase": ps["set_id"],
                        "parameter_summary": ps["values_summary"],
                        "numbers": ps["numbers"],
                        "question_number": ps["question_number"],
                        "difficulty": ps.get("difficulty") if ps.get("difficulty") in DIFFICULTY_WEIGHTS else "medium",
                        "tier": DIFFICULTY_WEIGHTS.get(ps.get("difficulty", "medium"), 2.0),
                    }
                    for ps in parameter_sets
                ],
            }
        )

    scope_and_req_blob = (
        " ".join(grounding.topics_in_scope)
        + " "
        + " ".join(f"{r['name']} {r['description']}" for r in cleaned_reqs)
    )
    compat_issues = validate_dimension_compatibility(assignment_type, final_dims, scope_text=scope_and_req_blob)
    if compat_issues:
        raise DesignGenerationError(
            "Incompatible personalisation dimensions: " + "; ".join(compat_issues)
        )

    # Topic coverage check: EVERY selected topic must be covered, and zero unselected syllabus topics may appear
    req_blob = " ".join(
        [f"{r['name']} {r['description']}" for r in cleaned_reqs]
        + [f"{q.get('topic', '')} {q.get('question_text', '')}" for q in cleaned_questions]
    ).lower()
    dim_blob = " ".join(v["value"] for d in final_dims for v in d["values"]).lower()
    combined_blob = f"{req_blob} {dim_blob}"

    if grounding.selected_topics:
        uncovered_sel: List[str] = []
        for st in grounding.selected_topics:
            st_low = st.lower().strip()
            if not st_low:
                continue
            words = [w for w in re.findall(r"[a-z0-9]{4,}", st_low)]
            ok_hit = (st_low in req_blob) or (words and sum(1 for w in words if w in req_blob) >= max(1, len(words) // 2))
            if not ok_hit:
                uncovered_sel.append(st)
        if uncovered_sel:
            raise DesignGenerationError(
                f"Every selected topic must be covered by at least one question/requirement; missing from tasks: {', '.join(uncovered_sel)}."
            )
        # Ensure anchor topic values strictly stay inside selected_topics (never unselected topics!)
        sel_norm_set = {" ".join(st.lower().split()) for st in grounding.selected_topics}
        unselected_subs: List[str] = []
        for mod in grounding.modules_all:
            for st in (mod.get("subtopics") or []):
                stn = " ".join(st.lower().split())
                if stn not in sel_norm_set and len(stn) >= 5:
                    # Ignore generic substrings that match part of a selected topic
                    if not any(stn in sn or sn in stn for sn in sel_norm_set):
                        unselected_subs.append(st)
        for q in cleaned_questions:
            q_tl = " ".join(str(q.get("topic") or "").lower().split())
            if q_tl and not any(sn in q_tl or q_tl in sn for sn in sel_norm_set):
                raise DesignGenerationError(
                    f"Question {q['question_number']} topic '{q['topic']}' is outside selected topics {grounding.selected_topics}."
                )
    else:
        uncovered_topics: List[str] = []
        for mod in grounding.modules_in_scope:
            candidates = [str(mod.get("title") or "").strip()] + [str(s).strip() for s in (mod.get("subtopics") or [])]
            matched = False
            for cand in candidates:
                t_low = cand.lower()
                if not t_low:
                    continue
                if t_low in combined_blob:
                    matched = True
                    break
                words = [w for w in re.findall(r"[a-z0-9]{4,}", t_low)]
                if words and sum(1 for w in words if w in combined_blob) >= max(1, len(words) // 2):
                    matched = True
                    break
            if not matched and mod.get("title"):
                uncovered_topics.append(str(mod["title"]))
        if uncovered_topics:
            raise DesignGenerationError(
                f"Design Step omitted syllabus topic(s) in scope: {', '.join(uncovered_topics)}."
            )

    if is_4c_explicit:
        col_issues = validate_design_column_parity(
            cleaned_reqs,
            final_dims,
            questions=cleaned_questions,
            parameter_sets=parameter_sets,
        )
        if col_issues:
            raise DesignGenerationError("Sheet column parity error: " + " | ".join(col_issues[:4]))

        banned_hits = scan_banned_student_phrases(
            " ".join(
                [title, learning_intent]
                + [f"{r['name']} {r['description']}" for r in cleaned_reqs]
                + deliverables
                + submission_format
            )
        )
        if banned_hits:
            raise DesignGenerationError("Banned phrase in design text: " + "; ".join(banned_hits[:3]))

    verified_refs = _filter_verified_references(raw.get("references"), grounding.verified_resources)

    capacity = 1
    for d in final_dims:
        capacity *= len(d["values"])

    is_group = bool(extra.get("is_group_mode") or ("group" in (batch_mode or "").lower()) or ((batch_mode or "").lower() == "pair"))
    group_size = int(extra.get("group_size") or 1) if is_group else 1

    return {
        "design_schema_version": "phase4c" if is_4c_explicit else "phase4b",
        "assignment_type": assignment_type,
        "type_id": type_spec["id"],
        "unit_name": type_spec["unit_name"],
        "question_based": bool(type_spec.get("question_based")),
        "naming_suffix": type_spec.get("naming_suffix", "Assignment.pdf"),
        "title": title,
        "learning_intent": learning_intent,
        "estimated_total_hours": est_total_hours,
        "workload_budget_hours": eff_budget,
        "scope": {
            "module_scope": resolved_scope_label,
            "selected_modules": selected_mod_nums,
            "module_choice_reason": module_choice_reason,
            "topics_in_scope": grounding.topics_in_scope,
            "selected_topics": list(grounding.selected_topics or []),
            "cos_covered": target_cos,
        },
        "mode": batch_mode or "Individual",
        "is_group_mode": is_group,
        "group_size": group_size,
        "duration": duration,
        "total_marks": resolved_total_marks,
        "deliverables": deliverables,
        "submission_format": submission_format,
        "requirements": cleaned_reqs,
        "questions": cleaned_questions,
        "parameter_sets": parameter_sets,
        "type_options": type_opts,
        "dimensions": final_dims,
        "references": verified_refs,
        "combinatorial_capacity": capacity,
        "extensions_applied": [],
    }


def _build_design_prompt(
    grounding: CourseGroundingPayload,
    syllabus_dims: List[Dict[str, Any]],
    *,
    total_marks: int,
    module_scope: str,
    title_hint: Optional[str],
    type_hint: Optional[str],
    co_hint: Optional[str],
    duration_hint: str,
    batch_mode: str = "Individual",
    extra_options: Optional[Dict[str, Any]] = None,
    repair_feedback: Optional[str] = None,
) -> str:
    extra = dict(extra_options or {})
    has_explicit_scope = bool(extra.get("selected_modules") or grounding.selected_topics)
    auto_scope = is_auto_module_scope(module_scope) and not has_explicit_scope
    type_opts = dict(extra.get("type_options") or {})
    other_desc = _clean_text(type_opts.get("other_description") or "")
    eff_type_hint = None if is_auto_assignment_type(type_hint) else type_hint
    type_spec = resolve_assignment_type_spec(eff_type_hint, other_description=other_desc)
    is_auto_type = is_auto_assignment_type(type_hint)

    mods_source = grounding.modules_all if (auto_scope and not grounding.selected_topics and grounding.modules_all) else grounding.modules_in_scope
    mods_text = "\n".join(
        f"- Module {m['module_number']}: {m['title']} | mapped COs: {grounding.module_co_map.get(int(m['module_number']), [])} | topics: {m.get('raw_topics') or 'N/A'}"
        for m in mods_source
    )
    all_cos = grounding.all_course_outcomes or grounding.course_outcomes
    cos_text = "\n".join(f"- {c['code']}: {c['statement']}" for c in all_cos) or "- None provided"
    los_text = "\n".join(f"- {l['code']}: {l['statement']}" for l in grounding.learning_outcomes[:15]) or "- None provided"
    refs_text = "\n".join(
        f"- [{r['id']}] {r['title']}" + (f" ({r['url']})" if r.get("url") else "")
        for r in grounding.verified_resources
    ) or "- NONE (do not invent any books or URLs; return [] for references)"

    budget_h = _duration_budget_hours(duration_hint)
    if grounding.selected_topics:
        scope_guidance = (
            f"FIXED SELECTED TOPICS SCOPE: Cover EVERY ONE of these exact syllabus topics and NOTHING outside them: "
            f"{json.dumps(grounding.selected_topics, ensure_ascii=False)}. Do NOT add any unselected syllabus topic."
        )
        sys_dims_preview = json.dumps(
            [{"name": d["name"], "kind": "syllabus", "values": [v["value"] for v in d["values"][:4]], "count": len(d["values"])} for d in syllabus_dims],
            ensure_ascii=False,
        )
    elif not auto_scope:
        scope_guidance = f"FIXED MODULE SCOPE: Use only module(s) in {module_scope}."
        sys_dims_preview = json.dumps(
            [{"name": d["name"], "kind": "syllabus", "sample_count": len(d["values"])} for d in syllabus_dims],
            ensure_ascii=False,
        )
    else:
        scope_guidance = (
            f'AUTOMATIC FOCUSED MODULE CHOICE: Pick the SINGLE best module (or at most 2 adjacent modules) from SYLLABUS MODULES above for a cohesive take-home assignment fitting within {budget_h:.1f} hours total student effort. Output `"selected_modules": [<module_number>]` and `"module_choice_reason": "<1-2 concise sentences>"`.'
        )
        sys_dims_preview = "Built automatically in code from your chosen module's subtopics: Anchor Topic + Topic Cross-Link Pair."

    # Build Phase 4c Question / Type Instructions
    type_lines: List[str] = []
    q_schema_block = ""
    param_sets_schema_block = ""
    if is_auto_type:
        type_lines.append("ASSIGNMENT TYPE: Choose the single best pedagogical format fitting the course and COs (e.g., Written assignment, Case study, Mini project / coding task, Research paper / literature review, Presentation, Poster, Concept / mind map).")
    else:
        type_lines.append(f"ASSIGNMENT TYPE (FIXED): {type_spec['label']} — {type_spec['short_description']}")
        type_lines.append(f"RUBRIC & DELIVERABLE GUIDANCE: {type_spec['rubric_guidance']} Expected file type/naming: {type_spec['naming_suffix']}.")
        if other_desc:
            type_lines.append(f'FACULTY CUSTOM BRIEF FOR "OTHER": "{other_desc}" — adapt all structure, sections, and rubric strictly to this brief.')
        if type_spec["id"] == "research_paper":
            lp = int(type_opts.get("length_pages") or 4)
            mr = int(type_opts.get("min_references") or 6)
            type_lines.append(f"RESEARCH PAPER PARAMETERS: Target length = {lp} pages, minimum {mr} scholarly references ({batch_mode} mode). Design clear paper sections (e.g. Abstract/Scope, Literature Synthesis, Comparative Analysis using assigned dimensions, Critical Critique & Conclusion) summing to {total_marks} marks.")
        elif type_spec["id"] == "presentation":
            dm = int(type_opts.get("duration_minutes") or 10)
            ms = int(type_opts.get("max_slides") or 12)
            type_lines.append(f"PRESENTATION PARAMETERS: Oral duration = {dm} minutes, maximum {ms} slides ({batch_mode} mode). Design clear timed presentation sections summing to {total_marks} marks.")
        elif type_spec["id"] == "poster":
            ps = str(type_opts.get("poster_size") or "A2")
            type_lines.append(f"POSTER PARAMETERS: Physical canvas size = {ps} single-page visual poster ({batch_mode} mode). Design 4–6 structured poster zones summing to {total_marks} marks.")
        elif type_spec["id"] == "concept_map":
            type_lines.append(f"CONCEPT MAP PARAMETERS: Visual central-node + color-coded branches + labelled cross-links diagram summing to {total_marks} marks.")

    q_count = int(extra.get("question_count") or type_spec.get("default_count") or 5)
    style_mix = dict(extra.get("style_mix") or {}) if not extra.get("style_mix_auto") else {}
    q_marks_req = list(extra.get("question_marks") or []) if extra.get("question_marks") else None
    has_numerical_requested = False

    if type_spec.get("question_based"):
        allowed = type_spec.get("allowed_styles") or ORDERED_STYLE_KEYS
        auto_pool = (
            [s for s in allowed if s != "numerical"]
            if type_spec["id"] in ("mini_project", "case_study") and not style_mix and len(allowed) > 1
            else allowed
        )
        if style_mix:
            style_seq = expand_style_sequence(style_mix, q_count, allowed)
            has_numerical_requested = "numerical" in style_seq
        else:
            style_seq = []
        marks_seq = q_marks_req or (auto_distribute_marks_for_styles(style_seq, total_marks) if style_seq else None)
        mix_desc = (
            ", ".join(f"{style_label_for_key(sk)} ({marks_seq[i] if marks_seq else '?'} marks)" for i, sk in enumerate(style_seq))
            if style_seq
            else f"varied styles totaling {q_count} {type_spec['unit_plural']} drawn from {[style_label_for_key(s) for s in auto_pool]}"
        )
        type_lines.append(
            f"QUESTION PLAN: Output a `questions` array with EXACTLY {q_count} {type_spec['unit_plural']} matching: [{mix_desc}]. Sum of marks MUST equal {total_marks}."
        )
        for sk in (set(style_seq) if style_seq else set(auto_pool)):
            cat = QUESTION_STYLES_CATALOG[normalize_style_key(sk)]
            type_lines.append(f"  - Style `{cat['label']}` rule: {cat['conformity_rule']} Personalisation rule: {cat['parameter_hint']}")

        q_schema_block = """
  "questions": [
    {
      "question_number": 1,
      "title": "Short descriptive title",
      "style": "Theory / Conceptual | Numerical / Calculation | Derivation / Proof | Real-World Scenario | Application-Based | Thought-Provoking / GATE",
      "topic": "EXACT selected topic name covered",
      "co_mapping": ["CO1"],
      "marks": 3,
      "estimated_hours": 1.2,
      "bank_columns": ["Anchor Topic"],
      "question_text": "Common question prompt stating which bank column(s) to use by column name ('your assigned Anchor Topic', 'your assigned Parameter Set', etc.) — NEVER hardcode one student's example domain or literal cross-link pair!",
      "rubric": {
        "full_marks": "DISTINCT criterion-specific standard for full marks",
        "partial_marks": "DISTINCT criterion-specific partial credit standard",
        "zero_marks": "DISTINCT criterion-specific zero marks standard"
      }
    }
  ],"""
        if has_numerical_requested or (not style_mix and type_spec["id"] == "written"):
            param_sets_schema_block = """
  "parameter_sets": [
    {"set_id": "Set 01", "question_number": 2, "values_summary": "<concrete numeric inputs #1 with units>", "numbers": ["<n1>", "<n2>"], "difficulty": "easy"},
    {"set_id": "Set 02", "question_number": 2, "values_summary": "<distinct numeric inputs #2 with units>", "numbers": ["<n1>", "<n2>"], "difficulty": "easy"},
    {"set_id": "Set 03", "question_number": 2, "values_summary": "<distinct numeric inputs #3 with units>", "numbers": ["<n1>", "<n2>"], "difficulty": "medium"},
    {"set_id": "Set 04", "question_number": 2, "values_summary": "<distinct numeric inputs #4 with units>", "numbers": ["<n1>", "<n2>"], "difficulty": "medium"},
    {"set_id": "Set 05", "question_number": 2, "values_summary": "<distinct numeric inputs #5 with units>", "numbers": ["<n1>", "<n2>"], "difficulty": "hard"},
    {"set_id": "Set 06", "question_number": 2, "values_summary": "<distinct numeric inputs #6 with units>", "numbers": ["<n1>", "<n2>"], "difficulty": "hard"}
  ],"""
    req_schema_block = (
        ""
        if type_spec.get("question_based")
        else f"""
  "requirements": [
    {{
      "name": "<Section/Milestone 1 Title (produce 4 to 6 distinct graded sections summing to total_marks)>",
      "description": "<Focused task prompt naming bank column(s) explicitly — NEVER write concrete domain/topic examples here, ONLY write 'your assigned Anchor Topic', 'your assigned Topic Cross-Link Pair', 'your assigned Application Domain', 'your assigned Evaluation Lens'>",
      "marks": 3,
      "estimated_hours": 1.2,
      "co_mapping": ["CO1"],
      "rubric": {{
        "full_marks": "<distinct 10-word bar earning full marks>",
        "partial_marks": "<distinct partial-credit bar>",
        "zero_marks": "<distinct zero-marks bar>"
      }}
    }},
    {{
      "name": "<Section/Milestone 2 Title>",
      "description": "<Focused task prompt using 'your assigned ...' columns (zero hardcoded examples)>",
      "marks": 4,
      "estimated_hours": 1.5,
      "co_mapping": ["CO1"],
      "rubric": {{
        "full_marks": "<distinct full marks bar>",
        "partial_marks": "<distinct partial credit bar>",
        "zero_marks": "<distinct zero marks bar>"
      }}
    }}
  ],"""
    )

    type_block_txt = "\n".join(f"- {ln}" for ln in type_lines)
    syl_col_names = [d["name"] for d in syllabus_dims] if syllabus_dims else ["Anchor Topic", "Topic Cross-Link Pair"]
    if "Topic Cross-Link Pair" not in syl_col_names and len(syl_col_names) < 2:
        syl_col_names = ["Anchor Topic", "Topic Cross-Link Pair"]
    mandatory_cols_preview = ", ".join(f"`{c}`" for c in syl_col_names) + ", EVERY custom dimension you define in `dimensions` (e.g. `Application Domain`, `Evaluation Lens`)"
    if has_numerical_requested or (not style_mix and type_spec["id"] == "written"):
        mandatory_cols_preview += ", and `Parameter Set`"

    repair_block = (
        f"\nPREVIOUS ATTEMPT WAS REJECTED FOR THIS REASON:\n{repair_feedback}\nFIX THIS ISSUE COMPLETELY IN YOUR NEW JSON OUTPUT.\n"
        if repair_feedback
        else ""
    )

    return f"""You are designing a focused, authentic academic assignment for a university course.
Ground your response STRICTLY in the syllabus data below. Do NOT copy examples from other subjects.
{repair_block}
COURSE DETAILS:
- Code & Name: {grounding.course_code} — {grounding.course_name}
- Semester / Program / Dept: {grounding.semester or 'N/A'} | {grounding.program or 'N/A'} | {grounding.department or 'N/A'}
- Target Module Scope: {scope_guidance}
- Mode: {batch_mode or 'Individual'}
- Target Total Marks: {total_marks} (marks MUST sum EXACTLY to {total_marks})
- Effort Budget: Total student work should stay realistic for "{duration_hint}" (<= {budget_h:.1f}h ideal)
- Optional Title Hint: {title_hint or 'Write "Assignment on <chosen module title>"'}
- Optional CO Target Hint: {co_hint or 'Use ONLY the CO(s) mapped to the selected module(s)'}
- Relative Duration Constraint: "{duration_hint}" (NEVER invent absolute dates!)

ASSIGNMENT TYPE & STRUCTURE SPEC:
{type_block_txt}

MANDATORY BANK COLUMNS CHECKLIST (MUST PASS ON FIRST ATTEMPT):
- Syllabus bank columns automatically included by CourseCraft: {sys_dims_preview}
- Your `dimensions` array MUST define 2 custom `"kind": "llm"` dimensions (e.g. `"Application Domain"`, `"Evaluation Lens"`) with 6–10 DISTINCT 2–6 word phrases EACH, balanced across `"easy"`, `"medium"`, `"hard"`. NEVER reuse `"Anchor Topic"`, `"Topic Cross-Link Pair"`, or `"Parameter Set"` as dimension names inside `"dimensions"`.
- EVERY single bank column ({mandatory_cols_preview}) MUST appear verbatim as `"your assigned <Column Name>"` in at least one `question_text` or `description`! Recommended 1-per-item mapping:
  * Item #1 -> explicitly include `"your assigned {syl_col_names[0]}"`
  * Item #2 -> explicitly include `"your assigned {syl_col_names[1] if len(syl_col_names) > 1 else 'Topic Cross-Link Pair'}"`{' and `"your assigned Parameter Set"`' if (has_numerical_requested or (not style_mix and type_spec['id'] == 'written')) else ''}
  * Item #3 -> explicitly include `"your assigned <your 1st custom llm dimension>"` (e.g. `"your assigned Application Domain"`)
  * Item #4 -> explicitly include `"your assigned <your 2nd custom llm dimension>"` (e.g. `"your assigned Evaluation Lens"`)
- ZERO LITERALS OR INLINE EXAMPLES IN COMMON PROSE:
  * NEVER copy ANY phrase from `dimensions[*].values` (not even in `(e.g., ...)` parentheses!) into ANY `question_text` or `description` — write ONLY `"your assigned <Column Name>"`.
  * NEVER write concrete multi-digit numbers or percentages (such as `50%`, `10%`, `1000`, `500`) inside a Numerical `question_text`! Reference ONLY `"the values in your assigned Parameter Set"` and put all concrete numbers exclusively in `"parameter_sets"` (produce ALL 6 entries `Set 01`–`Set 06` whenever a Numerical question exists; omit `"parameter_sets"` completely when there is NO Numerical question).

SYLLABUS MODULES & TOPICS:
{mods_text}

COURSE OUTCOMES:
{cos_text}

SAMPLE LEARNING OUTCOMES:
{los_text}

VERIFIED REFERENCES ALLOWED (USE ONLY THESE; NEVER INVENT URLs OR TITLES):
{refs_text}

PRE-BUILT SYLLABUS DIMENSIONS (BUILT IN CODE FROM CHOSEN SCOPE — DO NOT DUPLICATE THESE IN `dimensions`):
{sys_dims_preview}

YOUR TASK: Return ONE strict JSON object with these keys:
{{
  "selected_modules": [1],
  "module_choice_reason": "1-2 plain sentences explaining why this module/topic focus makes an authentic take-home assignment.",
  "assignment_type": "{type_spec['label']}",
  "title": "Assignment on <chosen module title>",
  "learning_intent": "2 concise sentences explaining why these syllabus topics interact in real practice rather than staying isolated.",
  "scope": {{
    "cos_covered": ["CO1"]
  }},
  "duration": "{duration_hint}",
  "total_marks": {total_marks},
  "dimensions": [
    {{
      "name": "Application Domain",
      "kind": "llm",
      "values": [
        {{"value": "<2-5 word phrase 1>", "difficulty": "easy"}},
        {{"value": "<2-5 word phrase 2>", "difficulty": "easy"}},
        {{"value": "<2-5 word phrase 3>", "difficulty": "medium"}},
        {{"value": "<2-5 word phrase 4>", "difficulty": "medium"}},
        {{"value": "<2-5 word phrase 5>", "difficulty": "hard"}},
        {{"value": "<2-5 word phrase 6>", "difficulty": "hard"}}
      ]
    }},
    {{
      "name": "Evaluation Lens",
      "kind": "llm",
      "values": [
        {{"value": "<2-5 word phrase 1>", "difficulty": "easy"}},
        {{"value": "<2-5 word phrase 2>", "difficulty": "easy"}},
        {{"value": "<2-5 word phrase 3>", "difficulty": "medium"}},
        {{"value": "<2-5 word phrase 4>", "difficulty": "medium"}},
        {{"value": "<2-5 word phrase 5>", "difficulty": "hard"}},
        {{"value": "<2-5 word phrase 6>", "difficulty": "hard"}}
      ]
    }}
  ],{q_schema_block}{req_schema_block}{param_sets_schema_block}
  "deliverables": ["Exact single artifact(s) to submit ({type_spec['naming_suffix']})"],
  "submission_format": ["Upload single file to LMS with your Name and Roll No. on page 1 using filename RollNumber_Name_{grounding.course_code or 'Course'}_{type_spec['naming_suffix']}"],
  "references": [{{"id": "ref_1"}}]
}}

RULES:
1. CRITICAL BANK COLUMN RULE: EVERY bank column (`Anchor Topic`, `Topic Cross-Link Pair`, every column you define in `dimensions`, plus `Parameter Set` if numerical) MUST be named explicitly inside at least one requirement/question by its exact column name (e.g., `"your assigned Application Domain"`, `"your assigned Evaluation Lens"`, `"your assigned Implementation Focus"`, `"your assigned Parameter Set"`). Unused bank columns will be rejected!
2. CRITICAL NO-HARDCODING RULE: NEVER hardcode a literal bank value (e.g. `"medical abstracts"`) or a single fixed cross-link pair (`"A <-> B"`) inside common requirements/questions. Write common prompts referencing `"your assigned <Column Name>"` so every row in the Personalisation Bank produces a distinct valid version.
3. NUMERICAL QUESTIONS RULE (ONLY when a `Numerical / Calculation` question exists; omit `parameter_sets` completely for non-numerical assignments): Put ZERO concrete sample percentages/counts inside `question_text`; reference `"the numeric values in your assigned Parameter Set"` and provide ALL 6 distinct entries in `"parameter_sets"` (`Set 01`..`Set 06`) with non-empty `"numbers"` lists!
4. CLEAN STUDENT WORDING: NEVER use internal words like `"PII"`, `"tuple"`, `"allocation"`, `"allocator"`, `"seed"`, `"Faculty to enter"`, `"TODO"` anywhere in requirements, deliverables, or submission format.
5. TOPIC & STYLE COVERAGE: Cover EVERY selected topic across questions/requirements and omit ALL unselected syllabus topics. Ensure every question in `questions` strictly conforms to its declared style (`Numerical`, `Derivation`, `Real-World`, `Application`, `Thought-Provoking`, `Theory`).
6. COMPATIBILITY & DIMENSIONS: Produce 2 to 3 rich `"llm"` dimensions tailored to this activity (6–15 concise verbatim phrases of 2–6 words tagged `"easy"`, `"medium"`, or `"hard"`). NEVER invent neural-network constraints (`hidden layers`, `epochs`, `dropout`) unless neural networks are in the selected syllabus topics.
7. COMPLETE FIELDS & UNIQUE RUBRICS: EVERY item in `questions` or `requirements` MUST include `"topic"`, `"co_mapping"`, `"marks"`, `"bank_columns"`, AND a complete `"rubric"` object with distinct `"full_marks"`, `"partial_marks"`, and `"zero_marks"` criteria. References may ONLY cite ids from VERIFIED REFERENCES above (or [] if NONE).
"""


def _safe_int_num(val: Any, default: int = 1) -> int:
    """Extract an integer question/item number safely even when LLMs return 'Q1' or 'q2'."""
    if isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return int(val)
    m = re.search(r"\d+", str(val or ""))
    return int(m.group()) if m else default


def _canonicalize_question_objects(questions: List[Any]) -> List[Dict[str, Any]]:
    """Normalize LLM-returned question aliases (`id`->`question_number`, `description`->`question_text`, `name`->`title`)."""
    out: List[Dict[str, Any]] = []
    for idx_q, q in enumerate(questions, start=1):
        if not isinstance(q, dict):
            continue
        q_c = dict(q)
        raw_qnum = q_c.get("question_number") if q_c.get("question_number") is not None else q_c.get("id")
        q_c.pop("id", None)
        q_c["question_number"] = _safe_int_num(raw_qnum, idx_q)
        if not q_c.get("question_text") and q_c.get("description"):
            q_c["question_text"] = q_c.pop("description")
        else:
            q_c.pop("description", None)
        if not q_c.get("title") and q_c.get("name"):
            q_c["title"] = q_c.pop("name")
        else:
            q_c.pop("name", None)
        out.append(q_c)
    return out


def _llm_complete_parameter_sets(
    parsed: Dict[str, Any],
    *,
    grounding: CourseGroundingPayload,
    call_fn: Callable[..., Any],
    model_name: str,
    extra_options: Optional[Dict[str, Any]] = None,
) -> bool:
    """Populate 6-8 distinct numerical parameter sets via focused LLM call when omitted or too short."""
    questions = parsed.get("questions") if isinstance(parsed.get("questions"), list) else []
    extra = dict(extra_options or {})
    style_mix = dict(extra.get("style_mix") or {}) if not extra.get("style_mix_auto") else {}
    target_seq: List[str] = []
    if style_mix and questions:
        try:
            target_seq = expand_style_sequence(style_mix, len(questions))
        except Exception:
            target_seq = []
    num_qs = []
    for idx_q, q in enumerate(questions):
        if not isinstance(q, dict):
            continue
        raw_s = q.get("style_key") or q.get("style") or (target_seq[idx_q] if idx_q < len(target_seq) else None)
        if normalize_style_key(raw_s) == "numerical":
            num_qs.append(q)
    if not num_qs:
        return False
    qnum = _safe_int_num(num_qs[0].get("question_number"), 1)
    ps_prompt = (
        "Generate EXACTLY 6 DISTINCT numerical parameter sets for the numerical question below. "
        "Every set MUST have DIFFERENT concrete numeric values fitting the question variables and an explicit 'numbers' array.\n\n"
        f"COURSE: {grounding.course_code} — {grounding.course_name}\n"
        f"NUMERICAL QUESTION(S): {json.dumps(num_qs, ensure_ascii=False)}\n\n"
        'Return ONLY strict JSON matching this exact 6-item list:\n'
        '{\n  "parameter_sets": [\n'
        f'    {{"set_id": "Set 01", "question_number": {qnum}, "values_summary": "<inputs #1 with units>", "numbers": ["10", "2"], "difficulty": "easy"}},\n'
        f'    {{"set_id": "Set 02", "question_number": {qnum}, "values_summary": "<inputs #2>", "numbers": ["20", "3"], "difficulty": "easy"}},\n'
        f'    {{"set_id": "Set 03", "question_number": {qnum}, "values_summary": "<inputs #3>", "numbers": ["30", "4"], "difficulty": "medium"}},\n'
        f'    {{"set_id": "Set 04", "question_number": {qnum}, "values_summary": "<inputs #4>", "numbers": ["40", "5"], "difficulty": "medium"}},\n'
        f'    {{"set_id": "Set 05", "question_number": {qnum}, "values_summary": "<inputs #5>", "numbers": ["50", "6"], "difficulty": "hard"}},\n'
        f'    {{"set_id": "Set 06", "question_number": {qnum}, "values_summary": "<inputs #6>", "numbers": ["60", "7"], "difficulty": "hard"}}\n'
        '  ]\n}'
    )
    resp = call_fn(
        model=model_name,
        messages=[
            {"role": "system", "content": "Output valid JSON containing all 6 distinct parameter_sets items."},
            {"role": "user", "content": ps_prompt},
        ],
        json_mode=True,
        temperature=0.2,
        max_completion_tokens=2600,
    )
    txt = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
    obj = _parse_json_object(txt)
    if isinstance(obj, dict) and isinstance(obj.get("parameter_sets"), list) and len(obj["parameter_sets"]) >= 4:
        parsed["parameter_sets"] = obj["parameter_sets"]
        return True
    return False


def _llm_complete_rubrics(
    parsed: Dict[str, Any],
    *,
    call_fn: Callable[..., Any],
    model_name: str,
) -> bool:
    """Populate missing per-question or per-requirement rubrics cleanly via focused LLM call."""
    target_key = "questions" if (isinstance(parsed.get("questions"), list) and parsed["questions"]) else "requirements"
    items = parsed.get(target_key) if isinstance(parsed.get(target_key), list) else []
    if not items:
        return False
    rub_prompt = (
        "Write UNIQUE criterion-specific 3-level grading rubrics (full_marks, partial_marks, zero_marks) "
        f"for EACH item in `{target_key}` below. Every row must be distinct and strictly tailored to that item.\n\n"
        f"ITEMS: {json.dumps([{'item_index': q.get('question_number') or (i+1), 'title': q.get('title') or q.get('name'), 'marks': q.get('marks'), 'prompt': q.get('question_text') or q.get('description')} for i, q in enumerate(items) if isinstance(q, dict)], ensure_ascii=False)}\n\n"
        'Return ONLY strict JSON: {"rubrics": [{"item_index": 1, "full_marks": "...", "partial_marks": "...", "zero_marks": "..."}]}'
    )
    resp = call_fn(
        model=model_name,
        messages=[
            {"role": "system", "content": "Output valid JSON matching rubrics per item_index with distinct descriptors."},
            {"role": "user", "content": rub_prompt},
        ],
        json_mode=True,
        temperature=0.2,
        max_completion_tokens=2400,
    )
    txt = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
    obj = _parse_json_object(txt)
    rub_list = obj.get("rubrics") if isinstance(obj, dict) else []
    if not isinstance(rub_list, list) or not rub_list:
        return False
    by_idx = {}
    for r in rub_list:
        if isinstance(r, dict):
            k_id = r.get("item_index") if r.get("item_index") is not None else r.get("question_number")
            if k_id is not None:
                by_idx[_safe_int_num(k_id, 0)] = r
    for idx_q, q in enumerate(items, start=1):
        if not isinstance(q, dict):
            continue
        qnum = _safe_int_num(q.get("question_number"), idx_q)
        matched_r = by_idx.get(qnum) or by_idx.get(idx_q) or (rub_list[idx_q - 1] if idx_q - 1 < len(rub_list) else None)
        if isinstance(matched_r, dict):
            q["rubric"] = {
                "full_marks": matched_r.get("full_marks") or "",
                "partial_marks": matched_r.get("partial_marks") or "",
                "zero_marks": matched_r.get("zero_marks") or "",
            }
    return True


def _repair_missing_columns_targeted(
    parsed: Dict[str, Any],
    *,
    syllabus_dims: List[Dict[str, Any]],
    call_fn: Callable[..., Any],
    model_name: str,
    design_tokens: Optional[Dict[str, int]] = None,
) -> bool:
    """
    Deterministic check + targeted micro-repair for missing bank columns ONLY.
    Edits only the specific item(s) assigned to carry missing columns rather than regenerating or rewriting everything.
    """
    target_key = "questions" if isinstance(parsed.get("questions"), list) and parsed["questions"] else "requirements"
    rows = parsed.get(target_key) or []
    if not rows:
        return False
    text_field = "question_text" if target_key == "questions" else "description"

    # Build normalized list of bank column names expected for this draft
    dim_names: List[str] = [str(d["name"]) for d in syllabus_dims if d.get("name")]
    seen_low = {dn.lower() for dn in dim_names}
    for d in parsed.get("dimensions") or []:
        if isinstance(d, dict) and d.get("name"):
            dn = str(d["name"]).strip()
            if dn.lower() not in seen_low and dn.lower() != "parameter set":
                seen_low.add(dn.lower())
                dim_names.append(dn)
    has_num_q = (
        target_key == "questions"
        and any(isinstance(r, dict) and normalize_style_key(r.get("style_key") or r.get("style")) == "numerical" for r in rows)
    )
    if has_num_q and parsed.get("parameter_sets") and "parameter set" not in seen_low:
        dim_names.append("Parameter Set")

    combined_low = " ".join(
        str(r.get(text_field) or r.get("description") or r.get("question_text") or "").lower()
        for r in rows
        if isinstance(r, dict)
    )
    combined_norm = re.sub(r"[^a-z0-9]+", " ", combined_low)
    missing_cols = [
        dn for dn in dim_names
        if dn.lower() not in combined_low and re.sub(r"[^a-z0-9]+", " ", dn.lower()).strip() not in combined_norm
    ]
    if not missing_cols:
        return False

    # Assign each missing column to a distinct item index cleanly
    targets: List[Dict[str, Any]] = []
    used_indices: set[int] = set()
    for dn in missing_cols:
        if dn.lower() == "parameter set":
            pref = next(
                (i for i, r in enumerate(rows) if isinstance(r, dict) and normalize_style_key(r.get("style_key") or r.get("style")) == "numerical"),
                0,
            )
        else:
            pref = next((i for i in range(len(rows)) if i not in used_indices), len(targets) % len(rows))
        used_indices.add(pref)
        r_obj = rows[pref]
        targets.append({
            "item_index": pref + 1,
            "missing_column": dn,
            "title": str(r_obj.get("title") or r_obj.get("name") or f"Item {pref + 1}"),
            "text": str(r_obj.get(text_field) or r_obj.get("description") or r_obj.get("question_text") or ""),
        })

    prompt = (
        f"Update ONLY the `{len(targets)}` item(s) below so each item weaves in the literal phrase "
        "`your assigned <missing_column>` naturally while keeping all other meaning, verbs, and question style intact.\n"
        "NEVER hardcode literal example values.\n\n"
        f"ITEMS TO UPDATE: {json.dumps(targets, ensure_ascii=False)}\n\n"
        'Return ONLY strict JSON matching item_index: {"updates": [{"item_index": 1, "text": "<updated text>"}]}'
    )
    resp = call_fn(
        model=model_name,
        messages=[
            {"role": "system", "content": "Output valid JSON with key updates editing ONLY the specified items."},
            {"role": "user", "content": prompt},
        ],
        json_mode=True,
        temperature=0.1,
        max_completion_tokens=1600,
    )
    if design_tokens is not None:
        u_tok = _extract_usage_tokens(resp)
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            design_tokens[k] = design_tokens.get(k, 0) + u_tok.get(k, 0)

    obj = _parse_json_object((resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp))
    updates = obj.get("updates") if isinstance(obj, dict) else None
    if not isinstance(updates, list) or not updates:
        return False
    applied = False
    for u in updates:
        if isinstance(u, dict) and u.get("item_index") is not None:
            idx = int(u["item_index"]) - 1
            new_t = str(u.get("text") or "").strip()
            if 0 <= idx < len(rows) and isinstance(rows[idx], dict) and new_t:
                rows[idx][text_field] = new_t
                if target_key == "questions":
                    rows[idx].pop("description", None)
                applied = True
    return applied


def _llm_repair_sheet_column_parity(
    parsed: Dict[str, Any],
    *,
    syllabus_dims: List[Dict[str, Any]],
    error_msg: str,
    call_fn: Callable[..., Any],
    model_name: str,
) -> bool:
    """Rewrite questions/requirements text to cite every Personalisation Bank column by exact name and strip leaked literal values."""
    dim_names = [d["name"] for d in syllabus_dims] + [
        str(d.get("name")) for d in (parsed.get("dimensions") or []) if isinstance(d, dict) and d.get("name")
    ]
    has_num_q = (
        isinstance(parsed.get("questions"), list)
        and any(isinstance(r, dict) and normalize_style_key(r.get("style_key") or r.get("style")) == "numerical" for r in parsed["questions"])
    )
    if has_num_q and parsed.get("parameter_sets"):
        dim_names.append("Parameter Set")
    target_key = "questions" if isinstance(parsed.get("questions"), list) and parsed["questions"] else "requirements"
    rows = parsed.get(target_key) or []
    if not rows:
        return False
    text_field = "question_text" if target_key == "questions" else "description"
    # Build explicit per-item column assignment map so the LLM weaves each column naturally into visible prose
    non_param_dims = [dn for dn in dim_names if dn.lower() != "parameter set"]
    plan_lines: List[str] = []
    for idx_d, dn in enumerate(non_param_dims):
        item_num = (idx_d % len(rows)) + 1
        plan_lines.append(f"  - Item #{item_num}: include literally the words `your assigned {dn}` inside `{text_field}`.")
    if "Parameter Set" in dim_names:
        num_idx = next(
            (i + 1 for i, r in enumerate(rows) if isinstance(r, dict) and normalize_style_key(r.get("style_key") or r.get("style")) == "numerical"),
            1,
        )
        plan_lines.append(f"  - Item #{num_idx}: include literally the words `your assigned Parameter Set` inside `{text_field}` (and NO inline concrete numbers like 10,000 or 70%).")

    slim_rows = [
        {
            "item_index": i + 1,
            "title": str(r.get("title") or r.get("name") or f"Item {i + 1}"),
            "style": str(r.get("style") or "") if target_key == "questions" else "",
            "text": str(r.get(text_field) or r.get("description") or r.get("question_text") or ""),
        }
        for i, r in enumerate(rows)
        if isinstance(r, dict)
    ]

    parity_prompt = (
        f"Rewrite ONLY the `text` string of the `{len(slim_rows)}` items below to fix this Sheet Column Parity error:\n"
        f"ERROR: {error_msg}\n\n"
        f"REQUIRED PLACEMENT PLAN (insert each `'your assigned <Column>'` literally inside the corresponding item's `text`):\n"
        + "\n".join(plan_lines)
        + "\n\nRULES:\n"
        "1. Do NOT paste all columns into every item — follow the 1-per-item plan above!\n"
        "2. Delete or paraphrase ANY forbidden literal bank value named in ERROR above from BOTH `title` and `text` (never copy a bank column value verbatim into either field!), remove inline sample numbers from Numerical questions using `Parameter Set`, replace 'parameter set 3'/'set 3' with 'your assigned Parameter Set', replace fixed nouns like 'tweet' with 'a sample matching your assigned Application Domain', and replace arrow pairs ('X <-> Y' or 'X ↔ Y') with 'your assigned Topic Cross-Link Pair'.\n"
        "3. Keep Numerical calculation verbs ('Compute' + 'your assigned Parameter Set') and Thought-Provoking verbs ('Why', 'Critique', 'Trade-off', 'Defend') intact.\n\n"
        f"ITEMS: {json.dumps(slim_rows, ensure_ascii=False)}\n\n"
        'Return ONLY strict JSON matching item_index 1..N: {"edited_texts": [{"item_index": 1, "title": "<updated title>", "text": "<updated text>"}, ...]}'
    )
    resp = call_fn(
        model=model_name,
        messages=[
            {"role": "system", "content": "Output valid JSON with key edited_texts containing updated text for every item."},
            {"role": "user", "content": parity_prompt},
        ],
        json_mode=True,
        temperature=0.15,
        max_completion_tokens=2800,
    )
    txt = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
    obj = _parse_json_object(txt)
    edited_list = obj.get("edited_texts") if isinstance(obj, dict) else (obj.get(target_key) if isinstance(obj, dict) else None)
    if not isinstance(edited_list, list) or len(edited_list) != len(rows):
        return False
    by_idx = {}
    for e in edited_list:
        if isinstance(e, dict) and e.get("item_index") is not None:
            by_idx[int(e["item_index"])] = e
    for i, old_r in enumerate(rows):
        if not isinstance(old_r, dict):
            continue
        ed = by_idx.get(i + 1) or (edited_list[i] if i < len(edited_list) and isinstance(edited_list[i], dict) else None)
        if ed:
            title_field = "title" if target_key == "questions" else "name"
            new_title = str(ed.get("title") or ed.get("name") or "").strip()
            if new_title:
                old_r[title_field] = new_title
            new_t = str(ed.get("text") or ed.get(text_field) or ed.get("description") or ed.get("question_text") or "").strip()
            if new_t:
                old_r[text_field] = new_t
                if target_key == "questions":
                    old_r.pop("description", None)
    return True


def _llm_repair_question_styles(
    parsed: Dict[str, Any],
    *,
    error_msg: str,
    call_fn: Callable[..., Any],
    model_name: str,
    extra_options: Optional[Dict[str, Any]] = None,
) -> bool:
    """Rewrite question_text wording cleanly so every question satisfies its declared style while preserving bank columns & topics."""
    questions = parsed.get("questions") if isinstance(parsed.get("questions"), list) else []
    if not questions:
        return False
    extra = dict(extra_options or {})
    style_mix = dict(extra.get("style_mix") or {}) if not extra.get("style_mix_auto") else {}
    target_seq: List[str] = []
    if style_mix:
        try:
            target_seq = expand_style_sequence(style_mix, len(questions))
        except Exception:
            target_seq = []
    slim_qs = []
    for idx_q, q in enumerate(questions):
        if not isinstance(q, dict):
            continue
        raw_s = q.get("style_key") or q.get("style") or (target_seq[idx_q] if idx_q < len(target_seq) else "theory")
        slim_qs.append({
            "item_index": idx_q + 1,
            "question_number": int(q.get("question_number") or (idx_q + 1)),
            "style": style_label_for_key(normalize_style_key(raw_s)),
            "text": str(q.get("question_text") or q.get("description") or ""),
        })

    style_prompt = (
        f"Rewrite ONLY the `text` string of the failing question(s) below so EVERY question satisfies its declared `style` while keeping EVERY `'your assigned <Column>'` phrase intact.\n"
        f"ERROR TO FIX: {error_msg}\n"
        "EXACT VERIFICATION RULES YOU MUST SATISFY:\n"
        "- For `Numerical / Calculation`: `text` MUST ask to `compute` or `calculate` quantitatively AND include `your assigned Parameter Set`.\n"
        "- For `Thought-Provoking / GATE`: `text` MUST pose an open-ended `Why...` / `trade-off` / `failure` / `critique` / `defend` judgment.\n"
        "- For `Derivation / Proof`: `text` MUST ask to `derive`, `prove`, or `show that`.\n\n"
        f"QUESTIONS: {json.dumps(slim_qs, ensure_ascii=False)}\n\n"
        'Return ONLY strict JSON matching item_index 1..N: {"edited_texts": [{"item_index": 1, "text": "<updated text>"}, ...]}'
    )
    resp = call_fn(
        model=model_name,
        messages=[
            {"role": "system", "content": "Output valid JSON with key edited_texts matching each question style."},
            {"role": "user", "content": style_prompt},
        ],
        json_mode=True,
        temperature=0.15,
        max_completion_tokens=2800,
    )
    txt = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
    obj = _parse_json_object(txt)
    edited_list = obj.get("edited_texts") if isinstance(obj, dict) else (obj.get("questions") if isinstance(obj, dict) else None)
    if not isinstance(edited_list, list) or len(edited_list) != len(questions):
        return False
    by_idx = {int(e["item_index"]): e for e in edited_list if isinstance(e, dict) and e.get("item_index") is not None}
    for i, old_q in enumerate(questions):
        if not isinstance(old_q, dict):
            continue
        ed = by_idx.get(i + 1) or (edited_list[i] if i < len(edited_list) and isinstance(edited_list[i], dict) else None)
        if ed:
            new_t = str(ed.get("text") or ed.get("question_text") or ed.get("description") or "").strip()
            if new_t:
                old_q["question_text"] = new_t
                old_q.pop("description", None)
    return True


def run_design_step_for_batch(
    grounding: CourseGroundingPayload,
    *,
    batch_title: Optional[str],
    batch_type: Optional[str],
    batch_module_scope: str,
    batch_co_target: Optional[str],
    batch_total_marks: Optional[int],
    batch_duration: str,
    batch_mode: str,
    extra_options: Optional[Dict[str, Any]] = None,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    Execute the Design Step (plus targeted validation/style/parity repairs).
    Pure orchestration without committing half-saved DB state.
    """
    syllabus_dims = build_syllabus_dimensions(grounding)
    resolved_marks = int(batch_total_marks or grounding.isa_marks or 20)
    call_fn = llm_call_fn or request_groq_completion

    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    last_error: Optional[str] = None
    design_tokens = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    extra = dict(extra_options or {})
    enforce_4c = bool(
        extra.get("question_count") is not None
        or extra.get("style_mix")
        or extra.get("selected_topics")
        or extra.get("selected_modules")
        or extra.get("type_options")
        or extra.get("is_group_mode")
        or extra.get("enforce_phase4c")
        or is_canonical_assignment_type(batch_type)
    )

    def _finalize_parsed(candidate: Dict[str, Any]) -> Dict[str, Any]:
        validated = _normalize_and_validate_design(
            candidate,
            grounding=grounding,
            syllabus_dims=syllabus_dims,
            target_marks=resolved_marks,
            batch_title_hint=batch_title,
            batch_type_hint=batch_type,
            batch_module_scope=batch_module_scope,
            batch_co_target=batch_co_target,
            batch_duration=batch_duration,
            batch_mode=batch_mode,
            extra_options=extra,
            enforce_phase4c=enforce_4c,
        )
        if validated.get("questions"):
            style_issues, style_verdicts = validate_question_styles_conformity(
                validated["questions"],
                llm_call_fn=call_fn,
                run_llm_judge=(llm_call_fn is None),
            )
            validated["style_conformity_report"] = {
                "passed": not style_issues,
                "verdicts": style_verdicts,
                "issues": style_issues,
            }
            if style_issues:
                raise DesignGenerationError("Style conformity check failed: " + " | ".join(style_issues[:3]))
        validated["token_usage"] = dict(design_tokens)
        return validated

    max_attempts = 4
    for attempt in range(max_attempts):
        prompt = _build_design_prompt(
            grounding,
            syllabus_dims,
            total_marks=resolved_marks,
            module_scope=batch_module_scope,
            title_hint=batch_title,
            type_hint=batch_type,
            co_hint=batch_co_target,
            duration_hint=batch_duration,
            batch_mode=batch_mode,
            extra_options=extra,
            repair_feedback=last_error,
        )
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": f"Output ONLY valid JSON matching the requested {type_spec_pre['label'] if 'type_spec_pre' in locals() else (batch_type or 'assignment')} schema cleanly on the first attempt."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.25 if attempt == 0 else 0.1,
                max_completion_tokens=7500,
            )
            u_tok = _extract_usage_tokens(resp)
            design_tokens["prompt_tokens"] += u_tok["prompt_tokens"]
            design_tokens["completion_tokens"] += u_tok["completion_tokens"]
            design_tokens["total_tokens"] += u_tok["total_tokens"]
            content_str = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
        except Exception as exc:
            raise DesignGenerationError(f"LLM request failed: {_sanitize_error_message(exc)}") from exc

        try:
            parsed = _parse_json_object(content_str) if isinstance(content_str, str) else content_str
            if not isinstance(parsed, dict):
                raise ValueError("Response did not parse into a JSON object.")
            if isinstance(parsed.get("questions"), list):
                parsed["questions"] = _canonicalize_question_objects(parsed["questions"])
        except Exception as exc:
            last_error = f"Invalid JSON syntax or non-object response: {exc}"
            if attempt < max_attempts - 1:
                continue
            raise DesignGenerationError(f"LLM returned invalid JSON after repair retry: {_sanitize_error_message(exc)}") from exc

        # Pre-populate missing/undersized `llm` dimensions (filtering reserved names & deduping first)
        if llm_call_fn is None:
            raw_dims_cur = parsed.get("dimensions") if isinstance(parsed.get("dimensions"), list) else []
            reserved_names = {d["name"].lower() for d in syllabus_dims} | {"parameter set"}
            valid_llm_dims = []
            for d_cand in raw_dims_cur:
                if not isinstance(d_cand, dict):
                    continue
                dn = _clean_text(d_cand.get("name"))
                dk = _clean_text(d_cand.get("kind") or "llm").lower()
                if not dn or _is_placeholder(dn) or dk == "syllabus" or dn.lower() in reserved_names:
                    continue
                ded = _fuzzy_dedupe_values(d_cand.get("values") or [], is_numeric=(dk == "numeric"))
                if len(ded) >= 2 and dk != "numeric":
                    valid_llm_dims.append(d_cand)
            if not valid_llm_dims:
                try:
                    dim_gen_prompt = (
                        f"Design 2 course-specific `" + 'llm' + f"` personalisation dimensions for {grounding.course_code} ({grounding.course_name}, "
                        f"activity='{type_spec_pre if 'type_spec_pre' in locals() else (batch_type or 'Assignment')}', topics={grounding.selected_topics or grounding.topics_in_scope}): "
                        "`Application Domain` and `Evaluation Lens` (each with 6 DISTINCT 2-5 word phrases balanced across easy, medium, and hard).\n\n"
                        'Return ONLY strict JSON: {"dimensions": [{"name": "Application Domain", "kind": "llm", "values": [{"value": "...", "difficulty": "easy"}]}, {"name": "Evaluation Lens", "kind": "llm", "values": [...]}]}'
                    )
                    dg_resp = call_fn(
                        model=model_name,
                        messages=[{"role": "system", "content": "Output valid JSON with 2 dimensions x 6 values each."}, {"role": "user", "content": dim_gen_prompt}],
                        json_mode=True,
                        temperature=0.25,
                        max_completion_tokens=1800,
                    )
                    u_dg = _extract_usage_tokens(dg_resp)
                    for k_u in ("prompt_tokens", "completion_tokens", "total_tokens"):
                        design_tokens[k_u] += u_dg.get(k_u, 0)
                    dg_obj = _parse_json_object((dg_resp.choices[0].message.content or "").strip())
                    if isinstance(dg_obj, dict) and isinstance(dg_obj.get("dimensions"), list) and dg_obj["dimensions"]:
                        parsed["dimensions"] = dg_obj["dimensions"]
                except Exception as exc_dg:
                    logger.warning("[PRE-VALIDATE DIMS GENERATE] failed: %s", exc_dg)

        if llm_call_fn is None and isinstance(parsed.get("dimensions"), list):
            undersized = [
                d for d in parsed["dimensions"]
                if isinstance(d, dict) and str(d.get("kind") or "llm").lower() == "llm"
                and isinstance(d.get("values"), list) and 1 <= len(d["values"]) < 5
            ]
            if undersized:
                try:
                    dim_exp_prompt = (
                        f"Expand EACH personalisation dimension below for {grounding.course_code} ({grounding.course_name}) "
                        "to AT LEAST 6 DISTINCT, syllabus-relevant values (2-5 words each), balanced across easy, medium, and hard.\n\n"
                        f"EXISTING: {json.dumps(undersized, ensure_ascii=False)}\n\n"
                        'Return ONLY strict JSON: {"dimensions": [{"name": "...", "kind": "llm", "values": [{"value": "...", "difficulty": "easy|medium|hard"}]}]}'
                    )
                    d_resp = call_fn(
                        model=model_name,
                        messages=[{"role": "system", "content": "Output valid JSON expanding dimensions to >=6 values each."}, {"role": "user", "content": dim_exp_prompt}],
                        json_mode=True,
                        temperature=0.25,
                        max_completion_tokens=1800,
                    )
                    d_obj = _parse_json_object((d_resp.choices[0].message.content or "").strip())
                    if isinstance(d_obj, dict) and isinstance(d_obj.get("dimensions"), list):
                        by_dn = {str(x.get("name") or "").strip().lower(): x.get("values") for x in d_obj["dimensions"] if isinstance(x, dict)}
                        for d_cur in parsed["dimensions"]:
                            if isinstance(d_cur, dict):
                                dn_low = str(d_cur.get("name") or "").strip().lower()
                                if dn_low in by_dn and isinstance(by_dn[dn_low], list) and len(by_dn[dn_low]) >= 5:
                                    d_cur["values"] = by_dn[dn_low]
                except Exception as exc_d:
                    logger.warning("[PRE-VALIDATE DIMS] expansion failed: %s", exc_d)

        if llm_call_fn is None:
            questions_cur = parsed.get("questions") if isinstance(parsed.get("questions"), list) else []
            has_num_cur = any(
                isinstance(q, dict) and normalize_style_key(q.get("style_key") or q.get("style")) == "numerical"
                for q in questions_cur
            )
            if has_num_cur:
                raw_ps_cur = parsed.get("parameter_sets") if isinstance(parsed.get("parameter_sets"), list) else []
                valid_ps_cnt = sum(
                    1
                    for ps in raw_ps_cur
                    if isinstance(ps, dict) and re.search(r"\d", str(ps.get("values_summary") or ps.get("numbers") or ps.get("values") or ""))
                )
                if valid_ps_cnt < 4:
                    try:
                        _llm_complete_parameter_sets(parsed, grounding=grounding, call_fn=call_fn, model_name=model_name, extra_options=extra)
                    except Exception as exc_ps:
                        logger.warning("[PRE-VALIDATE PARAM_SETS] call failed: %s", exc_ps)
            elif "parameter_sets" in parsed and not questions_cur:
                parsed["parameter_sets"] = []

            check_list = (parsed.get("questions") if isinstance(parsed.get("questions"), list) and parsed["questions"] else parsed.get("requirements")) or []
            missing_rub_items = [
                q for q in check_list
                if isinstance(q, dict) and (
                    not isinstance(q.get("rubric"), dict)
                    or not _clean_text(q["rubric"].get("full_marks") or q["rubric"].get("full"))
                    or not _clean_text(q["rubric"].get("partial_marks") or q["rubric"].get("partial"))
                    or not _clean_text(q["rubric"].get("zero_marks") or q["rubric"].get("zero"))
                )
            ]
            if missing_rub_items:
                try:
                    _llm_complete_rubrics(parsed, call_fn=call_fn, model_name=model_name)
                except Exception as exc_rub:
                    logger.warning("[PRE-VALIDATE RUBRICS] call failed: %s", exc_rub)

        # Up to 4 targeted in-place repairs (rubrics / parameter_sets / sheet column parity / style conformity) before full retry
        for _fix_round in range(5):
            try:
                return _finalize_parsed(parsed)
            except DesignGenerationError as exc:
                last_error = str(exc)
                logger.warning("[DESIGN ATTEMPT %d/%d r=%d] validation failed: %s", attempt + 1, max_attempts, _fix_round, last_error)
                if _fix_round == 4:
                    break
                repaired = False
                if llm_call_fn is None:
                    if "parameter_sets" in last_error:
                        try:
                            repaired = _llm_complete_parameter_sets(parsed, grounding=grounding, call_fn=call_fn, model_name=model_name, extra_options=extra)
                        except Exception:
                            pass
                    elif "Sheet column parity error" in last_error:
                        try:
                            if "hardcoded" not in last_error.lower() and "inline" not in last_error.lower():
                                repaired = _repair_missing_columns_targeted(
                                    parsed, syllabus_dims=syllabus_dims, call_fn=call_fn, model_name=model_name, design_tokens=design_tokens
                                )
                            if not repaired:
                                repaired = _llm_repair_sheet_column_parity(
                                    parsed, syllabus_dims=syllabus_dims, error_msg=last_error, call_fn=call_fn, model_name=model_name
                                )
                        except Exception:
                            pass
                    elif "Style conformity check failed" in last_error:
                        try:
                            repaired = _llm_repair_question_styles(
                                parsed, error_msg=last_error, call_fn=call_fn, model_name=model_name, extra_options=extra
                            )
                        except Exception:
                            pass
                    elif "rubric" in last_error.lower():
                        try:
                            repaired = _llm_complete_rubrics(parsed, call_fn=call_fn, model_name=model_name)
                        except Exception:
                            pass
                if not repaired:
                    break
        if attempt == max_attempts - 1:
            raise DesignGenerationError(last_error or "Design generation failed.")

    raise DesignGenerationError(last_error or "Design generation failed.")


def persist_validated_design_to_batch(
    db_session: Any,
    batch: AssignmentBatch,
    design: Dict[str, Any],
    *,
    invalidate_allocations: bool = True,
) -> AssignmentBatch:
    """Save validated design as next version on batch and cleanly invalidate old allocations if present."""
    history = list(batch.design_history or [])
    if batch.design_json and (batch.design_version or 0) > 0:
        history.append(
            {
                "version": int(batch.design_version),
                "design": batch.design_json,
                "replaced_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    batch.design_history = history
    batch.design_version = int(batch.design_version or 0) + 1
    batch.design_json = design
    batch.title = design["title"]
    batch.assignment_type = design["assignment_type"]
    scope_dict = design.get("scope") or {}
    if scope_dict.get("module_scope"):
        batch.module_scope = str(scope_dict["module_scope"])[:500]
    if scope_dict.get("cos_covered"):
        batch.co_target = ", ".join(str(c) for c in scope_dict["cos_covered"])[:120]
    batch.total_marks = design["total_marks"]
    batch.duration = design["duration"]
    batch.status = "designed"
    batch.error = None

    if invalidate_allocations:
        batch.allocator_stats = None
        batch.validation_report = None
        items = (
            db_session.query(AssignmentItem)
            .filter(AssignmentItem.batch_id == batch.id)
            .all()
        )
        for item in items:
            item.tuple_json = None
            item.tuple_hash = None
            item.difficulty_tier = None
            item.status = "pending_design"
            item.error = None

    db_session.commit()
    db_session.refresh(batch)
    return batch


def rebalance_design_dimension_tiers(
    design: Dict[str, Any],
    *,
    total_students: int,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> tuple[Dict[str, Any], Dict[str, int]]:
    """
    Re-run the Design LLM ONLY for difficulty tier tags (`easy`/`medium`/`hard`) on existing
    dimension values when every allocator restart misses tolerance, preserving all value strings,
    requirements, questions, marks, and rubrics untouched.
    """
    from app.services.assignment_allocator import analyze_tier_feasibility

    updated = copy.deepcopy(design)
    raw_dims = list(updated.get("dimensions") or [])
    if not raw_dims:
        raise DesignGenerationError("Cannot rebalance tiers without existing dimensions.")

    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    tokens = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    dim_summary = [
        {
            "name": str(d.get("name") or ""),
            "values": [
                {
                    "value": str(v.get("value") if isinstance(v, dict) else v),
                    "current_difficulty": str(v.get("difficulty") or "medium") if isinstance(v, dict) else "medium",
                }
                for v in (d.get("values") or [])
            ],
        }
        for d in raw_dims
        if isinstance(d, dict) and (d.get("values") or [])
    ]

    last_feas_reason = ""
    for attempt in range(2):
        feedback = (
            f"\nPREVIOUS TAGGING STILL FAILED FEASIBILITY CHECK: {last_feas_reason}\nMake sure AT LEAST 2 dimensions distribute 'easy', 'medium', and 'hard' evenly (~1/3 each)."
            if last_feas_reason
            else ""
        )
        prompt = (
            f"Re-tag the difficulty levels (`easy`, `medium`, or `hard`) for EACH value in these existing personalisation dimensions "
            f"for a cohort of {total_students} students so composite student difficulty balances evenly.\n{feedback}\n"
            "STRICT RULES:\n"
            "1. Keep EVERY dimension `name` and EVERY value `value` string VERBATIM — do NOT add, delete, or rename any values.\n"
            "2. Across AT LEAST TWO dimensions, balance labels roughly equally across `easy`, `medium`, and `hard` (~1/3 each), rather than assigning `medium` to every value in syllabus dimensions.\n\n"
            f"DIMENSIONS:\n{json.dumps(dim_summary, ensure_ascii=False)}\n\n"
            'Return ONLY strict JSON: {"dimensions": [{"name": "...", "values": [{"value": "...", "difficulty": "easy|medium|hard"}]}]}'
        )
        resp = call_fn(
            model=model_name,
            messages=[
                {"role": "system", "content": "Output valid JSON reassigning ONLY easy/medium/hard difficulty tags verbatim for the given values."},
                {"role": "user", "content": prompt},
            ],
            json_mode=True,
            temperature=0.15,
            max_completion_tokens=2000,
        )
        u_tok = _extract_usage_tokens(resp)
        for k_u in ("prompt_tokens", "completion_tokens", "total_tokens"):
            tokens[k_u] += u_tok.get(k_u, 0)

        txt = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
        obj = _parse_json_object(txt)
        returned_dims = obj.get("dimensions") if isinstance(obj, dict) else None
        if not isinstance(returned_dims, list):
            last_feas_reason = "Response omitted dimensions list."
            continue

        tag_map: Dict[str, Dict[str, str]] = {}
        for rd in returned_dims:
            if not isinstance(rd, dict) or not rd.get("name"):
                continue
            dn_low = str(rd["name"]).strip().lower()
            tag_map[dn_low] = {}
            for rv in rd.get("values") or []:
                if isinstance(rv, dict) and rv.get("value"):
                    diff = str(rv.get("difficulty") or "").strip().lower()
                    if diff in DIFFICULTY_WEIGHTS:
                        tag_map[dn_low][str(rv["value"]).strip().lower()] = diff

        candidate_dims = copy.deepcopy(raw_dims)
        changed = 0
        for d in candidate_dims:
            if not isinstance(d, dict):
                continue
            dn_low = str(d.get("name") or "").strip().lower()
            dmap = tag_map.get(dn_low, {})
            for v in d.get("values") or []:
                if not isinstance(v, dict):
                    continue
                vlow = str(v.get("value") or "").strip().lower()
                new_diff = dmap.get(vlow)
                if new_diff and new_diff in DIFFICULTY_WEIGHTS:
                    if v.get("difficulty") != new_diff:
                        changed += 1
                    v["difficulty"] = new_diff
                    v["tier"] = DIFFICULTY_WEIGHTS[new_diff]

        feas = analyze_tier_feasibility(candidate_dims, total_students)
        if not feas["is_impossible"] and int(feas.get("varying_dims_count") or 0) >= 2:
            updated["dimensions"] = candidate_dims
            notes = list(updated.get("extensions_applied") or [])
            notes.append(f"Difficulty tier tags rebalanced across {len(candidate_dims)} dimensions ({changed} labels updated).")
            updated["extensions_applied"] = notes
            return updated, tokens
        last_feas_reason = feas.get("reason") or "Re-tagged dimensions remain uneven or single-dimension-only."

    raise DesignGenerationError(f"Tier tag rebalancing failed feasibility check: {last_feas_reason}")
