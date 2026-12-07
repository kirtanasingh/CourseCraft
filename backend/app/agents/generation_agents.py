"""
A3  — Course objective agent   (llama-3.3-70b)
A4  — CO generator             (llama-3.3-70b)  — also writes learning_outcomes (see note)
A5  — CO-PO-PSO mapper         (llama-3.3-70b)
A6  — Lesson planner           (llama-3.3-70b)
A7  — Assignment generator     (llama-3.3-70b)
A8  — Assessment planner       (llama-3.3-70b)
A9  — Lab activity agent       (llama-3.3-70b)
A10 — Rubric builder           (llama-3.3-70b)

Each agent reads the AAPContext fields it depends on (already populated by
earlier agents in the orchestrator's run order) and writes its own field(s).

All system prompts are passed through self._with_instruction() so a faculty
member's regeneration note (e.g. "make CO3 more measurable") gets applied
when the orchestrator re-runs a single agent from the Phase 3 review loop.
"""

import json

from pydantic import ValidationError

from app.agents.base import AgentError, BaseAgent
from app.core.config import settings
from app.schemas.aap_context import AAPContext, CourseOutcome, POPSOMapping

# One configured model across the pipeline prevents a hidden agent-specific
# model from failing due to project model permissions or unexpected limits.
MODEL = settings.GROQ_MODEL


class CourseObjectiveAgent(BaseAgent):
    """A3 — depends on: parsed_syllabus"""

    name = "A3_CourseObjective"
    model = MODEL

    def run(self, context: AAPContext) -> AAPContext:
        syllabus = context.parsed_syllabus
        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You write Course Objectives for a university course — broad, "
                "instructor-facing statements of intent (distinct from measurable "
                "Course Outcomes). Return JSON: {\"objectives\": [string, ...]} "
                "with 4-6 objectives."
            ),
            user_prompt=json.dumps(
                {"course": context.course.model_dump(), "units": [
                    {"unit_title": (u.get("unit_title", "") if isinstance(u, dict) else getattr(u, "unit_title", "")),
                     "topics": (u.get("topics", []) if isinstance(u, dict) else getattr(u, "topics", []))[:8]}
                    for u in (syllabus.raw_units if syllabus and syllabus.raw_units else [])
                ]}
            ),
        )
        context.course_objectives = result["objectives"]
        return context


class COGeneratorAgent(BaseAgent):
    """A4 — depends on: course_objectives, parsed_syllabus.

    NOTE: also writes `learning_outcomes`. The original 17-agent spec had no
    separate agent for the "Learning Outcomes" AAP section — it's derived
    here as student-facing rephrasings of the COs (same substance, "I can..."
    framing instead of instructor-facing action-verb statements) rather than
    left unpopulated. If you'd rather have a dedicated A4b agent for this,
    split it out; functionally nothing downstream depends on which agent
    writes the field.
    """

    name = "A4_COGenerator"
    model = MODEL

    def run(self, context: AAPContext) -> AAPContext:
        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You write Course Outcomes (COs) — specific, measurable statements "
                "using Bloom's Taxonomy action verbs, one per major skill/topic — and "
                "Learning Outcomes, which restate each CO in student-facing 'I can...' "
                "language. Return JSON: {\"outcomes\": [{\"co_id\": \"CO1\", "
                "\"statement\": string, \"blooms_level\": one of remember/understand/"
                "apply/analyze/evaluate/create}, ...], \"learning_outcomes\": "
                "[string, ...]}. Generate 5-7 COs and a matching learning outcome "
                "for each."
            ),
            user_prompt=json.dumps(
                {
                    "objectives": context.course_objectives,
                    "units": context.parsed_syllabus.raw_units if context.parsed_syllabus else [],
                }
            ),
        )
        context.course_outcomes = [CourseOutcome(**co) for co in result["outcomes"]]
        context.learning_outcomes = result["learning_outcomes"]
        return context


class COPOMapperAgent(BaseAgent):
    """A5 — depends on: course_outcomes. Writes both co_po_mapping and co_pso_mapping."""

    name = "A5_COPOMapper"
    model = MODEL

    PO_COUNT = 12   # standard NBA PO1-PO12
    PSO_COUNT = 2

    def _deterministic_fallback(self, context: AAPContext) -> dict[str, list[dict[str, object]]]:
        """Keep the pipeline usable if a provider rejects a complex mapping
        JSON draft. Faculty can still refine these conservative starter
        mappings in review; the agent never leaves downstream stages empty.
        """
        co_po: list[dict[str, object]] = []
        co_pso: list[dict[str, object]] = []
        for index, outcome in enumerate(context.course_outcomes):
            primary = f"PO{(index % self.PO_COUNT) + 1}"
            secondary = f"PO{((index + 1) % self.PO_COUNT) + 1}"
            co_po.append({"co_id": outcome.co_id, "mappings": {primary: 3, secondary: 2}})
            co_pso.append({"co_id": outcome.co_id, "mappings": {f"PSO{(index % self.PSO_COUNT) + 1}": 2}})
        return {"co_po": co_po, "co_pso": co_pso}

    def run(self, context: AAPContext) -> AAPContext:
        try:
            result = self.call_llm(
                system_prompt=self._with_instruction(
                    f"You map Course Outcomes to Program Outcomes (PO1-PO{self.PO_COUNT}) "
                    f"and Program Specific Outcomes (PSO1-PSO{self.PSO_COUNT}) using NBA's "
                    "1 (slight)/2 (moderate)/3 (substantial) correlation scale. Omit a PO/PSO "
                    "key entirely if there's no correlation — don't include zeros. Return exactly one JSON object: "
                    "{\"co_po\": [{\"co_id\": \"CO1\", \"mappings\": {\"PO1\": 3}}], "
                    "\"co_pso\": [{\"co_id\": \"CO1\", \"mappings\": {\"PSO1\": 2}}]}."
                ),
                user_prompt=json.dumps({"course_outcomes": [co.model_dump() for co in context.course_outcomes]}),
            )
        except AgentError:
            result = self._deterministic_fallback(context)
        try:
            context.co_po_mapping = [POPSOMapping(**m) for m in result["co_po"]]
            context.co_pso_mapping = [POPSOMapping(**m) for m in result["co_pso"]]
        except (KeyError, TypeError, ValidationError):
            fallback = self._deterministic_fallback(context)
            context.co_po_mapping = [POPSOMapping(**m) for m in fallback["co_po"]]
            context.co_pso_mapping = [POPSOMapping(**m) for m in fallback["co_pso"]]
        return context


class LessonPlannerAgent(BaseAgent):
    """A6 — depends on: parsed_syllabus, course_outcomes"""

    name = "A6_LessonPlanner"
    model = MODEL

    def run(self, context: AAPContext) -> AAPContext:
        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You build a theory-only week-by-week lesson plan (NO laboratory sessions or practicals) tagged to Course Outcomes. "
                "Each week's topic MUST be a descriptive multi-topic phrase combining 2-4 related syllabus topics "
                "(never bare single acronyms like CYK, RNN, or LSTM), cover every module topic at least once, "
                "and never repeat a topic across weeks unless marked (contd.). "
                "Return JSON: {\"plan\": [{\"week\": int, \"topic\": string, "
                "\"hours\": int, \"co_tags\": [str, ...]}, ...]} covering the full "
                "syllabus across a standard 14-15 week semester."
            ),
            user_prompt=json.dumps(
                {
                    "units": context.parsed_syllabus.raw_units if context.parsed_syllabus else [],
                    "course_outcomes": [co.model_dump() for co in context.course_outcomes],
                }
            ),
        )
        context.lesson_plan = result["plan"]
        return context


class AssignmentGeneratorAgent(BaseAgent):
    """A7 — depends on: lesson_plan, course_outcomes"""

    name = "A7_AssignmentGenerator"
    model = MODEL

    def run(self, context: AAPContext) -> AAPContext:
        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You design assignments tagged to Course Outcomes and lesson plan "
                "weeks. Return JSON: {\"assignments\": [{\"title\": string, "
                "\"description\": string, \"co_tags\": [str,...], \"due_week\": int, "
                "\"marks\": int}, ...]}. Generate 4-6 assignments spread across the term."
            ),
            user_prompt=json.dumps(
                {
                    "lesson_plan": context.lesson_plan,
                    "course_outcomes": [co.model_dump() for co in context.course_outcomes],
                }
            ),
        )
        context.assignments = result["assignments"]
        return context


class AssessmentPlannerAgent(BaseAgent):
    """A8 — depends on: parsed_marking_scheme, course_outcomes"""

    name = "A8_AssessmentPlanner"
    model = MODEL

    def run(self, context: AAPContext) -> AAPContext:
        scheme = context.parsed_marking_scheme
        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You build an assessment plan that maps each marking-scheme component "
                "to the Course Outcomes it evaluates. Return JSON: {\"plan\": "
                "[{\"component\": string, \"weight\": number, \"type\": "
                "'internal'|'external', \"co_tags\": [str,...]}, ...]}."
            ),
            user_prompt=json.dumps(
                {
                    "marking_scheme": scheme.model_dump() if scheme else {},
                    "course_outcomes": [co.model_dump() for co in context.course_outcomes],
                }
            ),
        )
        context.assessment_plan = result["plan"]
        return context


class LabActivityAgent(BaseAgent):
    """A9 — depends on: parsed_syllabus, course_outcomes. Only meaningful for lab-bearing courses."""

    name = "A9_LabActivity"
    model = MODEL

    def run(self, context: AAPContext) -> AAPContext:
        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You design exclusively PBL (Problem-Based Learning) lab practicals tied to Course Outcomes and modules "
                "(include integer module_no on each practical). Every experiment MUST follow a problem-based approach where "
                "students solve a defined real-world or subject-specific problem (never use non-PBL activity types). If the syllabus "
                "has no lab component, return an empty list rather than inventing one. "
                "Return JSON: {\"practicals\": [{\"title\": string, \"objective\": "
                "string, \"pbl\": \"Yes\", \"co_tags\": [str,...], \"week\": int}, ...]}."
            ),
            user_prompt=json.dumps(
                {
                    "units": context.parsed_syllabus.raw_units if context.parsed_syllabus else [],
                    "course_outcomes": [co.model_dump() for co in context.course_outcomes],
                }
            ),
        )
        context.lab_practicals = result["practicals"]
        return context


class RubricBuilderAgent(BaseAgent):
    """A10 — depends on: assignments, lab_practicals"""

    name = "A10_RubricBuilder"
    model = MODEL

    def run(self, context: AAPContext) -> AAPContext:
        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You build grading rubrics for assignments and lab practicals. "
                "Return JSON: {\"rubrics\": [{\"item_title\": string, \"criteria\": "
                "[{\"name\": string, \"max_marks\": int, \"description\": string}, ...]}"
                ", ...]}."
            ),
            user_prompt=json.dumps(
                {"assignments": context.assignments, "lab_practicals": context.lab_practicals}
            ),
        )
        context.rubrics = result["rubrics"]
        return context
