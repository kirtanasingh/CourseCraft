"""
AAPContext — the single shared state object that flows through the whole
17-agent pipeline. Each agent reads the fields it needs and writes the
field(s) it owns. The orchestrator persists this to `generation_jobs.progress`
after every agent completes, and individual section content gets written to
`aap_sections.content` keyed by section_key.

This schema is the contract between agents — if an agent's output shape
changes, update it here first so downstream agents don't silently break.
"""

from typing import Any, Optional
from pydantic import BaseModel, Field


class CourseMeta(BaseModel):
    course_id: str
    course_name: str
    course_code: str
    semester: str
    credits: Optional[int] = None
    department: Optional[str] = None
    program: Optional[str] = None


class ParsedSyllabus(BaseModel):
    """Written by A1."""
    raw_units: list[dict[str, Any]] = Field(default_factory=list)   # unit title, topics, hours
    textbooks: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)


class ParsedMarkingScheme(BaseModel):
    """Written by A2."""
    components: list[dict[str, Any]] = Field(default_factory=list)  # name, weight, type (internal/external)
    total_marks: Optional[int] = None
    passing_criteria: Optional[str] = None


class CourseOutcome(BaseModel):
    co_id: str          # "CO1", "CO2", ...
    statement: str
    blooms_level: Optional[str] = None   # remember/understand/apply/analyze/evaluate/create


class POPSOMapping(BaseModel):
    co_id: str
    mappings: dict[str, int] = Field(default_factory=dict)  # e.g. {"PO1": 3, "PO2": 2}


class AAPContext(BaseModel):
    """The full shared state. Optional/empty until the owning agent runs."""

    course: CourseMeta

    # A1, A2
    parsed_syllabus: Optional[ParsedSyllabus] = None
    parsed_marking_scheme: Optional[ParsedMarkingScheme] = None

    # A3, A4
    course_objectives: list[str] = Field(default_factory=list)
    course_outcomes: list[CourseOutcome] = Field(default_factory=list)

    # A5
    co_po_mapping: list[POPSOMapping] = Field(default_factory=list)
    co_pso_mapping: list[POPSOMapping] = Field(default_factory=list)

    # A6-A10
    learning_outcomes: list[str] = Field(default_factory=list)
    lesson_plan: list[dict[str, Any]] = Field(default_factory=list)      # week, topic, hours, CO tag
    assignments: list[dict[str, Any]] = Field(default_factory=list)
    assessment_plan: list[dict[str, Any]] = Field(default_factory=list)
    lab_practicals: list[dict[str, Any]] = Field(default_factory=list)
    rubrics: list[dict[str, Any]] = Field(default_factory=list)

    # A11-A15 (Tavily-backed)
    research_papers: list[dict[str, Any]] = Field(default_factory=list)   # title, authors, url, relevance
    industry_map: list[dict[str, Any]] = Field(default_factory=list)      # company, application, CO tag
    mooc_recommendations: list[dict[str, Any]] = Field(default_factory=list)
    guest_speakers: list[dict[str, Any]] = Field(default_factory=list)
    competitions: list[dict[str, Any]] = Field(default_factory=list)

    # A16
    nba_compliance: dict[str, Any] = Field(default_factory=dict)   # per-section pass/fail + notes

    # A17 fills this in last
    export_ready: bool = False

    def section_content(self, section_key: str) -> Any:
        """Maps a section_key (as used in aap_sections table) to its slice
        of context, for the orchestrator to persist per-section."""
        mapping = {
            "course_objectives": self.course_objectives,
            "course_outcomes": [co.model_dump() for co in self.course_outcomes],
            "co_po_mapping": [m.model_dump() for m in self.co_po_mapping],
            "co_pso_mapping": [m.model_dump() for m in self.co_pso_mapping],
            "learning_outcomes": self.learning_outcomes,
            "lesson_plan": self.lesson_plan,
            "assignments": self.assignments,
            "assessment_plan": self.assessment_plan,
            "lab_practicals": self.lab_practicals,
            "research_papers": self.research_papers,
            "industry_map": self.industry_map,
            "mooc_recommendations": self.mooc_recommendations,
            "references": self.parsed_syllabus.references if self.parsed_syllabus else [],
            "nba_annexure": self.nba_compliance,
        }
        return mapping.get(section_key)
