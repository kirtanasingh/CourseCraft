"""
A16 — NBA compliance checker (mixtral-8x7b)

Runs last before assembly. Checks the fully-built context against NBA's
structural requirements (every CO must map to at least one PO, every CO must
be assessed somewhere, Bloom's levels should span a reasonable range) and
produces the nba_compliance annexure + a pass/fail per rule the frontend's
NBA Compliance screen can render as a checklist.
"""

import json

from app.agents.base import BaseAgent
from app.core.config import settings
from app.services.bloom_utils import CANONICAL_BLOOM_ORDER, normalize_bloom_levels

MODEL = settings.GROQ_MODEL


class NBAComplianceAgent(BaseAgent):
    name = "A16_NBACompliance"
    model = MODEL

    def run(self, context):
        co_ids = [co.co_id for co in context.course_outcomes]
        mapped_co_ids = {m.co_id for m in context.co_po_mapping}
        assessed_co_ids = {
            tag
            for item in context.assessment_plan
            for tag in item.get("co_tags", [])
        }

        bloom_set = {
            lvl
            for co in context.course_outcomes
            for lvl in normalize_bloom_levels(getattr(co, "blooms_level", None))
        }
        checks = {
            "all_cos_mapped_to_po": sorted(set(co_ids) - mapped_co_ids) == [],
            "all_cos_assessed": sorted(set(co_ids) - assessed_co_ids) == [],
            "min_co_count_met": len(co_ids) >= 5,
            "blooms_spread": len(bloom_set) >= 3,
        }

        # Let the LLM write the human-readable notes/recommendations; the
        # boolean checks above are computed deterministically so compliance
        # status doesn't depend on the model getting arithmetic right.
        result = self.call_llm(
            system_prompt=(
                "You are an NBA (National Board of Accreditation) compliance "
                "reviewer. Given these deterministic check results and the course "
                "outcomes, write a short note for each failing check explaining "
                "what to fix, and one overall summary. Return JSON: {\"notes\": "
                "{\"<check_name>\": string, ...}, \"summary\": string}. Only include "
                "notes for checks that are false."
            ),
            user_prompt=json.dumps(
                {
                    "checks": checks,
                    "course_outcomes": [co.model_dump() for co in context.course_outcomes],
                }
            ),
        )

        bloom_coverage = {
            lvl: sorted(
                co.co_id
                for co in context.course_outcomes
                if lvl in normalize_bloom_levels(getattr(co, "blooms_level", None))
            )
            for lvl in CANONICAL_BLOOM_ORDER
        }
        context.nba_compliance = {
            "checks": checks,
            "notes": result.get("notes", {}),
            "summary": result.get("summary", ""),
            "overall_pass": all(checks.values()),
            "bloom_coverage": bloom_coverage,
        }
        return context
