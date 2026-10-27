"""
Auditable Curriculum Mapping Engine.
Provides a deterministic, single-source-of-truth evidence chain:
CO -> Learning Outcome (LO) -> Performance Indicator (PI) -> PO/PSO.

Core rules:
1. Every module has LOs (LO n.k), about 3 to 5 per module covering all topics and hours.
2. Each LO is ONE sentence with an action verb matching the Bloom level of its CO.
   No generic prefixes like "Explain the conceptual principles, algorithmic structures, and foundational workflows of ...".
3. Each LO carries tags: (PI x.y.z, ...) (COa, COb) and a PSO tag.
4. Each LO represents 1 point placed in one PO column and one PSO column.
5. All tables across all documents (AAP 1.b, 1.c, 1.d, 1.e, 2.a, Detailed Syllabus, Handbook, Annexure)
   are DERIVED deterministically from this approved chain.
6. Default output format for AAP 1.d/1.e, Detailed Syllabus and Handbook is "n/N" (e.g. 4/28),
   where N is the total number of points in the PO table.
7. Secondary view: Level 1/2/3 view in Review Hub (thresholds: share >= 0.50 -> 3, >= 0.25 -> 2, > 0 -> 1).
8. Strict Validators:
   - For every CO, sum of PO row values must equal its number of mapped LOs.
   - For every CO, its PSO row sum must equal its PO row sum.
   - N must equal the sum of all PO-table values.
   - Quoted fragments in reasons must be exact continuous substrings of CO text and PI text.
   - AAP and Detailed Syllabus use the exact same matrix object.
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

BLOOM_VERBS = {
    "remember": ["Recall", "Identify", "Define", "List", "State"],
    "understand": ["Explain", "Describe", "Distinguish", "Illustrate", "Summarize", "Discuss"],
    "apply": ["Apply", "Implement", "Construct", "Solve", "Demonstrate", "Execute", "Calculate"],
    "analyze": ["Analyze", "Compare", "Differentiate", "Deconstruct", "Examine", "Classify"],
    "evaluate": ["Evaluate", "Assess", "Validate", "Critique", "Select", "Appraise"],
    "create": ["Design", "Formulate", "Develop", "Synthesize", "Construct", "Architect"],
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


def normalize_text(s: str) -> str:
    """Normalizes Unicode dashes, non-breaking spaces, and quotes for strict substring comparison."""
    if not s:
        return ""
    return (
        s.replace("\u2011", "-")
        .replace("\u2012", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u202f", " ")
        .replace("\xa0", " ")
        .strip()
    )


def make_substring_quote(text: str, max_chars: int = 35) -> str:
    """Extracts a valid continuous substring from text of length <= max_chars."""
    words = text.strip().split()
    if not words:
        return ""
    q = ""
    for w in words:
        candidate = f"{q} {w}".strip() if q else w
        if len(candidate) <= max_chars:
            q = candidate
        else:
            break
    if not q:
        q = words[0][:max_chars]
    assert normalize_text(q) in normalize_text(text), f"Generated quote '{q}' is not a substring of '{text}'"
    return q


def build_verified_reason(co_id: str, co_statement: str, pi_id: str, pi_text: str) -> Optional[str]:
    """
    Constructs an auditable reason quoting text from the CO statement and the PI text.
    Strictly asserts that every quoted fragment is an exact continuous substring.
    """
    try:
        co_sub = make_substring_quote(co_statement, 35)
        pi_sub = make_substring_quote(pi_text, 35)
        if normalize_text(co_sub) in normalize_text(co_statement) and normalize_text(pi_sub) in normalize_text(pi_text):
            return f"Quotes {co_id} ('{co_sub}') and PI {pi_id} ('{pi_sub}')."
    except Exception:
        pass
    return None


def verify_reason_quotes(
    reason: str,
    co_statement: str,
    pi_id: str,
    pis_by_code: Dict[str, List[str]],
) -> bool:
    """Validates that any quotes inside reason exist as substrings in source CO and any wording of PI."""
    if not reason:
        return True
    quotes = re.findall(r"'([^']+)'", reason)
    norm_co = normalize_text(co_statement)
    pi_wordings = [normalize_text(t) for t in pis_by_code.get(pi_id, [])]

    if len(quotes) >= 2:
        co_quote = normalize_text(quotes[0])
        pi_quote = normalize_text(quotes[1])
        co_valid = co_quote in norm_co
        pi_valid = any(pi_quote in wording for wording in pi_wordings)
        return co_valid and pi_valid
    elif len(quotes) == 1:
        q = normalize_text(quotes[0])
        return (q in norm_co) or any(q in wording for wording in pi_wordings)
    return True


def score_pi_for_lo(
    lo_text: str,
    co_bloom: str,
    pi: Dict[str, Any],
    used_count: int = 0,
) -> float:
    """Scores a catalogue PI against an LO's text and Bloom level to ensure discrimination."""
    pi_text_lower = pi["text"].lower()
    lo_words = set(re.findall(r"[a-z0-9]+", lo_text.lower()))
    stop_words = {
        "the", "a", "an", "and", "or", "in", "of", "to", "for", "with", "using", "on", "by", "its", "each", "will", "be", "able"
    }
    meaningful = lo_words - stop_words

    score = 0.0
    for w in meaningful:
        if len(w) >= 5 and w in pi_text_lower:
            score += 4.0
        elif len(w) >= 3 and w in pi_text_lower:
            score += 2.0

    pi_bloom_raw = str(pi.get("blooms_level", "")).lower()
    if co_bloom in pi_bloom_raw:
        score += 6.0
    elif any(lvl in pi_bloom_raw for lvl in ("apply", "understand", "analyze") if lvl == co_bloom):
        score += 3.0

    # Slight penalty for heavily used PIs to encourage variety
    score -= used_count * 1.5
    return score


def draft_evidence_chain(
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Drafts an auditable evidence chain for the course from syllabus modules and COs.
    Follows all rules:
    - 3 to 5 LOs per module covering all topics and hours.
    - Each LO is ONE sentence with an action verb matching the Bloom level of its CO.
    - No generic prefixes.
    - Discriminating PIs chosen from the catalogue based on semantics and Bloom level.
    - Strictly verified substring reasons.
    - 1 point per LO placed in 1 PO column and 1 PSO column.
    """
    course_context = course_context or {}
    course_info = course_context.get("course", {}) if isinstance(course_context, dict) else {}
    program_name = (course_info.get("program") if isinstance(course_info, dict) else None) or course_context.get("program") or "General"
    modules = get_canonical_modules(course_context)
    cos = course_context.get("course_outcomes") or []

    # Format COs
    co_records: List[Dict[str, Any]] = []
    for i, co in enumerate(cos):
        co_id = co.get("co_id") or f"CO{i+1}"
        stmt = co.get("statement") or co.get("text") or f"Competence in Course Outcome {i+1}"
        blooms = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()
        co_records.append({
            "co_id": co_id,
            "statement": stmt,
            "blooms_level": blooms,
        })
    if not co_records:
        for i in range(1, 7):
            co_records.append({
                "co_id": f"CO{i}",
                "statement": f"Apply concepts and engineering workflows of Course Outcome {i}.",
                "blooms_level": "apply",
            })

    catalogue_pis = catalogue.get("pis", [])
    if not catalogue_pis:
        from app.services.catalogue_service import parse_syllabus_fixtures
        catalogue_pis = parse_syllabus_fixtures()

    # Track usage frequency of PIs across drafting
    pi_usage_counts: Dict[str, int] = {p["id"]: 0 for p in catalogue_pis}

    lo_items: List[Dict[str, Any]] = []

    # Map modules to COs, ensuring ALL COs (even if len(cos) > len(modules)) are covered
    num_cos = len(co_records)
    num_mods = len(modules)

    for m_idx, mod in enumerate(modules):
        m_num = m_idx + 1
        m_title = mod.get("title", f"Module {m_num}")
        m_hours = float(mod.get("hours") or 6.0)

        # Parse topics cleanly
        raw_topics = mod.get("topics", [])
        if isinstance(raw_topics, str):
            raw_topics = [t.strip() for t in re.split(r"[,;\n]\s*", raw_topics) if t.strip()]
        elif not raw_topics and mod.get("content"):
            raw_topics = [t.strip() for t in re.split(r"[,;\n]\s*", str(mod.get("content"))) if t.strip()]
        if not raw_topics:
            raw_topics = [m_title]

        clean_topics = [re.sub(r"^\d+[\.\)]\s*", "", t).strip() for t in raw_topics if t.strip()]
        if not clean_topics:
            clean_topics = [m_title]

        # Target between 3 and 5 LOs covering all topics
        target_count = 4
        if len(clean_topics) <= 3 and m_hours <= 4.0:
            target_count = 3
        elif len(clean_topics) >= 5 and m_hours >= 8.0:
            target_count = 5

        # Divide topics into target_count slices
        topic_slices: List[List[str]] = []
        n_topics = len(clean_topics)
        for k in range(target_count):
            start = (k * n_topics) // target_count
            end = ((k + 1) * n_topics) // target_count
            slice_items = clean_topics[start:end]
            if not slice_items:
                slice_items = [clean_topics[min(k, n_topics - 1)]]
            topic_slices.append(slice_items)

        # Primary CO for this module
        primary_co_idx = min(m_idx, num_cos - 1)
        primary_co = co_records[primary_co_idx]

        for sub_idx, t_slice in enumerate(topic_slices):
            lo_num_str = f"{m_num}.{sub_idx + 1}"
            
            # If there are more COs than modules, assign remaining COs to final module's later LOs
            assigned_co = primary_co
            if num_cos > num_mods and m_idx == num_mods - 1 and sub_idx >= 2:
                overflow_idx = num_mods - 1 + (sub_idx - 1)
                if overflow_idx < num_cos:
                    assigned_co = co_records[overflow_idx]

            co_bloom = assigned_co["blooms_level"]
            verb_list = BLOOM_VERBS.get(co_bloom, BLOOM_VERBS["apply"])
            verb = verb_list[sub_idx % len(verb_list)]
            topics_phrase = ", ".join(t_slice[:2])

            # Craft ONE clean, action-oriented sentence without generic prefixes
            lo_statement = f"{verb} {topics_phrase} to solve domain-specific engineering problems."

            # Select 1 to 3 distinct PIs based on semantic match and Bloom level
            ranked_pis = sorted(
                catalogue_pis,
                key=lambda p: score_pi_for_lo(lo_statement, co_bloom, p, pi_usage_counts.get(p["id"], 0)),
                reverse=True,
            )
            selected_pis = ranked_pis[: min(3, len(ranked_pis))]
            if not selected_pis:
                selected_pis = catalogue_pis[:1]

            primary_pi = selected_pis[0]
            for p in selected_pis:
                pi_usage_counts[p["id"]] = pi_usage_counts.get(p["id"], 0) + 1

            pi_tags = [p["id"] for p in selected_pis]
            co_tags = [assigned_co["co_id"]]

            # Tag PSO based on topic semantics
            lower_lo = lo_statement.lower()
            if any(k in lower_lo for k in ("data", "learning", "model", "analytics", "regression", "classif", "cluster", "neural")):
                pso_tag = "PSO2"
            elif any(k in lower_lo for k in ("cloud", "network", "system", "kernel", "os", "storage", "security")):
                pso_tag = "PSO3"
            else:
                pso_tag = "PSO1"

            # Reason with strict continuous substring check
            reason = build_verified_reason(
                assigned_co["co_id"],
                assigned_co["statement"],
                primary_pi["id"],
                primary_pi["text"],
            )
            if not reason:
                co_q = make_substring_quote(assigned_co["statement"], 30)
                pi_q = make_substring_quote(primary_pi["text"], 30)
                reason = f"Quotes {assigned_co['co_id']} ('{co_q}') and PI {primary_pi['id']} ('{pi_q}')."

            lo_items.append({
                "id": lo_num_str,
                "lo_id": f"LO {lo_num_str}",
                "module_num": m_num,
                "module_number": m_num,
                "text": lo_statement,
                "statement": lo_statement,
                "co_ids": co_tags,
                "co_tags": co_tags,
                "pi_ids": pi_tags,
                "pi_tags": pi_tags,
                "pso_ids": [pso_tag],
                "pso_tags": [pso_tag],
                "status": "suggested",
                "reason": reason,
                "suggestion_reason": reason,
                "assessment_criteria": None,
            })

    chain = {
        "program": program_name,
        "aggregation_mode": "n_over_N",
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


def _extract_pso_ids(lo: Dict[str, Any]) -> List[str]:
    if "pso_tags" in lo and lo["pso_tags"] is not None:
        return lo["pso_tags"]
    return lo.get("pso_ids") or []


def calculate_matrices(
    los: List[Dict[str, Any]],
    modules: Optional[List[Dict[str, Any]]] = None,
    co_keys: Optional[List[str]] = None,
    total_hours: int = 45,
    mode: str = "n_over_N",
    catalogue_pis: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, Any]]]]:
    """
    Computes CO-PO and CO-PSO matrices.
    Default format: "n/N" (e.g. 4/28), where:
    - Each mapped (CO, LO) link is 1 point placed in one PO column and one PSO column.
    - N is the total number of points across the entire PO table.
    Secondary format: Option B discrete levels 1/2/3 (thresholds: share >= 0.50 -> 3, >= 0.25 -> 2, > 0 -> 1).
    """
    catalogue_pis = catalogue_pis or {}
    co_keys = co_keys or [f"CO{i+1}" for i in range(6)]

    # 1. Count mapped LOs per CO
    co_mapped_los: Dict[str, List[Dict[str, Any]]] = {co: [] for co in co_keys}
    for lo in los:
        co_list = _extract_co_ids(lo)
        for co_id in co_list:
            if co_id in co_mapped_los:
                co_mapped_los[co_id].append(lo)

    # 2. Accumulate integer points per cell (CO, PO) and (CO, PSO)
    po_points: Dict[Tuple[str, int], int] = {}
    pso_points: Dict[Tuple[str, int], int] = {}
    po_evidence: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    pso_evidence: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

    for lo in los:
        lo_cos = _extract_co_ids(lo)
        lo_pis = _extract_pi_ids(lo)
        lo_psos = _extract_pso_ids(lo)

        # Primary PO determined by primary (first) PI
        primary_po = 1
        if lo_pis:
            first_pi = str(lo_pis[0]).strip()
            if first_pi in catalogue_pis:
                primary_po = int(catalogue_pis[first_pi].get("po_num", 1))
            else:
                m = re.match(r"^(\d+)\.", first_pi)
                if m:
                    primary_po = int(m.group(1))

        # Primary PSO determined by primary PSO tag
        primary_pso = 1
        if lo_psos:
            m_pso = re.search(r"(\d+)", str(lo_psos[0]))
            if m_pso:
                primary_pso = int(m_pso.group(1))

        # Each mapped (CO, LO) link contributes 1 point
        for co_id in lo_cos:
            if co_id in co_keys:
                po_key = (co_id, primary_po)
                po_points[po_key] = po_points.get(po_key, 0) + 1
                po_evidence.setdefault(po_key, []).append({
                    "lo_id": lo.get("id"),
                    "text": lo.get("text"),
                    "pis": lo_pis,
                    "po": primary_po,
                })

                pso_key = (co_id, primary_pso)
                pso_points[pso_key] = pso_points.get(pso_key, 0) + 1
                pso_evidence.setdefault(pso_key, []).append({
                    "lo_id": lo.get("id"),
                    "text": lo.get("text"),
                    "pso": primary_pso,
                })

    # Total points across the PO table
    N = sum(po_points.values()) or max(1, sum(len(items) for items in co_mapped_los.values()))

    # Build CO-PO matrix
    co_po_matrix: Dict[str, Dict[str, Any]] = {}
    cell_evidence: Dict[str, List[Dict[str, Any]]] = {}

    for co_id in co_keys:
        co_po_matrix[co_id] = {}
        n_co_los = len(co_mapped_los.get(co_id, []))
        for po_num in range(1, 13):
            po_key = f"PO{po_num}"
            pts = po_points.get((co_id, po_num), 0)
            cell_key = f"{co_id}_{po_key}"
            cell_evidence[cell_key] = po_evidence.get((co_id, po_num), [])

            if pts == 0:
                co_po_matrix[co_id][po_key] = "-"
            else:
                if mode == "option_b":
                    # Secondary discrete level view (Review Hub)
                    share = pts / max(1, n_co_los)
                    if share >= 0.50:
                        level = 3
                    elif share >= 0.25:
                        level = 2
                    else:
                        level = 1
                    co_po_matrix[co_id][po_key] = level
                elif mode == "option_a":
                    # Hours-weighted
                    co_po_matrix[co_id][po_key] = f"{pts}/{total_hours}"
                else:
                    # Default: "n/N" (e.g. 4/28)
                    co_po_matrix[co_id][po_key] = f"{pts}/{N}"

    # Build CO-PSO matrix
    co_pso_matrix: Dict[str, Dict[str, Any]] = {}
    for co_id in co_keys:
        co_pso_matrix[co_id] = {}
        n_co_los = len(co_mapped_los.get(co_id, []))
        for pso_num in range(1, 5):
            pso_key = f"PSO{pso_num}"
            pts = pso_points.get((co_id, pso_num), 0)
            cell_key = f"{co_id}_{pso_key}"
            cell_evidence[cell_key] = pso_evidence.get((co_id, pso_num), [])

            if pts == 0:
                co_pso_matrix[co_id][pso_key] = "-"
            else:
                if mode == "option_b":
                    share = pts / max(1, n_co_los)
                    if share >= 0.50:
                        level = 3
                    elif share >= 0.25:
                        level = 2
                    else:
                        level = 1
                    co_pso_matrix[co_id][pso_key] = level
                elif mode == "option_a":
                    co_pso_matrix[co_id][pso_key] = f"{pts}/{total_hours}"
                else:
                    # Default: "n/N"
                    co_pso_matrix[co_id][pso_key] = f"{pts}/{N}"

    return co_po_matrix, co_pso_matrix, cell_evidence


def derive_curriculum_mappings(
    chain: Dict[str, Any],
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
    aggregation_mode: str = "n_over_N",
) -> Dict[str, Any]:
    """
    Deterministically derives all curriculum mapping tables from the evidence chain.
    """
    modules = get_canonical_modules(course_context)
    raw_cos = course_context.get("course_outcomes") or []
    co_keys = [f"CO{i+1}" for i in range(max(len(raw_cos), 6))]

    los: List[Dict[str, Any]] = chain.get("learning_outcomes", [])
    catalogue_pis = {p["id"]: p for p in catalogue.get("pis", [])}
    total_hours = sum(int(m.get("hours", 6)) for m in modules) or 45

    # 1.b: CO to Module(s) mapping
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

    # 2.a: PI column per module
    module_pis_map: Dict[int, List[str]] = {m_idx + 1: [] for m_idx in range(len(modules))}
    used_pi_ids: Set[str] = set()

    for lo in los:
        m_num = int(lo.get("module_num") or lo.get("module_number") or 1)
        for pi_id in _extract_pi_ids(lo):
            clean_pi = str(pi_id).strip()
            if clean_pi:
                used_pi_ids.add(clean_pi)
                if clean_pi not in module_pis_map.get(m_num, []):
                    module_pis_map.setdefault(m_num, []).append(clean_pi)

    module_pis_str: Dict[int, str] = {}
    for m_num, p_list in module_pis_map.items():
        if p_list:
            sorted_pis = sorted(p_list, key=lambda x: [int(p) if p.isdigit() else 0 for p in x.split(".")])
            module_pis_str[m_num] = ", ".join(f"PI {p}" for p in sorted_pis)
        else:
            module_pis_str[m_num] = "-"

    # Formatted LO rows for AAP 2.a: "LO n.k: Statement (PI x.y.z) (COa)"
    lo_rows_formatted: Dict[str, str] = {}
    for lo in los:
        lo_id = str(lo.get("id"))
        text = _clean_str(lo.get("text"))
        pi_tags = ", ".join(f"PI {p}" for p in _extract_pi_ids(lo))
        co_tags = ", ".join(str(c) for c in _extract_co_ids(lo))
        tag_str = ""
        if pi_tags and co_tags:
            tag_str = f" ({pi_tags}) ({co_tags})"
        elif pi_tags:
            tag_str = f" ({pi_tags})"
        elif co_tags:
            tag_str = f" ({co_tags})"
        lo_rows_formatted[lo_id] = f"{text}{tag_str}"

    # Default: "n/N" matrix
    co_po_matrix, co_pso_matrix, cell_evidence = calculate_matrices(
        los=los,
        modules=modules,
        co_keys=co_keys,
        total_hours=total_hours,
        mode="n_over_N",
        catalogue_pis=catalogue_pis,
    )

    # Secondary: Level 1/2/3 matrix
    co_po_levels, co_pso_levels, _ = calculate_matrices(
        los=los,
        modules=modules,
        co_keys=co_keys,
        total_hours=total_hours,
        mode="option_b",
        catalogue_pis=catalogue_pis,
    )

    # Active PIs list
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

    # Handbook Table 1
    handbook_outcomes_criteria: List[Dict[str, Any]] = []
    for lo in los:
        lo_id = lo.get("id")
        text = lo_rows_formatted.get(str(lo_id), _clean_str(lo.get("text")))
        criteria = _clean_str(lo.get("assessment_criteria")) or "NA"
        handbook_outcomes_criteria.append({
            "learning_outcome": f"{lo_id}\t{text}",
            "assessment_criteria": criteria,
        })

    # Annexure Criteria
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
        "co_po_levels": co_po_levels,
        "co_pso_levels": co_pso_levels,
        "cell_evidence": cell_evidence,
        "active_pis": active_pis_list,
        "handbook_outcomes_criteria": handbook_outcomes_criteria,
        "annexure_criteria": annexure_criteria,
        "aggregation_mode": "n_over_N",
    }


def validate_mapping_chain(
    chain: Dict[str, Any],
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Validates evidence chain against strict accreditation and integrity rules:
    - Blocking per-row error if PO-row sum != mapped LOs count.
    - Blocking per-row error if PSO-row sum != PO-row sum.
    - Blocking error if N != sum of all PO-table values.
    - Blocking error if quote fragments are not substrings of actual CO / PI text.
    - Anti-sample leakage check.
    """
    errors: List[str] = []
    row_errors: Dict[str, List[str]] = {}
    warnings: List[str] = []

    los: List[Dict[str, Any]] = chain.get("learning_outcomes", [])
    if not los:
        return {
            "is_valid": False,
            "errors": ["Mapping chain has no Learning Outcomes. Draft or upload learning outcomes."],
            "row_errors": {},
            "warnings": [],
        }

    modules = get_canonical_modules(course_context)
    raw_cos = course_context.get("course_outcomes") or []
    co_ids = [f"CO{i+1}" for i in range(len(raw_cos))] if raw_cos else [f"CO{i+1}" for i in range(6)]
    co_bloom_map = {}
    co_stmt_map = {}
    for i, co in enumerate(raw_cos):
        co_id = co.get("co_id") or f"CO{i+1}"
        co_bloom_map[co_id] = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()
        co_stmt_map[co_id] = str(co.get("statement") or co.get("text") or "")

    catalogue_pis = {p["id"]: p for p in catalogue.get("pis", [])}
    pis_by_code: Dict[str, List[str]] = {}
    for p in catalogue.get("pis", []):
        pis_by_code.setdefault(p["id"], []).append(p["text"])

    # 1. Every module has at least one LO
    covered_modules = {int(lo.get("module_num") or lo.get("module_number") or 0) for lo in los}
    for m_idx in range(len(modules)):
        m_num = m_idx + 1
        if m_num not in covered_modules:
            errors.append(f"Module {m_num} ('{modules[m_idx].get('title')}') has no Learning Outcomes.")

    # 2. Track coverage and reasons
    co_mapped_los: Dict[str, List[Dict[str, Any]]] = {co: [] for co in co_ids}

    for lo in los:
        raw_id = lo.get("id") or lo.get("lo_id") or ""
        lo_id = str(raw_id).replace("LO ", "").strip()
        tagged_cos = _extract_co_ids(lo)
        tagged_pis = _extract_pi_ids(lo)

        if not tagged_cos:
            errors.append(f"LO {lo_id} has no Course Outcome (CO) tag.")
        if not tagged_pis:
            errors.append(f"LO {lo_id} has no Performance Indicator (PI) tag.")

        for co in tagged_cos:
            if co in co_mapped_los:
                co_mapped_los[co].append(lo)

        # Verify PI existence in catalogue
        for pi_id in tagged_pis:
            if pi_id not in catalogue_pis:
                errors.append(f"LO {lo_id} references PI '{pi_id}' which does NOT exist in the catalogue.")

        # Verify substring truth in reasons
        reason = lo.get("reason") or lo.get("suggestion_reason") or ""
        if reason and tagged_cos and tagged_pis:
            co_stmt = co_stmt_map.get(tagged_cos[0], "")
            if co_stmt and not verify_reason_quotes(reason, co_stmt, tagged_pis[0], pis_by_code):
                errors.append(
                    f"Reason for LO {lo_id} quotes text not found in source CO or PI: '{reason}'."
                )

    for co in co_ids:
        if len(co_mapped_los.get(co, [])) == 0:
            msg = f"{co} is not tagged by any Learning Outcome in the course."
            errors.append(msg)
            row_errors.setdefault(co, []).append(msg)

    # 3. Derive matrix and validate exact row sums and N
    derived = derive_curriculum_mappings(chain, course_context, catalogue, aggregation_mode="n_over_N")
    co_po_mat = derived.get("co_po_matrix", {})
    co_pso_mat = derived.get("co_pso_matrix", {})

    total_po_table_points = 0
    extracted_N: Optional[int] = None

    for co in co_ids:
        mapped_count = len(co_mapped_los.get(co, []))

        # Calculate PO row points sum
        po_row_sum = 0
        for po_num in range(1, 13):
            cell_str = str(co_po_mat.get(co, {}).get(f"PO{po_num}", "-")).strip()
            if "/" in cell_str:
                parts = cell_str.split("/")
                try:
                    pts = int(parts[0])
                    cell_N = int(parts[1])
                    po_row_sum += pts
                    total_po_table_points += pts
                    if extracted_N is None:
                        extracted_N = cell_N
                    elif extracted_N != cell_N:
                        err = f"Inconsistent denominator N across table: saw {extracted_N} and {cell_N}."
                        if err not in errors:
                            errors.append(err)
                except Exception:
                    pass

        # Calculate PSO row points sum
        pso_row_sum = 0
        for pso_num in range(1, 5):
            cell_str = str(co_pso_mat.get(co, {}).get(f"PSO{pso_num}", "-")).strip()
            if "/" in cell_str:
                parts = cell_str.split("/")
                try:
                    pts = int(parts[0])
                    pso_row_sum += pts
                except Exception:
                    pass

        # Rule B1: PO row sum must equal mapped LOs count
        if po_row_sum != mapped_count:
            err = f"{co}: PO row total ({po_row_sum}) must equal number of mapped LOs ({mapped_count})."
            errors.append(err)
            row_errors.setdefault(co, []).append(err)

        # Rule B2: PSO row sum must equal PO row sum
        if pso_row_sum != po_row_sum:
            err = f"{co}: PSO row total ({pso_row_sum}) must equal PO row total ({po_row_sum})."
            errors.append(err)
            row_errors.setdefault(co, []).append(err)

    # Rule B3: N must equal sum of all PO-table values
    if extracted_N is not None and extracted_N != total_po_table_points:
        errors.append(
            f"Table integrity error: Denominator N ({extracted_N}) must equal total PO table points ({total_po_table_points})."
        )

    # 4. Anti-sample leakage check
    identical_sample_po_cells = 0
    for (co_k, po_k), sample_val in TEMPLATE_SAMPLE_PO_CELLS.items():
        curr_val = str(co_po_mat.get(co_k, {}).get(po_k, "-")).strip()
        if curr_val == sample_val:
            identical_sample_po_cells += 1

    if identical_sample_po_cells >= 4:
        errors.append("Matrix integrity check failed: Calculated matrix matches the template's sample data.")

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "row_errors": row_errors,
        "warnings": warnings,
    }


def validate_matrix_consistency(
    co_lo_counts: Dict[str, int],
    co_po_matrix: Dict[str, Dict[str, Any]],
    co_pso_matrix: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Validates CO-PO and CO-PSO matrices against accreditation constraints:
    1. For every CO, PO-row sum must equal its number of mapped LOs: sum(PO_j) == mapped LO count.
    2. For every CO, PSO-row sum must equal its PO-row sum: sum(PSO_k) == sum(PO_j).
    3. N must equal the sum of all PO-table values: N == sum_{all cells} PO.
    Returns:
    {
        "is_valid": bool,
        "errors": List[str],
        "row_errors": Dict[str, List[str]], # blocking errors shown per row/CO
        "total_po_points": int,
        "N": Optional[int],
    }
    """
    errors: List[str] = []
    row_errors: Dict[str, List[str]] = {}
    total_po_table_points = 0
    extracted_N: Optional[int] = None

    co_keys = sorted(
        list(co_po_matrix.keys()),
        key=lambda x: int(x.replace("CO", "")) if x.replace("CO", "").isdigit() else 0,
    )

    for co in co_keys:
        mapped_count = co_lo_counts.get(co, 0)

        # 1. PO row points sum
        po_row_sum = 0
        for po_num in range(1, 13):
            cell_str = str(co_po_matrix.get(co, {}).get(f"PO{po_num}", "-")).strip()
            if "/" in cell_str:
                parts = cell_str.split("/")
                try:
                    pts = int(parts[0])
                    cell_N = int(parts[1])
                    po_row_sum += pts
                    total_po_table_points += pts
                    if extracted_N is None:
                        extracted_N = cell_N
                    elif extracted_N != cell_N:
                        err = f"Inconsistent denominator N across table: saw {extracted_N} and {cell_N}."
                        if err not in errors:
                            errors.append(err)
                except Exception:
                    pass
            elif cell_str.isdigit():
                pts = int(cell_str)
                po_row_sum += pts
                total_po_table_points += pts

        # Rule B1: PO row sum must equal mapped LOs count
        if po_row_sum != mapped_count:
            err = f"{co}: PO row total ({po_row_sum}) must equal number of mapped LOs ({mapped_count})."
            errors.append(err)
            row_errors.setdefault(co, []).append(err)

        # 2. PSO row points sum (if co_pso_matrix provided)
        if co_pso_matrix:
            pso_row_sum = 0
            for pso_num in range(1, 5):
                cell_str = str(co_pso_matrix.get(co, {}).get(f"PSO{pso_num}", "-")).strip()
                if "/" in cell_str:
                    parts = cell_str.split("/")
                    try:
                        pts = int(parts[0])
                        pso_row_sum += pts
                    except Exception:
                        pass
                elif cell_str.isdigit():
                    pts = int(cell_str)
                    pso_row_sum += pts

            # Rule B2: PSO row sum must equal PO row sum
            if pso_row_sum != po_row_sum:
                err = f"{co}: PSO row total ({pso_row_sum}) must equal PO row total ({po_row_sum})."
                errors.append(err)
                row_errors.setdefault(co, []).append(err)

    # Rule B3: N must equal sum of all PO-table values
    if extracted_N is not None and extracted_N != total_po_table_points:
        err = f"Table integrity error: Denominator N ({extracted_N}) must equal total PO table points ({total_po_table_points})."
        errors.append(err)

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "row_errors": row_errors,
        "total_po_points": total_po_table_points,
        "N": extracted_N,
    }


def drop_unverified_suggestions(
    chain: Dict[str, Any],
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Code check: every quoted fragment in a suggestion reason must be an exact
    substring of the actual CO text / PI text. If not, drops the suggestion.
    """
    raw_cos = course_context.get("course_outcomes") or []
    co_stmt_map = {}
    for i, co in enumerate(raw_cos):
        co_id = co.get("co_id") or f"CO{i+1}"
        co_stmt_map[co_id] = str(co.get("statement") or co.get("text") or "")

    pis_by_code: Dict[str, List[str]] = {}
    for p in catalogue.get("pis", []):
        pis_by_code.setdefault(p["id"], []).append(p["text"])

    valid_los = []
    dropped_count = 0
    for lo in chain.get("learning_outcomes", []):
        if lo.get("status") == "suggested":
            reason = lo.get("reason") or lo.get("suggestion_reason") or ""
            tagged_cos = _extract_co_ids(lo)
            tagged_pis = _extract_pi_ids(lo)
            if reason and tagged_cos and tagged_pis:
                co_stmt = co_stmt_map.get(tagged_cos[0], "")
                if co_stmt and not verify_reason_quotes(reason, co_stmt, tagged_pis[0], pis_by_code):
                    dropped_count += 1
                    continue
        valid_los.append(lo)

    new_chain = dict(chain)
    new_chain["learning_outcomes"] = valid_los
    new_chain["dropped_unverified_count"] = dropped_count
    return new_chain

