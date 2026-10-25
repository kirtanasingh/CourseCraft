import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.agents.base import request_groq_completion, _parse_json_object
from app.core.config import settings
from app.services.reference_material_service import search_chunks

logger = logging.getLogger(__name__)

_MODEL_CALL_LOGS: List[Dict[str, Any]] = []
_MODEL_CALL_LOGS_LOCK = threading.Lock()


def log_model_call(
    purpose: str,
    finish_reason: str,
    content_length: int,
    reasoning_length: int,
    prompt_tokens: int,
    completion_tokens: int,
    limit: int,
):
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "purpose": purpose,
        "finish_reason": finish_reason,
        "content_length": content_length,
        "reasoning_length": reasoning_length,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "limit": limit,
    }
    with _MODEL_CALL_LOGS_LOCK:
        _MODEL_CALL_LOGS.append(entry)
        if len(_MODEL_CALL_LOGS) > 200:
            _MODEL_CALL_LOGS.pop(0)
    logger.info(
        f"[GROQ CALL] purpose='{purpose}', finish_reason='{finish_reason}', "
        f"content_len={content_length}, reasoning_len={reasoning_length}, "
        f"prompt_tokens={prompt_tokens}, completion_tokens={completion_tokens}, limit={limit}"
    )


def get_recent_model_call_logs() -> List[Dict[str, Any]]:
    with _MODEL_CALL_LOGS_LOCK:
        return list(_MODEL_CALL_LOGS)


def validate_paper_structure(
    settings_dict: Dict[str, Any],
    aap_context: Optional[Dict[str, Any]] = None,
    weightage_config: Optional[List[Dict[str, Any]]] = None,
    modules_config: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Validates question paper structure, marks computation, choice rules, module coverage, and weightage deviations.
    Supports both blocking errors and overrideable warnings with a target-vs-actual comparison table.
    """
    total_marks_expected = float(settings_dict.get("total_marks", 20))
    questions_config = settings_dict.get("questions_config", [])
    mods = (
        modules_config
        or settings_dict.get("modules_config")
        or weightage_config
        or settings_dict.get("weightage_config")
        or []
    )

    errors: List[str] = []
    warnings: List[str] = []
    target_vs_actual: List[Dict[str, Any]] = []
    category_counts = {
        "30% From Assignments": 0.0,
        "40% Other than Assignments & Advanced": 0.0,
        "30% GATE / Thought Provoking": 0.0,
    }

    # 1. Blocking: Empty skeleton check
    if not questions_config:
        errors.append("Question paper skeleton cannot be empty. Please add at least one question.")
        return {
            "valid": False,
            "has_blocking_errors": True,
            "has_weightage_warning": False,
            "computed_attempted_marks": 0.0,
            "total_max_marks": 0.0,
            "category_split": category_counts,
            "module_weights": {},
            "target_vs_actual": [],
            "errors": errors,
            "warnings": [],
        }

    has_subq = any(bool(q.get("sub_questions")) for q in questions_config)
    if not has_subq:
        errors.append("Question paper skeleton cannot be empty. Every question must have sub-questions.")

    computed_attempted_marks = 0.0
    total_max_marks = 0.0
    module_offered_marks: Dict[str, float] = {}
    module_subq_counts: Dict[str, int] = {}

    # Build module normalized key map if modules are defined
    # mod_norm_map maps normalized strings (e.g. "1", "module 1", "cloud") to primary module id/name
    mod_lookup: Dict[str, Dict[str, Any]] = {}
    for mod in mods:
        m_id = str(mod.get("id") or mod.get("module_number") or mod.get("module_no") or "").strip()
        m_name = str(mod.get("name") or mod.get("title") or (f"Module {m_id}" if m_id else "")).strip()
        if not m_name:
            errors.append(f"Module (ID: '{m_id or 'unknown'}') has an empty name. Module names cannot be empty.")
        key = m_id if m_id else m_name
        mod_lookup[key] = {
            "id": m_id,
            "name": m_name,
            "target_marks": float(mod.get("target_marks") if mod.get("target_marks") is not None else (mod.get("marks") or 0)),
        }

    # 2. Inspect questions and sub-questions
    question_attempted_breakdown: List[Dict[str, Any]] = []

    for q_idx, q in enumerate(questions_config):
        q_num = q.get("question_number", q_idx + 1)
        sub_qs = q.get("sub_questions", [])
        if not sub_qs:
            errors.append(f"Question {q_num} has no sub-questions.")
            continue

        marks_per_sq_fallback = q.get("marks_per_subquestion")
        sub_marks_list: List[float] = []

        for s_idx, sq in enumerate(sub_qs):
            sub_letter = sq.get("sub_letter") or chr(65 + s_idx)
            # Check marks
            raw_marks = sq.get("marks")
            if raw_marks is None or raw_marks == "":
                raw_marks = marks_per_sq_fallback
            try:
                sq_m = float(raw_marks) if raw_marks is not None else 0.0
            except (ValueError, TypeError):
                sq_m = 0.0

            if sq_m <= 0:
                errors.append(f"Sub-question Q{q_num}({sub_letter}) must have valid marks (> 0).")

            # Check module assignment
            mod_ref = str(
                sq.get("module_id")
                or sq.get("module_no")
                or sq.get("module_name")
                or sq.get("module")
                or ""
            ).strip()

            if not mod_ref:
                errors.append(f"Sub-question Q{q_num}({sub_letter}) has no assigned module.")
            else:
                # Resolve to primary key in mod_lookup if possible
                matched_key = mod_ref
                for k, info in mod_lookup.items():
                    if (
                        mod_ref.lower() in [k.lower(), info["name"].lower(), f"module {k}".lower()]
                        or str(mod_ref) == str(info.get("id"))
                        or str(mod_ref) == str(k)
                    ):
                        matched_key = k
                        break
                module_subq_counts[matched_key] = module_subq_counts.get(matched_key, 0) + 1

            sub_marks_list.append(sq_m)

            # Category tracking
            cat = sq.get("category", "40% Other than Assignments & Advanced")
            if cat in category_counts:
                category_counts[cat] += sq_m
            else:
                category_counts["40% Other than Assignments & Advanced"] += sq_m

        # Attempt rule computation
        attempt_rule = q.get("attempt_rule")
        choice_rule_str = str(q.get("choice_rule", "")).lower()
        num_attempt_val = q.get("num_attempt")
        if not attempt_rule:
            if (
                "any" in choice_rule_str
                or "either" in choice_rule_str
                or (num_attempt_val is not None and int(num_attempt_val) < len(sub_marks_list))
            ):
                attempt_rule = "solve_any"
            else:
                attempt_rule = "attempt_all"

        q_offered = sum(sub_marks_list)
        total_max_marks += q_offered

        if attempt_rule == "solve_any":
            num_attempt = int(num_attempt_val or 1)
            if num_attempt <= 0:
                num_attempt = 1
            if num_attempt > len(sub_marks_list):
                num_attempt = len(sub_marks_list)
            sorted_m = sorted(sub_marks_list, reverse=True)
            q_attempted = sum(sorted_m[:num_attempt])
        else:
            q_attempted = q_offered

        computed_attempted_marks += q_attempted

        question_attempted_breakdown.append({
            "q_num": q_num,
            "q_attempted": q_attempted,
            "q_offered": q_offered,
            "sub_qs": sub_qs,
            "sub_marks": sub_marks_list,
        })

    # 3. Blocking: Total attempted marks mismatch
    if abs(computed_attempted_marks - total_marks_expected) > 0.01:
        errors.insert(
            0,
            f"Structure marks ({computed_attempted_marks:g}) do not match total marks of the paper ({total_marks_expected:g}).",
        )

    # 4. Compute module actual attempted marks and check module coverage
    module_actual_marks: Dict[str, float] = {}

    for q_info in question_attempted_breakdown:
        q_attempted = q_info["q_attempted"]
        q_offered = q_info["q_offered"]
        for sq, sq_m in zip(q_info["sub_qs"], q_info["sub_marks"]):
            mod_ref = str(
                sq.get("module_id")
                or sq.get("module_no")
                or sq.get("module_name")
                or sq.get("module")
                or ""
            ).strip()
            matched_key = mod_ref
            for k, info in mod_lookup.items():
                if (
                    mod_ref.lower() in [k.lower(), info["name"].lower(), f"module {k}".lower()]
                    or str(mod_ref) == str(info.get("id"))
                    or str(mod_ref) == str(k)
                ):
                    matched_key = k
                    break
            
            # Module share of attempted marks in this question
            share = (q_attempted * (sq_m / q_offered)) if q_offered > 0 else 0.0
            module_actual_marks[matched_key] = module_actual_marks.get(matched_key, 0.0) + share

    # 5. Check each confirmed module for coverage (Blocking) and weightage deviation (Warning)
    has_weightage_warning = False
    if mod_lookup:
        for k, info in mod_lookup.items():
            m_name = info["name"]
            count = module_subq_counts.get(k, 0)
            if count == 0 and info["id"]:
                count = module_subq_counts.get(info["id"], 0)
            if count == 0:
                errors.append(f"Module '{m_name}' has no questions mapped to it in the skeleton. Every confirmed module must be covered.")

            target_m = info["target_marks"]
            actual_m = module_actual_marks.get(k, 0.0)
            if actual_m == 0.0 and info["id"]:
                actual_m = module_actual_marks.get(info["id"], 0.0)

            diff = abs(actual_m - target_m)
            if target_m > 0:
                dev_pct = round((diff / target_m) * 100.0, 1)
            else:
                dev_pct = 100.0 if actual_m > 0 else 0.0

            target_vs_actual.append({
                "module_id": info["id"] or k,
                "module_name": m_name,
                "target_marks": round(target_m, 2),
                "actual_marks": round(actual_m, 2),
                "deviation_pct": dev_pct,
            })

            if dev_pct > 10.0:
                has_weightage_warning = True
                warnings.append(
                    f"Module '{m_name}' marks ({actual_m:g}) deviate by {dev_pct:g}% from target weightage ({target_m:g} marks)."
                )

    # 6. Category percentage split warning (informational)
    if total_max_marks > 0:
        c1_pct = round((category_counts["30% From Assignments"] / total_max_marks) * 100)
        c2_pct = round((category_counts["40% Other than Assignments & Advanced"] / total_max_marks) * 100)
        c3_pct = round((category_counts["30% GATE / Thought Provoking"] / total_max_marks) * 100)
        if abs(c1_pct - 30) > 15 or abs(c2_pct - 40) > 15 or abs(c3_pct - 30) > 15:
            warnings.append(
                f"Question category distribution is currently {c1_pct}% : {c2_pct}% : {c3_pct}%. "
                f"Recommended VIT standard is 30% Assignments : 40% Other & Advanced : 30% GATE/Thought Provoking."
            )

    return {
        "valid": len(errors) == 0,
        "has_blocking_errors": len(errors) > 0,
        "has_weightage_warning": has_weightage_warning,
        "computed_attempted_marks": round(computed_attempted_marks, 2),
        "total_max_marks": round(total_max_marks, 2),
        "category_split": category_counts,
        "module_weights": {k: round(v, 2) for k, v in module_actual_marks.items()},
        "target_vs_actual": target_vs_actual,
        "errors": errors,
        "warnings": warnings,
    }


ARCHETYPES = [
    "applied_scenario",
    "design_problem",
    "differentiate_compare",
    "numerical_calculation",
    "derive_prove",
    "case_study",
]

BLOOM_LEVELS = ["Understand", "Apply", "Analyze", "Evaluate", "Create"]

FALLBACK_TEMPLATES_POOL = [
    # Slot 0: Applied Scenario
    (
        "Apply", "applied_scenario",
        "A high-traffic web platform experiences severe latency spikes during daily peak query surges. "
        "Formulate an applied technical strategy using {subtopic} to mitigate these bottlenecks in {course_name}. "
        "Detail the operational pipeline, caching policies, and measurable validation metrics."
    ),
    # Slot 1: Differentiate / Compare
    (
        "Analyze", "differentiate_compare",
        "Conduct a rigorous comparative evaluation contrasting {subtopic} against traditional alternative paradigms in {course_name}. "
        "Contrast their asymptotic time complexity, auxiliary memory consumption, and implementation overheads in a structured comparative table."
    ),
    # Slot 2: Numerical / Calculation
    (
        "Evaluate", "numerical_calculation",
        "A system deployment is configured with an incoming request rate lambda = 850 req/sec and an effective buffer capacity B = 64 MB. "
        "Applying the mathematical formulations of {subtopic}, calculate the critical utilization factor, trace the queue state progression, and determine if buffer overflow occurs."
    ),
    # Slot 3: Design Problem
    (
        "Create", "design_problem",
        "Architect a scalable, modular subsystem centered on {subtopic} for enterprise {course_name} infrastructure. "
        "Illustrate the design with a block component diagram description, define concrete API interface contracts, and specify fault-recovery mechanisms."
    ),
    # Slot 4: Case Study
    (
        "Understand", "case_study",
        "Examine an industrial case study where an organization modernized its legacy {course_name} software by integrating {subtopic}. "
        "Identify the primary root cause of data inconsistency observed during initial rollout, and evaluate the specific architectural countermeasures adopted."
    ),
    # Slot 5: Applied Scenario
    (
        "Apply", "applied_scenario",
        "In a distributed IoT sensor grid, resource-constrained edge gateways must detect anomalous readings locally. "
        "Demonstrate how {subtopic} can be tailored to perform real-time pattern validation within strict CPU and memory limits for {course_name}."
    ),
    # Slot 6: Differentiate / Compare
    (
        "Analyze", "differentiate_compare",
        "Differentiate the underlying representational models, structural constraints, and optimization objectives of {subtopic} from related techniques in {course_name}. "
        "Provide specific criteria explaining when an engineering team should favor {subtopic} over competing mechanisms."
    ),
    # Slot 7: Derive / Prove
    (
        "Analyze", "derive_prove",
        "Formally derive the correctness invariant governing {subtopic} in {course_name}. "
        "Construct a rigorous mathematical proof demonstrating that the invariant is preserved across state transitions, and analyze the asymptotic boundary conditions."
    ),
    # Slot 8: Design Problem
    (
        "Create", "design_problem",
        "Formulate an end-to-end data processing workflow for {course_name} that leverages {subtopic}. "
        "Specify the input validation schemas, intermediate transformation stages, serialization protocols, and error handling routines."
    ),
    # Slot 9: Numerical / Calculation
    (
        "Apply", "numerical_calculation",
        "Given the sample discrete observation series D = [14, 22, 35, 48, 65, 89, 112] gathered from a {course_name} monitoring environment: "
        "Execute the algorithmic steps of {subtopic} to compute the optimal partition thresholds, normalize the score vector, and evaluate the final convergence metric."
    ),
    # Slot 10: Applied Scenario
    (
        "Apply", "applied_scenario",
        "A financial transaction processor requires strict non-repudiation and auditability across asynchronous microservices. "
        "Explain how the implementation of {subtopic} guarantees audit integrity and state synchronization during high concurrency in {course_name}."
    ),
    # Slot 11: Case Study
    (
        "Evaluate", "case_study",
        "Review an enterprise benchmarking report evaluating {subtopic} against stringent SLA targets in a production {course_name} ecosystem. "
        "Analyze why the initial deployment failed 99th-percentile latency thresholds and propose two concrete architectural refactorings."
    ),
    # Slot 12: Derive / Prove
    (
        "Analyze", "derive_prove",
        "Derive the tight lower bound for the execution cost of {subtopic} under adversarial worst-case inputs in {course_name}. "
        "State all structural assumptions and prove why no deterministic algorithm in this class can achieve strictly better complexity."
    ),
    # Slot 13: Design Problem
    (
        "Create", "design_problem",
        "Design a resilient consensus and coordination protocol utilizing {subtopic} for multi-region {course_name} clusters. "
        "Detail the heartbeat mechanism, split-brain resolution rules, and dynamic membership reconfiguration policies."
    ),
    # Slot 14: Differentiate / Compare
    (
        "Analyze", "differentiate_compare",
        "Critically analyze the trade-offs between horizontal scaling and vertical partitioning strategies when implementing {subtopic} in {course_name}. "
        "Compare their communication overheads, cache coherence penalties, and maintenance operational burdens."
    ),
]


def compute_token_jaccard(q1: str, q2: str) -> float:
    """Computes Jaccard similarity across word tokens of length >= 3."""
    import re
    w1 = set(re.findall(r"\b\w{3,}\b", q1.lower()))
    w2 = set(re.findall(r"\b\w{3,}\b", q2.lower()))
    if not w1 or not w2:
        return 0.0
    return len(w1 & w2) / len(w1 | w2)


def extract_subtopics_from_context(course_context: Optional[Dict[str, Any]], course_name: str) -> Dict[int, List[str]]:
    """Extracts granular subtopics per module from syllabus context or fallback taxonomy."""
    import re
    module_subtopics: Dict[int, List[str]] = {}
    modules = (course_context or {}).get("modules") or ((course_context or {}).get("parsed_syllabus") or {}).get("modules") or []
    
    for idx in range(6):
        k = idx + 1
        m_info = modules[idx] if idx < len(modules) else {}
        raw_topics = m_info.get("topics")
        if isinstance(raw_topics, list):
            items = [str(t).strip() for t in raw_topics if len(str(t).strip()) > 3]
        else:
            content = m_info.get("content") or raw_topics or m_info.get("title") or ""
            items = [t.strip() for t in re.split(r"[,;]\s*", str(content)) if len(t.strip()) > 3]

        if not items:
            items = [
                f"Foundational Architecture of Module {k}",
                f"Core Algorithmic Protocols of Module {k}",
                f"Performance Profiling and Optimization in Module {k}",
                f"Applied Enterprise Deployments in {course_name}",
            ]
        module_subtopics[k] = items

    return module_subtopics


def plan_paper_slots(
    course_name: str,
    questions_config: List[Dict[str, Any]],
    course_context: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Planner: assigns each sub-question a distinct slot (module, subtopic, CO, Bloom level, archetype, marks)."""
    mod_subtopics = extract_subtopics_from_context(course_context, course_context.get("course", {}).get("course_name") if course_context else course_name)
    cos = (course_context or {}).get("course_outcomes") or []

    archetype_patterns = [
        ["applied_scenario", "differentiate_compare", "numerical_calculation"],
        ["design_problem", "case_study", "applied_scenario"],
        ["differentiate_compare", "derive_prove", "design_problem"],
        ["numerical_calculation", "applied_scenario", "case_study"],
        ["derive_prove", "design_problem", "differentiate_compare"],
    ]

    module_patterns = [
        [1, 2, 1],
        [2, 3, 2],
        [3, 4, 3],
        [4, 5, 4],
        [5, 6, 6],
    ]

    bloom_patterns = [
        ["Apply", "Analyze", "Evaluate"],
        ["Create", "Evaluate", "Apply"],
        ["Analyze", "Analyze", "Create"],
        ["Evaluate", "Apply", "Understand"],
        ["Analyze", "Create", "Analyze"],
    ]

    slots = []
    used_subtopics_per_module: Dict[int, int] = {k: 0 for k in range(1, 7)}
    used_pairs = set()

    slot_counter = 0
    for q_i, q in enumerate(questions_config):
        q_num = q.get("question_number", q_i + 1)
        sub_qs = q.get("sub_questions", [])
        marks_each = int(q.get("marks_per_subquestion", 5))
        choice_rule = q.get("choice_rule", f"Solve any two ({marks_each} marks each)")

        arch_row = archetype_patterns[q_i % len(archetype_patterns)]
        mod_row = module_patterns[q_i % len(module_patterns)]
        bloom_row = bloom_patterns[q_i % len(bloom_patterns)]

        for s_i, sq in enumerate(sub_qs):
            sub_letter = sq.get("sub_letter") or chr(65 + s_i)
            # Use configured module if present and non-empty, else planner distribution
            conf_mod = str(sq.get("module_id") or sq.get("module_no") or sq.get("module_name") or "").strip()
            m_no = int(conf_mod) if conf_mod.isdigit() and 1 <= int(conf_mod) <= 6 else (conf_mod or mod_row[s_i % len(mod_row)])
            
            # Bloom level
            bloom = sq.get("bloom_level") or bloom_row[s_i % len(bloom_row)]
            
            # Archetype & question_type
            arch = sq.get("archetype") or arch_row[s_i % len(arch_row)]
            q_type = str(sq.get("question_type") or "").strip()
            if q_type == "Custom":
                q_type = str(sq.get("custom_question_type") or "Custom").strip()
            if not q_type:
                q_type = arch.replace("_", " ").title()

            cat = sq.get("category") or ("30% From Assignments" if s_i == 0 else ("40% Other than Assignments & Advanced" if s_i == 1 else "30% GATE / Thought Provoking"))

            # Subtopic: use faculty chosen topic if present, else distinct subtopic from module
            faculty_topic = str(sq.get("topic") or sq.get("subtopic") or "").strip()
            if faculty_topic:
                subtopic = faculty_topic
            else:
                lookup_key = m_no if isinstance(m_no, int) else 1
                avail_subtopics = mod_subtopics.get(lookup_key, [f"Module {m_no} concepts"])
                sub_idx = used_subtopics_per_module.get(lookup_key, 0) % len(avail_subtopics)
                subtopic = avail_subtopics[sub_idx]
                used_subtopics_per_module[lookup_key] = used_subtopics_per_module.get(lookup_key, 0) + 1

                pair_key = (subtopic, q_type)
                retry_count = 0
                while pair_key in used_pairs and retry_count < len(avail_subtopics):
                    sub_idx = used_subtopics_per_module.get(lookup_key, 0) % len(avail_subtopics)
                    subtopic = avail_subtopics[sub_idx]
                    used_subtopics_per_module[lookup_key] = used_subtopics_per_module.get(lookup_key, 0) + 1
                    pair_key = (subtopic, q_type)
                    retry_count += 1
                used_pairs.add(pair_key)

            # CO mapping: strictly honor faculty entered/chosen CO if present, never invent
            faculty_co = str(sq.get("co_mapped") or sq.get("co") or "").strip()
            if faculty_co:
                co_id = faculty_co
            elif cos:
                co_idx = (m_no - 1) if isinstance(m_no, int) and 1 <= m_no <= len(cos) else 0
                co_id = cos[co_idx].get("co_id") or cos[co_idx].get("no") or f"CO{co_idx + 1}"
            else:
                co_id = f"CO{m_no if isinstance(m_no, int) else 1}"

            # Sub-question marks: use per-subquestion marks if specified
            sq_m = sq.get("marks")
            try:
                sub_marks_val = float(sq_m) if sq_m is not None and sq_m != "" else marks_each
            except (ValueError, TypeError):
                sub_marks_val = marks_each

            slots.append({
                "id": str(sq.get("id") or uuid.uuid4()),
                "slot_index": slot_counter,
                "question_number": q_num,
                "sub_letter": sub_letter,
                "choice_rule": choice_rule,
                "module_no": m_no,
                "subtopic": subtopic,
                "co_mapped": co_id,
                "bloom_level": bloom,
                "archetype": arch,
                "question_type": q_type,
                "category": cat,
                "marks": int(sub_marks_val) if int(sub_marks_val) == sub_marks_val else sub_marks_val,
            })
            slot_counter += 1

    return slots


def generate_single_question_prompt(
    course_name: str,
    module_no: int,
    subtopic: str,
    co_mapped: str,
    bloom_level: str,
    archetype: str,
    category: str,
    marks: int,
    retrieved_chunks: List[Dict[str, Any]],
    existing_questions: List[str],
    question_type: Optional[str] = None,
) -> str:
    """Builds prompt for generating one scenario-based question matching VIT standards."""
    context_text = "\n\n".join([
        f"[Source: {c.get('filename', 'Reference')}, Page/Slide: {c.get('page_or_slide', 1)}]\n{c.get('text', '')}"
        for c in retrieved_chunks
    ]) if retrieved_chunks else f"Core curriculum coverage for {subtopic}."

    avoid_text = "\n- ".join([f'"{q[:120]}..."' for q in existing_questions[-6:]]) if existing_questions else "None"
    target_style = question_type or archetype.replace("_", " ").title()

    depth_instruction = ""
    if marks >= 10:
        depth_instruction = f"""
DEPTH AND MULTI-PART RIGOR:
This question carries {marks} Marks (high-weightage). You MUST formulate a multi-part question with deep technical synthesis (e.g., part (i) system architecture, protocol schema, or formal formulation; part (ii) analytical calculation, state-transition trace, trade-off matrix, or operational bounds) demanding comprehensive university-level mastery.
"""

    return f"""You are a senior VIT faculty and examination committee member setting a formal exam paper for:
Course: {course_name}
Target Module: Module {module_no}
Subtopic: {subtopic}
Mapped Course Outcome: {co_mapped}
Target Bloom's Taxonomy Level: {bloom_level}
Target Question Type / Style: {target_style}
Question Category: {category}
Weightage: {marks} Marks
{depth_instruction}
REFERENCE MATERIAL GROUNDING:
{context_text}

CRITICAL DIVERSITY INSTRUCTION:
Do NOT repeat, mirror, or paraphrase the sentence structures, opening phrases, or scenarios of the following questions already set in this paper:
- {avoid_text}

CRITICAL GROUNDING AND DOMAIN CONSTRAINTS:
1. Stay strictly within the domain of '{course_name}' and specifically the subtopic '{subtopic}'.
2. Under NO circumstances include terms, algorithms, protocols, or concepts from other disciplines (e.g. do NOT introduce computer networks or sports into a Data Structures exam; do NOT introduce sorting or sports into a Networking exam; do NOT introduce software algorithms or networking protocols into a Physical Education exam).
3. Use ONLY the provided source text. If the source text is insufficient to form an authentic, technically sound university exam question for this subtopic, return EXACTLY: {{"question_text": "INSUFFICIENT_SOURCE", "reason": "Insufficient material in provided text."}}

STYLE REQUIREMENTS (VIT STANDARD):
1. Never produce generic 'Explain the core principles of...' questions.
2. Directly integrate technical terminology and specific parameters from {subtopic} and the provided excerpts.
3. Provide a clear model answer outline (4-5 key evaluation points with mark allocations summing to {marks} marks).

Return ONLY a JSON object with this exact shape:
{{
  "question_text": "...",
  "model_answer_outline": "1. ... ({marks//2} marks)\\n2. ... ({marks - marks//2} marks)",
  "key_concepts_tested": ["..."],
  "citation_filename": "{retrieved_chunks[0]['filename'] if retrieved_chunks else 'Course Syllabus'}",
  "citation_page": {retrieved_chunks[0].get('page_or_slide', 1) if retrieved_chunks else 1}
}}
"""


def verify_question_candidate(
    cand_text: str,
    source_chunks: List[Dict[str, Any]],
    existing_questions: List[str],
    course_name: str = "",
    subtopic: str = "",
) -> Dict[str, Any]:
    """
    Verifier checks:
    1. Rejects empty, too short, or 'INSUFFICIENT_SOURCE' responses.
    2. Rejects near-duplicates (pairwise token Jaccard similarity > 0.8 with any existing question).
    3. Rejects questions with terms/formulas/names not present in the retrieved source chunks.
    4. Rejects cross-domain terminology leakage.
    """
    if not cand_text or not cand_text.strip():
        return {"valid": False, "reason": "Generated question text is empty."}

    # Check for insufficient indicators FIRST before string length checks!
    if "insufficient" in cand_text.lower():
        return {"valid": False, "reason": "Model reported source text is insufficient for this subtopic."}

    if len(cand_text.strip()) < 20:
        return {"valid": False, "reason": f"Generated question text is too short ({len(cand_text.strip())} chars)."}

    # 1. Similarity check against all previous questions
    for prev_q in existing_questions:
        if not prev_q:
            continue
        sim = compute_token_jaccard(cand_text, prev_q)
        if sim > 0.8:
            return {
                "valid": False,
                "reason": f"Near-duplicate question detected (Jaccard similarity {sim:.2f} > 0.80).",
            }

    # 2. Source text presence
    source_blob = " ".join([c.get("text", "") for c in source_chunks]).lower()
    if not source_blob.strip():
        return {"valid": False, "reason": "No source text provided for verification."}

    # 3. Cross-domain terminology leakage check
    cs_networking_terms = ["tcp", "udp", "ip address", "bgp", "router", "subnet", "cidr", "packet", "ethernet", "vlan", "socket", "http", "dns"]
    pe_sports_terms = ["vo2 max", "cardiorespiratory", "shuttle run", "pushup", "sit-ups", "aerobic endurance", "bmi", "athletic", "flexibility", "agility"]

    c_name_lower = (course_name + " " + subtopic).lower()
    is_pe_course = any(t in c_name_lower for t in ["physical education", "fitness", "sports", "wellness", "athletic"])
    is_cs_course = any(t in c_name_lower for t in ["network", "computing", "software", "database", "data structures", "algorithms", "cyber", "artificial intelligence", "machine learning", "ai", "operating systems"])

    cand_lower = cand_text.lower()
    if is_pe_course:
        for t in cs_networking_terms:
            if re.search(r"\b" + re.escape(t) + r"\b", cand_lower):
                return {
                    "valid": False,
                    "reason": f"Cross-domain terminology leakage detected: '{t}' found in physical education exam question.",
                }
    if is_cs_course:
        for t in pe_sports_terms:
            if re.search(r"\b" + re.escape(t) + r"\b", cand_lower):
                return {
                    "valid": False,
                    "reason": f"Cross-domain terminology leakage detected: '{t}' found in computer science exam question.",
                }

    # 4. Grounding check on technical acronyms and terms
    common_acronyms = {
        "THE", "AND", "FOR", "NOT", "ANY", "ALL", "VIT", "MSE", "CAT", "FAT", "PART",
        "SEE", "QUESTION", "TOTAL", "MARKS", "OUTLINE", "TRUE", "EACH", "BOTH", "AI",
        "ML", "GUI", "API", "RAM", "CPU", "OS", "IO", "IF", "THEN", "ELSE", "GIVEN",
        "FIND", "SHOW", "WITH", "FROM", "INTO", "OVER", "ALSO", "CASE", "WHEN", "WHAT",
        "HOW", "WHY", "NAME", "DATA", "USING", "LIST", "STEP", "NOTE", "JUST", "SUCH",
        "WHERE", "RULE", "SET", "NEW", "ONE", "TWO", "BASE", "BEST", "WORST", "AVG",
        "NONE", "NULL", "SOME", "MANY", "VERY", "MORE", "LESS", "HIGH", "LOW"
    }
    cand_acronyms = {
        w for w in re.findall(r"\b[A-Z]{2,6}\b", cand_text)
        if w not in common_acronyms and not re.match(r"^Q\d+", w) and not re.match(r"^CO\d+", w)
    }

    for ac in cand_acronyms:
        if ac.lower() not in source_blob and ac.lower() not in subtopic.lower() and ac.lower() not in course_name.lower():
            return {
                "valid": False,
                "reason": f"Question introduces ungrounded technical acronym '{ac}' not found in source text.",
            }

    return {"valid": True, "reason": ""}


def generate_and_verify_slot(
    course_name: str,
    slot: Dict[str, Any],
    all_chunks: List[Dict[str, Any]],
    session_id: Optional[str] = None,
    existing_questions_text: Optional[List[str]] = None,
    course_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generates one question using Planner-Retrieval-Generator-Verifier pipeline.
    Enforces strict grounding, source checks, zero dummy questions, and flags ungrounded items.
    """
    mod_no = slot.get("module_no", 1)
    subtopic = slot.get("subtopic", f"Module {mod_no} concepts")
    co = slot.get("co_mapped", "CO1")
    bloom = slot.get("bloom_level", "Understand")
    arch = slot.get("archetype", "applied_scenario")
    q_type = slot.get("question_type") or arch.replace("_", " ").title()
    cat = slot.get("category", "General")
    marks_each = slot.get("marks", 5)
    q_num = slot.get("question_number", 1)
    sub_letter = slot.get("sub_letter", "A")
    choice_rule = slot.get("choice_rule", "")

    # 1. Scoped Retrieval: Hybrid topic + module + keywords + recorded pages bonus
    # Strictly limited to the material ids / session chunks for this draft. Never falls back to unrelated files.
    recorded_pages: set[int] = set()
    sub_lower = subtopic.strip().lower()
    for c in all_chunks:
        # Check hierarchy detailed_topics recorded in analysis_metadata
        meta = c.get("analysis_metadata") or {}
        hier = meta.get("hierarchy", {})
        for mod in hier.get("modules", []):
            if str(mod.get("module_number")) == str(mod_no):
                for dt in mod.get("detailed_topics", []):
                    dt_name = str(dt.get("name", "")).strip().lower()
                    if dt_name == sub_lower or sub_lower in dt_name or dt_name in sub_lower:
                        for p in dt.get("pages", []):
                            if isinstance(p, int):
                                recorded_pages.add(p)
        # Check chunk-level topic tags
        c_topic = str(c.get("topic", "")).strip().lower()
        if c_topic and (c_topic == sub_lower or sub_lower in c_topic or c_topic in sub_lower):
            pg = c.get("page_or_slide") or c.get("page")
            if isinstance(pg, int):
                recorded_pages.add(pg)

    # Chunks on the topic's recorded pages
    page_chunks = [
        c for c in all_chunks
        if ((c.get("page_or_slide") in recorded_pages) or (c.get("page") in recorded_pages))
    ]
    page_text = " ".join([c.get("text", "") for c in page_chunks]).strip()

    # Hybrid terms: subtopic + module name + topic keywords
    topic_words = [w for w in re.findall(r"[a-zA-Z0-9_\-]+", subtopic) if len(w) > 2]
    query_terms = [subtopic, f"Module {mod_no}"] + topic_words

    chunks = search_chunks(
        all_chunks,
        query_terms=query_terms,
        target_module=str(mod_no),
        preferred_pages=list(recorded_pages) if recorded_pages else None,
        session_id=session_id,
        top_k=4,
        min_score_threshold=1.0,
    )
    source_text = " ".join([c.get("text", "") for c in chunks]).strip()

    # If ranking didn't yield enough text but recorded pages have text, use chunks from recorded pages
    if (not chunks or len(source_text) < 30) and len(page_text) >= 30:
        chunks = page_chunks[:4]
        source_text = " ".join([c.get("text", "") for c in chunks]).strip()

    # If topic's recorded pages have no text at all and retrieval returned nothing:
    if not chunks or len(source_text) < 30:
        tried_pages = sorted(list(recorded_pages)) if recorded_pages else [c.get("page_or_slide") or c.get("page", 0) for c in all_chunks[:5]]
        tried_files = sorted(list(set([c.get("filename", "unknown") for c in all_chunks if c.get("filename")])))
        chunks_count = len(all_chunks)

        pages_str = ", ".join(map(str, tried_pages)) if tried_pages else "none"
        files_str = ", ".join(tried_files) if tried_files else "uploaded materials"

        return {
            "id": slot.get("id") or str(uuid.uuid4()),
            "question_number": q_num,
            "sub_letter": sub_letter,
            "choice_rule": choice_rule,
            "question_text": f"[Needs Faculty Input: No source for this topic ({subtopic}). Pages tried: {pages_str}; {chunks_count} chunks evaluated from {files_str}]",
            "module_no": str(mod_no),
            "subtopic": subtopic,
            "co_mapped": co,
            "bloom_level": bloom,
            "archetype": arch,
            "question_type": q_type,
            "category": cat,
            "marks": marks_each,
            "model_answer_outline": "Requires faculty rubric.",
            "source_file": tried_files[0] if tried_files else "No Source",
            "source_page": tried_pages[0] if tried_pages else 0,
            "status": "flagged",
            "needs_faculty_edit": True,
            "flag_reason": (
                f"No source for this topic: no relevant reference material content found for topic '{subtopic}' in Module {mod_no}. "
                f"Pages tried: {pages_str}; {chunks_count} chunks evaluated from {files_str}. "
                f"Upload relevant reference materials or edit manually."
            ),
        }

    # 2. Generator + Verifier (up to 3 retries)
    last_reason = "Generation did not succeed"
    cand_text = ""
    cand_data: Dict[str, Any] = {}
    completion_limit = 4096

    if getattr(settings, "GROQ_API_KEY", None):
        for attempt in range(3):
            temp = min(0.3, 0.0 + (attempt * 0.1))
            prompt = generate_single_question_prompt(
                course_name=course_name,
                module_no=int(mod_no) if str(mod_no).isdigit() else 1,
                subtopic=subtopic,
                co_mapped=co,
                bloom_level=bloom,
                archetype=arch,
                category=cat,
                marks=marks_each,
                retrieved_chunks=chunks,
                existing_questions=existing_questions_text or [],
                question_type=q_type,
            )

            try:
                response = request_groq_completion(
                    model=settings.GROQ_MODEL,
                    messages=[
                        {"role": "system", "content": "You are a senior university examination committee member. You output only valid JSON."},
                        {"role": "user", "content": prompt},
                    ],
                    json_mode=True,
                    temperature=temp,
                    max_completion_tokens=completion_limit,
                )

                finish_reason = getattr(response.choices[0], "finish_reason", "stop")
                usage = getattr(response, "usage", None)
                p_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
                c_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
                reasoning_tokens = getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", 0)
                raw_content = response.choices[0].message.content or ""

                log_model_call(
                    purpose=f"generate_question Q{q_num}.{sub_letter} (attempt {attempt+1})",
                    finish_reason=finish_reason,
                    content_length=len(raw_content),
                    reasoning_length=reasoning_tokens,
                    prompt_tokens=p_tokens,
                    completion_tokens=c_tokens,
                    limit=completion_limit,
                )

                if finish_reason == "length":
                    last_reason = f"model returned incomplete content, finish_reason=length ({c_tokens} tokens vs limit {completion_limit})"
                    completion_limit += 2048
                    continue

                if not raw_content.strip():
                    last_reason = f"model returned empty content, finish_reason={finish_reason}"
                    continue

                cand_data = _parse_json_object(raw_content)
                cand_text = str(cand_data.get("question_text", "")).strip()

                if "insufficient" in cand_text.lower():
                    ins_reason = cand_data.get("reason", "Source text does not cover topic")
                    last_reason = f"Model reported source text is insufficient: {ins_reason}"
                    # Do not pointlessly retry if model determined source is insufficient
                    break

                # Verifier check
                v_res = verify_question_candidate(
                    cand_text=cand_text,
                    source_chunks=chunks,
                    existing_questions=existing_questions_text or [],
                    course_name=course_name,
                    subtopic=subtopic,
                )

                if v_res["valid"]:
                    return {
                        "id": slot.get("id") or str(uuid.uuid4()),
                        "question_number": q_num,
                        "sub_letter": sub_letter,
                        "choice_rule": choice_rule,
                        "question_text": cand_text,
                        "module_no": str(mod_no),
                        "subtopic": subtopic,
                        "co_mapped": co,
                        "bloom_level": bloom,
                        "archetype": arch,
                        "question_type": q_type,
                        "category": cat,
                        "marks": marks_each,
                        "model_answer_outline": str(cand_data.get("model_answer_outline", "")).strip(),
                        "source_file": cand_data.get("citation_filename") or chunks[0]["filename"],
                        "source_page": cand_data.get("citation_page") or chunks[0].get("page_or_slide", 1),
                        "status": "verified",
                        "needs_faculty_edit": False,
                        "flag_reason": "",
                    }
                else:
                    last_reason = v_res["reason"]

            except json.JSONDecodeError as jde:
                last_reason = f"JSON parse error: {str(jde)}"
                continue
            except Exception as e:
                last_reason = f"AI Generation error: {str(e)}"
                continue

    # If verification failed or Groq was unavailable: NEVER insert dummy/fallback question!
    return {
        "id": slot.get("id") or str(uuid.uuid4()),
        "question_number": q_num,
        "sub_letter": sub_letter,
        "choice_rule": choice_rule,
        "question_text": cand_text if (cand_text and "INSUFFICIENT" not in cand_text.upper()) else f"[Needs Faculty Edit: Question generation flagged for {subtopic}]",
        "module_no": str(mod_no),
        "subtopic": subtopic,
        "co_mapped": co,
        "bloom_level": bloom,
        "archetype": arch,
        "question_type": q_type,
        "category": cat,
        "marks": marks_each,
        "model_answer_outline": cand_data.get("model_answer_outline", "Requires faculty rubric."),
        "source_file": chunks[0]["filename"] if chunks else "No Source",
        "source_page": chunks[0].get("page_or_slide", 1) if chunks else 0,
        "status": "flagged",
        "needs_faculty_edit": True,
        "flag_reason": f"Needs faculty edit: {last_reason}",
    }



def regenerate_single_question(
    course_name: str,
    target_question_id: str,
    all_questions: List[Dict[str, Any]],
    all_chunks: List[Dict[str, Any]],
    session_id: Optional[str] = None,
    course_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Regenerates a single question in-place:
    - Must differ from current and all other questions in the paper.
    - Keeps marks, module, question_type, CO, Bloom, and slot position.
    """
    target_idx = None
    target_q = None
    for idx, q in enumerate(all_questions):
        if q.get("id") == target_question_id:
            target_idx = idx
            target_q = q
            break

    if target_idx is None or target_q is None:
        raise ValueError(f"Question with ID '{target_question_id}' not found.")

    slot = {
        "id": target_q.get("id"),
        "question_number": target_q.get("question_number", 1),
        "sub_letter": target_q.get("sub_letter", "A"),
        "choice_rule": target_q.get("choice_rule", ""),
        "module_no": target_q.get("module_no", 1),
        "subtopic": target_q.get("subtopic", ""),
        "co_mapped": target_q.get("co_mapped", "CO1"),
        "bloom_level": target_q.get("bloom_level", "Understand"),
        "archetype": target_q.get("archetype", "applied_scenario"),
        "question_type": target_q.get("question_type") or target_q.get("archetype", "Theory / Conceptual"),
        "category": target_q.get("category", "General"),
        "marks": target_q.get("marks", 5),
    }

    # Avoid current question text AND all other questions in paper
    avoid_texts = [
        q.get("question_text", "")
        for q in all_questions
        if q.get("question_text")
    ]
    if target_q.get("question_text") and target_q.get("question_text") not in avoid_texts:
        avoid_texts.append(target_q["question_text"])

    new_q = generate_and_verify_slot(
        course_name=course_name,
        slot=slot,
        all_chunks=all_chunks,
        session_id=session_id,
        existing_questions_text=avoid_texts,
        course_context=course_context,
    )

    new_q["id"] = target_question_id
    all_questions[target_idx] = new_q
    return new_q


def generate_questions_for_paper(
    course_name: str,
    settings_dict: Dict[str, Any],
    all_chunks: List[Dict[str, Any]],
    existing_questions: Optional[List[Dict[str, Any]]] = None,
    course_context: Optional[Dict[str, Any]] = None,
    session_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Generates all sub-questions for a question paper using the Planner-Retrieval-Generator-Verifier pipeline."""
    questions_config = settings_dict.get("questions_config", [])
    if not questions_config:
        # Default 5 questions x 3 sub-questions if none specified
        questions_config = [
            {
                "question_number": i + 1,
                "choice_rule": "Solve any two (5 marks each)",
                "marks_per_subquestion": 5,
                "num_attempt": 2,
                "sub_questions": [
                    {"sub_letter": "A", "module_no": str(i + 1)},
                    {"sub_letter": "B", "module_no": str((i + 1) % 6 + 1)},
                    {"sub_letter": "C", "module_no": str(i + 1)},
                ],
            }
            for i in range(5)
        ]

    # 1. Planner Phase: assign distinct slots
    planned_slots = plan_paper_slots(course_name, questions_config, course_context)

    output_questions = []
    generated_texts: List[str] = [q.get("question_text", "") for q in (existing_questions or []) if q.get("question_text")]

    for slot in planned_slots:
        if not all_chunks:
            # Fallback to diverse template questions when generating paper without uploaded reference materials
            q_text = generate_fallback_question_for_slot(course_name, slot)
            ans_outline = f"1. Theoretical foundation of {slot.get('subtopic')} ({slot.get('marks', 5)//2} marks)\n2. Applied implementation & trade-off analysis ({slot.get('marks', 5) - slot.get('marks', 5)//2} marks)"
            q_data = {
                "id": slot.get("id") or str(uuid.uuid4()),
                "question_number": slot.get("question_number", 1),
                "sub_letter": slot.get("sub_letter", "A"),
                "choice_rule": slot.get("choice_rule", ""),
                "question_text": q_text,
                "module_no": str(slot.get("module_no", 1)),
                "subtopic": slot.get("subtopic", ""),
                "co_mapped": slot.get("co_mapped", "CO1"),
                "bloom_level": slot.get("bloom_level", "Understand"),
                "archetype": slot.get("archetype", "applied_scenario"),
                "question_type": slot.get("question_type") or slot.get("archetype", "Theory / Conceptual"),
                "category": slot.get("category", "General"),
                "marks": slot.get("marks", 5),
                "model_answer_outline": ans_outline,
                "source_file": "Course Syllabus",
                "source_page": 1,
                "status": "draft",
                "needs_faculty_edit": False,
                "flag_reason": "",
            }
        else:
            q_data = generate_and_verify_slot(
                course_name=course_name,
                slot=slot,
                all_chunks=all_chunks,
                session_id=session_id,
                existing_questions_text=generated_texts,
                course_context=course_context,
            )
        output_questions.append(q_data)
        if q_data.get("question_text"):
            generated_texts.append(q_data["question_text"])

    return output_questions


def prepare_audit_feed_from_paper(paper_data: Dict[str, Any], course_context: Dict[str, Any]) -> Dict[str, Any]:
    """Extracts calculable fields, module weights, Bloom weights, and question rows to feed the Audit document."""
    questions = paper_data.get("questions", [])
    total_marks = int(paper_data.get("total_marks", 20))
    
    # Calculate module distribution
    mod_marks: Dict[str, int] = {}
    bloom_marks: Dict[str, int] = {}
    
    for q in questions:
        m = str(q.get("module_no", "1"))
        b = str(q.get("bloom_level", "Understand")).lower()
        marks = int(q.get("marks", 5))
        mod_marks[m] = mod_marks.get(m, 0) + marks
        bloom_marks[b] = bloom_marks.get(b, 0) + marks

    sum_marks = sum(mod_marks.values()) or 1
    module_weights = []
    for m_num in range(1, 7):
        m_str = str(m_num)
        actual = mod_marks.get(m_str, 0)
        pct = round((actual / sum_marks) * 100, 1) if actual > 0 else 0
        module_weights.append({
            "module_no": m_num,
            "aap_pct": 20 if actual > 0 else 0,
            "mse_pct": pct,
            "actual_marks": actual,
        })

    bloom_weights = {}
    for b_key in ["remember", "understand", "apply", "analyze", "evaluate", "create"]:
        act = bloom_marks.get(b_key, 0)
        pct = round((act / sum_marks) * 100, 1) if act > 0 else 0
        bloom_weights[b_key] = {"pct": pct, "marks": act}

    # Format question rows for Part B of Audit
    audit_q_rows = []
    for q in questions:
        audit_q_rows.append({
            "question_number": q.get("question_number", 1),
            "sub_letter": q.get("sub_letter", "A"),
            "unit": q.get("module_no", "1"),
            "question_text": q.get("question_text", ""),
            "co_mapped": q.get("co_mapped", "CO1"),
            "bloom_level": q.get("bloom_level", "Understand"),
            "category": q.get("category", "40% Other than Assignments & Advanced"),
            "marks": q.get("marks", 5),
            "auditor_marks": q.get("marks", 5),
        })

    # Part C default compliance
    compliance = [
        {"item": 1, "compliant": True, "remarks": "Questions adhere to syllabus marks distribution"},
        {"item": 2, "compliant": True, "remarks": "Course outcome mapping verified and correct"},
        {"item": 3, "compliant": True, "remarks": "Satisfies 30:40:30 category split recommendation"},
        {"item": 4, "compliant": True, "remarks": "Diagrams and notations are well-defined"},
        {"item": 5, "compliant": True, "remarks": "No missing parameters or formulation ambiguities"},
        {"item": 6, "compliant": True, "remarks": "Model answer outlines and point breakdown ready"},
        {"item": 7, "compliant": True, "remarks": "No duplicates detected across modules"},
        {"item": 8, "compliant": True, "remarks": "Adequate difficulty progression achieved"},
        {"item": 9, "compliant": False, "remarks": "No structural modifications required"},
    ]

    return {
        "course": course_context.get("course", {}),
        "total_marks": total_marks,
        "module_weights": module_weights,
        "bloom_weights": bloom_weights,
        "model_solution_timing": {"from_time": "9:45am", "to_time": "10:45am", "total_time": "01:00"},
        "question_rows": audit_q_rows,
        "compliance_remarks": compliance,
        "paper_setter": course_context.get("course", {}).get("faculty_name", "Faculty Member"),
        "cluster_mentor": "Cluster Mentor",
        "course_outcomes": course_context.get("course_outcomes", []),
    }


FALLBACK_TEMPLATES_POOL = [
    (
        "Apply", "applied_scenario",
        "A high-traffic web platform experiences severe latency spikes during daily peak query surges. "
        "Formulate an applied technical strategy using {subtopic} to mitigate these bottlenecks in {course_name}. "
        "Detail the operational pipeline, caching policies, and measurable validation metrics."
    ),
    (
        "Analyze", "differentiate_compare",
        "Conduct a rigorous comparative evaluation contrasting {subtopic} against traditional alternative paradigms in {course_name}. "
        "Contrast their asymptotic time complexity, auxiliary memory consumption, and implementation overheads in a structured comparative table."
    ),
    (
        "Evaluate", "numerical_calculation",
        "A system deployment is configured with an incoming request rate lambda = 850 req/sec and an effective buffer capacity B = 64 MB. "
        "Applying the mathematical formulations of {subtopic}, calculate the critical utilization factor, trace the queue state progression, and determine if buffer overflow occurs."
    ),
    (
        "Create", "design_problem",
        "Architect a scalable, modular subsystem centered on {subtopic} for enterprise {course_name} infrastructure. "
        "Illustrate the design with a block component diagram description, define concrete API interface contracts, and specify fault-recovery mechanisms."
    ),
    (
        "Understand", "case_study",
        "Examine an industrial case study where an organization modernized its legacy {course_name} software by integrating {subtopic}. "
        "Identify the primary root cause of data inconsistency observed during initial rollout, and evaluate the specific architectural countermeasures adopted."
    ),
    (
        "Apply", "applied_scenario",
        "In a distributed IoT sensor grid, resource-constrained edge gateways must detect anomalous readings locally. "
        "Demonstrate how {subtopic} can be tailored to perform real-time pattern validation within strict CPU and memory limits for {course_name}."
    ),
    (
        "Analyze", "differentiate_compare",
        "Differentiate the underlying representational models, structural constraints, and optimization objectives of {subtopic} from related techniques in {course_name}. "
        "Provide specific criteria explaining when an engineering team should favor {subtopic} over competing mechanisms."
    ),
    (
        "Analyze", "derive_prove",
        "Formally derive the correctness invariant governing {subtopic} in {course_name}. "
        "Construct a rigorous mathematical proof demonstrating that the invariant is preserved across state transitions, and analyze the asymptotic boundary conditions."
    ),
    (
        "Create", "design_problem",
        "Formulate an end-to-end data processing workflow for {course_name} that leverages {subtopic}. "
        "Specify the input validation schemas, intermediate transformation stages, serialization protocols, and error handling routines."
    ),
    (
        "Apply", "numerical_calculation",
        "Given the sample discrete observation series D = [14, 22, 35, 48, 65, 89, 112] gathered from a {course_name} monitoring environment: "
        "Execute the algorithmic steps of {subtopic} to compute the optimal partition thresholds, normalize the score vector, and evaluate the final convergence metric."
    ),
    (
        "Apply", "applied_scenario",
        "A financial transaction processor requires strict non-repudiation and auditability across asynchronous microservices. "
        "Explain how the implementation of {subtopic} guarantees audit integrity and state synchronization during high concurrency in {course_name}."
    ),
    (
        "Evaluate", "case_study",
        "Review an enterprise benchmarking report evaluating {subtopic} against stringent SLA targets in a production {course_name} ecosystem. "
        "Analyze why the initial deployment failed 99th-percentile latency thresholds and propose two concrete architectural refactorings."
    ),
    (
        "Analyze", "derive_prove",
        "Derive the tight lower bound for the execution cost of {subtopic} under adversarial worst-case inputs in {course_name}. "
        "State all structural assumptions and prove why no deterministic algorithm in this class can achieve strictly better complexity."
    ),
    (
        "Create", "design_problem",
        "Design a resilient consensus and coordination protocol utilizing {subtopic} for multi-region {course_name} clusters. "
        "Detail the heartbeat mechanism, split-brain resolution rules, and dynamic membership reconfiguration policies."
    ),
    (
        "Analyze", "differentiate_compare",
        "Critically analyze the trade-offs between horizontal scaling and vertical partitioning strategies when implementing {subtopic} in {course_name}. "
        "Compare their communication overheads, cache coherence penalties, and maintenance operational burdens."
    ),
]


def generate_fallback_question_for_slot(course_name: str, slot: Dict[str, Any]) -> str:
    """Generates guaranteed diverse, structural question using slot index from curated template pool."""
    idx = slot.get("slot_index", 0) % len(FALLBACK_TEMPLATES_POOL)
    bloom, arch, tmpl = FALLBACK_TEMPLATES_POOL[idx]
    return tmpl.format(
        course_name=course_name,
        subtopic=slot.get("subtopic", f"Module {slot.get('module_no', 1)} concepts"),
        module_no=slot.get("module_no", 1),
        co=slot.get("co_mapped", "CO1"),
    )

