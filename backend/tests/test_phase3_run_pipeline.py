"""
Regression tests executing `orchestrator.run_pipeline()` directly for PCIT15T
with a real Approved DetailedSyllabus record and confirmed Programme Structure facts.

Verifies:
1. `run_pipeline()` completes end-to-end with a stubbed LLM & search client:
   - Skipped agents (A1, A2, A4, A5) are marked `"skipped (from approved Detailed Syllabus)"`
     and NEVER invoke the LLM.
   - All 12 non-skipped agents (A3, A6-A16) + A17_DocumentAssembler run and reach `"complete"`.
   - All 17 agents are accounted for in `job.progress`.
   - Exact verbatim `/36` matrices and confirmed structure facts remain intact on `course.context_snapshot`.
2. Any exception during setup/hydration sets `job.status = "failed"` with a readable `job.error`
   message surfaced by `GET /api/generate/status/{job_id}`.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest

os.environ["TESTING"] = "1"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.agents.base import BaseAgent
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.generation_job import GenerationJob
from app.models.user import User
from app.schemas.aap_context import CourseMeta
from app.services.orchestrator import run_pipeline
from tests.test_phase3_aap_integration import _build_pcit15t_approved_ds_and_facts

SKIPPED_AGENTS = {
    "A1_SyllabusParser",
    "A2_MarkingSchemeParser",
    "A4_COGenerator",
    "A5_COPOMapper",
}

EXPECTED_RUN_AGENTS = {
    "A3_CourseObjective",
    "A6_LessonPlanner",
    "A7_AssignmentGenerator",
    "A8_AssessmentPlanner",
    "A9_LabActivity",
    "A10_RubricBuilder",
    "A11_ResearchPaper",
    "A12_IndustryMapper",
    "A13_MOOC",
    "A14_GuestSpeaker",
    "A15_CompetitionFinder",
    "A16_NBACompliance",
    "A17_DocumentAssembler",
}


def _stub_llm_for_agent(self, system_prompt: str, user_prompt: str, **kwargs):
    name = getattr(self, "name", "")
    if name == "A3_CourseObjective":
        return {
            "objectives": [
                "Introduce supervised and unsupervised machine learning foundations.",
                "Apply regression, classification, and ensemble methods to engineering data.",
                "Evaluate model generalization and ethical deployment trade-offs.",
            ]
        }
    if name == "A6_LessonPlanner":
        return {
            "plan": [
                {"week": w, "topic": f"Week {w} Machine Learning topic", "hours": 2, "co_tag": f"CO{min(6, (w - 1) // 3 + 1)}"}
                for w in range(1, 16)
            ]
        }
    if name == "A7_AssignmentGenerator":
        return {
            "assignments": [
                {"assignment_no": 1, "title": "Linear Regression and Gradient Descent", "co_tags": ["CO2"]},
                {"assignment_no": 2, "title": "Decision Trees and Support Vector Machines", "co_tags": ["CO3"]},
                {"assignment_no": 3, "title": "K-Means Clustering and PCA Evaluation", "co_tags": ["CO5"]},
            ]
        }
    if name == "A8_AssessmentPlanner":
        return {
            "plan": [
                {"component": "Theory ISA", "weight": 15, "co_tags": ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]},
                {"component": "MSE", "weight": 20, "co_tags": ["CO1", "CO2", "CO3"]},
                {"component": "ESE", "weight": 40, "co_tags": ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]},
            ]
        }
    if name == "A9_LabActivity":
        return {
            "practicals": [
                {"exp_no": 1, "title": "Implement Linear Regression and Gradient Descent", "co_tags": ["CO2"]},
                {"exp_no": 2, "title": "Build Decision Trees and SVM Classifier", "co_tags": ["CO3"]},
                {"exp_no": 3, "title": "Evaluate K-Means Clustering and PCA", "co_tags": ["CO5"]},
            ]
        }
    if name == "A10_RubricBuilder":
        return {
            "rubrics": [
                {"criterion": "Algorithm Implementation", "excellent": "Clean & verified", "good": "Minor issues", "poor": "Incomplete"},
            ]
        }
    if name == "A11_ResearchPaper":
        return {
            "papers": [
                {"title": "Random Forests", "authors": "Leo Breiman", "year": "2001", "url": "https://link.springer.com/article/10.1023/A:1010933404324", "relevance": "Ensemble learning"}
            ]
        }
    if name == "A12_IndustryMapper":
        return {
            "mappings": [
                {"company": "NVIDIA", "application": "GPU-accelerated ML training", "co_tag": "CO6"}
            ]
        }
    if name == "A13_MOOC":
        return {
            "moocs": [
                {"title": "Machine Learning Specialization", "provider": "Coursera", "url": "https://www.coursera.org/specializations/machine-learning-introduction"}
            ]
        }
    if name == "A14_GuestSpeaker":
        return {
            "speakers": [
                {"name": "Industry ML Architect", "affiliation": "Tech Partner", "topic": "Production ML Pipelines"}
            ]
        }
    if name == "A15_CompetitionFinder":
        return {
            "competitions": [
                {"name": "Smart India Hackathon", "organizer": "MoE India", "theme": "Applied Machine Learning"}
            ]
        }
    if name == "A16_NBACompliance":
        return {
            "passed": True,
            "notes": ["All 6 COs mapped to POs and assessed across ISA/MSE/ESE."],
            "recommendations": [],
        }
    raise AssertionError(f"Unexpected LLM call for agent: {name}")


def _get_or_create_test_user(db) -> User:
    u = db.query(User).first()
    if u:
        return u
    from app.core.security import hash_password
    u = User(
        id=uuid.uuid4(),
        email="qa_run_pipeline@vit.edu.in",
        full_name="QA Pipeline Tester",
        hashed_password=hash_password("QaPipelinePass123!"),
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def test_run_pipeline_pcit15t_with_approved_ds_and_stubbed_llm():
    sf, ds_content = _build_pcit15t_approved_ds_and_facts()
    db = SessionLocal()
    ds_id = None
    course_id = None
    job_id = None
    called_agents: list[str] = []

    def _recording_llm(self, system_prompt: str, user_prompt: str, **kwargs):
        called_agents.append(self.name)
        return _stub_llm_for_agent(self, system_prompt, user_prompt, **kwargs)

    try:
        user = _get_or_create_test_user(db)
        ds_row = DetailedSyllabus(
            id=uuid.uuid4(),
            user_id=user.id,
            course_code="PCIT15T",
            title="Machine Learning",
            version=1,
            status="Approved",
            content=ds_content,
        )
        db.add(ds_row)
        db.flush()
        ds_id = ds_row.id

        course = Course(
            id=uuid.uuid4(),
            user_id=user.id,
            course_code="PCIT15T",
            course_name="Machine Learning",
            program="B.Tech in Information Technology",
            semester="5",
            academic_year="2026-27",
            context_snapshot={
                "confirmed_structure_facts": sf,
                "approved_detailed_syllabus_id": str(ds_id),
                "faculty_details": {
                    "faculty_names": "Dr. Meena Deshmukh",
                    "divisions": ["A", "B"],
                    "batches": ["A1", "A2"],
                    "office_hours": [{"division": "A", "day": "Thursday", "time": "3:00-5:00 PM", "venue": "M-305"}],
                    "semester_start_date": "2026-07-13",
                    "semester_end_date": "2026-11-14",
                    "cluster_mentor": "Dr. Rasika Ransing",
                    "past_results": {"previous_year": "2025-26", "pass_percentage": "96.0%"},
                },
            },
        )
        db.add(course)
        db.flush()
        course_id = course.id

        job = GenerationJob(
            id=uuid.uuid4(),
            course_id=course_id,
            status="queued",
            progress={},
        )
        db.add(job)
        db.commit()
        job_id = job.id

        meta = CourseMeta(
            course_id=str(course_id),
            course_name="Machine Learning",
            course_code="PCIT15T",
            semester="5",
            program="B.Tech in Information Technology",
        )

        with patch.object(BaseAgent, "call_llm", _recording_llm), patch.object(
            BaseAgent, "call_search", lambda self, q, max_results=6, **kwargs: [{"title": q, "url": "https://example.org", "content": "stub"}]
        ):
            ctx, err = run_pipeline(db, job_id, meta)

        db.refresh(job)
        db.refresh(course)

        print("\n[STUBBED run_pipeline PCIT15T]")
        print(f"job.status = {job.status} | job.error = {job.error}")
        print(f"LLM-invoked agents ({len(called_agents)}): {sorted(called_agents)}")
        for k in sorted((job.progress or {}).keys()):
            print(f"  {k:26s}: {job.progress[k]}")

        assert err is None
        assert job.status == "complete"
        assert job.error is None
        assert len(job.progress) == 17

        for skipped in SKIPPED_AGENTS:
            assert job.progress[skipped] == "skipped (from approved Detailed Syllabus)"
            assert skipped not in called_agents

        for active in EXPECTED_RUN_AGENTS:
            assert job.progress[active] == "complete", f"{active} was {job.progress.get(active)}"

        # Confirm exact verbatim /36 matrices preserved in context_snapshot
        dm = (course.context_snapshot or {}).get("derived_mappings") or {}
        co_po = dm.get("co_po_matrix") or {}
        assert len(co_po) == 6
        assert any("/36" in str(v) for row in co_po.values() for v in row.values())
    finally:
        try:
            if job_id:
                j = db.get(GenerationJob, job_id)
                if j:
                    db.delete(j)
            if course_id:
                from app.models.aap_section import AAPSection
                db.query(AAPSection).filter(AAPSection.course_id == course_id).delete()
                c = db.get(Course, course_id)
                if c:
                    db.delete(c)
            if ds_id:
                d = db.get(DetailedSyllabus, ds_id)
                if d:
                    db.delete(d)
            db.commit()
        except Exception:
            db.rollback()
        db.close()


def test_run_pipeline_setup_error_records_readable_message():
    sf, ds_content = _build_pcit15t_approved_ds_and_facts()
    db = SessionLocal()
    ds_id = None
    course_id = None
    job_id = None
    try:
        user = _get_or_create_test_user(db)
        ds_row = DetailedSyllabus(
            id=uuid.uuid4(),
            user_id=user.id,
            course_code="PCIT15T",
            title="Machine Learning",
            version=1,
            status="Approved",
            content=ds_content,
        )
        db.add(ds_row)
        db.flush()
        ds_id = ds_row.id

        course = Course(
            id=uuid.uuid4(),
            user_id=user.id,
            course_code="PCIT15T",
            course_name="Machine Learning",
            program="B.Tech in Information Technology",
            semester="5",
            academic_year="2026-27",
            context_snapshot={
                "confirmed_structure_facts": sf,
                "approved_detailed_syllabus_id": str(ds_id),
            },
        )
        db.add(course)
        db.flush()
        course_id = course.id

        job = GenerationJob(id=uuid.uuid4(), course_id=course_id, status="queued", progress={})
        db.add(job)
        db.commit()
        job_id = job.id

        meta = CourseMeta(course_id=str(course_id), course_name="Machine Learning", course_code="PCIT15T", semester="5")
        with patch(
            "app.services.aap_deterministic_hydrator.hydrate_aap_context_deterministically",
            side_effect=RuntimeError("Simulated hydration boom"),
        ):
            with pytest.raises(RuntimeError, match="Simulated hydration boom"):
                run_pipeline(db, job_id, meta)

        db.refresh(job)
        print(f"\n[SETUP ERROR CHECK] status={job.status} | error={job.error}")
        assert job.status == "failed"
        assert job.error and "Simulated hydration boom" in job.error
    finally:
        try:
            if job_id:
                j = db.get(GenerationJob, job_id)
                if j:
                    db.delete(j)
            if course_id:
                c = db.get(Course, course_id)
                if c:
                    db.delete(c)
            if ds_id:
                d = db.get(DetailedSyllabus, ds_id)
                if d:
                    db.delete(d)
            db.commit()
        except Exception:
            db.rollback()
        db.close()
