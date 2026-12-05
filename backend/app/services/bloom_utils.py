"""
Canonical Bloom's Taxonomy level normalizer shared across NBA Evaluator, Detailed Syllabus, and Mappings.
Normalizes all forms (case-insensitive, British/US spelling, L1-L6, lists, 'and'/slash-separated)
into canonical keys: remember | understand | apply | analyze | evaluate | create.
"""

from __future__ import annotations

import re
from typing import Any, List

CANONICAL_BLOOM_ORDER = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

_TOKEN_TO_CANONICAL = {
    "l1": "remember",
    "level 1": "remember",
    "level1": "remember",
    "remember": "remember",
    "remembering": "remember",
    "recall": "remember",
    "knowledge": "remember",
    "l2": "understand",
    "level 2": "understand",
    "level2": "understand",
    "understand": "understand",
    "understanding": "understand",
    "comprehension": "understand",
    "l3": "apply",
    "level 3": "apply",
    "level3": "apply",
    "apply": "apply",
    "applying": "apply",
    "application": "apply",
    "l4": "analyze",
    "level 4": "analyze",
    "level4": "analyze",
    "analyze": "analyze",
    "analyzing": "analyze",
    "analyse": "analyze",
    "analysing": "analyze",
    "analysis": "analyze",
    "l5": "evaluate",
    "level 5": "evaluate",
    "level5": "evaluate",
    "evaluate": "evaluate",
    "evaluating": "evaluate",
    "evaluation": "evaluate",
    "l6": "create",
    "level 6": "create",
    "level6": "create",
    "create": "create",
    "creating": "create",
    "synthesis": "create",
    "design": "create",
}


def normalize_bloom_levels(raw: Any) -> List[str]:
    """Extracts ordered unique canonical Bloom levels from string, list, 'L1..L6', 'and'/comma strings."""
    if raw is None:
        return []
    parts: List[str] = []
    if isinstance(raw, (list, tuple, set)):
        for item in raw:
            parts.extend(normalize_bloom_levels(item))
        return list(dict.fromkeys(parts))

    text = str(raw).strip().lower()
    if not text:
        return []

    chunks = re.split(r"[,;/&|]+|\band\b", text)
    found: List[str] = []
    for chunk in chunks:
        c = re.sub(r"\s+", " ", chunk).strip(" .:-()")
        if not c:
            continue
        if c in _TOKEN_TO_CANONICAL:
            canon = _TOKEN_TO_CANONICAL[c]
            if canon not in found:
                found.append(canon)
            continue
        # Match multi-word strings like "L3 Apply" or "BT3 Applying"
        for tok, canon in _TOKEN_TO_CANONICAL.items():
            if re.search(rf"\b{re.escape(tok)}\b", c):
                if canon not in found:
                    found.append(canon)
    return found


def normalize_primary_bloom(raw: Any, default: str = "apply") -> str:
    levels = normalize_bloom_levels(raw)
    return levels[0] if levels else default
