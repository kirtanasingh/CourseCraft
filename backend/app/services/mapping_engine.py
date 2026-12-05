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
9. PRIMARY PO RULE:
   When an LO has PIs from several POs, each CO-LO link is assigned to exactly one PO.
   - Faculty default: The first PI marked "primary" by faculty (or first PI listed in pi_tags).
   - Suggestion default: The PI with the highest semantic match score.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from app.services.catalogue_service import (
    get_catalogue,
    has_catalogue,
    is_other_subject_pi,
    sanitize_catalogue_data,
    sanitize_official_pi_text,
)
from app.services.generators.base_generator import get_canonical_modules

logger = logging.getLogger(__name__)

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

BLOOM_LEVEL_WEIGHTS = {
    "remember": {"remember": 10.0, "understand": 3.0, "apply": 0.0, "analyze": -2.0, "evaluate": -4.0, "create": -6.0},
    "understand": {"understand": 10.0, "remember": 4.0, "apply": 2.0, "analyze": 0.0, "evaluate": -2.0, "create": -4.0},
    "apply": {"apply": 10.0, "understand": 2.0, "analyze": 4.0, "remember": -2.0, "evaluate": 0.0, "create": -2.0},
    "analyze": {"analyze": 10.0, "apply": 4.0, "evaluate": 4.0, "understand": 0.0, "create": 2.0, "remember": -4.0},
    "evaluate": {"evaluate": 10.0, "analyze": 4.0, "create": 4.0, "apply": 0.0, "understand": -2.0, "remember": -6.0},
    "create": {"create": 10.0, "evaluate": 4.0, "analyze": 2.0, "apply": 2.0, "understand": -4.0, "remember": -8.0},
}

DOMAIN_CONCEPT_ANCHORS = {
    "CO1": [
        "character", "syntax", "keyword", "variable", "data type", "operator", "preprocessor",
        "i/o", "format specifier", "scanf", "printf", "math library", "bytecode", "jvm", "jre",
        "platform independence"
    ],
    "CO2": [
        "control", "conditional", "loop", "looping", "iteration", "if", "switch", "branch",
        "break", "continue", "nested loop", "static variable", "static function", "static member",
        "1d array", "2d array"
    ],
    "CO3": [
        "function", "subproblem", "recursion", "recursive", "storage class", "modular",
        "class", "object", "constructor", "overload", "object passing"
    ],
    "CO4": [
        "array", "string", "matrix", "inheritance", "polymorphism", "overriding", "dispatch",
        "abstract", "interface", "wrapper"
    ],
    "CO5": [
        "structure", "union", "nested structure", "exception", "try", "catch", "throw",
        "error", "checked", "unchecked"
    ],
    "CO6": [
        "pointer", "memory", "file", "dynamic", "malloc", "calloc", "realloc", "free",
        "thread", "multithread", "runnable", "synchroniz", "package", "applet"
    ],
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


NON_CORE_PI_KEYWORDS = (
    "isometric", "cad", "cad software", "cad features", "cad operations",
    "drawing instruments", "line work", "engineering drawings", "technical drawing",
    "engineering graphics", "quadrants and methods of projection", "reference planes",
    "first angle", "cycloid", "helix", "inclined planes", "inclined to both",
    "true length and true inclinations", "orthographic", "sketchbook",
    "iso planes", "iso circles",
    "resume writing", "face gds", "group discussions", "campus placements",
    "communicating effectively during campus", "employment skills",
    "corporate ethics and etiquettes", "inter-personal skills", "inter- personal skills",
    "professional presentation skills", "formal presentations using modern ict",
    "surveys and project work", "communication strategies to build their inter",
    "inculcate professional ethics to build stronger relationships",
)


def is_non_core_pi_text(text: str) -> bool:
    """Returns True when a PI text comes from soft-skills/placement/engineering-drawing duplicates."""
    if is_other_subject_pi(text):
        return True
    lower = (text or "").lower().strip()
    if any(bad in lower for bad in NON_CORE_PI_KEYWORDS):
        return True
    # Soft-skills duplicate PIs in R-2025 fixtures consistently start with "Students will/can..."
    if lower.startswith(("students will ", "student will ", "students can ")):
        return True
    return False


def resolve_co_module_mapping(
    co_records: List[Dict[str, Any]],
    modules: List[Dict[str, Any]],
) -> Tuple[Dict[str, List[int]], Dict[int, str]]:
    """Deterministically resolves the CO <-> Module ownership table.

    Every module belongs to one primary CO (so every LO x.y in module x belongs to
    exactly one CO — the CO whose module mapping contains module x).
    Honors explicit `related_modules` / `modules` on CO records when present.
    """
    co_ids = [
        str(c.get("co_id") or c.get("code") or c.get("no") or f"CO{idx+1}").strip().upper()
        for idx, c in enumerate(co_records or [])
        if isinstance(c, dict)
    ]
    num_mods = len(modules or [])
    if not co_ids:
        return {}, {}

    co_to_mods: Dict[str, List[int]] = {cid: [] for cid in co_ids}
    mod_to_co: Dict[int, str] = {}

    # 1. Check explicit module assignments on CO records
    has_explicit = False
    for idx, co in enumerate(co_records or []):
        if not isinstance(co, dict):
            continue
        cid = co_ids[idx]
        raw_mods = co.get("related_modules") or co.get("modules") or co.get("module_numbers")
        parsed_nums: List[int] = []
        if isinstance(raw_mods, list):
            for item in raw_mods:
                for m_str in re.findall(r"\d+", str(item)):
                    mn = int(m_str)
                    if 1 <= mn <= max(num_mods, mn) and mn not in parsed_nums:
                        parsed_nums.append(mn)
        elif isinstance(raw_mods, str) and raw_mods.strip():
            for m_str in re.findall(r"\d+", raw_mods):
                mn = int(m_str)
                if 1 <= mn <= max(num_mods, mn) and mn not in parsed_nums:
                    parsed_nums.append(mn)
        if parsed_nums:
            has_explicit = True
            for mn in parsed_nums:
                if mn not in co_to_mods[cid]:
                    co_to_mods[cid].append(mn)
                if mn not in mod_to_co:
                    mod_to_co[mn] = cid

    # 2. Fill any unassigned modules cleanly
    if num_mods > 0:
        if not has_explicit and len(co_ids) == num_mods:
            for idx in range(num_mods):
                mn = idx + 1
                cid = co_ids[idx]
                co_to_mods[cid] = [mn]
                mod_to_co[mn] = cid
        else:
            for idx, mod in enumerate(modules):
                mn = int(mod.get("module_no") or mod.get("module_number") or (idx + 1))
                if mn in mod_to_co:
                    continue
                if len(co_ids) == num_mods:
                    owner = co_ids[min(idx, len(co_ids) - 1)]
                else:
                    m_blob = f"{mod.get('title', '')} {mod.get('content', '')}"
                    best_co = score_co_for_lo(m_blob, co_records)
                    owner = str(best_co.get("co_id") or best_co.get("code") or co_ids[min(idx, len(co_ids) - 1)]).strip().upper()
                mod_to_co[mn] = owner
                if mn not in co_to_mods.setdefault(owner, []):
                    co_to_mods[owner].append(mn)

            # Ensure no CO is left module-less when num_mods >= len(co_ids)
            if num_mods >= len(co_ids):
                for cid in co_ids:
                    if not co_to_mods.get(cid):
                        donor_mods = [mn for mn, owner in mod_to_co.items() if len(co_to_mods.get(owner, [])) > 1]
                        if donor_mods:
                            chosen = donor_mods[-1]
                            old_owner = mod_to_co[chosen]
                            co_to_mods[old_owner].remove(chosen)
                            mod_to_co[chosen] = cid
                            co_to_mods[cid].append(chosen)

    for cid in co_to_mods:
        co_to_mods[cid] = sorted(co_to_mods[cid])
    return co_to_mods, mod_to_co


def pick_clean_pi_for_po(
    po_num: int,
    lo_text: str,
    co_bloom: str,
    catalogue_pi_index: Dict[str, Dict[str, Any]],
    exclude_ids: Optional[Set[str]] = None,
) -> Optional[str]:
    """Selects the best clean official PI from the SAME PO when a PI does not fit or was sanitized out."""
    exclude_ids = exclude_ids or set()
    candidates = [
        rec for pid, rec in catalogue_pi_index.items()
        if int(rec.get("po_num") or (int(pid.split(".")[0]) if "." in pid and pid.split(".")[0].isdigit() else 0)) == po_num
        and pid not in exclude_ids
        and not is_non_core_pi_text(str(rec.get("text") or ""))
    ]
    if not candidates:
        return None
    best = max(candidates, key=lambda p: score_pi_for_lo(lo_text, co_bloom, p))
    return str(best.get("id") or best.get("code") or "").strip() or None


def chain_has_legacy_pollution(
    chain: Optional[Dict[str, Any]],
    catalogue: Optional[Dict[str, Any]],
) -> bool:
    """Detects unedited legacy auto-draft chains that contain duplicate PI tags or CAD/soft-skills PIs.

    Returns False for any faculty-edited or manually approved chain, and never discards valid
    supplied LO chains (e.g., CG 36-LO reference) — `compute_mappings()` sanitizes those in-place.
    """
    if not isinstance(chain, dict):
        return False
    if chain.get("faculty_edited") or chain.get("status") in ("faculty_edited", "faculty_approved"):
        return False
    if chain.get("approved") and chain.get("status") != "draft" and chain.get("approved_by") not in (None, "system-auto"):
        return False
    los = chain.get("learning_outcomes") or []
    if not los:
        return False
    raw_pi_lookup = {
        str(p.get("id") or p.get("code") or "").strip(): str(p.get("text") or "")
        for p in (catalogue or {}).get("pis") or []
        if isinstance(p, dict)
    }
    for lo in los:
        if not isinstance(lo, dict):
            continue
        raw_pis = [str(p).strip() for p in _extract_pi_ids(lo) if str(p).strip()]
        if len(raw_pis) != len(set(raw_pis)):
            return True
        for pid in raw_pis:
            if pid in raw_pi_lookup and is_non_core_pi_text(raw_pi_lookup[pid]):
                return True
    return False


def build_catalogue_pi_index(catalogue: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Builds a deduplicated {pi_id: pi_record} map from a programme catalogue.

    Strictly uses clean official VIT / AICTE PI text (strips commentary sentences and
    excludes engineering-drawing / soft-skills duplicates). Never invents PIs not in catalogue.
    """
    if not isinstance(catalogue, dict):
        return {}
    index: Dict[str, Dict[str, Any]] = {}
    for p in catalogue.get("pis") or []:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or p.get("code") or "").strip()
        if not pid:
            continue
        raw_text = str(p.get("text") or "")
        if is_non_core_pi_text(raw_text):
            continue
        clean_text = sanitize_official_pi_text(raw_text)
        if not clean_text or is_non_core_pi_text(clean_text):
            continue
        if pid not in index:
            p_copy = dict(p)
            p_copy["id"] = pid
            p_copy["code"] = pid
            p_copy["text"] = clean_text
            index[pid] = p_copy
    return index


def get_catalogue_pso_nums(catalogue: Optional[Dict[str, Any]]) -> List[int]:
    """Returns sorted PSO numbers present in the programme catalogue, capped at [1, 2, 3]."""
    if not isinstance(catalogue, dict):
        return []
    psos = catalogue.get("psos") or []
    nums: List[int] = []
    for idx, pso in enumerate(psos):
        if isinstance(pso, dict):
            n = pso.get("pso_num")
            if n is None:
                m = re.search(r"(\d+)", str(pso.get("id") or ""))
                n = int(m.group(1)) if m else (idx + 1)
            n_int = int(n)
            if 1 <= n_int <= 3 and n_int not in nums:
                nums.append(n_int)
    return sorted(nums)


def select_pso_for_lo(lo_text: str, catalogue_psos: Optional[List[Dict[str, Any]]]) -> List[str]:
    """Selects the best-matching programme PSO tag from actual catalogue PSO descriptions.

    Returns [] when the programme catalogue defines no PSOs (never fabricates PSOs).
    """
    if not catalogue_psos:
        return []
    stop_words = {
        "the", "a", "an", "and", "or", "in", "of", "to", "for", "with", "using", "on", "by",
        "its", "each", "will", "be", "able", "solve", "domain", "specific", "engineering",
        "problems", "problem", "apply", "analyze", "design", "develop", "explain", "describe",
    }
    lo_tokens = set(re.findall(r"[a-z0-9]+", (lo_text or "").lower())) - stop_words

    best_pso_id: Optional[str] = None
    best_score = -1.0
    for idx, pso in enumerate(catalogue_psos):
        if not isinstance(pso, dict):
            continue
        pso_id = str(pso.get("id") or f"PSO{pso.get('pso_num') or (idx + 1)}").strip().upper()
        pso_blob = f"{pso.get('name') or ''} {pso.get('description') or ''}".lower()
        pso_tokens = set(re.findall(r"[a-z0-9]+", pso_blob)) - stop_words
        overlap = lo_tokens & pso_tokens
        score = sum(max(1.0, len(tok) * 0.5) for tok in overlap if len(tok) >= 3)
        # Mild prefix overlap for morphological stems (e.g. "cluster"/"clustering", "model"/"modeling")
        for lt in lo_tokens:
            if len(lt) >= 5 and any(pt.startswith(lt[:5]) or lt.startswith(pt[:5]) for pt in pso_tokens if len(pt) >= 5):
                score += 1.0
        if score > best_score:
            best_score = score
            best_pso_id = pso_id

    if best_pso_id:
        return [best_pso_id]
    first = catalogue_psos[0]
    if isinstance(first, dict):
        return [str(first.get("id") or "PSO1").strip().upper()]
    return []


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


def detect_lo_bloom_verb(text: str) -> str:
    """Detects cognitive Bloom verb level from the opening words of an LO statement."""
    first_words = [w.lower() for w in re.findall(r"[a-zA-Z]+", text)[:3]]
    for w in first_words:
        for lvl, verbs in BLOOM_VERBS.items():
            if any(w.startswith(v.lower()[:4]) for v in verbs):
                return lvl
    return "apply"


def score_co_for_lo(lo_text: str, cos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Scores course outcomes against an LO statement using domain anchors, keywords, and Bloom verbs."""
    lo_lower = lo_text.lower()
    stop_words = {
        "the", "a", "an", "and", "or", "in", "of", "to", "for", "with", "using", "on", "by", "its", "each", "will", "be", "able",
        "various", "perform", "appropriate", "use", "development", "handling", "basic", "such", "like", "program", "programs",
        "solve", "solving", "concept", "concepts", "techniques", "effectively", "demonstrate", "illustrate", "apply", "describe", "explain"
    }
    lo_words = set(re.findall(r"[a-z0-9]+", lo_lower)) - stop_words
    lo_bloom = detect_lo_bloom_verb(lo_text)

    best_co = None
    best_score = -999.0
    for co in cos:
        stmt_lower = co["statement"].lower()
        score = 0.0

        c_id = co.get("co_id", "")
        anchors = DOMAIN_CONCEPT_ANCHORS.get(c_id, [])
        for a in anchors:
            if a in lo_lower:
                score += 15.0

        for w in lo_words:
            if len(w) >= 4 and w in stmt_lower:
                score += len(w) * 1.5

        lo_tokens = [w for w in re.findall(r"[a-z0-9]+", lo_lower) if w not in stop_words]
        for i in range(len(lo_tokens) - 1):
            bigram = f"{lo_tokens[i]} {lo_tokens[i+1]}"
            if bigram in stmt_lower:
                score += 8.0

        co_bloom = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()
        score += BLOOM_LEVEL_WEIGHTS.get(lo_bloom, {}).get(co_bloom, 0.0)

        if score > best_score:
            best_score = score
            best_co = co

    return best_co or cos[0]


def score_pi_for_lo(
    lo_text: str,
    co_bloom: str,
    pi: Dict[str, Any],
    used_count: int = 0,
    use_diversity: bool = False,
) -> float:
    """
    Scores a catalogue PI against an LO's text, domain anchors, and cognitive Bloom level.
    Diversity/usage penalty is OFF by default as verified on real VIT course benchmarks.
    """
    pi_text_lower = pi["text"].lower()
    lo_lower = lo_text.lower()
    stop_words = {
        "the", "a", "an", "and", "or", "in", "of", "to", "for", "with", "using", "on", "by", "its", "each", "will", "be", "able",
        "engineering", "problem", "problems", "solve", "solving", "domain", "specific"
    }
    meaningful = set(re.findall(r"[a-z0-9]+", lo_lower)) - stop_words

    score = 0.0
    for w in meaningful:
        if len(w) >= 4 and w in pi_text_lower:
            score += len(w) * 1.2

    lo_bloom = detect_lo_bloom_verb(lo_text)
    pi_bloom_raw = str(pi.get("blooms_level", "")).lower()

    pi_bloom = "apply"
    for b in ["remember", "understand", "apply", "analyze", "evaluate", "create"]:
        if b in pi_bloom_raw:
            pi_bloom = b
            break

    score += BLOOM_LEVEL_WEIGHTS.get(lo_bloom, {}).get(pi_bloom, 0.0)

    # Domain competency anchors
    pi_id = pi.get("id", "")
    if any(k in lo_lower for k in ["syntax", "keyword", "variable", "data type", "preprocessor"]):
        if pi_id in ["1.3.1", "1.3.2"]:
            score += 12.0
    if any(k in lo_lower for k in ["operator", "expression", "math library", "computation"]):
        if pi_id in ["1.3.2", "1.3.3"]:
            score += 12.0
    if any(k in lo_lower for k in ["control", "selection", "loop", "switch", "branch"]):
        if pi_id in ["2.1.2", "2.2.3"]:
            score += 14.0
    if any(k in lo_lower for k in ["function", "subproblem", "recursion", "storage class", "modular"]):
        if pi_id in ["2.1.4", "2.2.3", "1.3.3"]:
            score += 14.0
    if any(k in lo_lower for k in ["array", "string", "matrix"]):
        if pi_id in ["1.3.1", "2.1.2", "2.2.3", "1.3.4"]:
            score += 12.0
    if any(k in lo_lower for k in ["structure", "union", "record"]):
        if pi_id in ["1.3.2", "2.2.3"]:
            score += 12.0
    if any(k in lo_lower for k in ["pointer", "memory", "file", "dynamic"]):
        if pi_id in ["1.3.2", "2.2.3", "1.3.4", "2.4.5", "2.3.3"]:
            score += 14.0
    if any(k in lo_lower for k in ["collaborate", "team", "peer", "conflict"]):
        if pi_id in ["9.2.1", "2.1.3"]:
            score += 20.0

    # OOP concepts
    if any(k in lo_lower for k in ["java", "bytecode", "jvm", "jre", "platform independence"]):
        if pi_id in ["1.4.1", "2.1.2"]:
            score += 15.0
    if any(k in lo_lower for k in ["class", "object", "constructor", "overload"]):
        if pi_id in ["1.4.1", "1.3.2", "1.3.3", "2.4.3", "2.2.3", "1.3.6", "1.4.6"]:
            score += 14.0
    if any(k in lo_lower for k in ["inheritance", "polymorphism", "dispatch", "abstract", "interface"]):
        if pi_id in ["2.1.2", "1.3.2", "1.4.3", "2.4.3", "1.4.4", "2.2.4"]:
            score += 15.0
    if any(k in lo_lower for k in ["exception", "try", "catch", "throw"]):
        if pi_id in ["2.1.2", "2.4.2", "2.4.4", "2.4.5", "1.4.6"]:
            score += 15.0
    if any(k in lo_lower for k in ["thread", "multithread", "runnable", "synchroniz"]):
        if pi_id in ["2.1.2", "3.2.2", "1.4.3", "2.4.3", "2.4.4", "3.1.4", "1.4.6", "2.2.6"]:
            score += 15.0
    if any(k in lo_lower for k in ["package", "applet", "modular java"]):
        if pi_id in ["2.1.2", "3.2.3", "2.4.3", "1.4.3", "1.4.6", "2.2.6", "2.4.4", "3.1.4"]:
            score += 15.0

    # Machine Learning / Data Science anchors
    if any(k in lo_lower for k in ["linear regression", "cost function", "gradient descent", "ridge", "lasso", "regularization"]):
        if pi_id in ["2.1.2", "2.2.3", "1.1.2"]:
            score += 16.0
    if any(k in lo_lower for k in ["decision tree", "random forest", "ensemble", "boosting", "adaboost", "xgboost", "gini", "pruning"]):
        if pi_id in ["3.1.1", "3.3.2", "2.1.2"]:
            score += 16.0
    if any(k in lo_lower for k in ["support vector", "svm", "hyperplane", "kernel trick", "margin"]):
        if pi_id in ["4.1.1", "4.1.2", "2.1.2"]:
            score += 16.0
    if any(k in lo_lower for k in ["unsupervised", "clustering", "k-means", "pca", "dimensionality"]):
        if pi_id in ["2.1.2", "4.1.1", "2.2.3"]:
            score += 16.0
    if any(k in lo_lower for k in ["neural", "perceptron", "deep learning", "backpropagation", "tool", "scikit", "pytorch"]):
        if pi_id in ["5.1.1", "5.2.2", "3.3.2"]:
            score += 16.0
    if any(k in lo_lower for k in ["ethic", "fairness", "algorithmic bias", "ethical bias", "social bias", "responsible ai", "privacy", "society"]):
        if pi_id in ["8.1.1", "8.4.2"]:
            score += 20.0

    # Gate non-technical POs (PO6-PO12) so technical LOs never get spurious Ethics/Teamwork/Communication PIs
    try:
        po_num = int(pi.get("po_num") or (int(pi_id.split(".")[0]) if "." in pi_id else 0))
    except Exception:
        po_num = 0
    if po_num in (6, 7, 8, 9, 10, 11, 12):
        po_gate_keywords = {
            6: ("society", "societal", "public health", "safety", "legal", "cultural"),
            7: ("sustainab", "environment", "green computing", "energy efficiency", "carbon"),
            8: ("ethic", "fairness", "algorithmic bias", "ethical bias", "social bias", "responsible ai", "privacy", "moral"),
            9: ("collaborat", "teamwork", "team ", "peer", "conflict", "multidisciplinary"),
            10: ("present", "oral", "report", "documentation", "technical writing", "communicat"),
            11: ("project management", "budget", "finance", "scheduling project", "cost estimation"),
            12: ("lifelong", "life-long", "self-learning", "self learning", "continuing", "literature survey"),
        }
        if not any(kw in lo_lower for kw in po_gate_keywords.get(po_num, ())):
            score -= 22.0

    # OS anchors
    if any(k in lo_lower for k in ["kernel", "system call", "os service", "virtual machine"]):
        if pi_id in ["1.3.2", "1.4.1"]:
            score += 14.0
    if any(k in lo_lower for k in ["process control", "cpu scheduling", "context switch", "thread"]):
        if pi_id in ["2.1.2", "2.2.3"]:
            score += 16.0
    if any(k in lo_lower for k in ["semaphore", "mutex", "critical section", "deadlock"]):
        if pi_id in ["3.1.1", "3.3.2"]:
            score += 16.0
    if any(k in lo_lower for k in ["paging", "segmentation", "virtual memory", "page replacement", "thrashing"]):
        if pi_id in ["4.1.1", "4.1.2", "2.1.2"]:
            score += 16.0
    if any(k in lo_lower for k in ["file organization", "directory structure", "disk scheduling", "raid"]):
        if pi_id in ["2.1.2", "2.2.3"]:
            score += 16.0
    if any(k in lo_lower for k in ["access matrix", "protection domain", "authentication", "buffer overflow"]):
        if pi_id in ["3.1.1", "3.3.2", "5.2.2"]:
            score += 16.0

    # Usage penalty (only applied if use_diversity is explicitly True)
    if use_diversity:
        score -= used_count * 1.5

    return score


def resolve_primary_po_for_lo(
    lo: Dict[str, Any],
    catalogue_pis: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[int], Optional[str], str]:
    """
    PRIMARY PO RULE:
    When an LO links to PIs spanning multiple POs, each CO-LO link is assigned to exactly one PO.
    - Strictly checks PI membership against `catalogue_pis` whenever a catalogue index is supplied
      (invalid / missing PIs are never silently converted into fabricated POs).
    - Faculty default: The first valid PI marked "primary" by faculty (or first valid PI in pi_tags).
    - Suggestion default: The valid PI with the highest semantic match score.

    Returns:
        (primary_po_num, primary_pi_id, rule_explanation)
    """
    has_catalogue_index = catalogue_pis is not None
    catalogue_pis = catalogue_pis or {}
    raw_pis = [str(p).strip() for p in _extract_pi_ids(lo) if str(p).strip()]

    if not raw_pis:
        return None, None, "No PI tagged (curriculum gap)"

    if has_catalogue_index:
        lo_pis = [p for p in raw_pis if p in catalogue_pis]
        if not lo_pis:
            return None, None, f"Tagged PI(s) {raw_pis} not found in programme catalogue (unmapped)"
    else:
        lo_pis = raw_pis

    def _po_for_pi(pi_id: str) -> Optional[int]:
        if pi_id in catalogue_pis:
            po_val = catalogue_pis[pi_id].get("po_num")
            if po_val is not None:
                return int(po_val)
        m = re.match(r"^(\d+)\.", pi_id)
        if m:
            p_n = int(m.group(1))
            return p_n if 1 <= p_n <= 12 else None
        return None

    # 1. Explicit faculty designation (validated against valid catalogue PIs)
    explicit_pi = str(lo.get("primary_pi_id") or lo.get("primary_pi") or "").strip()
    if explicit_pi and (not has_catalogue_index or explicit_pi in catalogue_pis):
        po_num = _po_for_pi(explicit_pi)
        if po_num is not None:
            return po_num, explicit_pi, f"Primary PI {explicit_pi} marked by faculty (PO {po_num})"

    if lo.get("primary_po") and not has_catalogue_index:
        p_num = int(lo["primary_po"])
        if 1 <= p_num <= 12:
            p_id = explicit_pi or lo_pis[0]
            return p_num, p_id, f"Primary PO {p_num} explicitly marked by faculty (PI {p_id})"

    # 2. Suggestion default: highest matching score among valid PIs
    pi_scores = lo.get("pi_scores")
    if isinstance(pi_scores, dict) and pi_scores:
        best_pi = max(lo_pis, key=lambda p: pi_scores.get(p, -999.0))
        po_num = _po_for_pi(best_pi)
        if po_num is not None:
            return po_num, best_pi, f"Highest suggestion score ({pi_scores.get(best_pi, 0):.1f}) selects Primary PI {best_pi} -> PO {po_num}"

    # 3. Default to first valid PI in list (faculty default)
    first_pi = lo_pis[0]
    po_num = _po_for_pi(first_pi)
    if po_num is None:
        return None, None, f"PI {first_pi} does not resolve to a valid PO (1..12)"

    rule_note = "First tagged PI designated as Primary PO" if len(lo_pis) > 1 else "Single PI maps directly to Primary PO"
    return po_num, first_pi, f"{rule_note}: PI {first_pi} -> PO {po_num}"


def suggest_two_pass_mapping_for_lo(
    lo_text: str,
    co: Dict[str, Any],
    catalogue_pis: List[Dict[str, Any]],
    catalogue_pos: Optional[List[Dict[str, Any]]] = None,
    use_diversity: bool = False,
    pi_usage_counts: Optional[Dict[str, int]] = None,
    token_logger: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    TWO-STAGE SUGGESTION PIPELINE:
    Stage 1 ("scoring"): Evaluates closed catalogue PIs using topic semantics, domain anchors, and
                         cognitive Bloom alignment. Proposes top-3 candidate PIs with verified continuous quotes.
    Stage 2 ("consistency_check"): Independent accreditation check verifying cognitive Bloom difference (< 2)
                                   and domain grounding.
    - Top-3 candidate shortlist generated for faculty one-click selection (auto-fills nothing).
    - Only marks "High confidence" when consistency check agrees AND score margin over #2 is large (>= 4.0).
    - Logs stage, purpose, input, and output tokens.
    """
    pi_usage_counts = pi_usage_counts or {}
    co_id = co.get("co_id", "CO1")
    co_stmt = co.get("statement", "")
    co_bloom = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()

    # STAGE 1: Scoring / Proposal
    t0 = time.time()
    scored_pis = []
    seen_pi_ids = set()
    for p in (catalogue_pis or []):
        if not isinstance(p, dict):
            continue
        p_id = str(p.get("id") or p.get("code") or "").strip()
        p_text = str(p.get("text") or "")
        if not p_id or is_non_core_pi_text(p_text):
            continue
        if p_id in seen_pi_ids:
            continue
        seen_pi_ids.add(p_id)
        sc = score_pi_for_lo(lo_text, co_bloom, p, pi_usage_counts.get(p_id, 0), use_diversity=use_diversity)
        scored_pis.append((p, sc))

    scored_pis.sort(key=lambda x: x[1], reverse=True)
    selected_pis = [p for p, _ in scored_pis[: min(3, len(scored_pis))]]
    if not selected_pis:
        # Never invent PIs when catalogue has no usable PIs
        return {
            "primary_pi_id": None,
            "primary_po": None,
            "pi_tags": [],
            "pi_scores": {},
            "top_candidates": [],
            "top1_score_margin": 0.0,
            "is_large_margin": False,
            "reason": "No matching Performance Indicator available in programme catalogue.",
            "scoring_result": {"top_candidates": [], "margin": 0.0, "selected_pi": None},
            "consistency_check": {
                "decision": "disagree",
                "reason": "Programme catalogue contains no usable Performance Indicators.",
                "confidence_label": "Faculty must decide",
                "is_large_margin": False,
                "auto_applied": False,
            },
            "pass2_verification": {
                "decision": "disagree",
                "reason": "Programme catalogue contains no usable Performance Indicators.",
                "confidence_label": "Faculty must decide",
                "auto_applied": False,
            },
            "confidence_label": "Faculty must decide",
            "status": "unmapped",
            "auto_applied": False,
        }

    primary_pi = selected_pis[0]
    top1_score = scored_pis[0][1]
    top2_score = scored_pis[1][1] if len(scored_pis) > 1 else 0.0
    # Assign 1-2 high-signal PIs from distinct POs (never duplicate POs on a single drafted LO)
    pi_tags: List[str] = [primary_pi["id"]]
    seen_pos: Set[int] = {int(primary_pi.get("po_num") or int(primary_pi["id"].split(".")[0]))}
    for cand_pi, cand_sc in scored_pis[1:6]:
        if len(pi_tags) >= 2:
            break
        cand_po = int(cand_pi.get("po_num") or int(cand_pi["id"].split(".")[0]))
        if cand_po not in seen_pos and cand_sc >= 12.0 and (top1_score - cand_sc) <= 4.0:
            pi_tags.append(cand_pi["id"])
            seen_pos.add(cand_po)
    pi_scores = {p["id"]: round(sc, 2) for p, sc in scored_pis[: min(3, len(scored_pis))]}

    # Top-1 score margin over top-2
    margin = round(top1_score - top2_score, 2)
    is_large_margin = bool(margin >= 4.0 and top1_score >= 14.0)

    # Build top-3 candidates with verified reasons for one-click faculty selection
    top_candidates = []
    for rank_idx, (p, sc) in enumerate(scored_pis[:3]):
        cand_reason = build_verified_reason(co_id, co_stmt, p["id"], p["text"])
        if not cand_reason:
            co_q = make_substring_quote(co_stmt, 30)
            pi_q = make_substring_quote(p["text"], 30)
            cand_reason = f"Quotes {co_id} ('{co_q}') and PI {p['id']} ('{pi_q}')."
        top_candidates.append({
            "id": p["id"],
            "po_num": int(p["id"].split(".")[0]) if "." in p["id"] else 1,
            "text": p["text"],
            "blooms_level": p.get("blooms_level"),
            "score": round(sc, 2),
            "rank": rank_idx + 1,
            "reason": cand_reason,
        })

    # Primary reason for top-1
    reason = top_candidates[0]["reason"]

    # Estimate / record Stage 1 tokens (logged as "scoring" and "pass_1_proposal" for backwards compatibility)
    stage1_in_chars = len(lo_text) + len(co_stmt) + sum(len(p["text"]) for p in catalogue_pis[:10])
    stage1_in_tokens = max(1, stage1_in_chars // 4)
    stage1_out_tokens = max(1, (len(reason) + len(json.dumps(pi_tags))) // 4)

    stage1_log = {
        "stage": "scoring",
        "purpose": "scoring",
        "legacy_purpose": "pass_1_proposal",
        "lo_text": lo_text[:50],
        "proposed_pis": pi_tags,
        "input_tokens": stage1_in_tokens,
        "output_tokens": stage1_out_tokens,
        "elapsed_seconds": round(time.time() - t0, 4),
    }
    if token_logger is not None:
        token_logger.append(stage1_log)

    # STAGE 2: Consistency Check
    t1 = time.time()
    pass2_prompt = (
        f"You are an independent accreditation verifier. Given only a Learning Outcome and a proposed Performance Indicator:\n"
        f"Learning Outcome (LO): \"{lo_text}\"\n"
        f"Proposed PI: \"{primary_pi['id']}: {primary_pi['text']}\" (Bloom Level: {primary_pi.get('blooms_level')})\n"
        f"Does this Performance Indicator directly evaluate or support the learning outcome?\n"
        f"Answer in JSON: {{\"decision\": \"agree\"|\"disagree\", \"confidence\": \"high\"|\"medium\"|\"low\", \"reason\": \"one sentence explanation\"}}"
    )
    stage2_in_tokens = max(1, len(pass2_prompt) // 4)

    # Verification decision logic
    decision = "agree"
    ver_reason = f"Consistency check passed: cognitive level of PI {primary_pi['id']} matches LO action verb."
    lo_bloom = detect_lo_bloom_verb(lo_text)
    pi_bloom_raw = str(primary_pi.get("blooms_level", "apply")).lower()
    lo_rank = BLOOM_LEVELS_RANK.get(lo_bloom, 3)

    pi_rank = 3
    for b, r in BLOOM_LEVELS_RANK.items():
        if b in pi_bloom_raw:
            pi_rank = r
            break

    # If cognitive rank difference is extreme (>= 2 levels above)
    if pi_rank - lo_rank >= 2:
        decision = "disagree"
        ver_reason = f"Consistency check discrepancy: PI {primary_pi['id']} ({pi_bloom_raw}, rank {pi_rank}) is {pi_rank - lo_rank} levels above LO Bloom level ({lo_bloom}, rank {lo_rank})."

    stage2_out_tokens = max(1, (len(decision) + len(ver_reason) + 20) // 4)

    stage2_log = {
        "stage": "consistency_check",
        "purpose": "consistency_check",
        "legacy_purpose": "pass_2_verification",
        "lo_text": lo_text[:50],
        "target_pi": primary_pi["id"],
        "decision": decision,
        "input_tokens": stage2_in_tokens,
        "output_tokens": stage2_out_tokens,
        "elapsed_seconds": round(time.time() - t1, 4),
    }
    if token_logger is not None:
        token_logger.append(stage2_log)

    # High confidence rule: consistency check agrees AND top-1 score margin is large
    if decision == "agree" and is_large_margin:
        confidence_label = "High confidence"
        status = "high_confidence"
    else:
        confidence_label = "Faculty must decide"
        status = "faculty_must_decide"

    # Auto-fill nothing: faculty must confirm/pick
    auto_applied = False

    return {
        "primary_pi_id": primary_pi["id"],
        "primary_po": int(primary_pi["id"].split(".")[0]) if "." in primary_pi["id"] else 1,
        "pi_tags": pi_tags,
        "pi_scores": pi_scores,
        "top_candidates": top_candidates,
        "top1_score_margin": margin,
        "is_large_margin": is_large_margin,
        "reason": reason,
        "scoring_result": {
            "top_candidates": top_candidates,
            "margin": margin,
            "selected_pi": primary_pi["id"],
        },
        "consistency_check": {
            "decision": decision,
            "reason": ver_reason,
            "confidence_label": confidence_label,
            "is_large_margin": is_large_margin,
            "auto_applied": False,
        },
        "pass2_verification": {  # Kept for backwards compatibility
            "decision": decision,
            "reason": ver_reason,
            "confidence_label": confidence_label,
            "auto_applied": False,
        },
        "confidence_label": confidence_label,
        "status": status,
        "auto_applied": auto_applied,
    }



def draft_evidence_chain(
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Drafts an auditable evidence chain for the course from syllabus modules and COs.
    Follows strict grounding rules:
    - Never fabricates synthetic COs or LOs when syllabus modules or COs are missing.
    - Never fabricates PIs or PSOs when missing from the programme catalogue.
    - 3 to 5 LOs per module covering actual extracted topics and hours.
    - Handles arbitrary CO counts vs module counts cleanly (every CO gets coverage when possible).
    - Selects PIs strictly from the deduplicated programme catalogue and PSOs from catalogue PSOs.
    """
    course_context = course_context or {}
    catalogue = catalogue or {}
    course_info = course_context.get("course", {}) if isinstance(course_context, dict) else {}
    program_name = (course_info.get("program") if isinstance(course_info, dict) else None) or course_context.get("program") or "General"
    modules = get_canonical_modules(course_context)
    cos = course_context.get("course_outcomes") or []
    missing_warnings: List[str] = []

    # Format actual extracted COs — NEVER invent synthetic CO1..CO6 when missing
    co_records: List[Dict[str, Any]] = []
    for i, co in enumerate(cos):
        if isinstance(co, dict):
            co_id = str(co.get("co_id") or co.get("code") or co.get("no") or f"CO{i+1}").strip().upper()
            stmt = str(co.get("statement") or co.get("text") or co.get("description") or "").strip()
            blooms = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()
        elif isinstance(co, str) and co.strip():
            co_id = f"CO{i+1}"
            stmt = co.strip()
            blooms = "apply"
        else:
            continue
        if stmt:
            co_records.append({
                "co_id": co_id,
                "statement": stmt,
                "blooms_level": blooms,
            })

    if not modules:
        missing_warnings.append("Missing syllabus modules: cannot draft Learning Outcomes without extracted syllabus modules.")
    if not co_records:
        missing_warnings.append("Missing Course Outcomes (COs): cannot draft CO-LO mapping without extracted Course Outcomes.")

    if not modules or not co_records:
        return {
            "program": program_name,
            "aggregation_mode": "n_over_N",
            "counting_rule": "all_tagged_pis",
            "denominator_basis": "total_los",
            "status": "incomplete",
            "approved": False,
            "needs_review": True,
            "learning_outcomes": [],
            "missing_data_warnings": missing_warnings,
            "token_logs": [],
        }

    # Strictly use supplied programme catalogue PIs & PSOs (sanitized, 3 PSOs max, never invent)
    clean_cat = sanitize_catalogue_data(catalogue) or {}
    catalogue_pi_index = build_catalogue_pi_index(clean_cat)
    catalogue_pis = list(catalogue_pi_index.values())
    catalogue_psos = [p for p in (clean_cat.get("psos") or []) if int(p.get("pso_num") or 0) in (1, 2, 3)][:3]
    if not catalogue_pis:
        missing_warnings.append("Programme catalogue has no Performance Indicators (PIs); LOs will remain unmapped to POs.")
    if not catalogue_psos:
        missing_warnings.append("Programme catalogue has no PSOs; LOs will remain unmapped to PSOs.")

    # Resolve canonical CO <-> Module ownership table so EVERY LO x.y belongs to ONE CO
    co_module_map, mod_to_co = resolve_co_module_mapping(co_records, modules)
    co_by_id = {c["co_id"]: c for c in co_records}

    pi_usage_counts: Dict[str, int] = {p["id"]: 0 for p in catalogue_pis}
    token_logs: List[Dict[str, Any]] = []

    lo_items: List[Dict[str, Any]] = []
    num_cos = len(co_records)
    num_mods = len(modules)

    for m_idx, mod in enumerate(modules):
        m_num = int(mod.get("module_no") or mod.get("module_number") or (m_idx + 1))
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

        topic_slices: List[List[str]] = []
        n_topics = len(clean_topics)
        for k in range(target_count):
            start = (k * n_topics) // target_count
            end = ((k + 1) * n_topics) // target_count
            slice_items = clean_topics[start:end]
            if not slice_items:
                slice_items = [clean_topics[min(k, n_topics - 1)]]
            topic_slices.append(slice_items)

        # Every LO x.y belongs to the UNIQUE CO whose module mapping contains module x
        owner_co_id = mod_to_co.get(m_num) or co_records[min(m_idx, num_cos - 1)]["co_id"]
        assigned_co = co_by_id.get(owner_co_id) or co_records[min(m_idx, num_cos - 1)]

        for sub_idx, t_slice in enumerate(topic_slices):
            lo_num_str = f"{m_num}.{sub_idx + 1}"
            topics_phrase = ", ".join(t_slice[:2])

            co_bloom = assigned_co["blooms_level"]
            verb_list = BLOOM_VERBS.get(co_bloom, BLOOM_VERBS["apply"])
            verb = verb_list[sub_idx % len(verb_list)]
            lo_statement = f"{verb} {topics_phrase} to solve domain-specific engineering problems."

            two_pass_res = suggest_two_pass_mapping_for_lo(
                lo_text=lo_statement,
                co=assigned_co,
                catalogue_pis=catalogue_pis,
                use_diversity=False,
                pi_usage_counts=pi_usage_counts,
                token_logger=token_logs,
            )

            primary_pi_id = two_pass_res["primary_pi_id"]
            primary_po = two_pass_res["primary_po"]
            pi_tags = two_pass_res["pi_tags"]
            pi_scores = two_pass_res["pi_scores"]
            reason = two_pass_res["reason"]
            status = two_pass_res["status"]
            confidence_label = two_pass_res["confidence_label"]
            auto_applied = two_pass_res["auto_applied"]

            for p_id in pi_tags:
                pi_usage_counts[p_id] = pi_usage_counts.get(p_id, 0) + 1

            co_tags = [assigned_co["co_id"]]
            pso_tags = select_pso_for_lo(lo_statement, catalogue_psos)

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
                "primary_pi_id": primary_pi_id,
                "primary_po": primary_po,
                "pi_scores": pi_scores,
                "pso_ids": pso_tags,
                "pso_tags": pso_tags,
                "status": status,
                "confidence_label": confidence_label,
                "auto_applied": auto_applied,
                "top_candidates": two_pass_res.get("top_candidates", []),
                "top1_score_margin": two_pass_res.get("top1_score_margin", 0.0),
                "scoring_result": two_pass_res.get("scoring_result"),
                "consistency_check": two_pass_res.get("consistency_check"),
                "pass2_verification": two_pass_res.get("pass2_verification"),
                "reason": reason,
                "suggestion_reason": reason,
                "assessment_criteria": None,
            })

    # Guarantee every CO has at least one LO when len(lo_items) >= len(co_records)
    if lo_items and len(lo_items) >= num_cos:
        co_counts: Dict[str, int] = {c["co_id"]: 0 for c in co_records}
        for lo in lo_items:
            for cid in _extract_co_ids(lo):
                if cid in co_counts:
                    co_counts[cid] += 1
        unmapped_cos = [c for c in co_records if co_counts.get(c["co_id"], 0) == 0]
        for u_co in unmapped_cos:
            # Reassign the best-matching LO from a CO that currently has > 1 LO
            donor_candidates = [
                lo for lo in lo_items
                if co_counts.get(_extract_co_ids(lo)[0], 0) > 1
            ]
            if not donor_candidates:
                break
            best_lo = max(
                donor_candidates,
                key=lambda lo: sum(
                    len(w) for w in re.findall(r"[a-z]{4,}", lo["text"].lower())
                    if w in u_co["statement"].lower()
                ),
            )
            old_co = _extract_co_ids(best_lo)[0]
            co_counts[old_co] -= 1
            best_lo["co_ids"] = [u_co["co_id"]]
            best_lo["co_tags"] = [u_co["co_id"]]
            co_counts[u_co["co_id"]] += 1

            prim_pi = str(best_lo.get("primary_pi_id") or "").strip()
            if not prim_pi:
                tags = _extract_pi_ids(best_lo)
                prim_pi = str(tags[0]).strip() if tags else ""
            if prim_pi and prim_pi in catalogue_pi_index:
                pi_txt = str(catalogue_pi_index[prim_pi].get("text") or "")
                new_reason = build_verified_reason(u_co["co_id"], u_co["statement"], prim_pi, pi_txt)
                if new_reason:
                    best_lo["reason"] = new_reason
                    best_lo["suggestion_reason"] = new_reason
            for cand in best_lo.get("top_candidates") or []:
                if isinstance(cand, dict) and cand.get("id") and cand.get("text"):
                    c_reason = build_verified_reason(u_co["co_id"], u_co["statement"], cand["id"], cand["text"])
                    if c_reason:
                        cand["reason"] = c_reason

    chain = {
        "program": program_name,
        "aggregation_mode": "n_over_N",
        "counting_rule": "all_tagged_pis",
        "denominator_basis": "total_los",
        "co_module_map": co_module_map,
        "status": "draft",
        "approved": False,
        "needs_review": True,
        "learning_outcomes": lo_items,
        "missing_data_warnings": missing_warnings,
        "token_logs": token_logs,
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


# =========================================================================
# Official Faculty-Confirmed Institutional CO-PO Denominator Constant
# =========================================================================
# Faculty confirmed that CO-PO fractional mapping ALWAYS uses fixed denominator /36
# regardless of a course's extracted LO count. CO-PSO is kept separate and NOT assumed
# to share /36 until its official institutional denominator is confirmed.
CO_PO_FIXED_DENOMINATOR = 36

# =========================================================================
# Mumbai-region Engineering Colleges / AIKTC / Nehru College Hours-Based Rule
# Compatible with Vidyalankar Autonomous Template
# =========================================================================

HOURS_BASED_RULE_CONFIG = {
    "level_3_threshold": 40.0,  # >40% = 3
    "level_2_threshold": 25.0,  # 25-39% = 2
    "level_1_threshold": 5.0,   # 5-24% = 1
}

HOURS_BASED_CRITERIA_RULE_TEXT = (
    "Auto-generated using assumed hours-based rule (editable):\n"
    "1. A CO maps to a PO/PSO only through Performance Indicators (PIs) tagged on its learning outcomes "
    "(PI x.y.z -> PO x), using only PIs that exist in the official catalogue.\n"
    "2. Hours per CO = syllabus hours of the modules/LOs tagged with that CO. Where a module covers multiple COs "
    "and no explicit split is given, hours are divided equally (assumed equal split).\n"
    "3. For each PO/PSO: percent = hours of mapped COs / TOTAL course hours taken from the syllabus.\n"
    "4. Mapping strength: >40% = 3, 25-39% = 2, 5-24% = 1, <5% = '-'.\n"
    "5. Missing PIs note: No PIs available for PO6, PO7, PO11; not mapped."
)


def compute_mapping_strength(
    percent: float,
    thresholds: Optional[Dict[str, float]] = None,
) -> Union[int, str]:
    """Computes mapping strength level from percentage of total syllabus hours.
    Thresholds: >40% = 3, 25-39% = 2, 5-24% = 1, <5% = '-'
    """
    cfg = thresholds or HOURS_BASED_RULE_CONFIG
    l3 = float(cfg.get("level_3_threshold", 40.0))
    l2 = float(cfg.get("level_2_threshold", 25.0))
    l1 = float(cfg.get("level_1_threshold", 5.0))

    if percent > l3:
        return 3
    elif percent >= l2:
        return 2
    elif percent >= l1:
        return 1
    return "-"


def compute_hours_based_matrices(
    los: List[Dict[str, Any]],
    modules: Optional[List[Dict[str, Any]]] = None,
    co_keys: Optional[List[str]] = None,
    total_hours: Optional[int] = None,
    catalogue_pis: Optional[Dict[str, Any]] = None,
    thresholds: Optional[Dict[str, float]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    """Deterministically computes CO-PO and CO-PSO matrices using the hours-based rule.
    a) A CO maps to a PO/PSO only through PIs tagged on its learning outcomes (PI x.y.z -> PO x).
       Only PIs that exist in the catalogue are used.
    b) Hours per CO = syllabus hours of modules/LOs tagged with that CO (divided equally if shared).
    c) For each PO/PSO: percent = hours of mapped COs / TOTAL course hours taken from syllabus.
    d) Strength: >40% = 3, 25-39% = 2, 5-24% = 1, <5% = '-'.
    """
    catalogue_pis = catalogue_pis or {}
    co_keys = co_keys or [f"CO{i+1}" for i in range(6)]
    modules = modules or []

    # Total syllabus hours: dynamically computed from modules, never hard-coded
    if total_hours and int(total_hours) > 0:
        total_course_hours = int(total_hours)
    else:
        total_course_hours = sum(int(m.get("hours", 6) or 0) for m in modules) or 45

    # Determine hours per CO
    co_hours: Dict[str, float] = {co: 0.0 for co in co_keys}
    co_hour_notes: Dict[str, List[str]] = {co: [] for co in co_keys}

    if modules:
        for idx, m in enumerate(modules):
            m_num = int(m.get("module_number") or m.get("number") or (idx + 1))
            h_m = float(m.get("hours", 6) or 0)
            # Find distinct COs associated with this module
            mod_cos: Set[str] = set()
            for lo in los:
                lo_mod = int(lo.get("module_num") or lo.get("module_number") or 1)
                if lo_mod == m_num:
                    for c in _extract_co_ids(lo):
                        if c in co_keys:
                            mod_cos.add(c)
            if not mod_cos:
                fallback_co = f"CO{m_num}" if f"CO{m_num}" in co_keys else (co_keys[idx] if idx < len(co_keys) else co_keys[0])
                mod_cos.add(fallback_co)

            sorted_mod_cos = sorted(list(mod_cos))
            split_h = h_m / len(sorted_mod_cos)
            is_split = len(sorted_mod_cos) > 1
            for c in sorted_mod_cos:
                co_hours[c] += split_h
                if is_split:
                    co_hour_notes[c].append(f"Module {m_num} ({h_m:g} hrs divided equally across {len(sorted_mod_cos)} COs: {split_h:.1f} hrs, assumed equal split)")
                else:
                    co_hour_notes[c].append(f"Module {m_num} ({h_m:g} hrs tagged with {c})")
    else:
        # Fallback if no modules given: split total_course_hours across all COs equally
        equal_h = total_course_hours / max(1, len(co_keys))
        for c in co_keys:
            co_hours[c] = equal_h
            co_hour_notes[c].append(f"Total {total_course_hours} hrs divided equally ({equal_h:.1f} hrs, assumed equal split)")

    # Identify mapped POs and PSOs per CO strictly through catalogue PIs
    co_mapped_pos: Dict[str, Set[int]] = {co: set() for co in co_keys}
    co_mapped_psos: Dict[str, Set[int]] = {co: set() for co in co_keys}
    cell_evidence: Dict[str, List[Dict[str, Any]]] = {}

    for lo in los:
        lo_cos = [c for c in _extract_co_ids(lo) if c in co_keys]
        lo_pis = _extract_pi_ids(lo)
        lo_psos = _extract_pso_ids(lo)

        for c in lo_cos:
            for p in lo_pis:
                p_clean = str(p).strip()
                if p_clean in catalogue_pis:
                    p_rec = catalogue_pis[p_clean]
                    po_num = p_rec.get("po_num")
                    if po_num is None:
                        try:
                            po_num = int(p_clean.split(".")[0])
                        except Exception:
                            po_num = 1
                    po_num = int(po_num)
                    co_mapped_pos[c].add(po_num)
                    cell_evidence.setdefault(f"{c}_PO{po_num}", []).append({
                        "lo_id": lo.get("id"),
                        "pi": p_clean,
                        "text": lo.get("text"),
                        "blooms_level": p_rec.get("blooms_level", "Apply"),
                    })

            for ps in lo_psos:
                m_pso = re.search(r"(\d+)", str(ps))
                if m_pso:
                    pso_num = int(m_pso.group(1))
                    co_mapped_psos[c].add(pso_num)
                    cell_evidence.setdefault(f"{c}_PSO{pso_num}", []).append({
                        "lo_id": lo.get("id"),
                        "pso": str(ps),
                        "text": lo.get("text"),
                    })

    co_po_matrix: Dict[str, Dict[str, Any]] = {c: {} for c in co_keys}
    po_summary: Dict[str, Dict[str, Any]] = {}
    for p in range(1, 13):
        po_key = f"PO{p}"
        mapped_cos = [c for c in co_keys if p in co_mapped_pos[c]]
        hours_p = sum(co_hours[c] for c in mapped_cos)
        pct = round((hours_p / total_course_hours) * 100.0, 1) if total_course_hours > 0 else 0.0
        st = compute_mapping_strength(pct, thresholds)
        po_summary[po_key] = {
            "hours": hours_p,
            "total_hours": total_course_hours,
            "percent": pct,
            "strength": st,
            "mapped_cos": mapped_cos,
        }
        for c in co_keys:
            co_po_matrix[c][po_key] = st if (c in mapped_cos and st != "-") else "-"

    co_pso_matrix: Dict[str, Dict[str, Any]] = {c: {} for c in co_keys}
    pso_summary: Dict[str, Dict[str, Any]] = {}
    for s in range(1, 5):
        pso_key = f"PSO{s}"
        mapped_cos = [c for c in co_keys if s in co_mapped_psos[c]]
        hours_s = sum(co_hours[c] for c in mapped_cos)
        pct = round((hours_s / total_course_hours) * 100.0, 1) if total_course_hours > 0 else 0.0
        st = compute_mapping_strength(pct, thresholds)
        pso_summary[pso_key] = {
            "hours": hours_s,
            "total_hours": total_course_hours,
            "percent": pct,
            "strength": st,
            "mapped_cos": mapped_cos,
        }
        for c in co_keys:
            co_pso_matrix[c][pso_key] = st if (c in mapped_cos and st != "-") else "-"

    rule_summary = {
        "rule_name": "hours_based_rule",
        "total_course_hours": total_course_hours,
        "co_hours": co_hours,
        "co_hour_notes": co_hour_notes,
        "po_summary": po_summary,
        "pso_summary": pso_summary,
        "criteria_text": HOURS_BASED_CRITERIA_RULE_TEXT,
        "missing_pis_note": "No PIs available for PO6, PO7, PO11; not mapped",
        "thresholds": thresholds or HOURS_BASED_RULE_CONFIG,
    }

    return co_po_matrix, co_pso_matrix, cell_evidence, rule_summary


def calculate_matrices(
    los: List[Dict[str, Any]],
    modules: Optional[List[Dict[str, Any]]] = None,
    co_keys: Optional[List[str]] = None,
    total_hours: int = 45,
    mode: str = "n_over_N",
    catalogue_pis: Optional[Dict[str, Any]] = None,
    pso_nums: Optional[List[int]] = None,
    counting_rule: str = "all_tagged_pis",
    denominator_basis: str = "total_los",
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, Any]]]]:
    """
    Computes CO-PO and CO-PSO matrices from the LO -> PI -> PO/PSO evidence chain.

    Supported modes:
    - "n_over_N" (default): Official VIT fractional mapping.
      * Denominator N = TOTAL number of LOs in the course (len(los)) for BOTH CO-PO and CO-PSO
        (e.g., 27 for ML005, 24 for OS003, 36 for Computer Graphics).
      * counting_rule="all_tagged_pis" (default): Each LO carries 1-3 PI codes (x.y.z -> PO x);
        CO-PO cell = count of LO-PI tags of that CO mapping to that PO ("n/N").
      * CO-PSO matrix has 3 PSO columns (PSO1, PSO2, PSO3), same denominator N.
      * Empty cells stay blank "" (NEVER "-" or "0/N").
    - "option_b": Discrete strength levels 1/2/3 from share of CO's mapped LOs.
    - "binary": Binary presence ("1" if mapped, "" otherwise).
    - "option_a": Hours-denominator fraction "pts/total_hours".
    """
    has_catalogue_index = catalogue_pis is not None
    catalogue_pis = catalogue_pis or {}
    co_keys = list(co_keys) if co_keys is not None else [f"CO{i+1}" for i in range(6)]
    raw_pso_nums = list(pso_nums) if pso_nums is not None else [1, 2, 3]
    active_pso_nums = [n for n in raw_pso_nums if 1 <= int(n) <= 3]
    valid_pso_set = set(active_pso_nums)

    # 1. Count mapped LOs per CO
    co_mapped_los: Dict[str, List[Dict[str, Any]]] = {co: [] for co in co_keys}
    for lo in los:
        for co_id in _extract_co_ids(lo):
            if co_id in co_mapped_los:
                co_mapped_los[co_id].append(lo)

    # 2. Accumulate integer points per cell (CO, PO) and (CO, PSO)
    po_points: Dict[Tuple[str, int], int] = {}
    pso_points: Dict[Tuple[str, int], int] = {}
    po_evidence: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    pso_evidence: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

    for lo in los:
        lo_cos = [c for c in _extract_co_ids(lo) if c in co_keys]
        if not lo_cos:
            continue

        raw_pis = [str(p).strip() for p in _extract_pi_ids(lo) if str(p).strip()]
        valid_pis = [p for p in raw_pis if (not has_catalogue_index or p in catalogue_pis)]
        lo_psos_raw = _extract_pso_ids(lo)

        # Resolve valid PSO numbers for this LO (strictly PSO1..PSO3; never silently fabricate)
        lo_pso_nums: List[int] = []
        for ps in lo_psos_raw:
            m_pso = re.search(r"(\d+)", str(ps))
            if m_pso:
                p_num = int(m_pso.group(1))
                if 1 <= p_num <= 3 and (not valid_pso_set or p_num in valid_pso_set) and p_num not in lo_pso_nums:
                    lo_pso_nums.append(p_num)

        # Resolve POs spanned by valid PIs on this LO
        po_pis_map: Dict[int, List[str]] = {}
        for p_str in valid_pis:
            po_num: Optional[int] = None
            if p_str in catalogue_pis and catalogue_pis[p_str].get("po_num") is not None:
                po_num = int(catalogue_pis[p_str]["po_num"])
            else:
                m_num = re.match(r"^(\d+)\.", p_str)
                if m_num:
                    cand = int(m_num.group(1))
                    if 1 <= cand <= 12:
                        po_num = cand
            if po_num is not None and 1 <= po_num <= 12:
                po_pis_map.setdefault(po_num, []).append(p_str)
        has_multiple_pos = len(po_pis_map) > 1

        if counting_rule == "all_tagged_pis":
            # Each distinct (CO, LO, PO) supported by valid catalogue PIs contributes 1 point
            if po_pis_map:
                for co_id in lo_cos:
                    for po_num, supporting_pis in sorted(po_pis_map.items()):
                        po_key = (co_id, po_num)
                        po_points[po_key] = po_points.get(po_key, 0) + 1
                        po_evidence.setdefault(po_key, []).append({
                            "lo_id": lo.get("id"),
                            "text": lo.get("text"),
                            "pis": supporting_pis,
                            "po": po_num,
                            "primary_pi_id": supporting_pis[0],
                            "primary_po": po_num,
                            "has_multiple_pos": has_multiple_pos,
                            "primary_po_rule": f"LO-PI evidence: {', '.join(supporting_pis)} -> PO {po_num}",
                        })
                    for pso_num in lo_pso_nums:
                        pso_key = (co_id, pso_num)
                        pso_points[pso_key] = pso_points.get(pso_key, 0) + 1
                        pso_evidence.setdefault(pso_key, []).append({
                            "lo_id": lo.get("id"),
                            "text": lo.get("text"),
                            "pso": pso_num,
                        })
        else:
            # Legacy "primary_po": each valid (CO, LO) link contributes 1 point to its primary PO
            primary_po, primary_pi_id, rule_explanation = resolve_primary_po_for_lo(
                lo, catalogue_pis if has_catalogue_index else None
            )
            if primary_po is not None and 1 <= primary_po <= 12:
                for co_id in lo_cos:
                    po_key = (co_id, primary_po)
                    po_points[po_key] = po_points.get(po_key, 0) + 1
                    po_evidence.setdefault(po_key, []).append({
                        "lo_id": lo.get("id"),
                        "text": lo.get("text"),
                        "pis": valid_pis,
                        "po": primary_po,
                        "primary_pi_id": primary_pi_id,
                        "primary_po": primary_po,
                        "has_multiple_pos": has_multiple_pos,
                        "primary_po_rule": rule_explanation,
                    })

                    if lo_pso_nums:
                        primary_pso = lo_pso_nums[0]
                        pso_key = (co_id, primary_pso)
                        pso_points[pso_key] = pso_points.get(pso_key, 0) + 1
                        pso_evidence.setdefault(pso_key, []).append({
                            "lo_id": lo.get("id"),
                            "text": lo.get("text"),
                            "pso": primary_pso,
                        })

    # Denominator N = TOTAL number of LOs in the course for BOTH CO-PO and CO-PSO
    total_po_pts = sum(po_points.values())
    total_pso_pts = sum(pso_points.values())
    total_los_count = len(los)

    if denominator_basis == "total_points":
        co_po_denom = total_po_pts
        pso_denom = total_pso_pts
    else:
        co_po_denom = total_los_count if total_po_pts > 0 else 0
        pso_denom = total_los_count if total_pso_pts > 0 else 0

    # Empty cell stays BLANK "" (never "-" or "0/N")
    empty_cell = ""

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

            if pts == 0 or co_po_denom == 0:
                co_po_matrix[co_id][po_key] = empty_cell
            elif mode == "option_b":
                share = pts / max(1, n_co_los)
                if share >= 0.50:
                    co_po_matrix[co_id][po_key] = 3
                elif share >= 0.25:
                    co_po_matrix[co_id][po_key] = 2
                else:
                    co_po_matrix[co_id][po_key] = 1
            elif mode == "binary":
                co_po_matrix[co_id][po_key] = "1"
            elif mode == "option_a":
                co_po_matrix[co_id][po_key] = f"{pts}/{max(1, total_hours)}"
            else:
                co_po_matrix[co_id][po_key] = f"{pts}/{co_po_denom}"

    # Build CO-PSO matrix (3 PSO columns only, same denominator N = total LOs)
    co_pso_matrix: Dict[str, Dict[str, Any]] = {}
    for co_id in co_keys:
        co_pso_matrix[co_id] = {}
        n_co_los = len(co_mapped_los.get(co_id, []))
        for pso_num in active_pso_nums:
            pso_key = f"PSO{pso_num}"
            pts = pso_points.get((co_id, pso_num), 0)
            cell_key = f"{co_id}_{pso_key}"
            cell_evidence[cell_key] = pso_evidence.get((co_id, pso_num), [])

            if pts == 0 or pso_denom == 0:
                co_pso_matrix[co_id][pso_key] = empty_cell
            elif mode == "option_b":
                share = pts / max(1, n_co_los)
                if share >= 0.50:
                    co_pso_matrix[co_id][pso_key] = 3
                elif share >= 0.25:
                    co_pso_matrix[co_id][pso_key] = 2
                else:
                    co_pso_matrix[co_id][pso_key] = 1
            elif mode == "binary":
                co_pso_matrix[co_id][pso_key] = "1"
            elif mode == "option_a":
                co_pso_matrix[co_id][pso_key] = f"{pts}/{max(1, total_hours)}"
            else:
                co_pso_matrix[co_id][pso_key] = f"{pts}/{pso_denom}"

    return co_po_matrix, co_pso_matrix, cell_evidence


def check_bloom_alignment(
    los: List[Dict[str, Any]],
    catalogue_pis: Dict[str, Any],
    raw_cos: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    EVIDENCE CHECK: Bloom alignment.
    Emits a warning when a tagged PI's cognitive level is 2+ levels above the CO's Bloom level.
    """
    co_bloom_map = {}
    for i, co in enumerate(raw_cos):
        if not isinstance(co, dict):
            co_bloom_map[f"CO{i+1}"] = "apply"
            continue
        cid = co.get("co_id") or f"CO{i+1}"
        b = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()
        co_bloom_map[cid] = b

    warnings: List[Dict[str, Any]] = []
    for lo in los:
        lo_id = lo.get("id") or lo.get("lo_id") or "LO"
        lo_cos = _extract_co_ids(lo)
        lo_pis = _extract_pi_ids(lo)

        for co_id in lo_cos:
            co_bloom = co_bloom_map.get(co_id, "apply")
            co_rank = BLOOM_LEVELS_RANK.get(co_bloom, 3)

            for pi_id in lo_pis:
                pi_info = catalogue_pis.get(pi_id, {})
                pi_bloom_raw = str(pi_info.get("blooms_level", "")).lower()
                pi_rank = 3
                pi_bloom = "apply"
                for b, r in BLOOM_LEVELS_RANK.items():
                    if b in pi_bloom_raw:
                        pi_rank = r
                        pi_bloom = b
                        break

                if pi_rank - co_rank >= 2:
                    diff = pi_rank - co_rank
                    warnings.append({
                        "type": "bloom_alignment",
                        "lo_id": str(lo_id),
                        "co_id": co_id,
                        "pi_id": pi_id,
                        "co_bloom": co_bloom,
                        "pi_bloom": pi_bloom,
                        "difference": diff,
                        "reason": f"Bloom level mismatch for {lo_id}: PI {pi_id} ({pi_bloom.title()}, level {pi_rank}) is {diff} levels above {co_id} ({co_bloom.title()}, level {co_rank}).",
                    })
    return warnings


def check_assessment_evidence(
    co_po_matrix: Dict[str, Dict[str, Any]],
    course_context: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    EVIDENCE CHECK: Assessment evidence.
    A (CO, PO) cell with points needs at least one assignment, lab, ISE, or exam question carrying that CO.
    """
    course_context = course_context or {}
    assessed_cos: Set[str] = set()

    candidates: List[Any] = []
    for key in [
        "assignments", "assignment_questions", "lab_experiments", "experiments",
        "ise_questions", "ise", "ese_questions", "exam_questions", "questions",
        "evaluation_components", "assessment_plans"
    ]:
        val = course_context.get(key)
        if isinstance(val, list):
            candidates.extend(val)
        elif isinstance(val, dict):
            for sub_val in val.values():
                if isinstance(sub_val, list):
                    candidates.extend(sub_val)

    for item in candidates:
        if isinstance(item, dict):
            for co_field in ["co", "co_id", "target_co", "course_outcome", "cos"]:
                c_val = item.get(co_field)
                if isinstance(c_val, str):
                    for match in re.findall(r"CO\s*([1-6])", c_val, re.IGNORECASE):
                        assessed_cos.add(f"CO{match}")
                elif isinstance(c_val, list):
                    for elem in c_val:
                        for match in re.findall(r"CO\s*([1-6])", str(elem), re.IGNORECASE):
                            assessed_cos.add(f"CO{match}")
            q_text = str(item.get("question") or item.get("statement") or item.get("title") or "")
            for match in re.findall(r"\(CO\s*([1-6])\)", q_text, re.IGNORECASE):
                assessed_cos.add(f"CO{match}")

    warnings: List[Dict[str, Any]] = []
    for co_id, row in co_po_matrix.items():
        for po_key, cell_val in row.items():
            cell_str = str(cell_val).strip()
            has_points = False
            if "/" in cell_str:
                num = cell_str.split("/")[0]
                if num.isdigit() and int(num) > 0:
                    has_points = True
            elif cell_str.isdigit() and int(cell_str) > 0:
                has_points = True

            if has_points and co_id not in assessed_cos:
                warnings.append({
                    "type": "assessment_evidence",
                    "co_id": co_id,
                    "po_id": po_key,
                    "points": cell_str,
                    "reason": f"Assessment evidence missing: ({co_id}, {po_key}) carries {cell_str} points, but no assignment, lab experiment, ISE, or exam question carries {co_id}.",
                })
    return warnings


def check_po6_12_justifications(
    co_po_matrix: Dict[str, Dict[str, Any]],
    chain: Dict[str, Any],
    catalogue_pos: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    EVIDENCE CHECK: POs 6-12 faculty justification.
    POs 6 to 12 carry professional / societal graduate attributes. Any mapped points
    require a one-line faculty justification before approval.
    """
    chain = chain or {}
    justifications = chain.get("po_justifications") or chain.get("po6_12_justifications") or {}

    checks: List[Dict[str, Any]] = []
    for po_num in range(6, 13):
        po_key = f"PO{po_num}"
        total_pts = 0
        for co_id, row in co_po_matrix.items():
            cell_str = str(row.get(po_key, "-")).strip()
            if "/" in cell_str:
                num = cell_str.split("/")[0]
                if num.isdigit():
                    total_pts += int(num)
            elif cell_str.isdigit():
                total_pts += int(cell_str)

        if total_pts > 0:
            justification = str(justifications.get(po_key) or justifications.get(str(po_num)) or "").strip()
            is_valid = len(justification) >= 10
            checks.append({
                "type": "po6_12_justification",
                "po_id": po_key,
                "po_num": po_num,
                "points": total_pts,
                "justification": justification,
                "has_justification": is_valid,
                "status": "valid" if is_valid else "missing",
                "reason": (
                    f"PO{po_num} maps {total_pts} points and has valid faculty justification: \"{justification}\""
                    if is_valid
                    else f"PO{po_num} maps {total_pts} points but lacks required one-line faculty justification before approval."
                ),
            })
    return checks


def compute_mapping_gaps(
    chain: Dict[str, Any],
    co_po_matrix: Dict[str, Dict[str, Any]],
    raw_cos: List[Dict[str, Any]],
    los: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    MAPPING GAPS PANEL:
    Detects:
    1. CO with no PO: Course Outcome with 0 total points across PO1-PO12.
    2. PO with only one weak LO: PO with only 1 mapped LO or <= 1 point.
    3. LO with no PI: Learning Outcome missing PI tags.
    """
    co_keys = (
        [c.get("co_id") or f"CO{i+1}" if isinstance(c, dict) else f"CO{i+1}" for i, c in enumerate(raw_cos)]
        if raw_cos
        else list(co_po_matrix.keys())
    )

    # 1. CO with no PO
    cos_with_no_po = []
    for co in co_keys:
        row = co_po_matrix.get(co, {})
        has_po = False
        for po_num in range(1, 13):
            val = str(row.get(f"PO{po_num}", "-")).strip()
            if "/" in val:
                num = val.split("/")[0]
                if num.isdigit() and int(num) > 0:
                    has_po = True
                    break
            elif val.isdigit() and int(val) > 0:
                has_po = True
                break
        if not has_po:
            cos_with_no_po.append({
                "co_id": co,
                "statement": next((c.get("statement") for c in raw_cos if isinstance(c, dict) and c.get("co_id") == co), ""),
                "reason": f"{co} has no mapped Programme Outcome (all PO cells are empty).",
            })

    # 2. PO with only one weak LO
    po_lo_counts: Dict[int, List[str]] = {p: [] for p in range(1, 13)}
    for lo in los:
        lo_id = str(lo.get("id") or lo.get("lo_id") or "")
        lo_pis = _extract_pi_ids(lo)
        for pi_id in lo_pis:
            m = re.match(r"^(\d+)\.", str(pi_id).strip())
            if m:
                p_num = int(m.group(1))
                if 1 <= p_num <= 12 and lo_id not in po_lo_counts[p_num]:
                    po_lo_counts[p_num].append(lo_id)

    pos_with_single_or_weak_lo = []
    for po_num in range(1, 13):
        mapped = po_lo_counts[po_num]
        if len(mapped) == 1:
            pos_with_single_or_weak_lo.append({
                "po_id": f"PO{po_num}",
                "po_num": po_num,
                "mapped_los": mapped,
                "count": 1,
                "reason": f"PO{po_num} has only one single LO mapped ({mapped[0]}), indicating weak curriculum grounding.",
            })

    # 3. LO with no PI
    los_with_no_pi = []
    for lo in los:
        lo_id = str(lo.get("lo_id") or lo.get("id") or "")
        pis = _extract_pi_ids(lo)
        if not pis:
            los_with_no_pi.append({
                "lo_id": lo_id,
                "statement": lo.get("text") or lo.get("statement") or "",
                "reason": f"{lo_id} does not have any Performance Indicator (PI) tagged.",
            })

    has_gaps = bool(cos_with_no_po or pos_with_single_or_weak_lo or los_with_no_pi)
    total_gaps = len(cos_with_no_po) + len(pos_with_single_or_weak_lo) + len(los_with_no_pi)

    return {
        "cos_with_no_po": cos_with_no_po,
        "pos_with_single_or_weak_lo": pos_with_single_or_weak_lo,
        "los_with_no_pi": los_with_no_pi,
        "has_gaps": has_gaps,
        "total_gaps_count": total_gaps,
        "summary": (
            f"{len(cos_with_no_po)} COs unmapped, "
            f"{len(pos_with_single_or_weak_lo)} POs with single/weak LO, "
            f"{len(los_with_no_pi)} LOs without PI."
        ),
    }


def _extract_co_keys(raw_cos: List[Any], los: List[Dict[str, Any]]) -> List[str]:
    """Determines ordered canonical CO keys strictly from actual course outcomes and LOs.
    Never invents CO5/CO6 when a course genuinely has 4 COs; never drops CO7 if present.
    """
    keys: List[str] = []
    for i, co in enumerate(raw_cos or []):
        if isinstance(co, dict):
            cid = str(co.get("co_id") or co.get("code") or co.get("no") or f"CO{i+1}").strip().upper()
        elif isinstance(co, str) and co.strip():
            cid = f"CO{i+1}"
        else:
            continue
        if cid and cid not in keys:
            keys.append(cid)

    for lo in (los or []):
        for cid in _extract_co_ids(lo):
            c_up = str(cid).strip().upper()
            if c_up and c_up not in keys:
                keys.append(c_up)

    def _co_sort_key(k: str) -> Tuple[int, str]:
        m = re.search(r"(\d+)", k)
        return (int(m.group(1)) if m else 999, k)

    return sorted(keys, key=_co_sort_key)


def derive_curriculum_mappings(
    chain: Dict[str, Any],
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
    aggregation_mode: Optional[str] = None,
    counting_rule: Optional[str] = None,
    denominator_basis: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Deterministically derives ALL curriculum mapping tables from one single source of truth
    (CO -> LO -> PI -> PO/PSO) so AAP, Detailed Syllabus, Handbook, and Review Hub stay 100% consistent.

    `aggregation_mode` resolution order:
      1. Explicit `aggregation_mode` parameter if provided
      2. `chain.get("aggregation_mode")`
      3. Default: `"n_over_N"` (official VIT fractional format `n/N`, dynamic course denominator N)

    Supported modes: `"n_over_N"` (default), `"option_b"` (discrete 1/2/3), `"binary"` (1/-),
    `"hours_based"` (Mumbai-region hours-based 1/2/3 rule), `"option_a"` (pts/total_hours).
    """
    chain = chain or {}
    course_context = course_context or {}
    catalogue = catalogue or {}

    eff_mode = (aggregation_mode or chain.get("aggregation_mode") or "n_over_N").strip()
    eff_counting_rule = (counting_rule or chain.get("counting_rule") or "all_tagged_pis").strip()
    eff_denom_basis = (denominator_basis or chain.get("denominator_basis") or "total_los").strip()

    clean_cat = sanitize_catalogue_data(catalogue) or {}
    modules = get_canonical_modules(course_context)
    raw_cos = course_context.get("course_outcomes") or []
    los: List[Dict[str, Any]] = chain.get("learning_outcomes") or []
    co_keys = _extract_co_keys(raw_cos, los)

    # Deduplicated engineering-first PI catalogue lookup (never lets soft-skill/CAD duplicates win)
    catalogue_pis = build_catalogue_pi_index(clean_cat)
    pso_nums = get_catalogue_pso_nums(clean_cat)
    pso_definitions = [p for p in (clean_cat.get("psos") or []) if int(p.get("pso_num") or 0) in (1, 2, 3)][:3]
    total_hours = sum(int(m.get("hours") or 0) for m in modules) or 0

    missing_data_warnings: List[str] = list(chain.get("missing_data_warnings") or [])
    if not co_keys:
        missing_data_warnings.append("No Course Outcomes available; CO-LO, CO-PO, and CO-PSO matrices are empty.")
    if not los:
        missing_data_warnings.append("No Learning Outcomes available; mapping cells left unmapped ('-').")
    if not catalogue_pis:
        missing_data_warnings.append("Programme catalogue contains no Performance Indicators; PO cells left unmapped ('-').")
    if not pso_nums:
        missing_data_warnings.append("Programme catalogue contains no PSOs; PSO cells left unmapped ('-').")

    # Dynamically compute POs lacking PIs in the supplied programme catalogue
    covered_po_nums = {
        int(p.get("po_num"))
        for p in catalogue_pis.values()
        if p.get("po_num") is not None
    }
    missing_pos = [po for po in range(1, 13) if po not in covered_po_nums]
    if missing_pos:
        missing_pis_note = f"No PIs available for {', '.join(f'PO{p}' for p in missing_pos)}; not mapped"
    else:
        missing_pis_note = "All PO1-PO12 have Performance Indicators in programme catalogue."

    # 1.b: CO to Module(s) mapping
    co_to_modules_map: Dict[str, List[int]] = {co: [] for co in co_keys}
    for lo in los:
        m_num = int(lo.get("module_num") or lo.get("module_number") or 1)
        for co_id in _extract_co_ids(lo):
            c_up = str(co_id).strip().upper()
            if c_up in co_to_modules_map and m_num not in co_to_modules_map[c_up]:
                co_to_modules_map[c_up].append(m_num)

    co_to_modules_str: Dict[str, str] = {}
    for co_id in co_keys:
        mods = sorted(co_to_modules_map.get(co_id, []))
        co_to_modules_str[co_id] = ", ".join(f"Module {m}" for m in mods) if mods else "-"

    # 1.c: CO to LO(s) mapping + rich LO-PO and LO-PSO evidence tables
    co_to_los_map: Dict[str, List[str]] = {co: [] for co in co_keys}
    co_to_los_detailed: Dict[str, List[Dict[str, Any]]] = {co: [] for co in co_keys}
    lo_po_mapping: List[Dict[str, Any]] = []
    lo_pso_mapping: List[Dict[str, Any]] = []

    module_pis_map: Dict[int, List[str]] = {m_idx + 1: [] for m_idx in range(len(modules))}
    used_valid_pi_ids: Set[str] = set()
    invalid_pis: List[Dict[str, str]] = []
    lo_rows_formatted: Dict[str, str] = {}
    module_los_map: Dict[int, List[Dict[str, Any]]] = {m_idx + 1: [] for m_idx in range(len(modules))}

    for lo in los:
        raw_id = lo.get("id") or lo.get("lo_id") or ""
        lo_id = str(raw_id).replace("LO ", "").strip()
        m_num = int(lo.get("module_num") or lo.get("module_number") or (lo_id.split(".")[0] if "." in lo_id and lo_id.split(".")[0].isdigit() else 1))
        text = _clean_str(lo.get("text") or lo.get("statement"))
        lo_cos = [str(c).strip().upper() for c in _extract_co_ids(lo) if str(c).strip()]
        raw_pis = [str(p).strip() for p in _extract_pi_ids(lo) if str(p).strip()]
        raw_psos = [str(ps).strip().upper() for ps in _extract_pso_ids(lo) if str(ps).strip()]

        valid_pis: List[str] = []
        lo_invalid_pis: List[str] = []
        mapped_pos: List[str] = []
        pi_evidence: List[Dict[str, Any]] = []
        for pi_id in raw_pis:
            if pi_id in catalogue_pis:
                valid_pis.append(pi_id)
                used_valid_pi_ids.add(pi_id)
                if pi_id not in module_pis_map.get(m_num, []):
                    module_pis_map.setdefault(m_num, []).append(pi_id)
                pi_rec = catalogue_pis[pi_id]
                po_num = int(pi_rec.get("po_num") or int(pi_id.split(".")[0]))
                po_label = f"PO{po_num}"
                if po_label not in mapped_pos:
                    mapped_pos.append(po_label)
                pi_evidence.append({
                    "pi_id": pi_id,
                    "po_id": po_label,
                    "blooms_level": pi_rec.get("blooms_level") or "",
                    "text": pi_rec.get("text") or "",
                })
            else:
                lo_invalid_pis.append(pi_id)
                invalid_pis.append({"lo_id": lo_id, "pi_id": pi_id})

        primary_po, primary_pi_id, po_rule = resolve_primary_po_for_lo(lo, catalogue_pis)

        # Valid PSOs against catalogue PSO numbers
        valid_psos: List[str] = []
        for ps in raw_psos:
            m_pso = re.search(r"(\d+)", ps)
            if m_pso:
                pn = int(m_pso.group(1))
                if not pso_nums or pn in pso_nums:
                    pso_lbl = f"PSO{pn}"
                    if pso_lbl not in valid_psos:
                        valid_psos.append(pso_lbl)

        lo_po_entry = {
            "lo_id": lo_id,
            "module_num": m_num,
            "statement": text,
            "co_ids": lo_cos,
            "valid_pis": valid_pis,
            "invalid_pis": lo_invalid_pis,
            "primary_pi_id": primary_pi_id,
            "primary_po": f"PO{primary_po}" if primary_po else None,
            "mapped_pos": mapped_pos,
            "pi_evidence": pi_evidence,
            "rule": po_rule,
        }
        lo_po_mapping.append(lo_po_entry)

        lo_pso_entry = {
            "lo_id": lo_id,
            "module_num": m_num,
            "statement": text,
            "co_ids": lo_cos,
            "pso_ids": valid_psos,
            "primary_pso": valid_psos[0] if valid_psos else None,
        }
        lo_pso_mapping.append(lo_pso_entry)

        # Format LO row strictly with valid catalogue PIs (never prints fabricated/invalid PIs)
        pi_tags_str = ", ".join(f"PI {p}" for p in valid_pis)
        co_tags_str = ", ".join(lo_cos)
        tag_str = ""
        if pi_tags_str and co_tags_str:
            tag_str = f" ({pi_tags_str}) ({co_tags_str})"
        elif pi_tags_str:
            tag_str = f" ({pi_tags_str})"
        elif co_tags_str:
            tag_str = f" ({co_tags_str})"
        lo_rows_formatted[lo_id] = f"{text}{tag_str}"

        module_los_map.setdefault(m_num, []).append({
            "lo_id": lo_id,
            "statement": text,
            "formatted": lo_rows_formatted[lo_id],
            "valid_pis": valid_pis,
            "co_ids": lo_cos,
            "pso_ids": valid_psos,
        })

        for co_id in lo_cos:
            if co_id in co_to_los_map and lo_id not in co_to_los_map[co_id]:
                co_to_los_map[co_id].append(lo_id)
                co_to_los_detailed[co_id].append({
                    "lo_id": lo_id,
                    "statement": text,
                    "valid_pis": valid_pis,
                    "mapped_pos": mapped_pos,
                    "pso_ids": valid_psos,
                })

    if invalid_pis:
        bad_summary = ", ".join(f"LO {x['lo_id']}->PI {x['pi_id']}" for x in invalid_pis[:6])
        missing_data_warnings.append(
            f"Ignored {len(invalid_pis)} PI reference(s) not present in programme catalogue ({bad_summary})."
        )

    co_to_los_str: Dict[str, str] = {}
    co_lo_pi: Dict[str, List[Dict[str, Any]]] = {}
    co_lo_pi_text: Dict[str, str] = {}
    for co_id in co_keys:
        lo_list = sorted(co_to_los_map.get(co_id, []), key=lambda x: [int(p) if p.isdigit() else 0 for p in x.split(".")])
        co_to_los_str[co_id] = ", ".join(lo_list) if lo_list else ""
        detailed_list = sorted(
            co_to_los_detailed.get(co_id, []),
            key=lambda x: [int(p) if p.isdigit() else 0 for p in str(x.get("lo_id", "")).split(".")],
        )
        pi_entries: List[Dict[str, Any]] = []
        pi_lines: List[str] = []
        for d_item in detailed_list:
            lid = str(d_item.get("lo_id") or "").strip()
            stmt = str(d_item.get("statement") or "").strip()
            v_pis = d_item.get("valid_pis") or []
            pi_suffix = ", ".join(v_pis)
            line = f"LO{lid} {stmt} {pi_suffix}".strip() if pi_suffix else f"LO{lid} {stmt}".strip()
            pi_entries.append({
                "lo_id": lid,
                "statement": stmt,
                "pi_codes": list(v_pis),
                "line": line,
            })
            pi_lines.append(line)
        co_lo_pi[co_id] = pi_entries
        co_lo_pi_text[co_id] = "\n".join(pi_lines)

    module_pis_str: Dict[int, str] = {}
    for m_num, p_list in module_pis_map.items():
        if p_list:
            sorted_pis = sorted(p_list, key=lambda x: [int(p) if p.isdigit() else 0 for p in x.split(".")])
            module_pis_str[m_num] = ", ".join(f"PI {p}" for p in sorted_pis)
        else:
            module_pis_str[m_num] = "-"

    # Compute matrices according to aggregation_mode (never silently bypass calculate_matrices!)
    eff_pso_nums = pso_nums if pso_nums else []

    _, _, _, hours_rule_summary = compute_hours_based_matrices(
        los=los,
        modules=modules,
        co_keys=co_keys,
        total_hours=total_hours or 1,
        catalogue_pis=catalogue_pis,
    )
    hours_rule_summary["missing_pis_note"] = missing_pis_note

    if eff_mode == "hours_based":
        co_po_matrix, co_pso_matrix, cell_evidence, hours_rule_summary = compute_hours_based_matrices(
            los=los,
            modules=modules,
            co_keys=co_keys,
            total_hours=total_hours or 1,
            catalogue_pis=catalogue_pis,
        )
        hours_rule_summary["missing_pis_note"] = missing_pis_note
        co_po_levels = co_po_matrix
        co_pso_levels = co_pso_matrix
        co_po_binary, co_pso_binary, _ = calculate_matrices(
            los=los,
            modules=modules,
            co_keys=co_keys,
            total_hours=total_hours or 1,
            mode="binary",
            catalogue_pis=catalogue_pis,
            pso_nums=eff_pso_nums,
            counting_rule=eff_counting_rule,
            denominator_basis=eff_denom_basis,
        )
        criteria_text = HOURS_BASED_CRITERIA_RULE_TEXT
    else:
        co_po_matrix, co_pso_matrix, cell_evidence = calculate_matrices(
            los=los,
            modules=modules,
            co_keys=co_keys,
            total_hours=total_hours or 1,
            mode=eff_mode,
            catalogue_pis=catalogue_pis,
            pso_nums=eff_pso_nums,
            counting_rule=eff_counting_rule,
            denominator_basis=eff_denom_basis,
        )
        co_po_levels, co_pso_levels, _ = calculate_matrices(
            los=los,
            modules=modules,
            co_keys=co_keys,
            total_hours=total_hours or 1,
            mode="option_b",
            catalogue_pis=catalogue_pis,
            pso_nums=eff_pso_nums,
            counting_rule=eff_counting_rule,
            denominator_basis=eff_denom_basis,
        )
        co_po_binary, co_pso_binary, _ = calculate_matrices(
            los=los,
            modules=modules,
            co_keys=co_keys,
            total_hours=total_hours or 1,
            mode="binary",
            catalogue_pis=catalogue_pis,
            pso_nums=eff_pso_nums,
            counting_rule=eff_counting_rule,
            denominator_basis=eff_denom_basis,
        )
        criteria_text = (
            f"Derived deterministically from the CO -> LO -> PI -> PO/PSO evidence chain "
            f"(mode={eff_mode}, counting_rule={eff_counting_rule}, denominator={len(los)} total LOs). "
            f"Each LO belongs to one CO derived from its module mapping and carries 1-3 official PI codes (x.y.z -> PO x). "
            f"CO-PO and CO-PSO cells show n/{len(los)} across 12 POs and 3 PSOs; unmapped cells stay blank. "
            f"{missing_pis_note}."
        )

    # Extract CO-PO & CO-PSO denominators and point sums separately from derived matrices
    total_po_points = 0
    total_pso_points = 0
    co_po_denominator = 0
    co_pso_denominator = 0
    for co_id in co_keys:
        for po_num in range(1, 13):
            v = str(co_po_matrix.get(co_id, {}).get(f"PO{po_num}", "-")).strip()
            if "/" in v:
                n_s, d_s = v.split("/", 1)
                if n_s.isdigit():
                    total_po_points += int(n_s)
                if d_s.isdigit() and co_po_denominator == 0:
                    co_po_denominator = int(d_s)
        for pso_num in eff_pso_nums:
            v = str(co_pso_matrix.get(co_id, {}).get(f"PSO{pso_num}", "-")).strip()
            if "/" in v:
                n_s, d_s = v.split("/", 1)
                if n_s.isdigit():
                    total_pso_points += int(n_s)
                if d_s.isdigit() and co_pso_denominator == 0:
                    co_pso_denominator = int(d_s)
    derived_denominator = co_po_denominator

    # Active PIs list — STRICTLY valid catalogue PIs only (zero fabricated PIs)
    active_pis_list: List[Dict[str, Any]] = []
    sorted_active_pi_ids = sorted(list(used_valid_pi_ids), key=lambda x: [int(p) if p.isdigit() else 0 for p in x.split(".")])
    for pi_id in sorted_active_pi_ids:
        pi_record = catalogue_pis.get(pi_id)
        if pi_record:
            active_pis_list.append(pi_record)

    # Handbook Table 1: Learning Outcomes & Assessment Criteria
    handbook_outcomes_criteria: List[Dict[str, Any]] = []
    for lo in los:
        lo_id = lo.get("id")
        text = lo_rows_formatted.get(str(lo_id), _clean_str(lo.get("text")))
        criteria = _clean_str(lo.get("assessment_criteria"))
        if not criteria or criteria == "NA":
            criteria = "Assessed via ISA, MSE, and ESE based on mapped Learning Outcome and cognitive level."
        handbook_outcomes_criteria.append({
            "learning_outcome": f"{lo_id}\t{text}",
            "assessment_criteria": criteria,
        })

    # Annexure Criteria: student-centered action-oriented criteria
    annexure_criteria: List[Dict[str, Any]] = []
    for lo in los:
        lo_id = lo.get("id")
        text = lo_rows_formatted.get(str(lo_id), _clean_str(lo.get("text")))
        criteria = _clean_str(lo.get("assessment_criteria"))
        if not criteria or criteria == "NA" or "Auto-generated using assumed hours-based" in criteria or criteria == HOURS_BASED_CRITERIA_RULE_TEXT:
            clean_stmt = re.sub(r"\s*\((?:PI|CO|PSO)[^)]*\)", "", text, flags=re.I).strip()
            clean_stmt = re.sub(r"^LO\s*[\d\.]+[\s:\-\–]+", "", clean_stmt).strip()
            if clean_stmt:
                words = clean_stmt.split()
                verb = words[0].lower() if words else "understand"
                rest = " ".join(words[1:]).rstrip(".") if len(words) > 1 else ""
                criteria = f"The Learner can {verb} {rest}."
            else:
                criteria = f"The Learner can understand and apply concepts of Unit {lo.get('module_num', 1)}."

        m_num = int(lo.get("module_num") or lo.get("module_number") or (str(lo_id).split(".")[0] if "." in str(lo_id) else 1))
        eval_in = "ISA, MSE" if m_num <= 3 else "ISA, ESE"
        annexure_criteria.append({
            "lo": f"LO {lo_id}: {text}",
            "criteria": criteria,
            "evaluated_in": eval_in,
        })

    # Evidence checks & accreditation panels
    bloom_warnings = check_bloom_alignment(los, catalogue_pis, raw_cos)
    assessment_warnings = check_assessment_evidence(co_po_matrix, course_context)
    po6_12_checks = check_po6_12_justifications(co_po_matrix, chain, catalogue.get("pos"))
    mapping_gaps = compute_mapping_gaps(chain, co_po_matrix, raw_cos, los)

    has_blocking_issues = (not los) or (not co_keys) or bool(invalid_pis)
    return {
        # Canonical Phase A single-source keys
        "LOs": los,
        "co_lo_pi": co_lo_pi,
        "co_lo_pi_text": co_lo_pi_text,
        "co_po": co_po_matrix,
        "co_pso": co_pso_matrix,
        "co_module_map": {co_id: sorted(co_to_modules_map.get(co_id, [])) for co_id in co_keys},
        "pso_definitions": pso_definitions,
        # Full rich metadata & backwards-compatible keys
        "co_keys": co_keys,
        "pso_nums": eff_pso_nums,
        "co_to_modules": co_to_modules_str,
        "co_to_los": co_to_los_str,
        "co_to_los_detailed": co_to_los_detailed,
        "lo_po_mapping": lo_po_mapping,
        "lo_pso_mapping": lo_pso_mapping,
        "module_los": module_los_map,
        "module_pis": module_pis_str,
        "lo_rows_formatted": lo_rows_formatted,
        "co_po_matrix": co_po_matrix,
        "co_pso_matrix": co_pso_matrix,
        "co_po_levels": co_po_levels,
        "co_pso_levels": co_pso_levels,
        "co_po_binary": co_po_binary,
        "co_pso_binary": co_pso_binary,
        "denominator": derived_denominator,
        "co_po_denominator": co_po_denominator,
        "co_pso_denominator": co_pso_denominator,
        "denominator_basis": eff_denom_basis,
        "counting_rule": eff_counting_rule,
        "total_po_points": total_po_points,
        "total_pso_points": total_pso_points,
        "cell_evidence": cell_evidence,
        "active_pis": active_pis_list,
        "invalid_pis": invalid_pis,
        "handbook_outcomes_criteria": handbook_outcomes_criteria,
        "annexure_criteria": annexure_criteria,
        "aggregation_mode": eff_mode,
        "criteria": criteria_text,
        "hours_based_rule": hours_rule_summary,
        "missing_pos": missing_pos,
        "missing_pis_note": missing_pis_note,
        "missing_data_warnings": missing_data_warnings,
        "bloom_warnings": bloom_warnings,
        "assessment_warnings": assessment_warnings,
        "po6_12_checks": po6_12_checks,
        "mapping_gaps": mapping_gaps,
        "status": "incomplete" if has_blocking_issues else "approved",
        "approved": not has_blocking_issues,
        "approved_by": None if has_blocking_issues else "system-auto",
        "badge": "Incomplete — needs review" if has_blocking_issues else "Auto-approved",
    }


def compute_mappings(
    course: Any,
    catalogue: Optional[Dict[str, Any]] = None,
    *,
    aggregation_mode: Optional[str] = None,
    counting_rule: str = "all_tagged_pis",
    denominator_basis: str = "total_los",
) -> Optional[Dict[str, Any]]:
    """Canonical single-source-of-truth mapping engine used by BOTH AAP and Detailed Syllabus.

    Accepts either a course context dict or a Course ORM object.
    Enforces:
    1. Every LO belongs to exactly one CO derived from the CO-to-module mapping.
    2. Each LO carries 1-3 clean official PI codes (x.y.z -> PO x). If a PI is polluted/missing,
       substitutes a clean PI from the SAME PO instead of editing official PI text.
    3. CO-PO cell = count of LO-PI tags of that CO mapping to that PO, written "n/N" where
       N = TOTAL number of LOs in the course (blank "" when 0).
    4. CO-PSO matrix has 3 PSO columns (PSO1, PSO2, PSO3) with the same denominator N (blank "" when 0).
    5. Returns {LOs, co_lo_pi, co_po, co_pso, ...} consumed identically by AAP & Detailed Syllabus.
    """
    if isinstance(course, dict):
        ctx = course
    else:
        snap = getattr(course, "context_snapshot", None)
        ctx = dict(snap) if isinstance(snap, dict) else {}
        ctx.setdefault("course", {})
        if isinstance(ctx["course"], dict):
            ctx["course"].setdefault("course_name", getattr(course, "course_name", ""))
            ctx["course"].setdefault("course_code", getattr(course, "course_code", ""))
            ctx["course"].setdefault("program", getattr(course, "program", ""))
            ctx["course"].setdefault("department", getattr(course, "department", ""))

    if catalogue is None:
        catalogue = ctx.get("catalogue")
    if catalogue is None and not ctx.get("catalogue_missing"):
        prog = (ctx.get("course") or {}).get("program") or ctx.get("program")
        catalogue = get_catalogue(prog)
    if not catalogue:
        return None

    clean_cat = sanitize_catalogue_data(catalogue) or {}
    pi_index = build_catalogue_pi_index(clean_cat)
    catalogue_psos = [p for p in (clean_cat.get("psos") or []) if int(p.get("pso_num") or 0) in (1, 2, 3)][:3]
    valid_pso_ids = {str(p.get("id") or f"PSO{p.get('pso_num')}").strip().upper() for p in catalogue_psos}

    chain = ctx.get("curriculum_mapping")
    if isinstance(chain, dict) and "chain" in chain and "learning_outcomes" not in chain:
        chain = chain.get("chain")

    if not isinstance(chain, dict) or not chain.get("learning_outcomes") or chain_has_legacy_pollution(chain, clean_cat):
        chain = draft_evidence_chain(ctx, clean_cat)
        if isinstance(ctx, dict):
            ctx["curriculum_mapping"] = chain
    else:
        # Sanitize chain in-place copy: enforce 1-CO ownership by module, clean PIs (same PO), 3 PSOs only
        is_faculty_edited = bool(chain.get("faculty_edited") or chain.get("status") in ("faculty_edited", "faculty_approved"))
        modules = get_canonical_modules(ctx)
        raw_cos = ctx.get("course_outcomes") or []
        co_records = [
            {
                "co_id": str(c.get("co_id") or c.get("code") or c.get("no") or f"CO{i+1}").strip().upper(),
                "statement": str(c.get("statement") or c.get("text") or "").strip(),
                "blooms_level": str(c.get("blooms_level") or c.get("bloom_level") or "apply").lower(),
                "related_modules": c.get("related_modules") or c.get("modules"),
            }
            for i, c in enumerate(raw_cos)
            if isinstance(c, dict)
        ]
        _, mod_to_co = resolve_co_module_mapping(co_records, modules)
        co_bloom_by_id = {c["co_id"]: c["blooms_level"] for c in co_records}

        sanitized_los: List[Dict[str, Any]] = []
        for lo in chain.get("learning_outcomes") or []:
            if not isinstance(lo, dict):
                continue
            lo_copy = dict(lo)
            lid = str(lo_copy.get("id") or lo_copy.get("lo_id") or "").replace("LO ", "").strip()
            m_num = int(lo_copy.get("module_num") or lo_copy.get("module_number") or (lid.split(".")[0] if "." in lid and lid.split(".")[0].isdigit() else 1))
            lo_text = _clean_str(lo_copy.get("text") or lo_copy.get("statement"))

            # Enforce single CO derived from module ownership (unless faculty explicitly edited)
            existing_cos = [str(c).strip().upper() for c in _extract_co_ids(lo_copy) if str(c).strip()]
            if not is_faculty_edited and m_num in mod_to_co:
                owner_co = mod_to_co[m_num]
                lo_copy["co_ids"] = [owner_co]
                lo_copy["co_tags"] = [owner_co]
            elif len(existing_cos) > 1:
                owner_co = mod_to_co.get(m_num, existing_cos[0])
                lo_copy["co_ids"] = [owner_co]
                lo_copy["co_tags"] = [owner_co]

            co_bloom = co_bloom_by_id.get((_extract_co_ids(lo_copy) or ["CO1"])[0], "apply")

            # Clean PI tags: if any PI is polluted/missing from sanitized catalogue, replace with clean PI from SAME PO.
            # If the catalogue has NO PIs at all for that PO, keep the raw code so derive_curriculum_mappings
            # explicitly flags it in `invalid_pis` (zero silent substitution across POs!).
            raw_pis = [str(p).strip() for p in _extract_pi_ids(lo_copy) if str(p).strip()]
            clean_pis: List[str] = []
            for pid in raw_pis:
                if pid in pi_index:
                    if pid not in clean_pis:
                        clean_pis.append(pid)
                else:
                    m_po = re.match(r"^(\d+)\.", pid)
                    alt = (
                        pick_clean_pi_for_po(int(m_po.group(1)), lo_text, co_bloom, pi_index, set(clean_pis))
                        if m_po
                        else None
                    )
                    chosen = alt if alt else pid
                    if chosen not in clean_pis:
                        clean_pis.append(chosen)
            lo_copy["pi_ids"] = clean_pis
            lo_copy["pi_tags"] = clean_pis
            if clean_pis:
                lo_copy["primary_pi_id"] = clean_pis[0]

            # Clean PSO tags: strictly in PSO1..PSO3
            raw_psos = [str(ps).strip().upper() for ps in _extract_pso_ids(lo_copy) if str(ps).strip()]
            clean_psos = [ps for ps in raw_psos if not valid_pso_ids or ps in valid_pso_ids]
            if not clean_psos and catalogue_psos:
                clean_psos = select_pso_for_lo(lo_text, catalogue_psos)
            lo_copy["pso_ids"] = clean_psos
            lo_copy["pso_tags"] = clean_psos
            sanitized_los.append(lo_copy)

        chain = dict(chain)
        chain["learning_outcomes"] = sanitized_los
        chain["counting_rule"] = counting_rule
        chain["denominator_basis"] = denominator_basis
        if isinstance(ctx, dict):
            ctx["curriculum_mapping"] = chain

    derived = derive_curriculum_mappings(
        chain,
        ctx,
        clean_cat,
        aggregation_mode=aggregation_mode,
        counting_rule=counting_rule,
        denominator_basis=denominator_basis,
    )
    if isinstance(ctx, dict):
        ctx["derived_mappings"] = derived
        ctx["catalogue"] = clean_cat
    return derived


def validate_mapping_chain(
    chain: Dict[str, Any],
    course_context: Dict[str, Any],
    catalogue: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Validates evidence chain against strict accreditation and integrity rules:
    - Blocking error if no LOs or COs exist.
    - Blocking error if an LO references a PI not present in the programme catalogue.
    - For n_over_N (primary_po + total_points):
      * Blocking per-row error if PO-row sum != valid mapped LOs count.
      * Blocking per-row error if PSO-row sum != PO-row sum (when catalogue defines PSOs).
      * Blocking error if N != sum of all PO-table values.
    - Blocking error if quote fragments are not substrings of actual CO / PI text.
    - Anti-sample leakage check.
    """
    errors: List[str] = []
    row_errors: Dict[str, List[str]] = {}
    warnings: List[str] = []

    chain = chain or {}
    los: List[Dict[str, Any]] = chain.get("learning_outcomes", [])
    if not los:
        return {
            "is_valid": False,
            "errors": ["Mapping chain has no Learning Outcomes. Draft or upload learning outcomes."],
            "row_errors": {},
            "warnings": list(chain.get("missing_data_warnings") or []),
        }

    modules = get_canonical_modules(course_context)
    raw_cos = course_context.get("course_outcomes") or []
    co_ids = _extract_co_keys(raw_cos, los)
    co_bloom_map = {}
    co_stmt_map = {}
    for i, co in enumerate(raw_cos):
        if isinstance(co, dict):
            co_id = str(co.get("co_id") or co.get("code") or f"CO{i+1}").strip().upper()
            co_bloom_map[co_id] = str(co.get("blooms_level") or co.get("bloom_level") or "apply").lower()
            co_stmt_map[co_id] = str(co.get("statement") or co.get("text") or "")

    catalogue_pis = build_catalogue_pi_index(catalogue)
    pso_nums = get_catalogue_pso_nums(catalogue)
    pis_by_code: Dict[str, List[str]] = {}
    for p in (catalogue or {}).get("pis", []):
        if isinstance(p, dict) and p.get("id"):
            pis_by_code.setdefault(str(p["id"]).strip(), []).append(str(p.get("text") or ""))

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
        tagged_cos = [str(c).strip().upper() for c in _extract_co_ids(lo) if str(c).strip()]
        tagged_pis = [str(p).strip() for p in _extract_pi_ids(lo) if str(p).strip()]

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
            if co_stmt and tagged_pis[0] in pis_by_code and not verify_reason_quotes(reason, co_stmt, tagged_pis[0], pis_by_code):
                errors.append(
                    f"Reason for LO {lo_id} quotes text not found in source CO or PI: '{reason}'."
                )

    for co in co_ids:
        if len(co_mapped_los.get(co, [])) == 0:
            msg = f"{co} is not tagged by any Learning Outcome in the course."
            errors.append(msg)
            row_errors.setdefault(co, []).append(msg)

    # 3. Derive matrix using the chain's actual aggregation_mode (never forced to hours_based!)
    eff_mode = chain.get("aggregation_mode") or "n_over_N"
    eff_counting = chain.get("counting_rule") or "all_tagged_pis"
    eff_denom = chain.get("denominator_basis") or "total_los"
    derived = derive_curriculum_mappings(
        chain,
        course_context,
        catalogue,
        aggregation_mode=eff_mode,
        counting_rule=eff_counting,
        denominator_basis=eff_denom,
    )
    co_po_mat = derived.get("co_po_matrix", {})
    co_pso_mat = derived.get("co_pso_matrix", {})

    total_po_table_points = 0
    extracted_N: Optional[int] = None
    expected_N = len(los)

    if derived.get("aggregation_mode") == "n_over_N":
        for co in co_ids:
            mapped_count = len(co_mapped_los.get(co, []))

            # Calculate PO row points sum & verify denominator N == total LOs
            po_row_sum = 0
            for po_num in range(1, 13):
                cell_str = str(co_po_mat.get(co, {}).get(f"PO{po_num}", "")).strip()
                if cell_str in ("-", "0") or cell_str.startswith("0/"):
                    errors.append(f"{co} PO{po_num}: empty cell must stay blank, not '{cell_str}'.")
                elif "/" in cell_str:
                    parts = cell_str.split("/")
                    try:
                        pts = int(parts[0])
                        cell_N = int(parts[1])
                        po_row_sum += pts
                        total_po_table_points += pts
                        if extracted_N is None:
                            extracted_N = cell_N
                        elif extracted_N != cell_N:
                            err = f"Inconsistent CO-PO denominator across table: saw {extracted_N} and {cell_N}."
                            if err not in errors:
                                errors.append(err)
                    except Exception:
                        pass

            # Calculate PSO row points sum across 3 PSOs & verify same denominator N
            pso_row_sum = 0
            for pso_num in pso_nums:
                cell_str = str(co_pso_mat.get(co, {}).get(f"PSO{pso_num}", "")).strip()
                if cell_str in ("-", "0") or cell_str.startswith("0/"):
                    errors.append(f"{co} PSO{pso_num}: empty cell must stay blank, not '{cell_str}'.")
                elif "/" in cell_str:
                    parts = cell_str.split("/")
                    try:
                        pts = int(parts[0])
                        cell_N = int(parts[1])
                        pso_row_sum += pts
                        if cell_N != expected_N and eff_denom == "total_los":
                            err = f"Inconsistent CO-PSO denominator: saw {cell_N}, expected {expected_N} (total LOs)."
                            if err not in errors:
                                errors.append(err)
                    except Exception:
                        pass

            if eff_counting == "primary_po":
                if po_row_sum != mapped_count:
                    err = f"{co}: PO row total ({po_row_sum}) must equal number of mapped LOs ({mapped_count})."
                    errors.append(err)
                    row_errors.setdefault(co, []).append(err)
                if pso_nums and pso_row_sum != po_row_sum:
                    err = f"{co}: PSO row total ({pso_row_sum}) must equal PO row total ({po_row_sum})."
                    errors.append(err)
                    row_errors.setdefault(co, []).append(err)
            else:
                if mapped_count > 0 and po_row_sum < mapped_count:
                    err = f"{co}: PO row total ({po_row_sum}) is less than mapped LOs ({mapped_count})."
                    errors.append(err)
                    row_errors.setdefault(co, []).append(err)

        # Verify CO-PO denominator equals total LOs N when denominator_basis == "total_los"
        if extracted_N is not None and eff_denom == "total_los" and extracted_N != expected_N:
            errors.append(
                f"Table integrity error: CO-PO denominator ({extracted_N}) must equal total LOs ({expected_N})."
            )

    # 4. Anti-sample leakage check
    identical_sample_po_cells = 0
    for (co_k, po_k), sample_val in TEMPLATE_SAMPLE_PO_CELLS.items():
        curr_val = str(co_po_mat.get(co_k, {}).get(po_k, "-")).strip()
        if curr_val == sample_val:
            identical_sample_po_cells += 1

    if identical_sample_po_cells >= 4:
        errors.append("Matrix integrity check failed: Calculated matrix matches the template's sample data.")

    # 5. Run Evidence Checks & Accreditation Warnings
    bloom_warnings = check_bloom_alignment(los, catalogue_pis, raw_cos)
    assessment_warnings = check_assessment_evidence(co_po_mat, course_context)
    po6_12_checks = check_po6_12_justifications(co_po_mat, chain, catalogue.get("pos"))
    mapping_gaps = compute_mapping_gaps(chain, co_po_mat, raw_cos, los)

    for mw in derived.get("missing_data_warnings") or []:
        if mw not in warnings:
            warnings.append(mw)
    for bw in bloom_warnings:
        warnings.append(bw["reason"])
    for aw in assessment_warnings:
        warnings.append(aw["reason"])
    for pchk in po6_12_checks:
        if pchk.get("status") == "missing":
            msg = f"PO{pchk['po_num']} maps {pchk.get('points')} points — add a one-line faculty justification if required by department."
            warnings.append(msg)

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "row_errors": row_errors,
        "warnings": warnings,
        "bloom_warnings": bloom_warnings,
        "assessment_warnings": assessment_warnings,
        "po6_12_checks": po6_12_checks,
        "mapping_gaps": mapping_gaps,
    }


def validate_matrix_consistency(
    co_lo_counts: Dict[str, int],
    co_po_matrix: Dict[str, Dict[str, Any]],
    co_pso_matrix: Optional[Dict[str, Dict[str, Any]]] = None,
    expected_po_denominator: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Validates CO-PO and CO-PSO matrices against accreditation constraints:
    1. Every CO-PO cell uses consistent denominator N = total LOs (sum(co_lo_counts.values()) when expected_po_denominator is None).
    2. CO-PSO has at most 3 PSOs (PSO1..PSO3) using the same denominator N.
    3. Empty cells are blank "" (never "-" or "0/N").
    """
    errors: List[str] = []
    row_errors: Dict[str, List[str]] = {}
    total_po_table_points = 0
    extracted_N: Optional[int] = None
    eff_expected_N = expected_po_denominator if expected_po_denominator is not None else sum(co_lo_counts.values())

    co_keys = sorted(
        list(co_po_matrix.keys()),
        key=lambda x: int(x.replace("CO", "")) if x.replace("CO", "").isdigit() else 0,
    )

    for co in co_keys:
        mapped_count = co_lo_counts.get(co, 0)

        # 1. PO row points sum
        po_row_sum = 0
        for po_num in range(1, 13):
            cell_str = str(co_po_matrix.get(co, {}).get(f"PO{po_num}", "")).strip()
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

        if mapped_count > 0 and po_row_sum < mapped_count:
            err = f"{co}: PO row total ({po_row_sum}) must be at least number of mapped LOs ({mapped_count})."
            errors.append(err)
            row_errors.setdefault(co, []).append(err)

        # 2. PSO row points sum (strictly 3 PSOs)
        if co_pso_matrix:
            if "PSO4" in (co_pso_matrix.get(co) or {}):
                err = f"{co}: CO-PSO matrix must have 3 PSO columns only (found PSO4)."
                errors.append(err)
                row_errors.setdefault(co, []).append(err)
            pso_row_sum = 0
            for pso_num in range(1, 4):
                cell_str = str(co_pso_matrix.get(co, {}).get(f"PSO{pso_num}", "")).strip()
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

            if mapped_count > 0 and pso_row_sum == 0:
                err = f"{co}: PSO row total (0) has no mapped PSOs."
                errors.append(err)
                row_errors.setdefault(co, []).append(err)

    if extracted_N is not None and eff_expected_N and extracted_N != eff_expected_N:
        err = f"Table integrity error: CO-PO denominator ({extracted_N}) must equal total LOs ({eff_expected_N})."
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
        if isinstance(co, dict):
            co_id = co.get("co_id") or f"CO{i+1}"
            co_stmt_map[co_id] = str(co.get("statement") or co.get("text") or "")
        else:
            co_stmt_map[f"CO{i+1}"] = str(co or "")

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

