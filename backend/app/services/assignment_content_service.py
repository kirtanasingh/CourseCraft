"""
Assignment Generator Phase 3 — Per-Student Grounded Content Engine.

Generates personalised student assignment content (`AssignmentItemVersion.content`) cleanly:
- Builds immutable `common` specification once per batch from design (code-enforced marks/order/rubric parity)
- Batches ~8 students per LLM call with bounded concurrency + exponential backoff on 429/timeouts
- Prompts include tuple values, requirements with marks, module syllabus topics & <=2 extracted reference passages
- Strict batch & item validation -> 1 batch JSON-repair retry -> per-student fallback retry -> isolated item failures
- Hash cache (`hash(tuple + design_version)`) makes resumes & restarts idempotent
- Automated coherence/fidelity/uniqueness/effort outlier remediation + full stored validation report
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from app.agents.base import _parse_json_object, request_groq_completion
_ORIG_REQUEST_GROQ_COMPLETION = request_groq_completion
from app.core.config import settings
from app.models.assignment import (
    AssignmentBatch,
    AssignmentDivision,
    AssignmentItem,
    AssignmentItemVersion,
)
from app.models.course import Course
from app.services.assignment_allocation_service import regenerate_single_student
from app.services.assignment_content_validator import (
    _FORBIDDEN_PHRASES,
    _DOI_RE,
    _item_personal_text,
    _narrative_fidelity_text,
    _norm_text,
    _value_matches_normalized,
    compute_content_uniqueness,
    evaluate_tuples_coherence,
    scan_for_fabricated_references,
    validate_batch_content,
)
from app.services.assignment_design_service import (
    _extract_usage_tokens,
    _sanitize_error_message,
)
from app.services.assignment_grounding_service import (
    CourseGroundingPayload,
    extract_course_grounding,
    extract_reference_passages_for_course,
    select_relevant_passages,
)

logger = logging.getLogger(__name__)

DEFAULT_CONTENT_BATCH_SIZE = 4
DEFAULT_MAX_CONCURRENCY = 3
MAX_COHERENCE_REGEN_TRIES = 5


def compute_content_cache_key(
    tuple_json: Optional[Dict[str, Any]],
    design_version: int,
    *,
    design_snapshot: Optional[Dict[str, Any]] = None,
) -> str:
    req_sig = [
        (str(r.get("name") or ""), int(r.get("marks") or 0))
        for r in ((design_snapshot or {}).get("requirements") or [])
        if isinstance(r, dict)
    ]
    payload = json.dumps(
        {
            "schema_ver": "p3b_v2",
            "design_version": int(design_version or 1),
            "title": str((design_snapshot or {}).get("title") or ""),
            "req_sig": req_sig,
            "tuple": tuple_json or {},
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _build_structured_parameters_block(
    tuple_json: Dict[str, Any],
    design: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Build deterministic 'Your personalised parameters' block in code (Phase 4/4c print-ready)."""
    canon_lookup: Dict[Tuple[str, str], str] = {}
    for d in design.get("dimensions") or []:
        dname = str(d.get("name") or "")
        for v in d.get("values") or []:
            if isinstance(v, dict):
                raw_val = str(v.get("value") or "")
                verb = str(v.get("verbatim_phrase") or raw_val)
                canon_lookup[(dname, raw_val)] = verb

    ps_by_id = {
        str(ps.get("set_id") or "").strip().lower(): ps
        for ps in (design.get("parameter_sets") or [])
        if isinstance(ps, dict) and ps.get("set_id")
    }

    block: List[Dict[str, Any]] = []
    for k, v in (tuple_json or {}).items():
        val_s = str(v or "")
        canon = canon_lookup.get((str(k), val_s), val_s)
        entry: Dict[str, Any] = {"dimension": str(k), "value": canon, "raw_value": val_s}
        if str(k).strip().lower() == "parameter set":
            ps = ps_by_id.get(val_s.strip().lower())
            if ps:
                entry["display_value"] = f"{val_s} ({ps.get('values_summary') or ''})"
                entry["values_summary"] = str(ps.get("values_summary") or "")
                entry["numbers"] = list(ps.get("numbers") or [])
                entry["question_number"] = int(ps.get("question_number") or 1)
        block.append(entry)
    return block


def build_common_assignment_part(
    *,
    batch: AssignmentBatch,
    grounding: CourseGroundingPayload,
    design: Dict[str, Any],
) -> Dict[str, Any]:
    """Build immutable common assignment structure once in code from batch & validated design."""
    reqs = list(design.get("requirements") or [])
    marks_table = [
        {
            "index": idx,
            "name": str(r.get("name") or f"Requirement {idx}"),
            "description": str(r.get("description") or ""),
            "marks": int(r.get("marks") or 0),
            "co_mapping": list(r.get("co_mapping") or []),
        }
        for idx, r in enumerate(reqs, start=1)
    ]
    rubric = [
        {
            "name": str(r.get("name") or f"Requirement {idx}"),
            "marks": int(r.get("marks") or 0),
            "full_marks": str((r.get("rubric") or {}).get("full_marks") or ""),
            "partial_marks": str((r.get("rubric") or {}).get("partial_marks") or ""),
            "zero_marks": str((r.get("rubric") or {}).get("zero_marks") or ""),
        }
        for idx, r in enumerate(reqs, start=1)
    ]

    return {
        "title": str(design.get("title") or batch.title),
        "course_code": grounding.course_code,
        "course_name": grounding.course_name,
        "semester": grounding.semester,
        "program": grounding.program,
        "department": grounding.department,
        "assignment_type": str(design.get("assignment_type") or batch.assignment_type or "Written assignment"),
        "type_id": str(design.get("type_id") or "written"),
        "question_based": bool(design.get("question_based")),
        "questions": list(design.get("questions") or []),
        "parameter_sets": list(design.get("parameter_sets") or []),
        "type_options": dict(design.get("type_options") or {}),
        "naming_suffix": str(design.get("naming_suffix") or "Assignment.pdf"),
        "is_group_mode": bool(design.get("is_group_mode")),
        "group_size": int(design.get("group_size") or 1),
        "mode": str(design.get("mode") or batch.mode or "Individual"),
        "duration": str(design.get("duration") or batch.duration or "1 week from date of issue"),
        "issue_date": batch.issue_date,
        "deadline_date": batch.deadline_date,
        "total_marks": int(design.get("total_marks") or batch.total_marks or 0),
        "scope": dict(design.get("scope") or {}),
        "write_in_fields": {
            "name_label": "Name",
            "roll_no_label": "Roll No.",
            "blank_line": "______________________",
        },
        "general_instructions": [
            "Write your Full Name, Roll No., Division, and assigned Student Identifier at the top of your submission.",
            "Complete every numbered requirement in alignment with your uniquely assigned parameters listed below.",
            "Do not substitute another student's parameter combination; grading checks alignment strictly against your assigned parameters.",
        ],
        "marks_table": marks_table,
        "rubric": rubric,
        "deliverables": list(design.get("deliverables") or []),
        "submission_format": list(design.get("submission_format") or []),
        "verified_references": list(design.get("references") or []),
    }


def _truncate_to_word_limit(text: str, max_words: int = 90) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    clipped = " ".join(words[:max_words]).rstrip(",;:-")
    if clipped and clipped[-1] not in ".!?":
        clipped += "."
    return clipped


def _build_allowed_grounding_sets(
    *,
    batch: AssignmentBatch,
    design: Dict[str, Any],
    grounding: CourseGroundingPayload,
    passages: List[Dict[str, str]],
) -> Tuple[set[str], set[str], str]:
    verified_refs = list(design.get("references") or []) or list(grounding.verified_resources or [])
    allowed_urls = {str(r.get("url") or "").strip().lower() for r in verified_refs if r.get("url")}
    corpus_parts = [
        str(batch.title or ""),
        " ".join(grounding.topics_in_scope),
        " ".join(str(r.get("title") or "") + " " + str(r.get("authors") or "") for r in verified_refs),
        " ".join(str(p.get("text") or "") for p in passages),
        " ".join(
            str(v.get("value") if isinstance(v, dict) else v)
            for d in (design.get("dimensions") or [])
            for v in (d.get("values") or [])
        ),
    ]
    blob = " ".join(corpus_parts).lower()
    allowed_dois = {d.lower() for d in _DOI_RE.findall(blob)}
    return allowed_urls, allowed_dois, blob


def _extract_topic_details_for_student(
    tuple_json: Dict[str, Any],
    grounding: CourseGroundingPayload,
) -> List[str]:
    anchor = str(tuple_json.get("Anchor Topic") or "")
    pair = str(tuple_json.get("Topic Cross-Link Pair") or "")
    needles = [anchor.lower()] + [p.strip().lower() for p in re.split(r"\u2194|<->|↔", pair) if p.strip()]
    details: List[str] = []
    for mod in grounding.modules_in_scope:
        m_title = str(mod.get("title") or "")
        m_raw = str(mod.get("raw_topics") or "")
        blob = f"{m_title} {m_raw}".lower()
        if any(n and (n in blob or any(tok in blob for tok in _norm_text(n).split() if len(tok) >= 4)) for n in needles):
            details.append(f"Module {mod.get('module_number')}: {m_title} — {m_raw[:240]}")
    if not details and grounding.modules_in_scope:
        for mod in grounding.modules_in_scope[:2]:
            details.append(f"Module {mod.get('module_number')}: {mod.get('title')} — {str(mod.get('raw_topics') or '')[:180]}")
    return details[:3]


def _assemble_and_validate_student_slot(
    *,
    raw_slot: Dict[str, Any],
    student_identifier: str,
    tuple_json: Dict[str, str],
    common_part: Dict[str, Any],
    design: Dict[str, Any],
    source_ids: List[str],
    allowed_urls: set[str],
    allowed_dois: set[str],
    allowed_corpus_blob: str,
    other_student_ids: set[str],
    check_tuple_fidelity: bool = True,
) -> Dict[str, Any]:
    """
    Validate and assemble ONE student's complete `content` object (`common` + `personal`).
    Code unconditionally copies marks, requirement order, and rubric from `design` (discarding
    any LLM attempt to modify marks or rubric).
    """
    design_reqs = list(design.get("requirements") or [])
    if not isinstance(raw_slot, dict):
        raise ValueError("Student slot is not a JSON object.")

    scenario = re.sub(r"\s+", " ", str(raw_slot.get("scenario") or "")).strip()
    if not scenario or len(scenario.split()) < 10:
        raise ValueError("Personalised scenario is empty or too short.")
    scenario = _truncate_to_word_limit(scenario, max_words=90)

    raw_tasks = raw_slot.get("tasks")
    if not isinstance(raw_tasks, list) or len(raw_tasks) != len(design_reqs):
        raise ValueError(
            f"Expected {len(design_reqs)} tasks matching design requirements, got {len(raw_tasks) if isinstance(raw_tasks, list) else 0}."
        )

    assembled_tasks: List[Dict[str, Any]] = []
    # Map by normalized requirement_name when order shifts slightly, else fallback positional
    by_name: Dict[str, Dict[str, Any]] = {}
    for rt in raw_tasks:
        if isinstance(rt, dict) and rt.get("requirement_name"):
            by_name[_norm_text(str(rt["requirement_name"]))] = rt

    total_effort = 0.0
    for idx, req in enumerate(design_reqs):
        rname = str(req.get("name") or f"Requirement {idx + 1}")
        rmarks = int(req.get("marks") or 0)
        rco = list(req.get("co_mapping") or [])

        cand_task = by_name.get(_norm_text(rname)) or (raw_tasks[idx] if isinstance(raw_tasks[idx], dict) else {})
        task_text = re.sub(r"\s+", " ", str(cand_task.get("task_text") or "")).strip()
        if not task_text or len(task_text.split()) < 6:
            raise ValueError(f"Task '{rname}' has empty or incomplete task_text.")

        raw_sq = cand_task.get("sub_questions") or []
        if not isinstance(raw_sq, list):
            raw_sq = []
        _junk_keys = {"estimated_hours", "sub_questions", "task_text", "requirement_name"}
        sub_qs = [
            re.sub(r"\s+", " ", str(q)).strip()
            for q in raw_sq
            if str(q).strip() and str(q).strip().lower() not in _junk_keys and len(str(q).strip().split()) >= 3
        ][:3]
        if not sub_qs:
            raise ValueError(f"Task '{rname}' must include 1-3 concrete sub-questions.")

        try:
            est_hrs = round(float(cand_task.get("estimated_hours") or 1.5), 2)
        except Exception:
            est_hrs = 1.5
        if est_hrs < 0.25 or est_hrs > 40.0:
            est_hrs = max(0.5, min(12.0, est_hrs))
        total_effort += est_hrs

        # Notice: `marks`, `requirement_name`, and `co_mapping` ALWAYS come from `design` (never from LLM!)
        assembled_tasks.append(
            {
                "requirement_name": rname,
                "marks": rmarks,
                "co_mapping": rco,
                "task_text": task_text,
                "sub_questions": sub_qs,
                "estimated_hours": est_hrs,
            }
        )

    raw_indiv = raw_slot.get("individual_requirements") or []
    if not isinstance(raw_indiv, list):
        raw_indiv = []
    indiv_reqs = [re.sub(r"\s+", " ", str(b)).strip() for b in raw_indiv if str(b).strip()][:5]
    if not indiv_reqs:
        indiv_reqs = [
            f"Address every parameter in your assigned combination explicitly ({', '.join(f'{k}: {v}' for k, v in tuple_json.items())})."
        ]

    params_block = _build_structured_parameters_block(tuple_json, design)
    content_obj = {
        "common": dict(common_part),
        "personal": {
            "student_identifier": student_identifier,
            "assigned_tuple": dict(tuple_json),
            "personalised_parameters_title": "Your personalised parameters",
            "personalised_parameters": params_block,
            "scenario": scenario,
            "tasks": assembled_tasks,
            "individual_requirements": indiv_reqs,
            "total_estimated_hours": round(total_effort, 2),
            "grounding_source_ids": list(source_ids),
        },
    }

    # Per-item immediate grounding & fabrication scan (personal narrative only)
    personal_txt = _item_personal_text(content_obj)
    low_txt = personal_txt.lower()
    for bad in _FORBIDDEN_PHRASES:
        if bad in low_txt:
            raise ValueError(f"Content contains forbidden placeholder phrase '{bad}'.")
    fab_issues = scan_for_fabricated_references(
        personal_txt,
        allowed_urls=allowed_urls,
        allowed_dois=allowed_dois,
        allowed_corpus_blob=allowed_corpus_blob,
    )
    if fab_issues:
        raise ValueError(f"Fabricated reference check failed: {'; '.join(fab_issues)}")

    for oid in other_student_ids:
        if oid and oid != student_identifier and oid.lower() in low_txt:
            raise ValueError(f"Cross-student identifier leak: '{oid}'")

    if check_tuple_fidelity:
        # Strict narrative check: EXCLUDES structured block (`personalised_parameters`) & checklist!
        narr_txt = _narrative_fidelity_text(content_obj)
        norm_narr = _norm_text(narr_txt)
        low_narr = narr_txt.lower()
        missing_tuple_vals = [
            str(entry["value"])
            for entry in params_block
            if str(entry["value"]).strip() and not _value_matches_normalized(str(entry["value"]), norm_narr, low_narr)
        ]
        if missing_tuple_vals:
            raise ValueError(
                "Assigned parameter phrase(s) missing from scenario/tasks narrative — copy EVERY missing phrase verbatim in scenario or tasks: "
                + ", ".join(missing_tuple_vals[:6])
            )
        narr_digits_norm = re.sub(r",", "", low_narr)
        for entry in params_block:
            nums = entry.get("numbers") or []
            if nums:
                miss_n = [
                    str(ns) for ns in nums
                    if re.sub(r",", "", str(ns).strip())
                    and not re.search(rf"(?<![\d.]){re.escape(re.sub(r',', '', str(ns).strip()))}(?![\d.])", narr_digits_norm)
                ]
                if miss_n:
                    raise ValueError(
                        f"Assigned {entry.get('value')} numerical values missing verbatim from task narrative: {miss_n}"
                    )

    return content_obj


def _build_batch_content_prompt(
    *,
    batch_items: List[Dict[str, Any]],
    common_part: Dict[str, Any],
    design: Dict[str, Any],
    steering_hint: Optional[str] = None,
    repair_feedback: Optional[str] = None,
) -> str:
    reqs_spec = [
        {
            "requirement_name": r["name"],
            "marks": r["marks"],
            "description": r["description"],
        }
        for r in (design.get("requirements") or [])
    ]
    refs_list = common_part.get("verified_references") or []
    refs_str = (
        "\n".join(f"- {r.get('title')} ({r.get('url', 'textbook')})" for r in refs_list)
        if refs_list
        else "- NONE (describe data purely by characteristics & types; DO NOT invent any external URL, DOI, paper, or benchmark dataset name!)"
    )

    repair_block = (
        f"\nPREVIOUS ATTEMPT FAILED VALIDATION:\n{repair_feedback}\nFix every listed issue cleanly.\n"
        if repair_feedback
        else ""
    )
    steering_block = f"\nADDITIONAL STEERING INSTRUCTION:\n{steering_hint}\n" if steering_hint else ""

    return f"""You are writing bespoke personalised assignment tasks for {len(batch_items)} individual student(s) in:
Course: {common_part['course_code']} — {common_part['course_name']}
Assignment Type: {common_part['assignment_type']} | Total Marks: {common_part['total_marks']} | Duration: {common_part['duration']}
{repair_block}{steering_block}
REQUIREMENT STRUCTURE (KEEP EXACT COUNT & NAMES — DO NOT ALTER MARKS):
{json.dumps(reqs_spec, ensure_ascii=False, indent=2)}

VERIFIED REFERENCES (USE ONLY THESE; NEVER INVENT ANY URL, DOI, PAPER, OR NAMED PUBLIC DATASET):
{refs_str}

STUDENTS TO PERSONALISE ({len(batch_items)}):
{json.dumps(batch_items, ensure_ascii=False, indent=2)}

OUTPUT FORMAT: Return ONE valid JSON object with key "items" containing EXACTLY {len(batch_items)} objects, one for each exact "student_identifier" above:
{{
  "items": [
    {{
      "student_identifier": "EXACT student_identifier from input",
      "scenario": "Original <= 90 words realistic problem scenario weaving the student's required_verbatim_phrases cleanly.",
      "tasks": [
        {{
          "requirement_name": "EXACT requirement_name",
          "task_text": "Actionable personalised prompt applying assigned parameter phrases verbatim.",
          "sub_questions": ["Focused sub-question 1", "Focused sub-question 2"],
          "estimated_hours": 1.2
        }}
      ],
      "individual_requirements": ["<= 5 concrete bullet deliverables/rules applying this student's tuple"]
    }}
  ]
}}

STRICT RULES:
1. CRITICAL VERBATIM FIDELITY: Every item in `required_verbatim_phrases` MUST appear verbatim where it is applied inside `scenario` or `tasks[*].task_text` (NOT only in `individual_requirements`). Never omit or replace distinguishing words. If `assigned_numerical_parameter_sets` is provided for a student, include BOTH the exact `set_id` (for example `'Per Set 01'`) AND EVERY number in `required_exact_numbers` verbatim inside that numerical question's `task_text`.
2. COHERENCE OF USE (NO MECHANICAL TACK-ONS): NEVER paste mechanical trailing boilerplate like "reflecting the cross-link X <-> Y" or "supporting the cross-link X <-> Y" onto unrelated tasks. Apply each assigned value ONLY in tasks where it makes genuine technical sense, and carry the assigned cross-link, anchor example, and constraint in their dedicated requirement tasks with a concrete 1-line technical explanation! Every task and constraint MUST stay consistent and non-contradictory.
3. COMPLETE UNIFORM TASKS: Each student object MUST include ALL {len(reqs_spec)} tasks matching {[r['requirement_name'] for r in reqs_spec]} with EXACTLY 2 concrete sub_questions per task. Target a balanced ~240-310 total personal words per student.
4. GENUINE DIVERSITY: Vary domain framing, concrete system context, metric reasoning, and sentence openers across students so every scenario and task wording differs in substance (not just swapped numbers). Scenarios <= 90 words.
5. REALISTIC EFFORT HOURS: Set per-task `estimated_hours` proportionally to complexity and requirement scope so total effort fits within {common_part['duration']}.
6. NO FABRICATION OR PROXY DATASETS: NEVER name external public benchmark datasets (e.g., UCI Wine, Iris, Titanic, Boston Housing, CIFAR-10, ImageNet, MNIST, Kaggle URLs) or invent URLs/DOIs unless verbatim in VERIFIED REFERENCES; describe realistic synthetic or domain-native schemas (fields, record types, row/feature counts) that genuinely fit the student's assigned Application Domain.
"""


def _classify_exc_retry_bucket(exc: Exception) -> str:
    low = str(exc).lower()
    if "json_validate_failed" in low or "status_code=400" in low or "error code: 400" in low:
        return "groq_400_json_validate_failed"
    if "429" in low or "rate limit" in low:
        return "groq_429_rate_limit"
    if "json" in low or "expected" in low or "items" in low:
        return "malformed_json"
    if "missing from scenario/tasks" in low or "parameter" in low:
        return "fidelity_repair"
    return "schema_repair"


def _generate_chunk_via_llm(
    *,
    chunk_inputs: List[Dict[str, Any]],
    common_part: Dict[str, Any],
    design: Dict[str, Any],
    allowed_urls: set[str],
    allowed_dois: set[str],
    allowed_corpus_blob: str,
    other_student_ids: set[str],
    llm_call_fn: Optional[Callable[..., Any]],
    steering_hint: Optional[str] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Tuple[Dict[str, Any], str]], Dict[str, str], int, int, Dict[str, int], Dict[str, int]]:
    """
    Call LLM for up to 4 students cleanly:
    - Initial chunk call + at most 1 chunk JSON/array repair retry
    - Targeted single-student repair (max 2 tries) for any failed student -> `needs_attention` if usable
      content exists after 2 tries with a check omission, else `failed` if unusable.
    Returns `(assembled_ok, needs_attention_map, failed_map, llm_calls, retries, retry_breakdown, token_usage)`.
    """
    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    expected_ids = [c["student_identifier"] for c in chunk_inputs]
    by_input = {c["student_identifier"]: c for c in chunk_inputs}

    assembled: Dict[str, Dict[str, Any]] = {}
    needs_attention: Dict[str, Tuple[Dict[str, Any], str]] = {}
    failed: Dict[str, str] = {}
    llm_calls = 0
    retries = 0
    retry_breakdown: Dict[str, int] = {
        "groq_400_json_validate_failed": 0,
        "groq_429_rate_limit": 0,
        "malformed_json": 0,
        "fidelity_repair": 0,
        "schema_repair": 0,
    }
    tok_totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    last_batch_err: Optional[str] = None
    parsed_slots_by_id: Optional[Dict[str, Dict[str, Any]]] = None

    for attempt in range(2):
        prompt = _build_batch_content_prompt(
            batch_items=chunk_inputs,
            common_part=common_part,
            design=design,
            steering_hint=steering_hint,
            repair_feedback=last_batch_err,
        )
        llm_calls += 1
        if attempt > 0:
            retries += 1
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output strictly valid JSON matching the requested schema."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.4 if attempt == 0 else 0.15,
                max_completion_tokens=max(2400, min(8000, 1050 * len(chunk_inputs))),
            )
            _u = _extract_usage_tokens(resp)
            tok_totals["prompt_tokens"] += _u["prompt_tokens"]
            tok_totals["completion_tokens"] += _u["completion_tokens"]
            tok_totals["total_tokens"] += _u["total_tokens"]
            raw_str = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
            parsed = _parse_json_object(raw_str) if isinstance(raw_str, str) else raw_str
            items_arr = parsed.get("items") if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else None)
            if not isinstance(items_arr, list):
                raise ValueError("Response did not contain an 'items' JSON array.")
            if len(items_arr) != len(expected_ids):
                raise ValueError(f"Expected {len(expected_ids)} items, got {len(items_arr)}.")

            seen_ids: set[str] = set()
            slot_map: Dict[str, Dict[str, Any]] = {}
            for slot in items_arr:
                if not isinstance(slot, dict):
                    raise ValueError("Item entry is not a JSON object.")
                sid = str(slot.get("student_identifier") or "").strip()
                if sid not in by_input:
                    raise ValueError(f"Unexpected or missing student_identifier '{sid}'.")
                if sid in seen_ids:
                    raise ValueError(f"Duplicate student_identifier '{sid}' in batch response.")
                seen_ids.add(sid)
                slot_map[sid] = slot

            if set(expected_ids) != seen_ids:
                raise ValueError(f"Missing student_identifier(s): {set(expected_ids) - seen_ids}")

            parsed_slots_by_id = slot_map
            break
        except Exception as exc:
            last_batch_err = _sanitize_error_message(exc)
            bkt = _classify_exc_retry_bucket(exc)
            if attempt == 0:
                retry_breakdown[bkt] = retry_breakdown.get(bkt, 0) + 1
                continue

    if parsed_slots_by_id is not None:
        for sid, raw_slot in parsed_slots_by_id.items():
            inp = by_input[sid]
            try:
                content_obj = _assemble_and_validate_student_slot(
                    raw_slot=raw_slot,
                    student_identifier=sid,
                    tuple_json=inp["assigned_tuple"],
                    common_part=common_part,
                    design=design,
                    source_ids=inp.get("source_ids") or [
                        str(p.get("source_id"))
                        for p in (inp.get("reference_passages") or [])
                        if isinstance(p, dict) and p.get("source_id")
                    ],
                    allowed_urls=allowed_urls,
                    allowed_dois=allowed_dois,
                    allowed_corpus_blob=allowed_corpus_blob,
                    other_student_ids=other_student_ids,
                    check_tuple_fidelity=True,
                )
                assembled[sid] = content_obj
            except Exception as exc:
                failed[sid] = str(exc)
                bkt = _classify_exc_retry_bucket(exc)
                retry_breakdown[bkt] = retry_breakdown.get(bkt, 0) + 1
    else:
        for sid in expected_ids:
            failed[sid] = last_batch_err or "Batch LLM generation failed."

    # Single-student targeted repair (max 2 tries) ONLY for failed items in chunk
    if failed:
        for sid in list(failed.keys()):
            inp = by_input[sid]
            last_slot_obj: Optional[Dict[str, Any]] = None
            last_err = failed[sid]

            for r_try in range(1, 3):
                # When already called as batch=1 and initial batch try failed twice with schema/fidelity, do at most 2 targeted tries total
                prompt_one = _build_batch_content_prompt(
                    batch_items=[inp],
                    common_part=common_part,
                    design=design,
                    steering_hint=steering_hint,
                    repair_feedback=f"Targeted single-student repair attempt {r_try}/2. Fix this exact issue: {last_err}",
                )
                llm_calls += 1
                retries += 1
                try:
                    resp = call_fn(
                        model=model_name,
                        messages=[
                            {"role": "system", "content": "Output strictly valid JSON for this single student."},
                            {"role": "user", "content": prompt_one},
                        ],
                        json_mode=True,
                        temperature=0.2 if r_try == 1 else 0.1,
                        max_completion_tokens=2400,
                    )
                    _u1 = _extract_usage_tokens(resp)
                    tok_totals["prompt_tokens"] += _u1["prompt_tokens"]
                    tok_totals["completion_tokens"] += _u1["completion_tokens"]
                    tok_totals["total_tokens"] += _u1["total_tokens"]
                    raw_str = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
                    parsed = _parse_json_object(raw_str) if isinstance(raw_str, str) else raw_str
                    items_arr = parsed.get("items") if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
                    if not isinstance(items_arr, list) or len(items_arr) != 1 or not isinstance(items_arr[0], dict):
                        raise ValueError("Single-student repair did not return exactly 1 valid item.")
                    slot = dict(items_arr[0])
                    slot.setdefault("student_identifier", sid)

                    # First validate schema/grounding cleanly to know if usable content exists
                    usable_obj = _assemble_and_validate_student_slot(
                        raw_slot=slot,
                        student_identifier=sid,
                        tuple_json=inp["assigned_tuple"],
                        common_part=common_part,
                        design=design,
                        source_ids=inp.get("source_ids") or [
                            str(p.get("source_id"))
                            for p in (inp.get("reference_passages") or [])
                            if isinstance(p, dict) and p.get("source_id")
                        ],
                        allowed_urls=allowed_urls,
                        allowed_dois=allowed_dois,
                        allowed_corpus_blob=allowed_corpus_blob,
                        other_student_ids=other_student_ids,
                        check_tuple_fidelity=False,
                    )
                    last_slot_obj = usable_obj

                    # Now enforce narrative fidelity strictly (unless steering/other check is fine)
                    content_obj = _assemble_and_validate_student_slot(
                        raw_slot=slot,
                        student_identifier=sid,
                        tuple_json=inp["assigned_tuple"],
                        common_part=common_part,
                        design=design,
                        source_ids=inp.get("source_ids") or [
                            str(p.get("source_id"))
                            for p in (inp.get("reference_passages") or [])
                            if isinstance(p, dict) and p.get("source_id")
                        ],
                        allowed_urls=allowed_urls,
                        allowed_dois=allowed_dois,
                        allowed_corpus_blob=allowed_corpus_blob,
                        other_student_ids=other_student_ids,
                        check_tuple_fidelity=True,
                    )
                    assembled[sid] = content_obj
                    last_slot_obj = None
                    del failed[sid]
                    break
                except Exception as exc:
                    last_err = _sanitize_error_message(exc)
                    bkt = _classify_exc_retry_bucket(exc)
                    if r_try < 2:
                        retry_breakdown[bkt] = retry_breakdown.get(bkt, 0) + 1

            # After 2 targeted retries: if usable content exists cleanly, mark `needs_attention` (never silently `ready`!)
            if sid in failed:
                if last_slot_obj is not None:
                    needs_attention[sid] = (last_slot_obj, last_err)
                    del failed[sid]
                else:
                    failed[sid] = last_err

    return assembled, needs_attention, failed, llm_calls, retries, retry_breakdown, tok_totals


def _persist_item_content_with_history(
    db: Session,
    item: AssignmentItem,
    *,
    content_obj: Dict[str, Any],
    content_hash: str,
    design_snapshot: Dict[str, Any],
    action_name: str,
    status_value: str = "ready",
    error_message: Optional[str] = None,
    force_new_version: bool = False,
    overwrite_current: bool = False,
    preloaded_versions: Optional[List[AssignmentItemVersion]] = None,
) -> int:
    """
    Phase 3 Content History Rule:
    - Fills the current version's `content` column cleanly if it has no content yet.
    - During internal pre-presentation remediation (`overwrite_current=True` and `not force_new_version`),
      updates the active version cleanly without minting spurious v2/v3 rows before faculty preview.
    - Any explicit user-triggered regeneration appends a brand-new AssignmentItemVersion (v+1).
    """
    cur_ver_num = int(item.current_version or 1)
    if preloaded_versions is not None:
        ver_rows = sorted(preloaded_versions, key=lambda v: int(v.version))
    else:
        ver_rows = (
            db.query(AssignmentItemVersion)
            .filter(AssignmentItemVersion.item_id == item.id)
            .order_by(AssignmentItemVersion.version.asc())
            .all()
        )
    cur_row = next((v for v in ver_rows if v.version == cur_ver_num), None)

    if cur_row is not None and (cur_row.content is None or (overwrite_current and not force_new_version)):
        cur_row.content = content_obj
        cur_row.content_hash = content_hash
        cur_row.scenario_text = content_obj["personal"]["scenario"]
        if cur_row.design_snapshot is None:
            cur_row.design_snapshot = design_snapshot
        used_ver = cur_row.version
    else:
        next_ver = (max([int(v.version) for v in ver_rows] + [cur_ver_num])) + 1
        new_ver = AssignmentItemVersion(
            item_id=item.id,
            version=next_ver,
            tuple_json=item.tuple_json,
            tuple_hash=item.tuple_hash,
            difficulty_tier=item.difficulty_tier,
            scenario_text=content_obj["personal"]["scenario"],
            content=content_obj,
            content_hash=content_hash,
            design_snapshot=design_snapshot,
            created_by_action=action_name,
        )
        db.add(new_ver)
        if preloaded_versions is not None:
            preloaded_versions.append(new_ver)
        item.current_version = next_ver
        used_ver = next_ver

    item.content_json = content_obj
    item.content_hash = content_hash
    item.scenario_text = content_obj["personal"]["scenario"]
    item.status = status_value
    item.error = error_message
    return used_ver


def _build_prompt_dict_for_item(
    it: AssignmentItem,
    grounding: CourseGroundingPayload,
    design: Dict[str, Any],
    passages: List[Dict[str, str]],
) -> Tuple[Dict[str, Any], List[str]]:
    tuple_vals = dict(it.tuple_json or {})
    anchor = str(tuple_vals.get("Anchor Topic") or "")
    pair = str(tuple_vals.get("Topic Cross-Link Pair") or "")
    rel_passages = select_relevant_passages(passages, anchor_topic=anchor, pair_topic=pair, limit=2)
    params_block = _build_structured_parameters_block(tuple_vals, design)
    req_phrases = [entry["value"] for entry in params_block if entry.get("value")]
    num_params = [
        {
            "set_id": e["value"],
            "question_number": e.get("question_number"),
            "exact_values": e.get("values_summary"),
            "required_exact_numbers": e.get("numbers"),
        }
        for e in params_block
        if e.get("numbers")
    ]
    prompt_dict: Dict[str, Any] = {
        "student_identifier": it.student_identifier,
        "assigned_tuple": tuple_vals,
        "required_verbatim_phrases": req_phrases,
        "syllabus_topic_context": _extract_topic_details_for_student(tuple_vals, grounding),
        "reference_passages": [
            {"source_id": p["source_id"], "excerpt": p["text"]} for p in rel_passages
        ],
    }
    if num_params:
        prompt_dict["assigned_numerical_parameter_sets"] = num_params
    return prompt_dict, [p["source_id"] for p in rel_passages]


def run_batch_content_generation(
    db: Session,
    batch: AssignmentBatch,
    *,
    target_item_ids: Optional[set[str]] = None,
    force_regenerate: bool = False,
    steering_hints_by_id: Optional[Dict[str, str]] = None,
    batch_size: int = DEFAULT_CONTENT_BATCH_SIZE,
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY,
    llm_call_fn: Optional[Callable[..., Any]] = None,
    llm_judge_fn: Optional[Callable[..., Any]] = None,
    run_coherence_check: bool = True,
    progress_cb: Optional[Callable[[Dict[str, int], str], None]] = None,
) -> AssignmentBatch:
    """
    Generate, cache, validate, remediate, and persist Phase 3 per-student content for `batch`.
    """
    if not isinstance(batch.design_json, dict) or not batch.design_json.get("requirements"):
        raise ValueError("Design Step must be completed before writing assignments.")

    course = db.get(Course, batch.course_id)
    if not course:
        raise ValueError("Course not found for batch.")

    design = dict(batch.design_json)
    design_ver = int(batch.design_version or 1)
    grounding = extract_course_grounding(db, course, module_scope=batch.module_scope)
    passages = extract_reference_passages_for_course(db, course.id)
    common_part = build_common_assignment_part(batch=batch, grounding=grounding, design=design)
    allowed_urls, allowed_dois, allowed_corpus_blob = _build_allowed_grounding_sets(
        batch=batch, design=design, grounding=grounding, passages=passages
    )

    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id)
        .order_by(AssignmentItem.global_index.asc())
        .all()
    )
    if not items or any(not it.tuple_json for it in items):
        raise ValueError("All students must have allocated tuples before writing assignment content.")

    all_sids = {str(it.student_identifier) for it in items}
    versions_by_item: Dict[Any, List[AssignmentItemVersion]] = {it.id: [] for it in items}
    all_batch_versions = (
        db.query(AssignmentItemVersion)
        .join(AssignmentItem, AssignmentItem.id == AssignmentItemVersion.item_id)
        .filter(AssignmentItem.batch_id == batch.id)
        .all()
    )
    for vr in all_batch_versions:
        versions_by_item.setdefault(vr.item_id, []).append(vr)

    # Pre-check coherence on initial full run & regenerate incoherent tuples (up to 3 tries) before writing
    incoherent_map: Dict[str, str] = {}
    coherence_regen_count = 0
    if run_coherence_check and target_item_ids is None:
        tuple_payload = [
            {"student_identifier": it.student_identifier, "tuple": it.tuple_json}
            for it in items
        ]
        incoherent_map = evaluate_tuples_coherence(
            course_name=grounding.course_name,
            tuple_entries=tuple_payload,
            llm_call_fn=llm_judge_fn or llm_call_fn,
        )
        for sid in list(incoherent_map.keys()):
            target_it = next((x for x in items if x.student_identifier == sid), None)
            if not target_it:
                continue
            fixed = False
            orig_tuple = dict(target_it.tuple_json or {})
            orig_hash = target_it.tuple_hash
            orig_tier = target_it.difficulty_tier
            for _ in range(MAX_COHERENCE_REGEN_TRIES):
                coherence_regen_count += 1
                try:
                    batch, updated_it = regenerate_single_student(db, batch, target_it.id, llm_call_fn=llm_call_fn)
                    uniq_check = next(
                        (c for c in ((batch.validation_report or {}).get("checks") or []) if c.get("name") == "uniqueness"),
                        None,
                    )
                    if uniq_check and uniq_check.get("status") != "pass":
                        updated_it.tuple_json = orig_tuple
                        updated_it.tuple_hash = orig_hash
                        updated_it.difficulty_tier = orig_tier
                        batch.status = "allocation_ready"
                        batch.error = None
                        db.commit()
                        break
                    recheck = evaluate_tuples_coherence(
                        course_name=grounding.course_name,
                        tuple_entries=[{"student_identifier": updated_it.student_identifier, "tuple": updated_it.tuple_json}],
                        llm_call_fn=llm_judge_fn or llm_call_fn,
                    )
                    if updated_it.student_identifier not in recheck:
                        if batch.status == "allocation_failed":
                            batch.status = "allocation_ready"
                            batch.error = None
                            db.commit()
                        fixed = True
                        break
                except Exception:
                    break
            if fixed:
                incoherent_map.pop(sid, None)
            elif target_it.tuple_hash != orig_hash:
                target_it.tuple_json = orig_tuple
                target_it.tuple_hash = orig_hash
                target_it.difficulty_tier = orig_tier
                batch.status = "allocation_ready"
                batch.error = None
                db.commit()
        items = (
            db.query(AssignmentItem)
            .filter(AssignmentItem.batch_id == batch.id)
            .order_by(AssignmentItem.global_index.asc())
            .all()
        )

    # Identify cached vs pending items cleanly (hash(tuple + design_version))
    existing_cache: Dict[str, Tuple[Dict[str, Any], str]] = {}
    if not force_regenerate:
        cached_rows = (
            db.query(AssignmentItemVersion)
            .filter(
                AssignmentItemVersion.content.isnot(None),
                AssignmentItemVersion.content_hash.isnot(None),
            )
            .limit(2000)
            .all()
        )
        for vr in cached_rows:
            if isinstance(vr.content, dict) and vr.content_hash:
                existing_cache[str(vr.content_hash)] = (vr.content, str(vr.content_hash))

    t_gen_start = time.perf_counter()
    retry_breakdown: Dict[str, int] = {
        "groq_400_json_validate_failed": 0,
        "groq_429_rate_limit": 0,
        "malformed_json": 0,
        "fidelity_repair": 0,
        "schema_repair": 0,
        "coherence_regeneration": coherence_regen_count,
        "remediation": 0,
    }
    counters: Dict[str, Any] = {
        "total": len(items),
        "queued": 0,
        "generating": 0,
        "ready": 0,
        "needs_attention": 0,
        "failed": 0,
        "llm_calls": 0,
        "retries": coherence_regen_count,
        "cache_hits": 0,
        "elapsed_seconds": 0.0,
        "sec_per_student": 0.0,
        "eta_seconds": None,
        "retry_breakdown": dict(retry_breakdown),
        "remediation_rounds": [],
    }
    content_tokens = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    pending_inputs: List[Dict[str, Any]] = []
    for it in items:
        c_key = compute_content_cache_key(it.tuple_json, design_ver, design_snapshot=design)
        is_target = target_item_ids is None or str(it.id) in target_item_ids

        if not is_target:
            if it.status in ("ready", "content_ready") and it.content_json:
                counters["ready"] += 1
                counters["cache_hits"] += 1
            elif it.status == "needs_attention" and it.content_json:
                counters["needs_attention"] += 1
            elif it.status in ("failed", "content_failed"):
                counters["failed"] += 1
            continue

        # Idempotent resume check ONLY for clean ready items with matching Phase 3b cache key
        if not force_regenerate and it.status in ("ready", "content_ready") and it.content_hash == c_key and it.content_json:
            counters["ready"] += 1
            counters["cache_hits"] += 1
            continue

        if not force_regenerate and c_key in existing_cache and steering_hints_by_id is None:
            cached_obj, _ = existing_cache[c_key]
            patched = json.loads(json.dumps(cached_obj))
            if isinstance(patched, dict) and isinstance(patched.get("personal"), dict):
                patched["personal"]["student_identifier"] = it.student_identifier
                patched["personal"]["assigned_tuple"] = dict(it.tuple_json or {})
                patched["personal"]["personalised_parameters"] = _build_structured_parameters_block(
                    it.tuple_json or {}, design
                )
                _persist_item_content_with_history(
                    db,
                    it,
                    content_obj=patched,
                    content_hash=c_key,
                    design_snapshot=design,
                    action_name="content_cache_resume",
                    status_value="ready",
                    force_new_version=False,
                    preloaded_versions=versions_by_item.get(it.id),
                )
                counters["ready"] += 1
                counters["cache_hits"] += 1
                continue

        prompt_dict, src_ids = _build_prompt_dict_for_item(it, grounding, design, passages)
        pending_inputs.append(
            {
                "item": it,
                "cache_key": c_key,
                "prompt_dict": prompt_dict,
                "source_ids": src_ids,
            }
        )

    def _update_throughput_eta(done_pending: int, total_pending: int) -> None:
        elapsed = round(time.perf_counter() - t_gen_start, 2)
        counters["elapsed_seconds"] = elapsed
        if done_pending > 0:
            sec_per = elapsed / done_pending
            counters["sec_per_student"] = round(sec_per, 3)
            remaining = max(0, total_pending - done_pending)
            counters["eta_seconds"] = round(remaining * sec_per, 1) if remaining > 0 else 0.0
        else:
            counters["sec_per_student"] = 0.0
            counters["eta_seconds"] = None
        counters["retry_breakdown"] = dict(retry_breakdown)

    counters["queued"] = len(pending_inputs)
    batch.content_progress = dict(counters)
    db.commit()
    if progress_cb:
        progress_cb(dict(counters), f"Writing assignments ({counters['ready']}/{counters['total']})...")

    item_by_sid = {p["item"].student_identifier: p for p in pending_inputs}
    total_pending_n = len(pending_inputs)
    done_pending_n = 0

    eff_batch_size = max(1, int(batch_size))
    chunks: List[List[Dict[str, Any]]] = [
        pending_inputs[i : i + eff_batch_size]
        for i in range(0, len(pending_inputs), eff_batch_size)
    ]

    def _run_one_chunk(chunk: List[Dict[str, Any]]):
        hint_strs = [
            steering_hints_by_id[str(c["item"].id)]
            for c in chunk
            if steering_hints_by_id and str(c["item"].id) in steering_hints_by_id
        ]
        combined_hint = " | ".join(hint_strs) if hint_strs else None
        return _generate_chunk_via_llm(
            chunk_inputs=[c["prompt_dict"] for c in chunk],
            common_part=common_part,
            design=design,
            allowed_urls=allowed_urls,
            allowed_dois=allowed_dois,
            allowed_corpus_blob=allowed_corpus_blob,
            other_student_ids=all_sids,
            llm_call_fn=llm_call_fn,
            steering_hint=combined_hint,
        )

    if chunks:
        counters["generating"] = min(len(pending_inputs), eff_batch_size * max(1, max_concurrency))
        batch.content_progress = dict(counters)
        db.commit()

        workers = 1 if len(chunks) == 1 else max(1, min(int(max_concurrency), len(chunks)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(_run_one_chunk, ch): ch for ch in chunks}
            for fut in as_completed(futs):
                ch = futs[fut]
                ch_size = len(ch)
                counters["queued"] = max(0, counters["queued"] - ch_size)
                done_pending_n += ch_size
                try:
                    assembled_map, needs_att_map, failed_map, calls_n, retries_n, rb, c_tok = fut.result()
                except Exception as exc:
                    assembled_map, needs_att_map = {}, {}
                    failed_map = {c["item"].student_identifier: _sanitize_error_message(exc) for c in ch}
                    calls_n, retries_n, rb, c_tok = 1, 0, {}, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

                counters["llm_calls"] += calls_n
                counters["retries"] += retries_n
                for tk_k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    content_tokens[tk_k] += int((c_tok or {}).get(tk_k) or 0)
                for bk, bv in (rb or {}).items():
                    retry_breakdown[bk] = retry_breakdown.get(bk, 0) + int(bv)

                for sid, content_obj in assembled_map.items():
                    meta = item_by_sid[sid]
                    it_obj = meta["item"]
                    _persist_item_content_with_history(
                        db,
                        it_obj,
                        content_obj=content_obj,
                        content_hash=meta["cache_key"],
                        design_snapshot=design,
                        action_name="content_regenerated" if force_regenerate else "content_generated",
                        status_value="ready",
                        error_message=None,
                        force_new_version=force_regenerate,
                        preloaded_versions=versions_by_item.get(it_obj.id),
                    )
                    counters["ready"] += 1

                for sid, (content_obj, att_reason) in needs_att_map.items():
                    meta = item_by_sid[sid]
                    it_obj = meta["item"]
                    _persist_item_content_with_history(
                        db,
                        it_obj,
                        content_obj=content_obj,
                        content_hash=meta["cache_key"],
                        design_snapshot=design,
                        action_name="content_needs_attention",
                        status_value="needs_attention",
                        error_message=att_reason,
                        force_new_version=force_regenerate,
                        preloaded_versions=versions_by_item.get(it_obj.id),
                    )
                    counters["needs_attention"] += 1

                for sid, err_msg in failed_map.items():
                    it_obj = item_by_sid[sid]["item"]
                    it_obj.status = "failed"
                    it_obj.error = err_msg
                    counters["failed"] += 1

                counters["generating"] = max(0, min(counters["queued"], eff_batch_size * workers))
                _update_throughput_eta(done_pending_n, total_pending_n)
                batch.content_progress = dict(counters)
                db.commit()
                if progress_cb:
                    eta_str = f" (~{int(counters['eta_seconds'])}s left)" if counters["eta_seconds"] else ""
                    progress_cb(
                        dict(counters),
                        f"Writing assignments ({counters['ready']}/{counters['total']} ready"
                        + (f", {counters['needs_attention']} needs_attention" if counters["needs_attention"] else "")
                        + (f", {counters['failed']} failed" if counters["failed"] else "")
                        + f"){eta_str}...",
                    )

    # Full validation + batched remediation (`needs_attention` fidelity/structure/words + duplicates > 0.50)
    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id)
        .order_by(AssignmentItem.global_index.asc())
        .all()
    )
    report = validate_batch_content(
        batch=batch,
        items=items,
        grounding_topics=grounding.topics_in_scope,
        verified_references=common_part["verified_references"],
        passages=passages,
        incoherent_map=incoherent_map,
        llm_judge_fn=llm_judge_fn or llm_call_fn,
        run_llm_judge=(target_item_ids is None or len(items) <= 200),
        coherence_judge_fn=llm_judge_fn,
        run_coherence_judge=(
            run_coherence_check
            and llm_call_fn is None
            and request_groq_completion is _ORIG_REQUEST_GROQ_COMPLETION
            and len(items) <= 200
        ),
    )

    remediation_rounds_log: List[Dict[str, Any]] = []
    if ((target_item_ids is None) or (len(target_item_ids) >= 3)) and not report["overall_ready"] and (counters["ready"] + counters["needs_attention"]) > 0:
        for rem_round in range(1, 4):
            if report["overall_ready"]:
                break
            pre_sum = report.get("summary") or {}
            to_fix: Dict[str, str] = {}
            chk_by_name = {c["name"]: c for c in report["checks"]}
            item_outcomes_init = report.get("item_outcomes") or {}

            wl_chk = chk_by_name.get("workload_equivalence") or {}
            modal_shape = (wl_chk.get("numbers") or {}).get("modal_subq_shape") or [2]
            wc_info = (wl_chk.get("numbers") or {}).get("word_counts") or {}
            wc_med = float(wc_info.get("median") or 280)
            wc_lo = float(wc_info.get("low") or int(0.70 * wc_med))
            wc_hi = float(wc_info.get("high") or int(1.30 * wc_med))
            target_lo = int(wc_lo + max(10, 0.05 * wc_med))
            target_hi = int(wc_hi - max(10, 0.05 * wc_med))

            # Collect failing fidelity values per student for razor-sharp repair instructions
            fid_chk = chk_by_name.get("tuple_fidelity") or {}
            missing_by_sid = {
                fi["student_identifier"]: fi.get("missing_values") or []
                for fi in (fid_chk.get("numbers") or {}).get("failed_items") or []
                if isinstance(fi, dict) and fi.get("student_identifier")
            }

            for it_m in items:
                sid_m = it_m.student_identifier
                ost, oreason = item_outcomes_init.get(sid_m, ("ready", None))
                if ost == "needs_attention" and oreason:
                    cur_wc = len(_item_personal_text(it_m.content_json).split()) if it_m.content_json else 0
                    hints_parts = [f"Round {rem_round}/3 repair ({oreason})."]
                    miss_vals = missing_by_sid.get(sid_m)
                    if miss_vals:
                        hints_parts.append(
                            f"MISSING VERBATIM PHRASES: {miss_vals}. Copy EVERY ONE of those exact character strings verbatim inside scenario and tasks!"
                        )
                    else:
                        hints_parts.append("Copy EVERY required_verbatim_phrases verbatim inside scenario/tasks.")
                    if cur_wc > wc_hi:
                        hints_parts.append(
                            f"STRICT LENGTH CUT: Previous draft was {cur_wc} words (exceeds batch max {int(wc_hi)}w; cohort median {int(wc_med)}w). "
                            f"Shorten scenario & task text concisely by ~{int(cur_wc - wc_med)} words so total personal words fall strictly within [{target_lo}, {target_hi}] (~{int(wc_med)} words)."
                        )
                    elif cur_wc < wc_lo:
                        hints_parts.append(
                            f"STRICT LENGTH EXPAND: Previous draft was {cur_wc} words (below batch min {int(wc_lo)}w; cohort median {int(wc_med)}w). "
                            f"Expand analytical specifics by ~{int(wc_med - cur_wc)} words so total personal words fall strictly within [{target_lo}, {target_hi}] (~{int(wc_med)} words)."
                        )
                    else:
                        hints_parts.append(f"Keep personal word count between [{target_lo}, {target_hi}] words (~{int(wc_med)}w).")
                    hints_parts.append(f"Use EXACTLY sub_questions counts={modal_shape}.")
                    to_fix[str(it_m.id)] = " ".join(hints_parts)

            # Near-duplicate pairs (> 0.50 personal Jaccard): rewrite second item distinctly
            uniq_chk = chk_by_name.get("content_uniqueness") or {}
            for viol in (uniq_chk.get("numbers") or {}).get("violations") or []:
                pair = viol.get("pair") or []
                if len(pair) == 2:
                    it_m = next((x for x in items if x.student_identifier == pair[1]), None)
                    if it_m and str(it_m.id) not in to_fix:
                        to_fix[str(it_m.id)] = (
                            f"Round {rem_round}/3 deduplication: High phrasing overlap ({viol.get('similarity')}) detected. "
                            f"Rewrite scenario and ALL task descriptions with a different institutional setting and fresh phrasing, keeping ~{int(wc_med)} words."
                        )

            if not to_fix or len(to_fix) > max(20, int(0.80 * len(items))):
                break

            fix_inputs: List[Dict[str, Any]] = []
            for fix_id_str, fix_hint in to_fix.items():
                it_m = next((x for x in items if str(x.id) == fix_id_str), None)
                if not it_m:
                    continue
                p_dict, src_ids = _build_prompt_dict_for_item(it_m, grounding, design, passages)
                fix_inputs.append({"item": it_m, "hint": fix_hint, "prompt_dict": p_dict, "source_ids": src_ids})

            if not fix_inputs:
                break

            fix_chunks = [fix_inputs[i : i + eff_batch_size] for i in range(0, len(fix_inputs), eff_batch_size)]
            for fch in fix_chunks:
                retry_breakdown["remediation"] += len(fch)
                hints_joined = " | ".join(f"{x['item'].student_identifier}: {x['hint']}" for x in fch)
                a_map, na_map, f_map, c_n, r_n, rb, c_tok = _generate_chunk_via_llm(
                    chunk_inputs=[x["prompt_dict"] for x in fch],
                    common_part=common_part,
                    design=design,
                    allowed_urls=allowed_urls,
                    allowed_dois=allowed_dois,
                    allowed_corpus_blob=allowed_corpus_blob,
                    other_student_ids=all_sids,
                    llm_call_fn=llm_call_fn,
                    steering_hint=hints_joined,
                )
                counters["llm_calls"] += c_n
                counters["retries"] += r_n + len(fch)
                for tk_k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    content_tokens[tk_k] += int((c_tok or {}).get(tk_k) or 0)
                for bk, bv in (rb or {}).items():
                    retry_breakdown[bk] = retry_breakdown.get(bk, 0) + int(bv)

                for x in fch:
                    it_m = x["item"]
                    sid_m = it_m.student_identifier
                    c_h = compute_content_cache_key(it_m.tuple_json, design_ver, design_snapshot=design)
                    if sid_m in a_map:
                        _persist_item_content_with_history(
                            db,
                            it_m,
                            content_obj=a_map[sid_m],
                            content_hash=c_h,
                            design_snapshot=design,
                            action_name="content_remediation",
                            status_value="ready",
                            error_message=None,
                            force_new_version=force_regenerate,
                            overwrite_current=not force_regenerate,
                            preloaded_versions=versions_by_item.get(it_m.id),
                        )
                    elif sid_m in na_map:
                        _persist_item_content_with_history(
                            db,
                            it_m,
                            content_obj=na_map[sid_m][0],
                            content_hash=c_h,
                            design_snapshot=design,
                            action_name="content_remediation",
                            status_value="needs_attention",
                            error_message=na_map[sid_m][1],
                            force_new_version=force_regenerate,
                            overwrite_current=not force_regenerate,
                            preloaded_versions=versions_by_item.get(it_m.id),
                        )
                    elif sid_m in f_map:
                        it_m.status = "failed"
                        it_m.error = f_map[sid_m]
            db.commit()
            items = (
                db.query(AssignmentItem)
                .filter(AssignmentItem.batch_id == batch.id)
                .order_by(AssignmentItem.global_index.asc())
                .all()
            )
            report = validate_batch_content(
                batch=batch,
                items=items,
                grounding_topics=grounding.topics_in_scope,
                verified_references=common_part["verified_references"],
                passages=passages,
                incoherent_map=incoherent_map,
                llm_judge_fn=llm_judge_fn or llm_call_fn,
                run_llm_judge=(len(items) <= 200),
                coherence_judge_fn=llm_judge_fn,
                run_coherence_judge=(
                    run_coherence_check
                    and llm_call_fn is None
                    and request_groq_completion is _ORIG_REQUEST_GROQ_COMPLETION
                    and len(items) <= 200
                ),
            )
            post_sum = report.get("summary") or {}
            remediation_rounds_log.append(
                {
                    "round": rem_round,
                    "targeted_count": len(fix_inputs),
                    "targeted_sids": [x["item"].student_identifier for x in fix_inputs],
                    "before_ready": int(pre_sum.get("ready", 0)),
                    "before_needs_attention": int(pre_sum.get("needs_attention", 0)),
                    "after_ready": int(post_sum.get("ready", 0)),
                    "after_needs_attention": int(post_sum.get("needs_attention", 0)),
                    "after_failed": int(post_sum.get("failed", 0)),
                    "overall_ready": bool(report.get("overall_ready")),
                }
            )
            if progress_cb:
                progress_cb(
                    {
                        **counters,
                        "ready": int(post_sum.get("ready", 0)),
                        "needs_attention": int(post_sum.get("needs_attention", 0)),
                        "failed": int(post_sum.get("failed", 0)),
                        "remediation_rounds": list(remediation_rounds_log),
                    },
                    f"Auto-remediation round {rem_round}/3: {post_sum.get('ready', 0)}/{len(items)} ready, {post_sum.get('needs_attention', 0)} needs_attention...",
                )

    # Stamp FINAL item statuses (`ready` / `needs_attention` / `failed`) deterministically from `report["item_outcomes"]`
    # so progress counters, bank rows, API responses, and validation report use IDENTICAL numbers.
    final_outcomes = report.pop("item_outcomes", {}) or {}
    for it_f in items:
        ost, oerr = final_outcomes.get(it_f.student_identifier, (it_f.status, it_f.error))
        if ost in ("ready", "needs_attention", "failed"):
            it_f.status = ost
            it_f.error = oerr

    rep_summary = report.get("summary") or {}
    final_ready = int(rep_summary.get("ready", 0))
    final_att = int(rep_summary.get("needs_attention", 0))
    final_failed = int(rep_summary.get("failed", 0))

    elapsed_total = round(time.perf_counter() - t_gen_start, 2)
    design_tok = dict((design.get("token_usage") or {}) if isinstance(design, dict) else {})
    d_total_tok = int(design_tok.get("total_tokens") or 0)
    c_total_tok = int(content_tokens.get("total_tokens") or 0)
    n_students = max(1, len(items))
    tok_per_stu = round(c_total_tok / n_students, 1) if c_total_tok else 0.0
    rpm_cfg = int(getattr(settings, "GROQ_REQUESTS_PER_MINUTE", 20) or 20)
    tpm_cfg = int(getattr(settings, "GROQ_TOKENS_PER_MINUTE", 7000) or 7000)
    model_cfg = str(getattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b"))
    est_tok_for_proj = tok_per_stu or 1500.0
    proj_160_tok = int(round(d_total_tok + est_tok_for_proj * 160))
    proj_1000_tok = int(round(d_total_tok + est_tok_for_proj * 1000))
    sec_per_stu_obs = round(elapsed_total / n_students, 3)
    proj_160_min = round(max(proj_160_tok / max(1, tpm_cfg), (sec_per_stu_obs * 160) / 60.0), 1)
    proj_1000_min = round(max(proj_1000_tok / max(1, tpm_cfg), (sec_per_stu_obs * 1000) / 60.0), 1)
    token_telemetry = {
        "design_tokens": design_tok or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "content_tokens": dict(content_tokens),
        "tokens_per_student": tok_per_stu,
        "design_tokens_per_student": round(d_total_tok / n_students, 1) if d_total_tok else 0.0,
        "total_tokens": d_total_tok + c_total_tok,
        "projected_n160_tokens": proj_160_tok,
        "projected_n1000_tokens": proj_1000_tok,
        "projected_n160_minutes": proj_160_min,
        "projected_n1000_minutes": proj_1000_min,
        "groq_limits": {
            "model": model_cfg,
            "rpm": rpm_cfg,
            "tpm": tpm_cfg,
            "source": ".env / app.core.config.Settings",
        },
        "n1000_exceeds_single_minute_tpm_or_long_run": bool(proj_1000_tok > tpm_cfg and proj_1000_min >= 10.0),
    }

    counters["queued"] = 0
    counters["generating"] = 0
    counters["ready"] = final_ready
    counters["needs_attention"] = final_att
    counters["failed"] = final_failed
    counters["elapsed_seconds"] = elapsed_total
    counters["sec_per_student"] = sec_per_stu_obs
    counters["eta_seconds"] = 0.0
    counters["retry_breakdown"] = dict(retry_breakdown)
    counters["remediation_rounds"] = list(remediation_rounds_log)
    counters["token_usage"] = token_telemetry

    report["summary"]["retry_breakdown"] = dict(retry_breakdown)
    report["summary"]["remediation_rounds"] = list(remediation_rounds_log)
    report["summary"]["token_usage"] = token_telemetry
    report["summary"]["llm_calls"] = counters["llm_calls"]
    report["summary"]["retries"] = counters["retries"]
    report["summary"]["elapsed_seconds"] = elapsed_total
    report["summary"]["sec_per_student"] = counters["sec_per_student"]

    batch.content_progress = dict(counters)
    batch.content_validation_report = report
    db.query(AssignmentBatch).filter(AssignmentBatch.id == batch.id).update(
        {"export_metadata": None, "export_validation_report": None}
    )
    batch.export_metadata = None
    batch.export_validation_report = None

    if report["overall_ready"] and final_ready == len(items) and final_att == 0 and final_failed == 0:
        batch.status = "assignments_ready"
        batch.error = None
    else:
        batch.status = "assignments_partial" if (final_ready > 0 or final_att > 0) else "content_failed"
        failed_msgs = [c["message"] for c in report["checks"] if c["severity"] == "hard" and c["status"] != "pass"]
        batch.error = f"{final_ready}/{len(items)} ready, {final_att} needs_attention, {final_failed} failed. " + "; ".join(failed_msgs[:3])

    db.commit()
    db.refresh(batch)
    return batch


def regenerate_single_student_content_action(
    db: Session,
    batch: AssignmentBatch,
    item_id: Any,
    *,
    change_variation: bool = False,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Tuple[AssignmentBatch, AssignmentItem]:
    """
    Single-student content regeneration:
    - change_variation=False: keep same tuple, append new AssignmentItemVersion with fresh content
    - change_variation=True : assign new unused equivalent-tier tuple (Phase 2), then generate fresh content
    Leaves all other N-1 students completely untouched and updates batch validation report.
    """
    item = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.id == item_id, AssignmentItem.batch_id == batch.id)
        .first()
    )
    if not item:
        raise LookupError(f"Assignment item {item_id} not found in batch {batch.id}.")

    if change_variation:
        batch, item = regenerate_single_student(db, batch, item.id, llm_call_fn=llm_call_fn)

    batch = run_batch_content_generation(
        db,
        batch,
        target_item_ids={str(item.id)},
        force_regenerate=True,
        llm_call_fn=llm_call_fn,
        run_coherence_check=False,
    )
    db.refresh(item)
    return batch, item


def regenerate_failed_batch_items(
    db: Session,
    batch: AssignmentBatch,
    *,
    llm_call_fn: Optional[Callable[..., Any]] = None,
    progress_cb: Optional[Callable[[Dict[str, Any], str], None]] = None,
) -> AssignmentBatch:
    """Retry ALL `needs_attention` and `failed` (plus unfinished) items cleanly without disturbing `ready` students."""
    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id)
        .all()
    )
    failed_ids = {
        str(it.id)
        for it in items
        if it.status != "ready" or not it.content_json
    }
    if not failed_ids:
        return batch
    return run_batch_content_generation(
        db,
        batch,
        target_item_ids=failed_ids,
        force_regenerate=True,
        llm_call_fn=llm_call_fn,
        run_coherence_check=False,
        progress_cb=progress_cb,
    )
