"""
Validates that an extracted PDF's text actually looks like a course
syllabus or marking scheme, before it gets embedded and stored.

Two-stage optimization:
  1. Deterministic structural check (free, instant, <1ms):
     If the document has 3+ matching domain structural keywords and sufficient
     length, it is verified immediately with high confidence.
  2. LLM classification fallback:
     Only borderline documents (2 keyword matches) trigger an LLM check
     to confirm document type without unnecessary network latency for valid files.
"""

import json
from dataclasses import dataclass

from app.agents.base import request_groq_completion
from app.core.config import settings

VALIDATION_MODEL = settings.GROQ_MODEL


MIN_CHARS = 300

HEURISTIC_KEYWORDS = {
    "syllabus": [
        "unit",
        "course outcome",
        "textbook",
        "reference",
        "topics",
        "hours",
        "credits",
        "prerequisite",
        "module",
        "syllabus",
    ],
    "marking_scheme": [
        "marks",
        "internal",
        "external",
        "weightage",
        "assessment",
        "examination",
        "passing",
        "evaluation",
        "component",
    ],
}


class DocumentValidationError(Exception):
    """Raised when an uploaded file doesn't look like the
    document type it was uploaded as."""

    pass


@dataclass
class ValidationResult:
    is_valid: bool
    confidence: str
    reason: str


def _count_keyword_hits(text: str, doc_type: str) -> int:
    if len(text.strip()) < MIN_CHARS:
        return 0

    lowered = text.lower()
    keywords = HEURISTIC_KEYWORDS.get(doc_type, [])
    return sum(1 for kw in keywords if kw in lowered)


def _heuristic_check(text: str, doc_type: str) -> bool:
    return _count_keyword_hits(text, doc_type) >= 2


def _llm_check(text: str, doc_type: str) -> ValidationResult:
    label = (
        "course syllabus"
        if doc_type == "syllabus"
        else "marking scheme / assessment weightage document"
    )

    # We only need enough text to classify the document.
    excerpt = text[:4000]

    completion = request_groq_completion(
        model=VALIDATION_MODEL,
        temperature=0,
        json_mode=True,
        messages=[
            {
                "role": "system",
                "content": (
                    f"You verify whether a document is a university {label}. "
                    'Return JSON: {"is_valid": bool, '
                    '"confidence": "high"|"medium"|"low", '
                    '"reason": string}. '
                    "The reason must be one sentence and specific to what "
                    "is actually present in the text. "
                    "Be strict: a document about the same general subject "
                    "but not structured as a "
                    f"{label} (for example, a textbook chapter, "
                    "research paper, or unrelated form) is NOT valid."
                ),
            },
            {
                "role": "user",
                "content": excerpt,
            },
        ],
    )

    raw = completion.choices[0].message.content

    if not raw:
        raise RuntimeError(
            "OpenRouter returned an empty response during document validation."
        )

    result = json.loads(raw)

    return ValidationResult(**result)


def validate_document(
    text: str,
    doc_type: str
) -> ValidationResult:
    """
    doc_type: "syllabus" | "marking_scheme"

    Raises DocumentValidationError if structural criteria fail.
    Uses deterministic fast-path when 3+ structural curriculum sections match,
    otherwise falls back to LLM validation.
    """
    if doc_type not in HEURISTIC_KEYWORDS:
        raise ValueError(f"Unknown doc_type '{doc_type}'")

    hits = _count_keyword_hits(text, doc_type)
    label = "syllabus" if doc_type == "syllabus" else "marking scheme"

    if hits < 2:
        raise DocumentValidationError(
            f"This file doesn't look like a {label} — "
            "it's too short or missing expected structure "
            "(units/outcomes for a syllabus; marks/weightage "
            "for a marking scheme). "
            "Please check you uploaded the right file."
        )

    # Fast deterministic verification: 3+ strong structural matches require no LLM roundtrip
    if hits >= 3:
        return ValidationResult(
            is_valid=True,
            confidence="high",
            reason=f"Verified structural {label} format with {hits} matching curriculum sections.",
        )

    # Borderline case (hits == 2): invoke LLM check for precision
    result = _llm_check(text, doc_type)

    if not result.is_valid:
        raise DocumentValidationError(
            f"This doesn't appear to be a {label}. "
            f"{result.reason} "
            "Please upload the correct document."
        )

    return result
