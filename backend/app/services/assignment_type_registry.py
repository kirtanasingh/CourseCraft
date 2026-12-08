"""
Phase 4c Assignment Type Registry & Shared Question Styles Catalog.

Zero course content is hardcoded here:
- Canonical assignment types, unit nouns, deliverable formats, naming rules, default durations,
  allowed Question Paper Studio styles, and sensible range constraints.
- Shared question style definitions & count/marks validation matching Question Paper Studio.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple


# Reuses exact Question Paper Studio names (`question_types_service.py` / `QuestionPaperScreen.tsx`)
QUESTION_STYLES_CATALOG: Dict[str, Dict[str, Any]] = {
    "theory": {
        "key": "theory",
        "label": "Theory / Conceptual",
        "weight": 1.0,
        "conformity_rule": "Asks the student to explain, compare, contrast, or define concepts clearly.",
        "parameter_hint": "Assigns a specific anchor topic or analytical aspect from your assigned parameter row.",
    },
    "numerical": {
        "key": "numerical",
        "label": "Numerical / Calculation",
        "weight": 1.25,
        "conformity_rule": "Provides concrete input numbers/values and asks the student to compute a quantitative result.",
        "parameter_hint": "Uses your assigned Parameter Set (listed in the Parameter Sets annex) so every student computes with distinct numbers.",
    },
    "derivation": {
        "key": "derivation",
        "label": "Derivation / Proof",
        "weight": 1.3,
        "conformity_rule": "Asks the student to derive an equation, prove a property, or show a formal mathematical relationship step by step.",
        "parameter_hint": "Uses your assigned model, assumption, or constraint variant for the derivation.",
    },
    "real_world": {
        "key": "real_world",
        "label": "Real-World Scenario",
        "weight": 1.1,
        "conformity_rule": "Frames a realistic practitioner/industry scenario requiring an authentic engineering decision.",
        "parameter_hint": "Uses your assigned Application Domain inside the realistic scenario.",
    },
    "application": {
        "key": "application",
        "label": "Application-Based",
        "weight": 1.15,
        "conformity_rule": "Asks the student to apply a stated syllabus technique or method directly to solve a concrete problem or case.",
        "parameter_hint": "Uses your assigned domain/implementation focus to apply the technique concretely.",
    },
    "thought_provoking": {
        "key": "thought_provoking",
        "label": "Thought-Provoking / GATE",
        "weight": 1.2,
        "conformity_rule": "Poses an open-ended critique, edge-case trade-off, or design challenge with no single trivial answer.",
        "parameter_hint": "Uses your assigned Topic Cross-Link Pair and/or Evaluation Lens to defend a critical stance.",
    },
}

ORDERED_STYLE_KEYS: List[str] = [
    "theory",
    "numerical",
    "derivation",
    "real_world",
    "application",
    "thought_provoking",
]

_STYLE_ALIAS_MAP: Dict[str, str] = {
    "theory": "theory",
    "theory / conceptual": "theory",
    "conceptual": "theory",
    "short answer": "theory",
    "numerical": "numerical",
    "numerical / calculation": "numerical",
    "calculation": "numerical",
    "derivation": "derivation",
    "derivation / proof": "derivation",
    "proof": "derivation",
    "real_world": "real_world",
    "real-world": "real_world",
    "real world": "real_world",
    "real-world scenario": "real_world",
    "application": "application",
    "application-based": "application",
    "application based": "application",
    "case study / application": "application",
    "thought_provoking": "thought_provoking",
    "thought-provoking": "thought_provoking",
    "thought provoking": "thought_provoking",
    "thought-provoking / gate": "thought_provoking",
    "30% gate / thought provoking": "thought_provoking",
    "gate / thought provoking": "thought_provoking",
}


def normalize_style_key(raw: Any) -> str:
    """Map any Question Paper Studio or Phase 4c style label/slug to a canonical style key."""
    s = " ".join(str(raw or "").strip().lower().split())
    if s in _STYLE_ALIAS_MAP:
        return _STYLE_ALIAS_MAP[s]
    for alias, key in _STYLE_ALIAS_MAP.items():
        if alias in s:
            return key
    return "theory"


def style_label_for_key(style_key: str) -> str:
    k = normalize_style_key(style_key)
    return QUESTION_STYLES_CATALOG[k]["label"]


ASSIGNMENT_TYPES_REGISTRY: Dict[str, Dict[str, Any]] = {
    "written": {
        "id": "written",
        "label": "Written assignment",
        "short_description": "A clear set of graded questions combining conceptual, numerical, or applied prompts.",
        "unit_name": "question",
        "unit_plural": "questions",
        "question_based": True,
        "allowed_styles": ["theory", "numerical", "derivation", "real_world", "application", "thought_provoking"],
        "count_range": (1, 15),
        "default_count": 5,
        "supports_group_mode": False,
        "default_duration": "1 week from date of issue",
        "deliverable_format": ["Single written or typed solution PDF with your Name and Roll No. on page 1"],
        "naming_suffix": "Assignment.pdf",
        "rubric_guidance": "Grade accuracy of reasoning, intermediate steps/calculations, and integration of assigned bank parameters per question.",
        "default_options": {},
    },
    "mini_project": {
        "id": "mini_project",
        "label": "Mini project / coding task",
        "short_description": "Hands-on software build, reproducible experiment, and concise technical write-up.",
        "unit_name": "part",
        "unit_plural": "parts",
        "question_based": True,
        "allowed_styles": ["theory", "numerical", "derivation", "real_world", "application", "thought_provoking"],
        "count_range": (1, 15),
        "default_count": 5,
        "supports_group_mode": True,
        "default_duration": "2 weeks from date of issue",
        "deliverable_format": ["Reproducible source code notebook/script ZIP and single summary PDF report with results"],
        "naming_suffix": "MiniProject.pdf",
        "rubric_guidance": "Grade working implementation, experimental evidence, parameter adherence, and analysis per part.",
        "default_options": {"group_size": 2},
    },
    "case_study": {
        "id": "case_study",
        "label": "Case study",
        "short_description": "Deep analysis of a realistic technical scenario with structured decision criteria.",
        "unit_name": "part",
        "unit_plural": "parts",
        "question_based": True,
        "allowed_styles": ["theory", "numerical", "real_world", "application", "thought_provoking"],
        "count_range": (1, 15),
        "default_count": 5,
        "supports_group_mode": True,
        "default_duration": "2 weeks from date of issue",
        "deliverable_format": ["Structured case analysis PDF covering diagnosis, metrics, and recommendations"],
        "naming_suffix": "CaseStudy.pdf",
        "rubric_guidance": "Grade domain framing, metric justification, trade-off evaluation, and use of assigned case parameters.",
        "default_options": {"group_size": 2},
    },
    "research_paper": {
        "id": "research_paper",
        "label": "Research paper / literature review",
        "short_description": "Structured comparative survey and critical synthesis across verified scholarly sources.",
        "unit_name": "section",
        "unit_plural": "sections",
        "question_based": False,
        "allowed_styles": [],
        "count_range": (4, 8),
        "default_count": 5,
        "supports_group_mode": True,
        "default_duration": "2 weeks from date of issue",
        "deliverable_format": ["Typeset research paper / literature review PDF in double-column or standard IEEE/APA layout"],
        "naming_suffix": "Paper.pdf",
        "rubric_guidance": "Grade literature synthesis, comparative methodology table, citation rigor, page discipline, and personalised focus.",
        "default_options": {"length_pages": 4, "min_references": 6, "group_size": 2},
    },
    "presentation": {
        "id": "presentation",
        "label": "Presentation",
        "short_description": "Timed slide deck and oral walkthrough with clear technical structure.",
        "unit_name": "section",
        "unit_plural": "sections",
        "question_based": False,
        "allowed_styles": [],
        "count_range": (4, 7),
        "default_count": 5,
        "supports_group_mode": True,
        "default_duration": "1 week from date of issue",
        "deliverable_format": ["Slide deck (PPTX or exported PDF) with brief speaker notes for each slide"],
        "naming_suffix": "Slides.pptx",
        "rubric_guidance": "Grade slide clarity, technical depth per section, time/slide pacing, Q&A readiness, and personalised angle.",
        "default_options": {"duration_minutes": 10, "max_slides": 12, "group_size": 3},
    },
    "poster": {
        "id": "poster",
        "label": "Poster",
        "short_description": "Single-page visual technical poster on A3 or A2 canvas organised into clear zones.",
        "unit_name": "zone",
        "unit_plural": "zones",
        "question_based": False,
        "allowed_styles": [],
        "count_range": (4, 6),
        "default_count": 5,
        "supports_group_mode": True,
        "default_duration": "1 week from date of issue",
        "deliverable_format": ["Print-ready single-page poster PDF matching selected A3 or A2 dimensions"],
        "naming_suffix": "Poster.pdf",
        "rubric_guidance": "Grade visual hierarchy across poster zones, technical accuracy, concise callouts, and personalised anchor application.",
        "default_options": {"poster_size": "A2", "group_size": 3},
    },
    "concept_map": {
        "id": "concept_map",
        "label": "Concept / mind map",
        "short_description": "Color-coded visual map connecting core topics, sub-nodes, and cross-links.",
        "unit_name": "branch",
        "unit_plural": "branches",
        "question_based": False,
        "allowed_styles": [],
        "count_range": (4, 7),
        "default_count": 6,
        "supports_group_mode": False,
        "default_duration": "1 week from date of issue",
        "deliverable_format": ["High-resolution concept map PDF or PNG image (digital diagram tool or neat scanned drawing)"],
        "naming_suffix": "ConceptMap.pdf",
        "rubric_guidance": "Grade hierarchical branch structure, color-coded visual separation, explicit cross-link explanations, and personalised example.",
        "default_options": {},
    },
    "other": {
        "id": "other",
        "label": "Other",
        "short_description": "Custom assignment format tailored to the faculty member's one-line brief.",
        "unit_name": "part",
        "unit_plural": "parts",
        "question_based": False,
        "allowed_styles": ["theory", "numerical", "derivation", "real_world", "application", "thought_provoking"],
        "count_range": (2, 10),
        "default_count": 5,
        "supports_group_mode": True,
        "default_duration": "1 week from date of issue",
        "deliverable_format": ["Completed submission PDF adhering to the custom format brief"],
        "naming_suffix": "CustomAssignment.pdf",
        "rubric_guidance": "Grade fidelity to the custom brief, syllabus grounding, and concrete use of assigned parameters.",
        "default_options": {"custom_description": ""},
    },
}

_TYPE_ALIAS_MAP: Dict[str, str] = {
    "written": "written",
    "written assignment": "written",
    "written assignment (questions)": "written",
    "problem set": "written",
    "mini project": "mini_project",
    "mini project / coding task": "mini_project",
    "coding task": "mini_project",
    "case study": "case_study",
    "research paper": "research_paper",
    "literature review": "research_paper",
    "research paper / literature review": "research_paper",
    "presentation": "presentation",
    "poster": "poster",
    "concept map": "concept_map",
    "concept / mind map": "concept_map",
    "concept map / visual diagram": "concept_map",
    "visual diagram": "concept_map",
    "mind map": "concept_map",
    "mind mapping activity": "concept_map",
    "other": "other",
}


def is_auto_assignment_type(raw_type: Optional[str]) -> bool:
    s = " ".join(str(raw_type or "").strip().lower().split())
    return s in ("auto", "let coursecraft choose", "let coursecraft pick")


def is_canonical_assignment_type(raw_type: Optional[str]) -> bool:
    """Return True only if raw_type resolves to an explicit Phase 4c registry type/alias (or Auto)."""
    import re
    s = " ".join(re.sub(r"[-_]+", " ", str(raw_type or "")).strip().lower().split())
    if not s:
        return False
    if is_auto_assignment_type(s):
        return True
    return s in _TYPE_ALIAS_MAP or any(alias in s for alias in _TYPE_ALIAS_MAP)


def resolve_assignment_type_spec(
    raw_type: Optional[str],
    other_description: Optional[str] = None,
) -> Dict[str, Any]:
    """Return a clean copy of the registry spec for `raw_type` (defaulting to 'written')."""
    import re
    s = " ".join(re.sub(r"[-_]+", " ", str(raw_type or "")).strip().lower().split())
    if not s or is_auto_assignment_type(s):
        return dict(ASSIGNMENT_TYPES_REGISTRY["written"])
    tid = _TYPE_ALIAS_MAP.get(s)
    if not tid:
        for alias, target in _TYPE_ALIAS_MAP.items():
            if alias in s:
                tid = target
                break
    if not tid:
        # Custom free-text type falls back cleanly onto 'other' preserving faculty label
        spec = dict(ASSIGNMENT_TYPES_REGISTRY["other"])
        spec["custom_label"] = str(raw_type).strip()
        if other_description:
            spec["custom_description"] = str(other_description).strip()
        return spec
    spec = dict(ASSIGNMENT_TYPES_REGISTRY[tid])
    if tid == "other" and other_description:
        spec["custom_description"] = str(other_description).strip()
    return spec


def auto_distribute_marks_for_styles(
    style_keys: List[str],
    total_marks: int,
) -> List[int]:
    """
    Deterministically distribute `total_marks` across `len(style_keys)` questions/parts,
    giving slightly higher weight to heavier problem-solving styles (derivation, numerical, thought_provoking).
    Guarantees exact integer sum == total_marks and >= 1 mark per item when total_marks >= count.
    """
    n = max(1, len(style_keys))
    tot = max(n, int(total_marks or n))
    weights = [float(QUESTION_STYLES_CATALOG.get(normalize_style_key(sk), {}).get("weight", 1.0)) for sk in style_keys]
    w_sum = sum(weights) or float(n)
    raw_alloc = [max(1, int(math.floor(tot * (w / w_sum)))) for w in weights]
    rem = tot - sum(raw_alloc)
    idx_order = sorted(range(n), key=lambda i: weights[i], reverse=True)
    step = 0
    while rem > 0:
        raw_alloc[idx_order[step % n]] += 1
        rem -= 1
        step += 1
    while rem < 0:
        for i in reversed(idx_order):
            if raw_alloc[i] > 1 and rem < 0:
                raw_alloc[i] -= 1
                rem += 1
        if rem < 0:
            break
    return raw_alloc


def expand_style_sequence(
    style_counts: Optional[Dict[str, int]],
    question_count: int,
    allowed_styles: Optional[List[str]] = None,
) -> List[str]:
    """Convert `{style: count}` into a deterministic ordered list of canonical style keys."""
    allowed = [normalize_style_key(s) for s in (allowed_styles or ORDERED_STYLE_KEYS)]
    if not style_counts:
        # Balanced default mix within allowed styles
        seq: List[str] = []
        pool = allowed or ["theory", "application", "real_world"]
        for i in range(question_count):
            seq.append(pool[i % len(pool)])
        return seq
    seq = []
    # Preserve canonical catalog order so tests & UI stay deterministic
    canon_counts: Dict[str, int] = {}
    for k, v in style_counts.items():
        nk = normalize_style_key(k)
        canon_counts[nk] = canon_counts.get(nk, 0) + int(v or 0)
    for sk in ORDERED_STYLE_KEYS:
        cnt = canon_counts.get(sk, 0)
        if cnt > 0:
            seq.extend([sk] * cnt)
    return seq[:question_count]


def validate_question_plan(
    *,
    type_id: str,
    question_count: Optional[int],
    style_counts: Optional[Dict[str, int]],
    total_marks: int,
    question_marks: Optional[List[int]] = None,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """
    Validate question/part count, allowed styles, sum of style counts == question_count,
    and question marks sum == total_marks.
    """
    spec = ASSIGNMENT_TYPES_REGISTRY.get(type_id, ASSIGNMENT_TYPES_REGISTRY["written"])
    errors: List[str] = []
    lo, hi = spec["count_range"]
    q_count = int(question_count if question_count is not None else spec["default_count"])

    if spec["question_based"] and not (lo <= q_count <= hi):
        errors.append(f"Number of {spec['unit_plural']} must be between {lo} and {hi} (got {q_count}).")

    allowed = set(spec["allowed_styles"] or ORDERED_STYLE_KEYS)
    norm_counts: Dict[str, int] = {}
    if style_counts:
        for k, raw_v in style_counts.items():
            v = int(raw_v or 0)
            if v < 0:
                errors.append(f"Count for style '{k}' cannot be negative.")
                continue
            if v == 0:
                continue
            sk = normalize_style_key(k)
            if sk not in allowed:
                errors.append(f"Style '{style_label_for_key(sk)}' is not available for {spec['label']}.")
            norm_counts[sk] = norm_counts.get(sk, 0) + v

        tot_styles = sum(norm_counts.values())
        if tot_styles != q_count:
            diff = q_count - tot_styles
            if diff > 0:
                errors.append(f"Style counts add up to {tot_styles}, expected {q_count} ({diff} left to assign).")
            else:
                errors.append(f"Style counts add up to {tot_styles}, exceeding {q_count} ({abs(diff)} too many).")

    style_seq = expand_style_sequence(norm_counts if norm_counts else None, q_count, list(allowed))
    eff_marks = list(question_marks) if question_marks else auto_distribute_marks_for_styles(style_seq, total_marks)

    if question_marks is not None:
        if len(eff_marks) != q_count:
            errors.append(f"Marks list has {len(eff_marks)} entries, expected {q_count}.")
        elif sum(int(m) for m in eff_marks) != int(total_marks):
            errors.append(
                f"Per-question marks sum to {sum(int(m) for m in eff_marks)}, expected {int(total_marks)}."
            )
        elif any(int(m) < 1 for m in eff_marks):
            errors.append("Every question/part must carry at least 1 mark.")

    return (
        len(errors) == 0,
        errors,
        {
            "question_count": q_count,
            "style_counts": norm_counts,
            "style_sequence": style_seq,
            "question_marks": eff_marks,
            "unit_name": spec["unit_name"],
        },
    )


def resolve_slot_count_for_division(
    student_count: int,
    *,
    group_mode: bool = False,
    group_size: int = 1,
) -> int:
    """For group mode with size >= 2, compute ceil(students / group_size); else return student_count."""
    if group_mode and int(group_size or 1) >= 2:
        return int(math.ceil(int(student_count) / int(group_size)))
    return int(student_count)
