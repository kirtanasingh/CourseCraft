"""
Assignment Generator Phase 2 — Allocation, Capacity Extension & Single-Student Regeneration Service.

Implements:
- Combinatorial capacity check before allocation
- Max-3-round LLM extension loop expanding ONLY smallest expandable ("llm"/"numeric") dimensions
  with plain faculty-readable summary of extended values and capacity gain
- Hard CapacityExceeded rejection after max 3 rounds (never repeats a combination)
- Integration with Phase 1 deterministic allocator + immutable AssignmentItemVersion history
- Deterministic Fairness & Uniqueness validation before marking batch `"allocation_ready"`
- Single-student regeneration preserving batch-wide uniqueness across all divisions and creating v2+
"""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.agents.base import _parse_json_object, request_groq_completion
from app.core.config import settings
from app.models.assignment import (
    AssignmentBatch,
    AssignmentDivision,
    AssignmentItem,
    AssignmentItemVersion,
)
from app.services.assignment_allocator import (
    CapacityExceededError,
    TierFeasibilityError,
    allocate_student_tuples,
    analyze_tier_feasibility,
    classify_assignment_error,
    regenerate_student_tuple,
)
from app.services.assignment_design_service import (
    DesignGenerationError,
    _fuzzy_dedupe_values,
    _sanitize_error_message,
    rebalance_design_dimension_tiers,
)
from app.services.assignment_fairness_validator import validate_batch_fairness_and_uniqueness

logger = logging.getLogger(__name__)

MAX_EXTENSION_ROUNDS = 3


class AllocationExecutionError(RuntimeError):
    """Raised cleanly when allocation, extension, or validation fails."""


def _compute_capacity(dimensions: List[Dict[str, Any]]) -> int:
    if not dimensions:
        return 0
    return math.prod(len(d.get("values") or []) for d in dimensions)


def _extend_smallest_dimensions_via_llm(
    dimensions: List[Dict[str, Any]],
    *,
    course_label: str,
    requested_students: int,
    round_num: int,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """Ask the LLM for new deduplicated values for up to 2 smallest non-syllabus dimensions."""
    expandable = [
        (idx, dim)
        for idx, dim in enumerate(dimensions)
        if str(dim.get("kind") or "llm").lower() in ("llm", "numeric")
    ]
    if not expandable:
        return dimensions, ""

    expandable.sort(key=lambda pair: (len(pair[1].get("values") or []), str(pair[1].get("name", ""))))
    targets = expandable[:2]
    current_capacity = _compute_capacity(dimensions)
    target_names = [t[1]["name"] for t in targets]

    prompt_targets = []
    for _, d in targets:
        cur_vals = [str(v.get("value") if isinstance(v, dict) else v) for v in (d.get("values") or [])]
        need_min = max(4, min(12, math.ceil(requested_students / max(1, current_capacity)) * 2 + 2))
        prompt_targets.append(
            {
                "dimension": d["name"],
                "kind": d.get("kind", "llm"),
                "current_count": len(cur_vals),
                "existing_values": cur_vals,
                "add_at_least": need_min,
            }
        )

    prompt = f"""You are extending personalisation dimension options for course: {course_label}.
Total cohort size is {requested_students}, current combinatorial capacity is {current_capacity}.
Add NEW, DISTINCT, syllabus-appropriate candidate values for ONLY the listed dimension(s) below.
Do NOT repeat or closely paraphrase any existing values!

TARGETS:
{json.dumps(prompt_targets, indent=2, ensure_ascii=False)}

Return ONLY valid JSON:
{{
  "extensions": [
    {{
      "dimension": "Exact dimension name from target",
      "new_values": [
        {{"value": "Distinct new candidate", "difficulty": "easy | medium | hard"}}
      ]
    }}
  ]
}}
"""
    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))

    try:
        resp = call_fn(
            model=model_name,
            messages=[
                {"role": "system", "content": "Return strict valid JSON containing only distinct new values."},
                {"role": "user", "content": prompt},
            ],
            json_mode=True,
            temperature=0.35,
            max_completion_tokens=1800,
        )
        content_str = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
        parsed = _parse_json_object(content_str) if isinstance(content_str, str) else content_str
    except Exception as exc:
        raise AllocationExecutionError(
            f"Capacity extension round {round_num} failed calling LLM: {_sanitize_error_message(exc)}"
        ) from exc

    if not isinstance(parsed, dict) or not isinstance(parsed.get("extensions"), list):
        return dimensions, ""

    ext_by_name = {
        str(e.get("dimension") or "").strip().lower(): e.get("new_values") or []
        for e in parsed["extensions"]
        if isinstance(e, dict)
    }

    updated_dims = copy.deepcopy(dimensions)
    changes: List[str] = []
    for idx, orig_dim in targets:
        dname = str(orig_dim["name"])
        new_candidates = ext_by_name.get(dname.lower(), [])
        if not isinstance(new_candidates, list) or not new_candidates:
            continue
        existing_vals = list(updated_dims[idx].get("values") or [])
        before_len = len(existing_vals)
        merged = _fuzzy_dedupe_values(
            existing_vals + list(new_candidates),
            is_numeric=(str(orig_dim.get("kind", "")).lower() == "numeric"),
        )
        updated_dims[idx]["values"] = merged
        added = len(merged) - before_len
        if added > 0:
            changes.append(f"'{dname}' (+{added} -> {len(merged)})")

    if not changes:
        return updated_dims, ""

    new_cap = _compute_capacity(updated_dims)
    note = (
        f"Round {round_num}: Extended {', '.join(changes)}; "
        f"combinatorial capacity {current_capacity} -> {new_cap} (for {requested_students} students)."
    )
    return updated_dims, note


def _persist_item_allocation_with_versioning(
    db: Session,
    item: AssignmentItem,
    *,
    tuple_values: Dict[str, str],
    tuple_hash: str,
    difficulty_tier: float,
    design_snapshot: Dict[str, Any],
    reallocation_action: str,
    preloaded_versions: Optional[List[AssignmentItemVersion]] = None,
) -> str:
    """
    Phase 1 History Rule:
    - Phase 1 created an empty v1 placeholder row (`tuple_json is None`). Fill it on initial allocation.
    - Once v1 has real tuple data (or version > 1), NEVER overwrite earlier versions; append v2+ instead.
    """
    existing_versions = (
        preloaded_versions
        if preloaded_versions is not None
        else (
            db.query(AssignmentItemVersion)
            .filter(AssignmentItemVersion.item_id == item.id)
            .order_by(AssignmentItemVersion.version.asc())
            .all()
        )
    )
    action_used = "initial_allocation"

    if (
        len(existing_versions) == 1
        and existing_versions[0].version == 1
        and existing_versions[0].tuple_json is None
        and int(item.current_version or 1) == 1
    ):
        v1 = existing_versions[0]
        v1.tuple_json = tuple_values
        v1.tuple_hash = tuple_hash
        v1.difficulty_tier = difficulty_tier
        v1.design_snapshot = design_snapshot
        v1.created_by_action = "initial_allocation"
        item.current_version = 1
    else:
        next_ver = max([int(v.version) for v in existing_versions] + [int(item.current_version or 1)]) + 1
        db.add(
            AssignmentItemVersion(
                item_id=item.id,
                version=next_ver,
                tuple_json=tuple_values,
                tuple_hash=tuple_hash,
                difficulty_tier=difficulty_tier,
                design_snapshot=design_snapshot,
                created_by_action=reallocation_action,
            )
        )
        item.current_version = next_ver
        action_used = reallocation_action

    item.tuple_json = tuple_values
    item.tuple_hash = tuple_hash
    item.difficulty_tier = difficulty_tier
    item.status = "allocated"
    item.error = None
    return action_used


def run_batch_allocation(
    db: Session,
    batch: AssignmentBatch,
    *,
    llm_call_fn: Optional[Callable[..., Any]] = None,
    allow_tier_rebalance: bool = True,
) -> AssignmentBatch:
    """
    Run combinatorial capacity check (+ up to 3 LLM extension rounds if C < N),
    deterministic seeded allocation (with multi-restart & tier-tag rebalance fallback if needed),
    immutable version persistence, and fairness validation.
    """
    if not isinstance(batch.design_json, dict) or not batch.design_json.get("dimensions"):
        raise AllocationExecutionError("Design Step must be completed before allocating combinations.")

    design = copy.deepcopy(batch.design_json)
    dimensions: List[Dict[str, Any]] = list(design.get("dimensions") or [])
    extensions_notes: List[str] = list(design.get("extensions_applied") or [])
    n_students = int(batch.total_students)

    capacity = _compute_capacity(dimensions)
    if capacity < n_students:
        for rnd in range(1, MAX_EXTENSION_ROUNDS + 1):
            dimensions, note = _extend_smallest_dimensions_via_llm(
                dimensions,
                course_label=batch.title,
                requested_students=n_students,
                round_num=rnd,
                llm_call_fn=llm_call_fn,
            )
            if note:
                extensions_notes.append(note)
            capacity = _compute_capacity(dimensions)
            if capacity >= n_students:
                break

    if capacity < n_students:
        smallest = sorted(
            [{"name": d["name"], "count": len(d.get("values") or [])} for d in dimensions],
            key=lambda item: (item["count"], item["name"]),
        )
        # Update batch failure state cleanly with exact numbers
        batch.status = "allocation_failed"
        tech_msg = (
            f"Capacity still short after {MAX_EXTENSION_ROUNDS} extension rounds: "
            f"capacity={capacity} < requested={n_students}. Smallest dimensions: "
            + ", ".join(f"{d['name']} ({d['count']})" for d in smallest)
        )
        err_code, user_msg, tech_detail = classify_assignment_error(
            tech_msg, batch_status="allocation_failed", stage="allocate"
        )
        batch.error = tech_msg
        batch.error_code = err_code
        batch.user_message = user_msg
        batch.technical_detail = tech_detail
        design["dimensions"] = dimensions
        design["combinatorial_capacity"] = capacity
        design["extensions_applied"] = extensions_notes
        batch.design_json = design
        db.commit()
        db.refresh(batch)
        raise CapacityExceededError(
            requested=n_students,
            capacity=capacity,
            smallest_dimensions=smallest,
            message=batch.error,
        )

    design["dimensions"] = dimensions
    design["combinatorial_capacity"] = capacity
    design["extensions_applied"] = extensions_notes

    base_seed = int(batch.allocator_seed)
    alloc_result = allocate_student_tuples(
        dimensions,
        n_students,
        seed=base_seed,
    )

    tier_rebalanced = False
    if allow_tier_rebalance and (not alloc_result.tier_feasible or alloc_result.worst_tier_deviation > alloc_result.tier_tolerance):
        logger.warning(
            "[ALLOC_TIER_REBALANCE] batch_id=%s worst_dev=%.3f tol=%.3f feasible=%s; re-running design tier tags only.",
            batch.id,
            alloc_result.worst_tier_deviation,
            alloc_result.tier_tolerance,
            alloc_result.tier_feasible,
        )
        try:
            rebalanced_design, _reb_tok = rebalance_design_dimension_tiers(
                design,
                total_students=n_students,
                llm_call_fn=llm_call_fn,
            )
            design = rebalanced_design
            dimensions = list(design.get("dimensions") or [])
            extensions_notes = list(design.get("extensions_applied") or [])
            tier_rebalanced = True
            alloc_result = allocate_student_tuples(
                dimensions,
                n_students,
                seed=base_seed,
            )
        except (DesignGenerationError, Exception) as exc_reb:
            logger.warning("[ALLOC_TIER_REBALANCE_FAILED] batch_id=%s err=%s", batch.id, exc_reb)

    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id)
        .order_by(AssignmentItem.global_index.asc())
        .all()
    )
    if len(items) != n_students:
        raise AllocationExecutionError(
            f"Batch item count mismatch: expected {n_students} items in DB, found {len(items)}."
        )

    divisions = (
        db.query(AssignmentDivision)
        .filter(AssignmentDivision.batch_id == batch.id)
        .order_by(AssignmentDivision.division_index.asc())
        .all()
    )

    # Preload AssignmentItemVersion rows in one IN query (eliminates N+1 per student)
    item_ids = [it.id for it in items]
    all_versions = (
        db.query(AssignmentItemVersion)
        .filter(AssignmentItemVersion.item_id.in_(item_ids))
        .order_by(AssignmentItemVersion.version.asc())
        .all()
        if item_ids
        else []
    )
    versions_by_item: Dict[Any, List[AssignmentItemVersion]] = {}
    for ver_row in all_versions:
        versions_by_item.setdefault(ver_row.item_id, []).append(ver_row)

    version_actions: set[str] = set()
    for item, slot in zip(items, alloc_result.slots):
        act = _persist_item_allocation_with_versioning(
            db,
            item,
            tuple_values=slot.values,
            tuple_hash=slot.tuple_hash,
            difficulty_tier=slot.difficulty_tier,
            design_snapshot=design,
            reallocation_action="reallocation",
            preloaded_versions=versions_by_item.get(item.id, []),
        )
        version_actions.add(act)

    report = validate_batch_fairness_and_uniqueness(
        total_students=n_students,
        design=design,
        divisions=divisions,
        items=items,
    )

    batch.design_json = design
    batch.validation_report = report
    batch.allocator_seed = int(alloc_result.seed)
    batch.allocator_stats = {
        "seed": alloc_result.seed,
        "used_seed": alloc_result.seed,
        "base_seed": alloc_result.base_seed,
        "restarts_used": alloc_result.restarts_used,
        "worst_tier_deviation": alloc_result.worst_tier_deviation,
        "tier_tolerance": alloc_result.tier_tolerance,
        "internal_target": alloc_result.internal_target,
        "tier_rebalanced": tier_rebalanced,
        "capacity": alloc_result.capacity,
        "per_dimension_counts": alloc_result.per_dimension_counts,
        "avg_neighbor_diff": alloc_result.avg_neighbor_diff,
        "min_neighbor_diff": alloc_result.min_neighbor_diff,
        "extensions_applied": extensions_notes,
        "version_actions": sorted(version_actions),
    }

    if report["overall_ready"]:
        batch.status = "allocation_ready"
        batch.error = None
        batch.error_code = None
        batch.user_message = None
        batch.technical_detail = None
    else:
        batch.status = "allocation_failed"
        failed_msgs = [c["message"] for c in report["checks"] if c["severity"] == "hard" and c["status"] != "pass"]
        tech_msg = "; ".join(failed_msgs) or "Fairness/uniqueness validation failed."
        if not alloc_result.tier_feasible and alloc_result.feasibility_reason:
            tech_msg = f"{tech_msg} ({alloc_result.feasibility_reason})"
        err_code, user_msg, tech_detail = classify_assignment_error(
            tech_msg, batch_status="allocation_failed", stage="allocate"
        )
        batch.error = tech_msg
        batch.error_code = err_code
        batch.user_message = user_msg
        batch.technical_detail = tech_detail

    db.commit()
    db.refresh(batch)
    return batch


def regenerate_single_student(
    db: Session,
    batch: AssignmentBatch,
    item_id: Any,
    *,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Tuple[AssignmentBatch, AssignmentItem]:
    """
    Regenerate ONE student's personalisation tuple cleanly:
    - Picks an unused tuple across the ENTIRE batch (all divisions) matching equivalent difficulty tier
    - Creates a new AssignmentItemVersion (v2+) without touching any other student
    - Re-runs full batch Fairness & Uniqueness validation
    """
    if not isinstance(batch.design_json, dict) or not batch.design_json.get("dimensions"):
        raise AllocationExecutionError("Batch has no validated design.")

    design = copy.deepcopy(batch.design_json)
    dimensions: List[Dict[str, Any]] = list(design.get("dimensions") or [])
    items = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id)
        .order_by(AssignmentItem.global_index.asc())
        .all()
    )
    target_idx = next((idx for idx, it in enumerate(items) if str(it.id) == str(item_id)), None)
    if target_idx is None:
        raise LookupError(f"Assignment item {item_id} not found in batch {batch.id}.")

    target_item = items[target_idx]
    existing_tuples: List[Dict[str, str]] = [dict(it.tuple_json or {}) for it in items]
    if any(not t for t in existing_tuples):
        raise AllocationExecutionError("Batch must be allocated before regenerating an individual student.")

    capacity = _compute_capacity(dimensions)
    if capacity <= len(items):
        dimensions, note = _extend_smallest_dimensions_via_llm(
            dimensions,
            course_label=batch.title,
            requested_students=len(items) + 1,
            round_num=len(design.get("extensions_applied") or []) + 1,
            llm_call_fn=llm_call_fn,
        )
        if note:
            design.setdefault("extensions_applied", []).append(note)
            design["dimensions"] = dimensions
            design["combinatorial_capacity"] = _compute_capacity(dimensions)

    new_slot = regenerate_student_tuple(
        existing_tuples,
        dimensions,
        target_index=target_idx,
        seed=int(batch.allocator_seed) + int(target_item.current_version or 1) * 997,
        target_tier=target_item.difficulty_tier,
    )

    _persist_item_allocation_with_versioning(
        db,
        target_item,
        tuple_values=new_slot.values,
        tuple_hash=new_slot.tuple_hash,
        difficulty_tier=new_slot.difficulty_tier,
        design_snapshot=design,
        reallocation_action="single_student_regeneration",
    )

    divisions = (
        db.query(AssignmentDivision)
        .filter(AssignmentDivision.batch_id == batch.id)
        .order_by(AssignmentDivision.division_index.asc())
        .all()
    )
    report = validate_batch_fairness_and_uniqueness(
        total_students=int(batch.total_students),
        design=design,
        divisions=divisions,
        items=items,
    )

    # Recompute exact per-dimension counts cleanly
    dim_names = [str(d["name"]) for d in dimensions]
    per_dim_counts: Dict[str, Dict[str, int]] = {
        d["name"]: {str(v["value"] if isinstance(v, dict) else v): 0 for v in d["values"]}
        for d in dimensions
    }
    for it in items:
        tj = it.tuple_json or {}
        for dn in dim_names:
            val = str(tj.get(dn, ""))
            if val in per_dim_counts[dn]:
                per_dim_counts[dn][val] += 1

    batch.design_json = design
    batch.validation_report = report
    stats = dict(batch.allocator_stats or {})
    stats["per_dimension_counts"] = per_dim_counts
    stats["avg_neighbor_diff"] = report["summary"]["avg_neighbor_diff"]
    stats["min_neighbor_diff"] = report["summary"]["min_neighbor_diff"]
    batch.allocator_stats = stats

    if report["overall_ready"]:
        batch.status = "allocation_ready"
        batch.error = None
    else:
        # Note: if an isolated student regeneration ever shifts single-value count outside floor/ceil when capacity > N+1?
        # Keep validation report transparent cleanly!
        failed_msgs = [c["message"] for c in report["checks"] if c["severity"] == "hard" and c["status"] != "pass"]
        batch.status = "allocation_failed"
        batch.error = "; ".join(failed_msgs) or "Post-regeneration validation failed."

    db.commit()
    db.refresh(target_item)
    db.refresh(batch)
    return batch, target_item
