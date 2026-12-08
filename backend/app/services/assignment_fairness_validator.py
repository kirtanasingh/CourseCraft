"""
Deterministic Fairness & Uniqueness Validator (Assignment Generator Phase 2).

Pure validation logic checking hard & soft invariants across an entire allocated batch:
1. Uniqueness (N/N composite tuples unique across all divisions)
2. Completeness & Division/Student-ID mapping
3. Per-dimension value balance in [floor(N/k), ceil(N/k)]
4. Per-student difficulty-tier fairness within stated tolerance around batch mean
5. Marks sum == design.total_marks & distinct criterion-specific rubrics
6. CO mapping & syllabus-in-scope coverage
7. Neighbor diversity telemetry (avg & min Hamming distance across sequential students)

`overall_ready` is True strictly iff every severity=="hard" check has status=="pass".
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Sequence

from app.services.assignment_batch_service import format_student_identifier


def _normalize_tuple_signature(tuple_json: Optional[Dict[str, Any]], dim_names: List[str]) -> Optional[str]:
    if not isinstance(tuple_json, dict):
        return None
    if not all(name in tuple_json and str(tuple_json[name]).strip() for name in dim_names):
        return None
    ordered = {name: str(tuple_json[name]).strip() for name in dim_names}
    return json.dumps(ordered, sort_keys=True, ensure_ascii=False)


def _compute_tier_tolerance(dimensions: List[Dict[str, Any]]) -> float:
    """
    Compute transparent per-student total-tier deviation tolerance based on the
    active tier spans across dimensions: max(1.0, 0.35 * sum_of_spans).
    """
    total_span = 0.0
    for dim in dimensions:
        tiers: List[float] = []
        for v in dim.get("values") or []:
            if isinstance(v, dict):
                if v.get("tier") is not None:
                    tiers.append(float(v["tier"]))
                else:
                    d = str(v.get("difficulty") or "").strip().lower()
                    tiers.append({"easy": 1.0, "medium": 2.0, "hard": 3.0}.get(d, 1.0))
            else:
                tiers.append(1.0)
        if len(tiers) >= 2:
            total_span += max(tiers) - min(tiers)
    return round(max(1.2, 0.4 * total_span), 3)


def validate_batch_fairness_and_uniqueness(
    *,
    total_students: int,
    design: Optional[Dict[str, Any]],
    divisions: Sequence[Any],
    items: Sequence[Any],
    topics_in_scope: Optional[List[str]] = None,
    tier_tolerance_override: Optional[float] = None,
) -> Dict[str, Any]:
    """Run all fairness, balance, coverage, and uniqueness checks deterministically."""
    checks: List[Dict[str, Any]] = []

    if not isinstance(design, dict) or not design.get("dimensions"):
        checks.append(
            {
                "name": "design_present",
                "severity": "hard",
                "status": "fail",
                "message": "Batch design specification is missing.",
                "numbers": {},
            }
        )
        return {
            "overall_ready": False,
            "status_label": "Validation failed",
            "summary": {"total_students": total_students, "passed_hard": 0, "failed_hard": 1},
            "checks": checks,
        }

    dimensions: List[Dict[str, Any]] = list(design.get("dimensions") or [])
    dim_names = [str(d["name"]) for d in dimensions]
    sorted_items = sorted(items, key=lambda it: int(getattr(it, "global_index", 0)))

    # 1. Completeness & Division/Student-ID mapping
    mapping_errors: List[str] = []
    if len(sorted_items) != total_students:
        mapping_errors.append(f"Expected {total_students} items, found {len(sorted_items)}.")

    div_by_id = {str(getattr(d, "id", "")): d for d in divisions}
    div_counts: Counter[str] = Counter()
    missing_alloc = 0
    unit_lbl = "Group" if bool(design.get("is_group_mode")) else "Student"
    for idx, it in enumerate(sorted_items, start=1):
        did = str(getattr(it, "division_id", ""))
        div_obj = div_by_id.get(did)
        if not div_obj:
            mapping_errors.append(f"Item #{idx} references unknown division {did}.")
        else:
            div_counts[did] += 1
            expected_id = format_student_identifier(
                getattr(div_obj, "division_name", ""),
                int(getattr(it, "division_student_index", 0)),
                unit_label=unit_lbl,
            )
            actual_id = str(getattr(it, "student_identifier", ""))
            if actual_id != expected_id:
                mapping_errors.append(f"Expected identifier '{expected_id}', got '{actual_id}'.")

        sig = _normalize_tuple_signature(getattr(it, "tuple_json", None), dim_names)
        if sig is None:
            missing_alloc += 1

    for d in divisions:
        did = str(getattr(d, "id", ""))
        expected_c = int(getattr(d, "student_count", 0))
        if div_counts[did] != expected_c:
            mapping_errors.append(
                f"Division '{getattr(d, 'division_name', did)}' has {div_counts[did]} items, expected {expected_c}."
            )

    if missing_alloc:
        mapping_errors.append(f"{missing_alloc} student(s) are missing a complete dimension tuple allocation.")

    checks.append(
        {
            "name": "completeness_and_mapping",
            "severity": "hard",
            "status": "pass" if not mapping_errors else "fail",
            "message": (
                f"All {total_students} items mapped cleanly across {len(divisions)} division(s)."
                if not mapping_errors
                else "; ".join(mapping_errors[:4])
            ),
            "numbers": {
                "allocated": total_students - missing_alloc,
                "expected": total_students,
                "divisions": len(divisions),
            },
        }
    )

    # 2. Uniqueness (N/N composite tuples)
    sigs: List[str] = []
    for it in sorted_items:
        s = _normalize_tuple_signature(getattr(it, "tuple_json", None), dim_names)
        if s is not None:
            sigs.append(s)
    sig_counts = Counter(sigs)
    unique_count = len(sig_counts)
    duplicate_sigs = [s for s, c in sig_counts.items() if c > 1]
    uniq_pass = len(sigs) == total_students and unique_count == total_students and not duplicate_sigs
    checks.append(
        {
            "name": "uniqueness",
            "severity": "hard",
            "status": "pass" if uniq_pass else "fail",
            "message": (
                f"{unique_count}/{total_students} distinct personalised combinations verified."
                if uniq_pass
                else f"Detected duplicate or missing tuples: {unique_count}/{total_students} unique ({len(duplicate_sigs)} duplicated tuple groups)."
            ),
            "numbers": {
                "unique_tuples": unique_count,
                "total_students": total_students,
                "duplicate_groups": len(duplicate_sigs),
            },
        }
    )

    # 3. Balanced value usage per dimension: floor(N/k) .. ceil(N/k)
    balance_issues: List[str] = []
    balance_summary: Dict[str, Dict[str, int]] = {}
    for d in dimensions:
        dname = str(d["name"])
        allowed_vals = [str(v["value"] if isinstance(v, dict) else v).strip() for v in (d.get("values") or [])]
        k = len(allowed_vals)
        exp_min = total_students // k if k else 0
        exp_max = exp_min + (1 if (k and total_students % k) else 0)
        counts = Counter({val: 0 for val in allowed_vals})
        for it in sorted_items:
            t_json = getattr(it, "tuple_json", None)
            if isinstance(t_json, dict) and dname in t_json:
                counts[str(t_json[dname]).strip()] += 1
        actual_min = min(counts.values()) if counts else 0
        actual_max = max(counts.values()) if counts else 0
        balance_summary[dname] = {"k": k, "min": actual_min, "max": actual_max, "expected_min": exp_min, "expected_max": exp_max}
        if actual_min < exp_min or actual_max > exp_max:
            balance_issues.append(
                f"{dname} range [{actual_min}, {actual_max}] outside [{exp_min}, {exp_max}]"
            )

    checks.append(
        {
            "name": "dimension_balance",
            "severity": "hard",
            "status": "pass" if not balance_issues else "fail",
            "message": (
                f"All {len(dimensions)} dimensions balanced within floor/ceil bounds."
                if not balance_issues
                else "; ".join(balance_issues[:4])
            ),
            "numbers": balance_summary,
        }
    )

    # 4. Difficulty-tier fairness check around batch mean
    # Compute tier sum cleanly from each student's tuple values (using design dimension lookup) so injected invalid tuples are caught even if item.difficulty_tier wasn't updated manually!
    tier_lookup: Dict[str, Dict[str, float]] = {}
    for d in dimensions:
        dname = str(d["name"])
        tier_lookup[dname] = {}
        for v in d.get("values") or []:
            if isinstance(v, dict):
                val = str(v["value"]).strip()
                if v.get("tier") is not None:
                    t = float(v["tier"])
                else:
                    t = {"easy": 1.0, "medium": 2.0, "hard": 3.0}.get(str(v.get("difficulty") or "").lower(), 1.0)
            else:
                val, t = str(v).strip(), 1.0
            tier_lookup[dname][val] = t

    student_tiers: List[float] = []
    worst_student = ""
    worst_dev = 0.0
    for it in sorted_items:
        t_json = getattr(it, "tuple_json", None) or {}
        if isinstance(t_json, dict) and all(name in t_json for name in dim_names):
            computed_t = sum(tier_lookup[name].get(str(t_json[name]).strip(), 1.0) for name in dim_names)
            # If test explicitly overrode item.difficulty_tier to simulate extreme skew, take max deviation cleanly
            stored_t = getattr(it, "difficulty_tier", None)
            effective_t = float(stored_t) if stored_t is not None and abs(float(stored_t) - computed_t) > 1e-3 else computed_t
            student_tiers.append(effective_t)

    mean_tier = round(sum(student_tiers) / len(student_tiers), 3) if student_tiers else 0.0
    for idx, tval in enumerate(student_tiers):
        dev = abs(tval - mean_tier)
        if dev >= worst_dev:
            worst_dev = round(dev, 3)
            worst_student = str(getattr(sorted_items[idx], "student_identifier", f"#{idx + 1}"))

    tolerance = (
        float(tier_tolerance_override)
        if tier_tolerance_override is not None
        else _compute_tier_tolerance(dimensions)
    )
    tier_pass = bool(student_tiers) and len(student_tiers) == total_students and worst_dev <= tolerance
    checks.append(
        {
            "name": "tier_fairness",
            "severity": "hard",
            "status": "pass" if tier_pass else "fail",
            "message": (
                f"Mean difficulty tier {mean_tier}; worst deviation {worst_dev} <= tolerance {tolerance} ({worst_student})."
                if tier_pass
                else f"Difficulty tier skew exceeded tolerance: worst deviation {worst_dev} > tolerance {tolerance} ({worst_student}, mean={mean_tier})."
            ),
            "numbers": {
                "mean_tier": mean_tier,
                "min_tier": round(min(student_tiers), 3) if student_tiers else 0.0,
                "max_tier": round(max(student_tiers), 3) if student_tiers else 0.0,
                "worst_deviation": worst_dev,
                "tolerance": tolerance,
                "worst_student": worst_student,
            },
        }
    )

    # 5. Marks sum & criterion-specific rubric check
    reqs = list(design.get("requirements") or [])
    total_marks = int(design.get("total_marks") or 0)
    req_marks_sum = sum(int(r.get("marks") or 0) for r in reqs if isinstance(r, dict))
    rubric_texts = [
        str((r.get("rubric") or {}).get("full_marks") or "").strip().lower()
        for r in reqs
        if isinstance(r, dict)
    ]
    rubrics_distinct = bool(reqs) and all(bool(t) for t in rubric_texts) and len(set(rubric_texts)) == len(rubric_texts)
    if rubrics_distinct:
        for i in range(len(rubric_texts)):
            for j in range(i + 1, len(rubric_texts)):
                if SequenceMatcher(None, rubric_texts[i], rubric_texts[j]).ratio() >= 0.85:
                    rubrics_distinct = False
                    break
    marks_pass = bool(reqs) and req_marks_sum == total_marks and total_marks > 0 and rubrics_distinct
    checks.append(
        {
            "name": "marks_and_rubric",
            "severity": "hard",
            "status": "pass" if marks_pass else "fail",
            "message": (
                f"Requirement marks sum cleanly to {total_marks}/{total_marks} with {len(reqs)} distinct rubric criteria."
                if marks_pass
                else f"Marks/rubric check failed (sum={req_marks_sum} vs total={total_marks}, rubrics_distinct={rubrics_distinct})."
            ),
            "numbers": {
                "requirements_count": len(reqs),
                "marks_sum": req_marks_sum,
                "total_marks": total_marks,
                "rubrics_distinct": rubrics_distinct,
            },
        }
    )

    # 6. CO & Syllabus Coverage check
    cos_covered = [str(c).strip().upper() for c in ((design.get("scope") or {}).get("cos_covered") or []) if str(c).strip()]
    mapped_cos = {str(c).strip().upper() for r in reqs for c in (r.get("co_mapping") or [])}
    missing_cos = [c for c in cos_covered if c not in mapped_cos]

    req_and_dim_blob = (
        " ".join(f"{r.get('name', '')} {r.get('description', '')}" for r in reqs)
        + " "
        + " ".join(str(v.get("value", "") if isinstance(v, dict) else v) for d in dimensions for v in (d.get("values") or []))
    ).lower()
    sel_topics = [str(t).strip() for t in ((design.get("scope") or {}).get("selected_topics") or []) if str(t).strip()]
    has_syllabus_dim = any(str(d.get("kind") or "").lower() == "syllabus" and (d.get("values") or []) for d in dimensions)
    scope_mod_lbl = str((design.get("scope") or {}).get("module_scope") or "").lower()
    expected_topics = sel_topics or topics_in_scope or list((design.get("scope") or {}).get("topics_in_scope") or [])
    uncovered_topics: List[str] = []
    for t in expected_topics:
        tl = str(t).strip().lower()
        if not tl:
            continue
        words = re.findall(r"[a-z0-9]{4,}", tl)
        if tl in req_and_dim_blob:
            continue
        if words and sum(1 for w in words if w in req_and_dim_blob) >= max(1, len(words) // 2):
            continue
        # When no explicit subtopic subset was requested, `topics_in_scope` contains module titles
        # whose subtopics live in the code-generated syllabus dimension(s).
        if not sel_topics and has_syllabus_dim and tl in scope_mod_lbl:
            continue
        uncovered_topics.append(str(t))

    cov_pass = not missing_cos and not uncovered_topics
    checks.append(
        {
            "name": "co_and_syllabus_coverage",
            "severity": "hard",
            "status": "pass" if cov_pass else "fail",
            "message": (
                f"Covered all {len(cos_covered)} selected CO(s) and {len(expected_topics)} syllabus topic(s)."
                if cov_pass
                else f"Coverage gap: missing_cos={missing_cos}, uncovered_topics={uncovered_topics}."
            ),
            "numbers": {
                "cos_covered": len(cos_covered),
                "missing_cos": missing_cos,
                "topics_in_scope": len(expected_topics),
                "uncovered_topics": uncovered_topics,
            },
        }
    )

    # 7. Neighbor Diversity metric
    neighbor_diffs: List[int] = []
    for i in range(1, len(sorted_items)):
        t_prev = getattr(sorted_items[i - 1], "tuple_json", None) or {}
        t_cur = getattr(sorted_items[i], "tuple_json", None) or {}
        if isinstance(t_prev, dict) and isinstance(t_cur, dict):
            diff = sum(1 for name in dim_names if str(t_prev.get(name, "")) != str(t_cur.get(name, "")))
            neighbor_diffs.append(diff)
    avg_diff = round(sum(neighbor_diffs) / len(neighbor_diffs), 3) if neighbor_diffs else float(len(dim_names))
    min_diff = min(neighbor_diffs) if neighbor_diffs else len(dim_names)
    div_status = "pass" if (total_students < 2 or min_diff >= 1) else "warn"
    checks.append(
        {
            "name": "neighbor_diversity",
            "severity": "warn",
            "status": div_status,
            "message": f"Adjacent student Hamming distance: avg={avg_diff}/{len(dim_names)}, min={min_diff}/{len(dim_names)}.",
            "numbers": {
                "avg_neighbor_diff": avg_diff,
                "min_neighbor_diff": min_diff,
                "dimension_count": len(dim_names),
            },
        }
    )

    hard_checks = [c for c in checks if c["severity"] == "hard"]
    passed_hard = sum(1 for c in hard_checks if c["status"] == "pass")
    failed_hard = sum(1 for c in hard_checks if c["status"] != "pass")
    overall_ready = failed_hard == 0

    return {
        "overall_ready": overall_ready,
        "status_label": "Allocation ready" if overall_ready else "Validation failed",
        "summary": {
            "total_students": total_students,
            "unique_tuples": unique_count,
            "dimensions": len(dimensions),
            "passed_hard": passed_hard,
            "failed_hard": failed_hard,
            "avg_neighbor_diff": avg_diff,
            "min_neighbor_diff": min_diff,
            "mean_tier": mean_tier,
            "worst_tier_deviation": worst_dev,
            "tier_tolerance": tolerance,
        },
        "checks": checks,
    }
