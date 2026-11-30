

import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.agents.base import AgentError
from app.agents.parser_agents import SyllabusParserAgent, MarkingSchemeParserAgent
from app.agents.generation_agents import (
    CourseObjectiveAgent,
    COGeneratorAgent,
    COPOMapperAgent,
    LessonPlannerAgent,
    AssignmentGeneratorAgent,
    AssessmentPlannerAgent,
    LabActivityAgent,
    RubricBuilderAgent,
)
from app.agents.search_agents import (
    ResearchPaperAgent,
    IndustryMapperAgent,
    MOOCAgent,
    GuestSpeakerAgent,
    CompetitionFinderAgent,
)
from app.agents.compliance_agent import NBAComplianceAgent
from app.agents.assembly_agent import DocumentAssemblerAgent
from app.schemas.aap_context import AAPContext, CourseMeta
from app.models.generation_job import GenerationJob
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.aap_section import AAPSection


class OrchestratorError(Exception):
    def __init__(self, failed_agents: list[str]):
        self.failed_agents = failed_agents
        super().__init__(f"Agents failed: {', '.join(failed_agents)}")

SECTION_KEYS = [
    "course_objectives", "course_outcomes", "co_po_mapping", "co_pso_mapping",
    "learning_outcomes", "lesson_plan", "assignments", "assessment_plan",
    "lab_practicals", "research_papers", "industry_map", "mooc_recommendations",
    "references", "nba_annexure",
]


def _save_sections(context, course_id: uuid.UUID, db: Session) -> None:
    """Persists every currently-populated section to aap_sections, so
    partial progress survives even if a later stage fails."""
    for key in SECTION_KEYS:
        value = context.section_content(key)
        if not value:
            continue
        existing = (
            db.query(AAPSection)
            .filter(AAPSection.course_id == course_id, AAPSection.section_key == key)
            .first()
        )
        if existing:
            existing.content = value
            existing.status = "generated"
        else:
            db.add(AAPSection(
                course_id=course_id,
                section_key=key,
                content=value,
                status="generated",
            ))
    db.commit()

def _run_stage(agents: list, context: AAPContext, job: GenerationJob, db: Session) -> list[str]:
    """Runs a list of agents in parallel threads (I/O-bound: LLM/search
    calls). Returns list of agent names that failed. Context mutation from
    each agent is applied sequentially after the threads complete, since
    AAPContext isn't thread-safe to write concurrently."""
    failed: list[str] = []

    # Persist "running" before submitting work. The progress endpoint can
    # now report parallel agents live instead of only reporting completions.
    job.progress = {
        **(job.progress or {}),
        **{agent.name: "running" for agent in agents},
    }
    db.commit()

    with ThreadPoolExecutor(max_workers=max(len(agents), 1)) as pool:
        futures = {pool.submit(agent.run, context.model_copy(deep=True)): agent for agent in agents}

        for future in as_completed(futures):
            agent = futures[future]
            try:
                result = future.result()
                # Merge this agent's writes back into the shared context.
                # Each agent only writes its own field(s), so last-write-wins
                # per field across a parallel stage is safe.
                updated = result[0] if isinstance(result, tuple) else result
                for field in updated.model_fields_set:
                    setattr(context, field, getattr(updated, field))

                job.current_agent = agent.name
                job.progress = {**(job.progress or {}), agent.name: "complete"}
                db.commit()

            except AgentError as e:
                failed.append(agent.name)
                job.progress = {**(job.progress or {}), agent.name: f"failed: {e}"}
                db.commit()

    return failed


def run_pipeline(
    db: Session,
    job_id: uuid.UUID,
    course_meta: CourseMeta,
) -> tuple[AAPContext, Optional[str]]:
    job = db.get(GenerationJob, job_id)
    job.status = "running"
    job.progress = {}
    db.commit()

    context = AAPContext(course=course_meta)
    all_failed: list[str] = []

    stages = [
        [SyllabusParserAgent(db), MarkingSchemeParserAgent(db)],
        [CourseObjectiveAgent()],
        [COGeneratorAgent()],
        [
            COPOMapperAgent(),
            ResearchPaperAgent(),
            IndustryMapperAgent(),
            MOOCAgent(),
            GuestSpeakerAgent(),
            CompetitionFinderAgent(),
        ],
        [LessonPlannerAgent(), AssessmentPlannerAgent()],
        [AssignmentGeneratorAgent(), LabActivityAgent()],
        [RubricBuilderAgent()],
        [NBAComplianceAgent()],
    ]

    for stage in stages:
        failed = _run_stage(stage, context, job, db)
        all_failed.extend(failed)
        _save_sections(context, uuid.UUID(context.course.course_id), db)
        if failed:
            job.status = "failed"
            db.commit()
            raise OrchestratorError(all_failed)

    
    job.current_agent = "A17_DocumentAssembler"
    job.progress = {**(job.progress or {}), "A17_DocumentAssembler": "running"}
    db.commit()

    course = db.get(Course, uuid.UUID(context.course.course_id))
    course.context_snapshot = context.model_dump(mode="json")

    job.progress = {**(job.progress or {}), "A17_DocumentAssembler": "complete"}
    job.status = "complete"
    job.current_agent = None
    db.commit()

    return context, None


# ---------------------------------------------------------------------------
# Single-section regeneration (used by Phase 3's POST /sections/.../regenerate)
# ---------------------------------------------------------------------------

# Maps a section_key (as stored in aap_sections) to the agent(s) that produce
# it. Some agents write more than one section at once (A5 writes both PO and
# PSO mappings, A4 writes both course_outcomes and learning_outcomes) — in
# those cases every affected section_key is re-persisted, not just the one
# the faculty member clicked "regenerate" on, so the pair never drifts out
# of sync with each other.
def _build_section_agent_map(db: Session) -> dict[str, tuple]:
    from app.agents.parser_agents import SyllabusParserAgent
    from app.agents.generation_agents import (
        CourseObjectiveAgent,
        COGeneratorAgent,
        COPOMapperAgent,
        LessonPlannerAgent,
        AssignmentGeneratorAgent,
        AssessmentPlannerAgent,
        LabActivityAgent,
    )
    from app.agents.search_agents import ResearchPaperAgent, IndustryMapperAgent, MOOCAgent
    from app.agents.compliance_agent import NBAComplianceAgent

    return {
        "course_objectives": (CourseObjectiveAgent(), ["course_objectives"]),
        "course_outcomes": (COGeneratorAgent(), ["course_outcomes", "learning_outcomes"]),
        "learning_outcomes": (COGeneratorAgent(), ["course_outcomes", "learning_outcomes"]),
        "co_po_mapping": (COPOMapperAgent(), ["co_po_mapping", "co_pso_mapping"]),
        "co_pso_mapping": (COPOMapperAgent(), ["co_po_mapping", "co_pso_mapping"]),
        "lesson_plan": (LessonPlannerAgent(), ["lesson_plan"]),
        "assignments": (AssignmentGeneratorAgent(), ["assignments"]),
        "assessment_plan": (AssessmentPlannerAgent(), ["assessment_plan"]),
        "lab_practicals": (LabActivityAgent(), ["lab_practicals"]),
        "references": (SyllabusParserAgent(db), ["references"]),
        "research_papers": (ResearchPaperAgent(), ["research_papers"]),
        "industry_map": (IndustryMapperAgent(), ["industry_map"]),
        "mooc_recommendations": (MOOCAgent(), ["mooc_recommendations"]),
        "nba_annexure": (NBAComplianceAgent(), ["nba_annexure"]),
    }


class RegenerationError(Exception):
    pass


def run_single_agent(
    db: Session,
    course_id: uuid.UUID,
    section_key: str,
    instruction: Optional[str] = None,
) -> dict[str, object]:
    """Re-runs just the agent responsible for `section_key`, using the
    course's saved context_snapshot as input (falls back to raising if no
    full generation has ever completed — there's no context to regenerate
    from). Returns {section_key: new_content} for every section the agent
    touched, so the caller can persist each one.
    """
    course = db.get(Course, course_id)
    if not course or not course.context_snapshot:
        raise RegenerationError(
            "No prior generation found for this course — run full AAP generation "
            "at least once before regenerating an individual section."
        )

    context = AAPContext(**course.context_snapshot)

    agent_map = _build_section_agent_map(db)
    if section_key not in agent_map:
        raise RegenerationError(f"No agent mapped for section_key '{section_key}'")

    agent, affected_keys = agent_map[section_key]
    agent.instruction = instruction

    try:
        context = agent.run(context)
    except AgentError as e:
        raise RegenerationError(str(e))

    # Save the updated snapshot so the next regenerate (of this or any other
    # section) builds on the latest state rather than the last full run.
    course.context_snapshot = context.model_dump(mode="json")
    db.commit()

    return {key: context.section_content(key) for key in affected_keys}
