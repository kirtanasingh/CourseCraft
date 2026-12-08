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
    rubric: RubricCriterionSchema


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
) -> Dict[str, Any]:
    assignment_type = _clean_text(batch_type_hint or raw.get("assignment_type") or "Personalised Task")
    title = _clean_text(batch_title_hint or raw.get("title") or f"{grounding.course_code} Personalised Assignment")
    if _is_placeholder(assignment_type):
        raise DesignGenerationError("LLM returned empty or placeholder assignment_type.")
    if _is_placeholder(title):
        raise DesignGenerationError("LLM returned empty or placeholder title.")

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

    # Requirements
    raw_reqs = raw.get("requirements")
    if not isinstance(raw_reqs, list) or len(raw_reqs) < 2:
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
        rub = req.get("rubric") or {}
        cleaned_reqs.append(
            {
                "name": rname,
                "description": rdesc,
                "marks": rmarks,
                "co_mapping": co_map,
                "rubric": rub,
            }
        )

    if len(cleaned_reqs) < 2:
        raise DesignGenerationError("At least 2 valid requirements are needed after normalization.")

    # Marks total resolution & strict repair
    resolved_total_marks = int(target_marks)
    _repair_marks_sum(cleaned_reqs, resolved_total_marks)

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

    # Deliverables & Submission Format
    raw_deliv = raw.get("deliverables")
    deliverables = (
        [_clean_text(d) for d in raw_deliv if _clean_text(d) and not _is_placeholder(_clean_text(d))]
        if isinstance(raw_deliv, list)
        else []
    )
    if not deliverables:
        raise DesignGenerationError("Design Step returned empty deliverables.")

    raw_fmt = raw.get("submission_format")
    submission_format = (
        [_clean_text(s) for s in raw_fmt if _clean_text(s) and not _is_placeholder(_clean_text(s))]
        if isinstance(raw_fmt, list)
        else []
    )
    if not submission_format:
        submission_format = [
            "Single PDF/export uploaded via the course LMS before the stated deadline.",
            "Include write-in Name, Roll No., and your assigned Student Identifier in the submission header.",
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
        if dkind == "syllabus" or dname.lower() in seen_dim_names:
            # Skip any LLM attempt to re-create or override code-built syllabus dimensions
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

    # Topic coverage check: every syllabus module/topic in scope appears in syllabus dimensions or requirement text
    req_blob = " ".join(f"{r['name']} {r['description']}" for r in cleaned_reqs).lower()
    dim_blob = " ".join(v["value"] for d in final_dims for v in d["values"]).lower()
    combined_blob = f"{req_blob} {dim_blob}"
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

    verified_refs = _filter_verified_references(raw.get("references"), grounding.verified_resources)

    capacity = 1
    for d in final_dims:
        capacity *= len(d["values"])

    return {
        "assignment_type": assignment_type,
        "title": title,
        "scope": {
            "module_scope": batch_module_scope,
            "topics_in_scope": grounding.topics_in_scope,
            "cos_covered": target_cos,
        },
        "mode": batch_mode or "Individual",
        "duration": duration,
        "total_marks": resolved_total_marks,
        "deliverables": deliverables,
        "submission_format": submission_format,
        "requirements": cleaned_reqs,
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
    repair_feedback: Optional[str] = None,
) -> str:
    mods_text = "\n".join(
        f"- Module {m['module_number']}: {m['title']} (topics: {m.get('raw_topics') or 'N/A'})"
        for m in grounding.modules_in_scope
    )
    cos_text = "\n".join(f"- {c['code']}: {c['statement']}" for c in grounding.course_outcomes) or "- None provided"
    los_text = "\n".join(f"- {l['code']}: {l['statement']}" for l in grounding.learning_outcomes[:15]) or "- None provided"
    refs_text = "\n".join(
        f"- [{r['id']}] {r['title']}" + (f" ({r['url']})" if r.get("url") else "")
        for r in grounding.verified_resources
    ) or "- NONE (do not invent any books or URLs; return [] for references)"

    sys_dims_preview = json.dumps(
        [{"name": d["name"], "kind": "syllabus", "sample_count": len(d["values"])} for d in syllabus_dims],
        ensure_ascii=False,
    )

    repair_block = (
        f"\nPREVIOUS ATTEMPT WAS REJECTED FOR THIS REASON:\n{repair_feedback}\nFIX THIS ISSUE COMPLETELY IN YOUR NEW JSON OUTPUT.\n"
        if repair_feedback
        else ""
    )

    return f"""You are designing a personalised academic assignment specification for a university course.
Ground your response STRICTLY in the syllabus data below. Do NOT copy examples from other subjects.
{repair_block}
COURSE DETAILS:
- Code & Name: {grounding.course_code} — {grounding.course_name}
- Semester / Program / Dept: {grounding.semester or 'N/A'} | {grounding.program or 'N/A'} | {grounding.department or 'N/A'}
- Target Module Scope: {module_scope}
- Target Total Marks: {total_marks} (requirement marks MUST sum EXACTLY to {total_marks})
- Optional Title Hint: {title_hint or 'Choose a clear course-grounded title'}
- Optional Assignment Type Hint: {type_hint or 'Choose the single best pedagogical type for this course and COs (e.g. Case Study, Coding Lab, Mind Map, Mini-Project, Problem Set, Communication Brief)'}
- Optional CO Target Hint: {co_hint or 'Select relevant COs from the list below'}
- Relative Duration Constraint: "{duration_hint}" (NEVER output an absolute calendar date!)

SYLLABUS MODULES & TOPICS IN SCOPE:
{mods_text}

COURSE OUTCOMES:
{cos_text}

SAMPLE LEARNING OUTCOMES:
{los_text}

VERIFIED REFERENCES ALLOWED (USE ONLY THESE; NEVER INVENT URLs OR TITLES):
{refs_text}

PRE-BUILT SYLLABUS DIMENSIONS (ALREADY BUILT IN CODE — DO NOT RE-GENERATE OR DUPLICATE THESE):
{sys_dims_preview}

YOUR TASK: Return ONE strict JSON object with these exact keys:
{{
  "assignment_type": "string",
  "title": "string",
  "scope": {{
    "cos_covered": ["CO1", "..."]
  }},
  "duration": "{duration_hint}",
  "total_marks": {total_marks},
  "requirements": [
    {{
      "name": "Criterion name (4-7 requirements recommended)",
      "description": "Clear concrete expectation grounded in module topics",
      "marks": 3,
      "co_mapping": ["CO1"],
      "rubric": {{
        "full_marks": "DISTINCT criterion-specific standard for full marks on THIS exact requirement",
        "partial_marks": "DISTINCT criterion-specific partial credit standard for THIS requirement",
        "zero_marks": "DISTINCT criterion-specific standard earning 0 marks on THIS requirement"
      }}
    }}
  ],
  "deliverables": ["Exact student artifact(s) to submit"],
  "submission_format": ["Formatting & LMS rule (write-in Name/Roll No; zero PII)"],
  "dimensions": [
    {{
      "name": "Subject-appropriate personalisation dimension (e.g. Application Domain, Dataset/Case Context, Technique Constraint, Deliverable Twist — DO NOT copy generic dimensions unrelated to this subject)",
      "kind": "llm",
      "values": [
        {{"value": "Distinct specific value", "difficulty": "easy | medium | hard"}}
      ]
    }}
  ],
  "references": [{{"id": "ref_1"}}]
}}

RULES:
1. CRITICAL: Sum of requirements[*].marks MUST equal {total_marks} exactly.
2. CRITICAL: Every requirement's rubric.full_marks, rubric.partial_marks, and rubric.zero_marks MUST be distinct and specific to THAT requirement — NEVER repeat generic text across rows.
3. Produce 2 to 4 rich "llm" dimensions tailored specifically to {grounding.course_name} (each having 6 to 18 distinct concise values of 2–7 words tagged with difficulty "easy", "medium", or "hard"). Write short verbatim plain-English phrases WITHOUT parenthetical example lists like "(e.g., ...)" and WITHOUT inequality symbols ("<", "≤") — write explicit words like "under 5,000 rows" or "at most 2 hidden layers". You may optionally add 1 "numeric" dimension if mathematically fitting for the course.
4. Keep duration strictly relative (e.g. "1 week from date of issue"). No absolute dates.
5. For "references", ONLY cite verified ids from the VERIFIED REFERENCES list above (or [] if NONE).
"""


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
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    Execute the 1-LLM Design Step (plus at most 1 repair attempt on invalid JSON/validation).
    Pure orchestration without committing half-saved DB state.
    """
    syllabus_dims = build_syllabus_dimensions(grounding)
    resolved_marks = int(batch_total_marks or grounding.isa_marks or 20)
    call_fn = llm_call_fn or request_groq_completion

    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    last_error: Optional[str] = None
    design_tokens = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    for attempt in range(2):
        prompt = _build_design_prompt(
            grounding,
            syllabus_dims,
            total_marks=resolved_marks,
            module_scope=batch_module_scope,
            title_hint=batch_title,
            type_hint=batch_type,
            co_hint=batch_co_target,
            duration_hint=batch_duration,
            repair_feedback=last_error,
        )
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output only valid JSON matching the requested schema."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.25 if attempt == 0 else 0.1,
                max_completion_tokens=3200,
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
        except Exception as exc:
            last_error = f"Invalid JSON syntax or non-object response: {exc}"
            if attempt == 0:
                continue
            raise DesignGenerationError(f"LLM returned invalid JSON after repair retry: {_sanitize_error_message(exc)}") from exc

        try:
            validated = _normalize_and_validate_design(
                parsed,
                grounding=grounding,
                syllabus_dims=syllabus_dims,
                target_marks=resolved_marks,
                batch_title_hint=batch_title,
                batch_type_hint=batch_type,
                batch_module_scope=batch_module_scope,
                batch_co_target=batch_co_target,
                batch_duration=batch_duration,
                batch_mode=batch_mode,
            )
            validated["token_usage"] = dict(design_tokens)
            return validated
        except DesignGenerationError as exc:
            last_error = str(exc)
            if attempt == 0:
                continue
            raise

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
