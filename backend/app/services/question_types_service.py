"""
Question Types Service.

Generates module-tailored pedagogical question types via structured AI call from analyzed content.
- Enforces conditional options:
    * Numerical: only if formulas/numerical problems detected
    * Derivation: only if derivations/proofs detected
    * Diagram: only if diagrams/architectural figures detected
    * Case-study: only if case studies/applications detected
- Always includes standard fallback set: "Theory / Conceptual", "Short Answer"
- Always includes "Custom" option with free-text support
- Caches generated options per module
"""

import logging
import re
import threading
from typing import Any, Dict, List, Optional, Set

from app.agents.base import request_groq_completion, _parse_json_object
from app.core.config import settings

logger = logging.getLogger(__name__)

# In-memory cache for question types per module: (cache_key -> List[str])
_MODULE_QUESTION_TYPES_CACHE: Dict[str, List[str]] = {}
_CACHE_LOCK = threading.Lock()

# Standard universal fallbacks
FALLBACK_QUESTION_TYPES = [
    "Theory / Conceptual",
    "Short Answer",
]

# Conditional types
NUMERICAL_TYPE = "Numerical / Calculation"
DERIVATION_TYPE = "Derivation / Proof"
DIAGRAM_TYPE = "Diagram / Architecture"
CASE_STUDY_TYPE = "Case Study / Application"
CUSTOM_TYPE = "Custom"


def clear_question_types_cache():
    """Clears the question types cache (useful for tests)."""
    with _CACHE_LOCK:
        _MODULE_QUESTION_TYPES_CACHE.clear()


def detect_module_capabilities(
    content_types: Set[str],
    sample_text: str = "",
) -> Dict[str, bool]:
    """Evaluates whether numerical, derivation, diagram, or case-study types should be permitted."""
    ct_lower = {str(ct).lower().strip() for ct in content_types}

    has_numerical = any(t in ct_lower for t in ["formulas", "numerical_problems", "numerical", "calculations", "calculation"])
    has_derivation = any(t in ct_lower for t in ["derivations", "derivation", "proofs", "proof"])
    has_diagram = any(t in ct_lower for t in ["diagrams", "diagram", "architecture", "architectures", "figures", "figure"])
    has_case_study = any(t in ct_lower for t in ["case_studies", "case_study", "applications", "application"])

    # Fallback to regex text analysis only if content_types was completely empty
    if not ct_lower and sample_text:
        text_lower = sample_text.lower()
        has_numerical = bool(re.search(r"\b(calculate|compute|solve for|numerical|value of|equation)\b", text_lower))
        has_derivation = bool(re.search(r"\b(derive|derivation|proof|prove that|invariant|theorem)\b", text_lower))
        has_diagram = bool(re.search(r"\b(diagram|architecture|schematic|flowchart|figure|component block)\b", text_lower))
        has_case_study = bool(re.search(r"\b(case study|scenario|real-world|industrial deployment|incident report|failure mode)\b", text_lower))

    return {
        "has_numerical": has_numerical,
        "has_derivation": has_derivation,
        "has_diagram": has_diagram,
        "has_case_study": has_case_study,
    }


def get_question_types_for_module(
    module_id: str,
    module_name: str,
    content_types: Optional[List[str]] = None,
    topics: Optional[List[str]] = None,
    sample_chunks: Optional[List[Dict[str, Any]]] = None,
    course_name: str = "",
    cache_key: Optional[str] = None,
) -> List[str]:
    """Returns 4-8 tailored question types for a module, incorporating fallback and conditional rules."""
    ckey = cache_key or f"{course_name}::{module_id}::{module_name}"
    with _CACHE_LOCK:
        if ckey in _MODULE_QUESTION_TYPES_CACHE:
            return list(_MODULE_QUESTION_TYPES_CACHE[ckey])

    # Gather text sample from chunks
    chunks_text = "\n".join([c.get("text", "") for c in (sample_chunks or [])[:5]])
    ct_set = set(content_types or [])
    for c in sample_chunks or []:
        for ct in c.get("content_types", []):
            ct_set.add(ct)

    caps = detect_module_capabilities(ct_set, chunks_text)

    # Base list always starts with fallback set
    base_options = list(FALLBACK_QUESTION_TYPES)

    # Add permitted conditional types
    if caps["has_numerical"]:
        base_options.append(NUMERICAL_TYPE)
    if caps["has_derivation"]:
        base_options.append(DERIVATION_TYPE)
    if caps["has_diagram"]:
        base_options.append(DIAGRAM_TYPE)
    if caps["has_case_study"]:
        base_options.append(CASE_STUDY_TYPE)

    # Attempt structured AI generation of domain-specific pedagogical types
    ai_generated_types: List[str] = []
    topics_str = ", ".join(topics[:5]) if topics else module_name

    prompt = f"""You are an expert engineering university curriculum designer setting formal exam questions.
Analyze the following course module and generate 4 to 6 specific, highly pedagogical question types tailored strictly to this subject matter.

Course: {course_name or 'Engineering'}
Module: {module_name}
Topics: {topics_str}

Detected Content Types: {', '.join(sorted(list(ct_set))) or 'General'}
Sample Source Excerpts:
{chunks_text[:1200] if chunks_text else 'Foundational concepts and principles.'}

RULES:
1. Provide concise, descriptive question style titles (e.g. 'Trade-off Comparison Matrix', 'Algorithmic Trace & Complexity', 'System Protocol Synthesis', 'Fault-Tolerance Evaluation').
2. ONLY include 'Numerical Calculation' if mathematical equations or numbers are present in the text.
3. ONLY include 'Derivation / Proof' if mathematical derivations or proofs are present.
4. ONLY include 'Diagram / Architecture' if architectural schematics or block diagrams are present.
5. Return ONLY a JSON object with this exact shape:
{{
  "question_types": ["Type 1", "Type 2", "Type 3", "Type 4"]
}}
"""

    try:
        response = request_groq_completion(
            model=settings.GROQ_MODEL,
            messages=[
                {"role": "system", "content": "You are a university examination expert. You output only valid JSON objects."},
                {"role": "user", "content": prompt},
            ],
            json_mode=True,
            temperature=0.2,
        )
        data = _parse_json_object(response.choices[0].message.content)
        raw_types = data.get("question_types", [])
        if isinstance(raw_types, list):
            for t in raw_types:
                clean_t = str(t).strip()
                # Enforce conditional constraints on AI output
                if "numerical" in clean_t.lower() or "calculation" in clean_t.lower():
                    if not caps["has_numerical"]:
                        continue
                if "derivation" in clean_t.lower() or "proof" in clean_t.lower():
                    if not caps["has_derivation"]:
                        continue
                if "diagram" in clean_t.lower() or "architecture" in clean_t.lower():
                    if not caps["has_diagram"]:
                        continue
                if "case study" in clean_t.lower():
                    if not caps["has_case_study"]:
                        continue
                if clean_t and clean_t not in base_options and len(clean_t) < 50:
                    ai_generated_types.append(clean_t)
    except Exception as e:
        logger.warning(f"Could not generate AI question types for module '{module_name}': {e}")

    # Combine: fallback + conditional + AI types
    combined: List[str] = []
    seen = set()

    for item in base_options + ai_generated_types:
        if item.lower() not in seen:
            seen.add(item.lower())
            combined.append(item)

    # Bound to 4 to 8 options (excluding Custom)
    final_types = combined[:8]
    if len(final_types) < 4:
        # Guarantee minimum 4 types
        fillers = ["Applied Scenario", "Comparative Evaluation", "Design Problem"]
        for f in fillers:
            if f.lower() not in seen:
                seen.add(f.lower())
                final_types.append(f)
            if len(final_types) >= 4:
                break

    # Always append Custom at the end
    final_types.append(CUSTOM_TYPE)

    with _CACHE_LOCK:
        _MODULE_QUESTION_TYPES_CACHE[ckey] = final_types

    return list(final_types)
