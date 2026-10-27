"""
Auditable Curriculum Mapping Engine.
Provides a deterministic, single-source-of-truth evidence chain:
CO -> Learning Outcome (LO) -> Performance Indicator (PI) -> PO/PSO.

Core rules:
1. Every module has LOs (LO n.k).
2. Each LO carries tags: (PI x.y.z, ...) (COa, COb).
3. All tables across all documents (AAP 1.b, 1.c, 1.d, 1.e, 2.a, Detailed Syllabus, Handbook, Annexure)
   are DERIVED deterministically from this approved chain.
4. Aggregation modes:
   - Option B (default until confirmed): Level 1/2/3 based on the share of supporting LOs:
     share > 0.60 -> Level 3 (Substantial)
     share > 0.25 -> Level 2 (Moderate)
     share > 0.00 -> Level 1 (Slight)
     share == 0.00 -> "-"
   - Option A: Hours-weighted (value = sum of module_hours / count_LOs_in_module for each supporting LO,
     shown as round(value)/total_course_hours).
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from app.services.catalogue_service import get_catalogue, has_catalogue
from app.services.generators.base_generator import get_canonical_modules

BLOOM_LEVELS_RANK = {
    "remember": 1,
    "understand": 2,
    "apply": 3,
    "analyze": 4,
    "evaluate": 5,
    "create": 6,
}

# Template sample matrices to detect and block sample leakage
TEMPLATE_SAMPLE_PO_CELLS = {
    ("CO1", "PO1"): "10/45",
    ("CO1", "PO2"): "1/45",
    ("CO1", "PO5"): "1/45",
    ("CO2", "PO1"): "2/45",
    ("CO2", "PO2"): "10/45",
}
TEMPLATE_SAMPLE_PSO_CELLS = {
    ("CO1", "PSO1"): "11/45",
    ("CO1", "PSO2"): "1/45",
    ("CO2", "PSO1"): "12/45",
    ("CO3", "PSO1"): "11/45",
    ("CO3", "PSO2"): "2/45",
}


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def draft_evidence_chain(
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Drafts an auditable evidence chain for the course from syllabus modules and COs.
    Uses ONLY catalogue PIs. Every suggested link includes a one-line reason.
    """
    course_context = course_context or {}
    course_info = course_context.get("course", {}) if isinstance(course_context, dict) else {}
    program_name = (course_info.get("program") if isinstance(course_info, dict) else None) or course_context.get("program") or "General"
    modules = get_canonical_modules(course_context)
    cos = course_context.get("course_outcomes") or []

    # Format COs
    co_records: List[Dict[str, Any]] = []
    for i, co in enumerate(cos):
        co_id = f"CO{i+1}"
        stmt = co.get("statement") or co.get("text") or f"Competence in Course Outcome {i+1}"
        blooms = co.get("blooms_level") or co.get("bloom_level") or "apply"
        co_records.append({
            "co_id": co_id,
            "statement": stmt,
            "blooms_level": str(blooms).lower(),
        })
    if not co_records:
        # Fallback to 6 standard COs if syllabus lacked explicit outcomes
        for i in range(1, 7):
            co_records.append({
                "co_id": f"CO{i}",
                "statement": f"Apply concepts and engineering workflows of Course Outcome {i}.",
                "blooms_level": "apply",
            })

    # Available catalogue PIs and POs
    catalogue_pis = catalogue.get("pis", [])
    catalogue_pi_ids = {p["id"] for p in catalogue_pis}
    pis_by_po: Dict[int, List[Dict[str, Any]]] = {}
    for p in catalogue_pis:
        po_n = int(p["po_num"])
        pis_by_po.setdefault(po_n, []).append(p)

    # Draft 2 to 3 Learning Outcomes per module
    lo_items: List[Dict[str, Any]] = []
    for m_idx, mod in enumerate(modules):
        m_num = m_idx + 1
        m_title = mod.get("title", f"Module {m_num}")
        m_hours = int(mod.get("hours", 6))
        topics = mod.get("topics", [])
        if not topics and mod.get("content"):
            topics = [t.strip() for t in re.split(r"[,;\n]\s*", str(mod.get("content"))) if t.strip()]
        if not topics:
            topics = [m_title]

        # Target 2 LOs per module (LO m_num.1, LO m_num.2)
        half = max(1, len(topics) // 2)
        group1 = topics[:half]
        group2 = topics[half:] if len(topics) > 1 else [f"Advanced applications of {m_title}"]

        g1_str = ", ".join(group1[:3])
        g2_str = ", ".join(group2[:3])

        # Match CO: module m_num maps primarily to CO min(m_num, len(co_records))
        primary_co_idx = min(m_idx, len(co_records) - 1)
        primary_co = co_records[primary_co_idx]
        sec_co_idx = (primary_co_idx + 1) % len(co_records) if len(co_records) > 1 else primary_co_idx
        sec_co = co_records[sec_co_idx]

        # Select PIs from catalogue based on Bloom level and topic nature
        # LO 1: Core concepts and mathematical/analytical foundations (PO1/PO2)
        lo1_id = f"{m_num}.1"
        lo1_text = f"Explain the conceptual principles, algorithmic structures, and foundational workflows of {g1_str}."
        lo1_co_ids = [primary_co["co_id"]]
        
        # Pick relevant PIs from catalogue
        po1_pi = next((p["id"] for p in pis_by_po.get(1, []) if p["id"] in catalogue_pi_ids), "1.1.1")
        po2_pi = next((p["id"] for p in pis_by_po.get(2, []) if p["id"] in catalogue_pi_ids), "2.1.1")
        lo1_pi_ids = [po1_pi, po2_pi] if po1_pi != po2_pi else [po1_pi]

        pi_txt_1 = next((p["text"] for p in catalogue_pis if p["id"] == po1_pi), "Engineering Knowledge")
        lo1_reason = f"Quotes {primary_co['co_id']} ('{primary_co['statement'][:40]}...') and PI {po1_pi} ('{pi_txt_1[:45]}...')."

        lo_items.append({
            "id": lo1_id,
            "lo_id": f"LO {lo1_id}",
            "module_num": m_num,
            "module_number": m_num,
            "text": lo1_text,
            "statement": lo1_text,
            "co_ids": lo1_co_ids,
            "co_tags": lo1_co_ids,
            "pi_ids": lo1_pi_ids,
            "pi_tags": lo1_pi_ids,
            "pso_ids": ["PSO1"],
            "pso_tags": ["PSO1"],
            "status": "suggested",
            "reason": lo1_reason,
            "suggestion_reason": lo1_reason,
            "assessment_criteria": None,
        })

        # LO 2: Practical implementation, system modeling, or tool application (PO2/PO3/PO5)
        lo2_id = f"{m_num}.2"
        lo2_text = f"Analyze, implement, and evaluate computational models and engineering solutions using {g2_str}."
        lo2_co_ids = [primary_co["co_id"]]
        if sec_co["co_id"] != primary_co["co_id"] and m_idx >= 2:
            lo2_co_ids.append(sec_co["co_id"])

        po3_pi = next((p["id"] for p in pis_by_po.get(3, []) if p["id"] in catalogue_pi_ids), None)
        po5_pi = next((p["id"] for p in pis_by_po.get(5, []) if p["id"] in catalogue_pi_ids), None)
        chosen_pis = [p for p in [po2_pi, po3_pi or po5_pi] if p and p in catalogue_pi_ids]
        if not chosen_pis:
            chosen_pis = [po1_pi]

        pi_txt_2 = next((p["text"] for p in catalogue_pis if p["id"] == chosen_pis[0]), "Problem Analysis")
        lo2_reason = f"Quotes {primary_co['co_id']} ('{primary_co['statement'][:40]}...') and PI {chosen_pis[0]} ('{pi_txt_2[:45]}...')."

        pso_choice = "PSO2" if "PSO2" in [p["id"] for p in catalogue.get("psos", [])] else "PSO1"
        lo_items.append({
            "id": lo2_id,
            "lo_id": f"LO {lo2_id}",
            "module_num": m_num,
            "module_number": m_num,
            "text": lo2_text,
            "statement": lo2_text,
            "co_ids": lo2_co_ids,
            "co_tags": lo2_co_ids,
            "pi_ids": chosen_pis,
            "pi_tags": chosen_pis,
            "pso_ids": [pso_choice],
            "pso_tags": [pso_choice],
            "status": "suggested",
            "reason": lo2_reason,
            "suggestion_reason": lo2_reason,
            "assessment_criteria": None,
        })

    chain = {
        "program": program_name,
        "aggregation_mode": "option_b",
        "status": "draft",
        "approved": False,
        "needs_review": True,
        "learning_outcomes": lo_items,
    }
    return chain


def _extract_co_ids(lo: Dict[str, Any]) -> List[str]:
    if "co_tags" in lo and lo["co_tags"] is not None:
        return lo["co_tags"]
    return lo.get("co_ids") or []


def _extract_pi_ids(lo: Dict[str, Any]) -> List[str]:
    if "pi_tags" in lo and lo["pi_tags"] is not None:
        return lo["pi_tags"]
    return lo.get("pi_ids") or []


def derive_curriculum_mappings(
    chain: Dict[str, Any],
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
    aggregation_mode: str = "option_b",
) -> Dict[str, Any]:
    """
    Deterministically computes all derived tables from the approved evidence chain.
    Zero hallucination, zero template fallback.
    """
    modules = get_canonical_modules(course_context)
    raw_cos = course_context.get("course_outcomes") or []
    co_keys = [f"CO{i+1}" for i in range(max(len(raw_cos), 6))]

    los: List[Dict[str, Any]] = chain.get("learning_outcomes", [])
    catalogue_pis = {p["id"]: p for p in catalogue.get("pis", [])}
    total_hours = sum(int(m.get("hours", 6)) for m in modules) or 45

    # 1.b: CO to Module(s) mapping
    # Modules whose LOs carry that CO
    co_to_modules_map: Dict[str, List[int]] = {co: [] for co in co_keys}
    for lo in los:
        m_num = int(lo.get("module_num") or lo.get("module_number") or 1)
        for co_id in _extract_co_ids(lo):
            if co_id in co_to_modules_map and m_num not in co_to_modules_map[co_id]:
                co_to_modules_map[co_id].append(m_num)

    co_to_modules_str: Dict[str, str] = {}
    for co_id in co_keys:
        mods = sorted(co_to_modules_map.get(co_id, []))
        if mods:
            co_to_modules_str[co_id] = ", ".join(f"Module {m}" for m in mods)
        else:
            co_to_modules_str[co_id] = "-"

    # 1.c: CO to LO(s) mapping
    co_to_los_map: Dict[str, List[str]] = {co: [] for co in co_keys}
    for lo in los:
        raw_id = lo.get("id") or lo.get("lo_id") or ""
        lo_id = str(raw_id).replace("LO ", "").strip()
        for co_id in _extract_co_ids(lo):
            if co_id in co_to_los_map and lo_id not in co_to_los_map[co_id]:
                co_to_los_map[co_id].append(lo_id)

    co_to_los_str: Dict[str, str] = {}
    for co_id in co_keys:
        lo_list = sorted(co_to_los_map.get(co_id, []), key=lambda x: [int(p) if p.isdigit() else 0 for p in x.split(".")])
        if lo_list:
            co_to_los_str[co_id] = ", ".join(lo_list)
        else:
            co_to_los_str[co_id] = "-"

    # 2.a: PI column per module (union of PIs on that module's LOs, deduplicated)
    module_pis_map: Dict[int, List[str]] = {m_idx + 1: [] for m_idx in range(len(modules))}
    module_los_map: Dict[int, List[Dict[str, Any]]] = {m_idx + 1: [] for m_idx in range(len(modules))}
    used_pi_ids: Set[str] = set()

    for lo in los:
        m_num = int(lo.get("module_num") or lo.get("module_number") or 1)
        module_los_map.setdefault(m_num, []).append(lo)
        for pi_id in _extract_pi_ids(lo):
            clean_pi = str(pi_id).strip()
            if clean_pi:
                used_pi_ids.add(clean_pi)
                if clean_pi not in module_pis_map.get(m_num, []):
                    module_pis_map.setdefault(m_num, []).append(clean_pi)

    module_pis_str: Dict[int, str] = {}
    for m_num, p_list in module_pis_map.items():
        if p_list:
            # Sort PIs numerically: 1.1.1, 1.4.1, 2.1.1
            sorted_pis = sorted(p_list, key=lambda x: [int(p) if p.isdigit() else 0 for p in x.split(".")])
            module_pis_str[m_num] = ", ".join(f"PI {p}" for p in sorted_pis)
        else:
            module_pis_str[m_num] = "-"

    # Module LO formatted rows for AAP 2.a Table 24:
    # "LO n.k: Statement (PI x.y.z) (COa)"
    lo_rows_formatted: Dict[str, str] = {}
    for lo in los:
        lo_id = str(lo.get("id"))
        text = _clean_str(lo.get("text"))
        pi_tags = ", ".join(f"PI {p}" for p in lo.get("pi_ids", []))
        co_tags = ", ".join(str(c) for c in lo.get("co_ids", []))
        tag_str = ""
        if pi_tags and co_tags:
            tag_str = f" ({pi_tags}) ({co_tags})"
        elif pi_tags:
            tag_str = f" ({pi_tags})"
        elif co_tags:
            tag_str = f" ({co_tags})"
        lo_rows_formatted[lo_id] = f"{text}{tag_str}"

    # 1.d CO-PO Matrix & 1.e CO-PSO Matrix
    # Single unified deterministic calculation
    mode = chain.get("aggregation_mode") or aggregation_mode or "option_b"
    co_po_matrix, co_pso_matrix, cell_evidence = calculate_matrices(
        los=los,
        modules=modules,
        co_keys=co_keys,
        total_hours=total_hours,
        mode=mode,
        catalogue_pis=catalogue_pis,
    )

    # Detailed Syllabus: Active Performance Indicators list (only PIs actually used in this course)
    active_pis_list: List[Dict[str, Any]] = []
    sorted_active_pi_ids = sorted(list(used_pi_ids), key=lambda x: [int(p) if p.isdigit() else 0 for p in x.split(".")])
    for pi_id in sorted_active_pi_ids:
        pi_record = catalogue_pis.get(pi_id)
        if pi_record:
            active_pis_list.append(pi_record)
        else:
            active_pis_list.append({
                "id": pi_id,
                "po_num": int(pi_id.split(".")[0]) if pi_id.replace(".", "").isdigit() else 1,
                "text": f"Performance indicator {pi_id}",
                "blooms_level": "apply",
            })

    # Handbook Table 1 (Learning Outcomes & Assessment Criteria)
    handbook_outcomes_criteria: List[Dict[str, Any]] = []
    for lo in los:
        lo_id = lo.get("id")
        text = lo_rows_formatted.get(str(lo_id), _clean_str(lo.get("text")))
        criteria = _clean_str(lo.get("assessment_criteria")) or "NA"
        handbook_outcomes_criteria.append({
            "learning_outcome": f"{lo_id}\t{text}",
            "assessment_criteria": criteria,
        })

    # Annexure (AAP Table 88)
    annexure_criteria: List[Dict[str, Any]] = []
    for lo in los:
        lo_id = lo.get("id")
        text = lo_rows_formatted.get(str(lo_id), _clean_str(lo.get("text")))
        criteria = _clean_str(lo.get("assessment_criteria")) or "NA"
        annexure_criteria.append({
            "lo": f"LO {lo_id}: {text}",
            "criteria": criteria,
            "evaluated_in": "ISA, MSE, ESE",
        })

    return {
        "co_to_modules": co_to_modules_str,
        "co_to_los": co_to_los_str,
        "module_pis": module_pis_str,
        "lo_rows_formatted": lo_rows_formatted,
        "co_po_matrix": co_po_matrix,
        "co_pso_matrix": co_pso_matrix,
        "cell_evidence": cell_evidence,
        "active_pis": active_pis_list,
        "handbook_outcomes_criteria": handbook_outcomes_criteria,
        "annexure_criteria": annexure_criteria,
        "aggregation_mode": mode,
    }


def calculate_matrices(
    los: List[Dict[str, Any]],
    modules: Optional[List[Dict[str, Any]]] = None,
    co_keys: Optional[List[str]] = None,
    total_hours: int = 45,
    mode: str = "option_b",
    catalogue_pis: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, Any]]]]:
    catalogue_pis = catalogue_pis or {}
    modules = modules or []
    co_keys = co_keys or [f"CO{i+1}" for i in range(6)]
    mod_hours_map = {m_idx + 1: int(m.get("hours", 6)) for m_idx, m in enumerate(modules)}
    mod_lo_count_map: Dict[int, int] = {}
    for lo in los:
        m_num = int(lo.get("module_num") or lo.get("module_number") or 1)
        mod_lo_count_map[m_num] = mod_lo_count_map.get(m_num, 0) + 1

    # Total LOs supporting each CO
    co_lo_total_count: Dict[str, int] = {co: 0 for co in co_keys}
    for lo in los:
        co_list = lo.get("co_ids") or lo.get("co_tags") or []
        for co_id in co_list:
            if co_id in co_lo_total_count:
                co_lo_total_count[co_id] += 1

    # Accumulators for POs (1..12) and PSOs (1..4)
    # supporting_los[co][po_num] = list of LOs
    po_evidence: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    pso_evidence: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

    for lo in los:
        m_num = int(lo.get("module_num") or lo.get("module_number") or 1)
        m_hrs = mod_hours_map.get(m_num, 6)
        n_los = max(1, mod_lo_count_map.get(m_num, 1))
        weight = m_hrs / n_los

        lo_tagged_cos = lo.get("co_ids") or lo.get("co_tags") or []
        lo_pis = lo.get("pi_ids") or lo.get("pi_tags") or []
        lo_psos = lo.get("pso_ids") or lo.get("pso_tags") or []

        # Find which POs this LO supports via its PIs
        supported_po_nums: Set[int] = set()
        for pi_id in lo_pis:
            pi_clean = str(pi_id).strip()
            if pi_clean in catalogue_pis:
                supported_po_nums.add(int(catalogue_pis[pi_clean]["po_num"]))
            else:
                m = re.match(r"^(\d+)\.", pi_clean)
                if m:
                    supported_po_nums.add(int(m.group(1)))

        for co_id in lo_tagged_cos:
            for po_num in supported_po_nums:
                po_evidence.setdefault((co_id, po_num), []).append({
                    "lo_id": lo.get("id"),
                    "module_num": m_num,
                    "weight": weight,
                    "pis": lo_pis,
                    "text": lo.get("text"),
                })

            for pso_id in lo_psos:
                m_pso = re.search(r"(\d+)", str(pso_id))
                if m_pso:
                    pso_num = int(m_pso.group(1))
                    pso_evidence.setdefault((co_id, pso_num), []).append({
                        "lo_id": lo.get("id"),
                        "module_num": m_num,
                        "weight": weight,
                        "pso_id": pso_id,
                        "text": lo.get("text"),
                    })

    # Build CO-PO matrix
    co_po_matrix: Dict[str, Dict[str, Any]] = {}
    cell_evidence: Dict[str, List[Dict[str, Any]]] = {}

    for co_id in co_keys:
        co_po_matrix[co_id] = {}
        n_co_los = co_lo_total_count.get(co_id, 0)
        for po_num in range(1, 13):
            po_key = f"PO{po_num}"
            ev_list = po_evidence.get((co_id, po_num), [])
            cell_key = f"{co_id}_{po_key}"
            cell_evidence[cell_key] = ev_list

            if not ev_list:
                co_po_matrix[co_id][po_key] = "-"
            else:
                if mode == "option_a":
                    sum_weights = sum(item["weight"] for item in ev_list)
                    co_po_matrix[co_id][po_key] = f"{round(sum_weights)}/{total_hours}"
                else:
                    # Option B (default): Level 1, 2, or 3
                    share = len(ev_list) / max(1, n_co_los)
                    if share > 0.60:
                        level = 3
                    elif share > 0.25:
                        level = 2
                    else:
                        level = 1
                    co_po_matrix[co_id][po_key] = level

    # Build CO-PSO matrix
    co_pso_matrix: Dict[str, Dict[str, Any]] = {}
    for co_id in co_keys:
        co_pso_matrix[co_id] = {}
        n_co_los = co_lo_total_count.get(co_id, 0)
        for pso_num in range(1, 5):
            pso_key = f"PSO{pso_num}"
            ev_list = pso_evidence.get((co_id, pso_num), [])
            cell_key = f"{co_id}_{pso_key}"
            cell_evidence[cell_key] = ev_list

            if not ev_list:
                co_pso_matrix[co_id][pso_key] = "-"
            else:
                if mode == "option_a":
                    sum_weights = sum(item["weight"] for item in ev_list)
                    co_pso_matrix[co_id][pso_key] = f"{round(sum_weights)}/{total_hours}"
                else:
                    share = len(ev_list) / max(1, n_co_los)
                    if share > 0.60:
                        level = 3
                    elif share > 0.25:
                        level = 2
                    else:
                        level = 1
                    co_pso_matrix[co_id][pso_key] = level

    return co_po_matrix, co_pso_matrix, cell_evidence


def validate_mapping_chain(
    chain: Dict[str, Any],
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Validates evidence chain against strict accreditation and integrity rules.
    Returns:
    - is_valid: bool (blocking if False)
    - errors: list of blocking failure strings
    - warnings: list of advisory warning strings
    """
    errors: List[str] = []
    warnings: List[str] = []

    los: List[Dict[str, Any]] = chain.get("learning_outcomes", [])
    if not los:
        return {
            "is_valid": False,
            "errors": ["Mapping chain has no Learning Outcomes. Draft or upload learning outcomes."],
            "warnings": [],
        }

    modules = get_canonical_modules(course_context)
    raw_cos = course_context.get("course_outcomes") or []
    co_ids = [f"CO{i+1}" for i in range(len(raw_cos))] if raw_cos else [f"CO{i+1}" for i in range(6)]
    co_bloom_map = {}
    for i, co in enumerate(raw_cos):
        co_id = f"CO{i+1}"
        co_bloom_map[co_id] = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()

    catalogue_pis = {p["id"]: p for p in catalogue.get("pis", [])}

    # 1. Every module has at least one LO
    covered_modules = {int(lo.get("module_num") or lo.get("module_number") or 0) for lo in los}
    for m_idx in range(len(modules)):
        m_num = m_idx + 1
        if m_num not in covered_modules:
            errors.append(f"Module {m_num} ('{modules[m_idx].get('title')}') has no Learning Outcomes.")

    # 2. Every CO has at least one LO and one PO link
    co_lo_coverage: Dict[str, int] = {co: 0 for co in co_ids}
    co_po_coverage: Dict[str, Set[int]] = {co: set() for co in co_ids}

    for lo in los:
        raw_id = lo.get("id") or lo.get("lo_id") or ""
        lo_id = str(raw_id).replace("LO ", "").strip()
        tagged_cos = lo.get("co_ids") or lo.get("co_tags") or []
        tagged_pis = lo.get("pi_ids") or lo.get("pi_tags") or []

        # 3. Every LO has a CO and a PI
        if not tagged_cos:
            errors.append(f"LO {lo_id} has no Course Outcome (CO) tag.")
        if not tagged_pis:
            errors.append(f"LO {lo_id} has no Performance Indicator (PI) tag.")

        for co in tagged_cos:
            if co in co_lo_coverage:
                co_lo_coverage[co] += 1

        for pi_id in tagged_pis:
            # 4. Every PI id exists in the catalogue
            if pi_id not in catalogue_pis:
                errors.append(f"LO {lo_id} references PI '{pi_id}' which does NOT exist in the programme catalogue.")
            else:
                po_num = catalogue_pis[pi_id]["po_num"]
                for co in tagged_cos:
                    if co in co_po_coverage:
                        co_po_coverage[co].add(po_num)

                # Advisory Warning: Bloom level mismatch
                pi_bloom = str(catalogue_pis[pi_id].get("blooms_level") or "apply").lower()
                pi_rank = BLOOM_LEVELS_RANK.get(pi_bloom, 3)
                for co in tagged_cos:
                    co_bloom = co_bloom_map.get(co, "apply")
                    co_rank = BLOOM_LEVELS_RANK.get(co_bloom, 3)
                    if pi_rank > co_rank + 1:
                        warnings.append(
                            f"Bloom mismatch on LO {lo_id}: PI {pi_id} is '{pi_bloom.title()}' (Level {pi_rank}) "
                            f"which is significantly higher than {co}'s Bloom level '{co_bloom.title()}' (Level {co_rank})."
                        )

    for co in co_ids:
        if co_lo_coverage.get(co, 0) == 0:
            errors.append(f"{co} is not tagged by any Learning Outcome in the course.")
        if len(co_po_coverage.get(co, set())) == 0:
            errors.append(f"{co} does not link to any Program Outcome (PO).")

    # 5. The matrix is not identical to the template's sample matrix
    derived = derive_curriculum_mappings(chain, course_context, catalogue)
    co_po_mat = derived.get("co_po_matrix", {})
    co_pso_mat = derived.get("co_pso_matrix", {})

    identical_sample_po_cells = 0
    for (co_k, po_k), sample_val in TEMPLATE_SAMPLE_PO_CELLS.items():
        curr_val = str(co_po_mat.get(co_k, {}).get(po_k, "-")).strip()
        if curr_val == sample_val:
            identical_sample_po_cells += 1

    if identical_sample_po_cells >= 4:
        errors.append("Matrix integrity check failed: Calculated matrix matches the template's sample data.")

    # 6. Advisory Warning: PO column non-empty without practical/assignment evidence
    practicals = course_context.get("practicals") or []
    assignments = course_context.get("assignments") or []
    if not practicals and not assignments:
        warnings.append("No practicals or assignments recorded yet: PO matrix currently relies on lecture LOs only.")

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }
