"""
A1 — Syllabus parser
A2 — Marking scheme parser

Both pull their source text via rag_service.build_agent_context() rather than
re-reading the full PDF, then ask the LLM to structure it into the
ParsedSyllabus / ParsedMarkingScheme shape defined in aap_context.py.
"""

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.core.config import settings
from app.core.database import SessionLocal
from app.schemas.aap_context import AAPContext, ParsedSyllabus, ParsedMarkingScheme
from app.services.rag_service import build_agent_context


def _load_context_threadsafe(course_id: str, query: str, top_k: int, source_type: str) -> str:
    """Use a dedicated short-lived DB session so parallel parser threads never
    share a single SQLAlchemy Session concurrently."""
    local_db = SessionLocal()
    try:
        return build_agent_context(
            local_db,
            course_id=course_id,
            agent_query=query,
            top_k=top_k,
            source_type=source_type,
        )
    finally:
        local_db.close()


class SyllabusParserAgent(BaseAgent):
    name = "A1_SyllabusParser"
    model = settings.GROQ_MODEL

    def __init__(self, db: Session | None = None):
        self.db = db

    def run(self, context: AAPContext) -> AAPContext:
        raw_context = _load_context_threadsafe(
            course_id=context.course.course_id,
            query="course units, topics, textbooks, references, prerequisites",
            top_k=10,
            source_type="syllabus",
        )

        result = self.call_llm(
            system_prompt=self._with_instruction(
                "You are an academic syllabus parser. Extract structured data from the "
                "given syllabus text. Return JSON with keys: raw_units (list of "
                "{unit_title, topics: [...], hours}), textbooks (list of strings), "
                "references (list of strings), prerequisites (list of strings), "
                "keywords (list of strings, max 15)."
            ),
            user_prompt=raw_context,
        )

        context.parsed_syllabus = ParsedSyllabus(**result)
        return context


class MarkingSchemeParserAgent(BaseAgent):
    name = "A2_MarkingSchemeParser"
    model = settings.GROQ_MODEL

    def __init__(self, db: Session | None = None):
        self.db = db

    def run(self, context: AAPContext) -> AAPContext:
        raw_context = _load_context_threadsafe(
            course_id=context.course.course_id,
            query="marking scheme, assessment weightage, internal external marks",
            top_k=10,
            source_type="marking_scheme",
        )

        result = self.call_llm(
            system_prompt=(
                "You are an academic marking-scheme parser. Extract structured data "
                "from the given marking scheme text. Return JSON with keys: "
                "components (list of {name, weight (int, percent or marks), type: "
                "'internal'|'external'}), total_marks (int or null), "
                "passing_criteria (string or null)."
            ),
            user_prompt=raw_context,
        )

        context.parsed_marking_scheme = ParsedMarkingScheme(**result)
        return context
