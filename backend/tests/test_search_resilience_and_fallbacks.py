"""
Tests for Tavily quota resilience, unified search caching/capping, circuit breaker,
free keyless fallbacks, Layer 3 degraded completion, Sources & Verification audit,
retry-research endpoint, and QA/test live-Tavily guard.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from main import app
from app.agents.base import BaseAgent
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.generation_job import GenerationJob
from app.models.user import User
from app.services import orchestrator, search_service
from app.services.aap_section4_verifier import _tavily_search as verifier_tavily_search
from app.schemas.aap_context import AAPContext, CourseMeta, CourseOutcome, ParsedMarkingScheme, ParsedSyllabus

client = TestClient(app)


@dataclass
class _FakeResponse:
    status_code: int
    payload: Any = None
    text: str = ""

    def json(self) -> Any:
        return self.payload


def _fake_keyless_http(url: str, **_kwargs) -> _FakeResponse:
    u = url.lower()
    if "api.openalex.org/works" in u:
        return _FakeResponse(
            200,
            {
                "results": [
                    {
                        "id": "https://openalex.org/W1001",
                        "doi": "https://doi.org/10.1000/ml.2024.01",
                        "title": "Probabilistic Graphical Models in Modern Machine Learning",
                        "publication_year": 2024,
                        "authorships": [
                            {
                                "author": {
                                    "id": "https://openalex.org/A1001",
                                    "display_name": "Daphne Koller",
                                },
                                "institutions": [{"display_name": "Stanford University"}],
                            }
                        ],
                        "primary_location": {"source": {"display_name": "JMLR"}},
                        "abstract_inverted_index": {"Unified": [0], "graphical": [1], "inference.": [2]},
                    }
                ]
            },
        )
    if "api.openalex.org/authors" in u:
        return _FakeResponse(
            200,
            {
                "results": [
                    {
                        "id": "https://openalex.org/A2001",
                        "display_name": "Dr. Ananya Rao",
                        "last_known_institutions": [{"display_name": "IISc Bengaluru"}],
                        "works_count": 42,
                        "cited_by_count": 1200,
                    }
                ]
            },
        )
    if "api.openalex.org/institutions" in u:
        return _FakeResponse(
            200,
            {
                "results": [
                    {
                        "id": "https://openalex.org/I3001",
                        "display_name": "IIT Bombay",
                        "homepage_url": "https://www.iitb.ac.in",
                        "country_code": "IN",
                    }
                ]
            },
        )
    if "openlibrary.org/search.json" in u:
        return _FakeResponse(
            200,
            {
                "docs": [
                    {
                        "title": "Pattern Recognition and Machine Learning",
                        "key": "/works/OL12345W",
                        "author_name": ["Christopher Bishop"],
                        "first_publish_year": 2006,
                    }
                ]
            },
        )
    if "ocw.mit.edu" in u:
        return _FakeResponse(
            200,
            text='<a href="/courses/6-036-introduction-to-machine-learning-fall-2020/">6.036 Introduction to Machine Learning</a>',
        )
    if "nptel.ac.in" in u:
        return _FakeResponse(200, text="<html><title>NPTEL Courses - Machine Learning</title></html>")
    if "sih.gov.in" in u or "kaggle.com" in u:
        return _FakeResponse(200, text="<html><title>National Machine Learning Hackathon</title></html>")
    if "api.crossref.org" in u or "api.semanticscholar.org" in u:
        return _FakeResponse(200, {"message": {"items": []}, "data": []})
    return _FakeResponse(404, {})


def _make_user_and_course(db) -> tuple[User, Course, dict[str, str]]:
    user = User(
        id=uuid.uuid4(),
        email=f"resilience_{uuid.uuid4().hex[:6]}@vit.edu",
        hashed_password="test-hashed-password",
        full_name="Prof. Search Tester",
        department="Information Technology",
        roles=["faculty"],
    )
    db.add(user)
    db.flush()

    course = Course(
        id=uuid.uuid4(),
        user_id=user.id,
        course_code="PCIT15T",
        course_name="Machine Learning",
        semester="5",
        department="Information Technology",
        program="B.Tech Information Technology",
        teaching_hours=30,
        credits=3,
        context_snapshot={
            "course": {"course_code": "PCIT15T", "course_name": "Machine Learning", "semester": "5", "teaching_hours": 30},
            "modules": [
                {"module_no": 1, "title": "Supervised Learning", "topics": "Regression, classification, decision trees", "hours": 15},
                {"module_no": 2, "title": "Unsupervised Learning", "topics": "Clustering, PCA, graphical models", "hours": 15},
            ],
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Analyze supervised ML algorithms.", "blooms_level": "analyze"},
                {"co_id": "CO2", "statement": "Apply clustering and dimensionality reduction.", "blooms_level": "apply"},
            ],
        },
    )
    db.add(course)
    db.commit()
    token = create_access_token({"sub": str(user.id), "tv": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}
    return user, course, headers


@pytest.fixture(autouse=True)
def _clean_search_state(monkeypatch, tmp_path):
    monkeypatch.setattr(search_service, "SEARCH_CACHE_DIR", tmp_path / "search_cache")
    monkeypatch.setattr(search_service, "VERIFICATION_CACHE_DIR", tmp_path / "verification_cache")
    search_service.reset_global_quota_state()
    yield
    search_service.reset_global_quota_state()


def test_quota_error_trips_circuit_breaker_and_pipeline_completes_degraded(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE_TAVILY", "1")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-placeholder-never-printed")

    tavily_calls: list[str] = []

    def _quota_error_tavily(query: str, max_results: int = 5, *, search_depth: str = "basic"):
        tavily_calls.append(query)
        raise RuntimeError("Tavily HTTP 429: This request exceeds your plan's set usage limit.")

    def _fast_non_layer3_run(self, context: AAPContext, db=None):
        if self.name == "A1_SyllabusParser":
            context.parsed_syllabus = ParsedSyllabus(
                raw_units=[
                    {"module_no": 1, "title": "Supervised Learning", "topics": "Regression, classification, trees", "hours": 15},
                    {"module_no": 2, "title": "Unsupervised Learning", "topics": "Clustering, PCA, graphical models", "hours": 15},
                ],
                keywords=["Machine Learning", "Supervised Learning", "Graphical Models"],
            )
        elif self.name == "A2_MarkingSchemeParser":
            context.parsed_marking_scheme = ParsedMarkingScheme(components=[{"name": "MSE", "weight": 30}], total_marks=100)
        elif self.name == "A3_CourseObjective":
            context.course_objectives = ["Understand Machine Learning foundations."]
        elif self.name == "A4_COGenerator":
            context.course_outcomes = [CourseOutcome(co_id="CO1", statement="Analyze ML models.", blooms_level="analyze")]
        elif self.name == "A5_COPOMapper":
            context.co_po_mapping = []
        elif self.name == "A6_LessonPlanner":
            context.lesson_plan = [{"week": 1, "topic": "Supervised Learning", "hours": 4, "co_tag": "CO1"}]
        elif self.name == "A8_AssessmentPlanner":
            context.assessment_plan = [{"component": "MSE", "marks": 30}]
        elif self.name == "A9_LabActivity":
            context.lab_practicals = [{"no": 1, "title": "Linear Regression Lab"}]
        elif self.name == "A7_AssignmentGenerator":
            context.assignments = [{"title": "Assignment 1", "co_tag": "CO1"}]
        elif self.name == "A10_RubricBuilder":
            context.rubrics = [{"criteria": "Accuracy", "max_marks": 10}]
        elif self.name == "A16_NBACompliance":
            context.nba_compliance = {"compliant": True, "score": 92}
        elif self.name == "A17_DocumentAssembler":
            context.export_ready = True
        return context

    db = SessionLocal()
    course = None
    try:
        _user, course, headers = _make_user_and_course(db)
        job = GenerationJob(id=uuid.uuid4(), course_id=course.id, status="queued", total_agents=17, progress={})
        db.add(job)
        db.commit()

        meta = CourseMeta(
            course_id=str(course.id),
            course_name=course.course_name,
            course_code=course.course_code,
            semester=course.semester,
            credits=course.credits,
            department=course.department,
            program=course.program,
        )

        # Stub only non-Layer3 agent .run methods; let REAL A11-A15 execute!
        # For A11-A15's LLM call, simulate offline/quota-free extraction fallback so zero Groq key is needed.
        with (
            patch.object(search_service, "_call_tavily_raw", side_effect=_quota_error_tavily),
            patch.object(search_service, "_http_get", side_effect=_fake_keyless_http),
            patch.object(BaseAgent, "call_llm", side_effect=RuntimeError("LLM disabled in unit test")),
            patch("app.services.orchestrator.SyllabusParserAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.MarkingSchemeParserAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.CourseObjectiveAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.COGeneratorAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.COPOMapperAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.LessonPlannerAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.AssessmentPlannerAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.LabActivityAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.AssignmentGeneratorAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.RubricBuilderAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.NBAComplianceAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.DocumentAssemblerAgent.run", _fast_non_layer3_run),
            patch("app.services.external_verifier_service.warm_verified_context_async", return_value=None),
        ):
            ctx, err = orchestrator.run_pipeline(db, job.id, meta)

        assert err is None
        db.refresh(job)
        db.refresh(course)

        # Circuit breaker: once Tavily threw quota error, subsequent agents/queries skip Tavily (< 5 total)
        assert 1 <= len(tavily_calls) < 5
        pre_seq_calls = len(tavily_calls)
        with search_service.search_run_scope(f"course_{course.id}"):
            seq_resp = search_service.search_web("post-trip verification query", category="papers")
        assert len(tavily_calls) == pre_seq_calls
        assert seq_resp.degraded is True
        assert job.status == "complete"

        for l3 in orchestrator.LAYER3_AGENT_FIELDS:
            status_val = str((job.progress or {}).get(l3) or "")
            assert status_val.startswith("degraded:"), f"{l3} expected degraded status, got {status_val!r}"
            assert "used fallback sources" in status_val

        # Layer 3 populated fallback records
        assert len(ctx.research_papers) >= 1
        assert len(ctx.mooc_recommendations) >= 1
        assert len(ctx.guest_speakers) >= 1
        assert len(ctx.competitions) >= 1
        assert len(ctx.industry_map) >= 1

        # Sources and Verification has Layer 3 degraded audit entries
        va_sec = (
            db.query(AAPSection)
            .filter(AAPSection.course_id == course.id, AAPSection.section_key == "verification_audit")
            .first()
        )
        assert va_sec is not None and isinstance(va_sec.content, list)
        l3_rows = [r for r in va_sec.content if isinstance(r, dict) and str(r.get("section", "")).startswith("Layer 3")]
        assert len(l3_rows) == 5
        assert all("fallback" in str(r.get("reason", "")).lower() for r in l3_rows)

        # Status API returns banner & degraded metadata
        st_resp = client.get(f"/api/generate/status/{job.id}", headers=headers)
        assert st_resp.status_code == 200
        st_data = st_resp.json()
        assert st_data["status"] == "complete"
        assert st_data["has_degraded"] is True
        assert st_data["search_quota_exhausted"] is True
        assert st_data["search_banner"] == "Search quota reached: some research sections use free sources"
        assert len(st_data["degraded_agents"]) == 5

        # Settings search-status returns plain-language quota state and NEVER leaks the raw key
        ss_resp = client.get("/api/generate/search-status", headers=headers)
        assert ss_resp.status_code == 200
        ss_data = ss_resp.json()
        assert ss_data["configured"] is True
        assert ss_data["status"] == "exhausted"
        assert "tvly-test-placeholder" not in str(ss_data)
    finally:
        if course is not None:
            search_service.reset_search_run(f"course_{course.id}")
        db.close()


def test_empty_fallbacks_still_complete_pipeline_with_no_results_reason(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE_TAVILY", "1")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-placeholder")

    def _quota_error_tavily(query: str, max_results: int = 5, *, search_depth: str = "basic"):
        raise RuntimeError("Tavily HTTP 429: quota exceeded")

    def _empty_http(url: str, **_kwargs) -> _FakeResponse:
        return _FakeResponse(404, {})

    def _fast_non_layer3_run(self, context: AAPContext, db=None):
        return context

    db = SessionLocal()
    course = None
    try:
        _user, course, _headers = _make_user_and_course(db)
        job = GenerationJob(id=uuid.uuid4(), course_id=course.id, status="queued", total_agents=17, progress={})
        db.add(job)
        db.commit()

        meta = CourseMeta(
            course_id=str(course.id),
            course_name="Machine Learning",
            course_code="PCIT15T",
            semester="5",
        )

        with (
            patch.object(search_service, "_call_tavily_raw", side_effect=_quota_error_tavily),
            patch.object(search_service, "_http_get", side_effect=_empty_http),
            patch.object(BaseAgent, "call_llm", side_effect=RuntimeError("offline")),
            patch("app.services.orchestrator.SyllabusParserAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.MarkingSchemeParserAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.CourseObjectiveAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.COGeneratorAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.COPOMapperAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.LessonPlannerAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.AssessmentPlannerAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.LabActivityAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.AssignmentGeneratorAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.RubricBuilderAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.NBAComplianceAgent.run", _fast_non_layer3_run),
            patch("app.services.orchestrator.DocumentAssemblerAgent.run", _fast_non_layer3_run),
            patch("app.services.external_verifier_service.warm_verified_context_async", return_value=None),
        ):
            _ctx, err = orchestrator.run_pipeline(db, job.id, meta)

        assert err is None
        db.refresh(job)
        assert job.status == "complete"
        for l3 in orchestrator.LAYER3_AGENT_FIELDS:
            assert "no results" in str((job.progress or {}).get(l3) or "").lower()
    finally:
        if course is not None:
            search_service.reset_search_run(f"course_{course.id}")
        db.close()


def test_cache_hit_and_shared_session_prevent_repeat_tavily_calls(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE_TAVILY", "1")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")

    calls: list[str] = []

    def _ok_tavily(query: str, max_results: int = 5, *, search_depth: str = "basic"):
        calls.append(query)
        return [{"title": "Graphical Models Survey", "url": "https://example.org/pgm", "content": "Survey", "source": "Tavily"}]

    with patch.object(search_service, "_call_tavily_raw", side_effect=_ok_tavily):
        # First run fills 30-day disk cache
        r1 = search_service.search_web("  Probabilistic   Graphical Models  ", category="papers")
        assert r1.provider == "tavily"
        assert r1.from_cache is False
        assert len(r1.results) == 1

        # Second call with normalized whitespace/case hits disk cache -> zero new Tavily call
        r2 = search_service.search_web("probabilistic graphical models", category="papers")
        assert r2.provider == "cache"
        assert r2.from_cache is True
        assert len(calls) == 1

        # Verifier _tavily_search shares the exact same unified cache
        r3 = verifier_tavily_search("PROBABILISTIC GRAPHICAL MODELS", max_results=3)
        assert len(r3) == 1
        assert len(calls) == 1

        # Distinct query inside search_run_scope shares session memory between agents
        run_id = f"cache_share_{uuid.uuid4().hex[:6]}"
        try:
            with search_service.search_run_scope(run_id, cap=10) as sess:
                s1 = search_service.search_web("Machine Learning NPTEL syllabus", category="moocs")
                s2 = search_service.search_web("machine learning   nptel syllabus", category="moocs")
                assert s1.provider == "tavily"
                assert s2.provider == "shared"
                assert s2.from_cache is True
                assert sess.calls_used == 1
                assert len(calls) == 2
        finally:
            search_service.reset_search_run(run_id)


def test_per_run_cap_enforced_and_switches_to_fallback(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE_TAVILY", "1")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")

    calls: list[str] = []

    def _ok_tavily(query: str, max_results: int = 5, *, search_depth: str = "basic"):
        calls.append(query)
        return [{"title": f"Result for {query}", "url": f"https://example.org/{len(calls)}", "content": "OK", "source": "Tavily"}]

    run_id = f"cap_test_{uuid.uuid4().hex[:6]}"
    try:
        with (
            patch.object(search_service, "_call_tavily_raw", side_effect=_ok_tavily),
            patch.object(search_service, "_http_get", side_effect=_fake_keyless_http),
        ):
            with search_service.search_run_scope(run_id, cap=2) as sess:
                r1 = search_service.search_web("distinct query alpha", category="papers")
                r2 = search_service.search_web("distinct query beta", category="papers")
                r3 = search_service.search_web("distinct query gamma", category="papers")
                r4 = search_service.search_web("distinct query delta", category="books")

                assert r1.provider == "tavily"
                assert r2.provider == "tavily"
                assert r3.degraded is True and "cap reached (2/2)" in r3.reason
                assert r4.degraded is True and "cap reached (2/2)" in r4.reason
                assert len(calls) == 2
                assert sess.calls_used == 2
                assert sess.fallback_calls == 2
    finally:
        search_service.reset_search_run(run_id)


def test_live_tavily_blocked_in_test_mode_without_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("ALLOW_LIVE_TAVILY", raising=False)
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")

    calls: list[str] = []

    def _should_not_run(*args, **kwargs):
        calls.append("called")
        return []

    with (
        patch.object(search_service, "_call_tavily_raw", side_effect=_should_not_run),
        patch.object(search_service, "_http_get", side_effect=_fake_keyless_http),
    ):
        resp = search_service.search_web("guard test query", category="papers")
        assert len(calls) == 0
        assert resp.degraded is True
        assert "test/qa mode" in resp.reason.lower()
        assert len(resp.results) >= 1


def test_retry_research_endpoint_reruns_layer3_only(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE_TAVILY", "1")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")

    db = SessionLocal()
    course = None
    try:
        _user, course, headers = _make_user_and_course(db)
        job = GenerationJob(
            id=uuid.uuid4(),
            course_id=course.id,
            status="complete",
            total_agents=17,
            progress={
                "A3_CourseObjective": "complete",
                "A11_ResearchPaper": "degraded: Search service quota reached - used fallback sources",
                "A12_IndustryMapper": "degraded: Search service quota reached - used fallback sources",
                "A13_MOOC": "degraded: Search service quota reached - used fallback sources",
                "A14_GuestSpeaker": "degraded: Search service quota reached - used fallback sources",
                "A15_CompetitionFinder": "degraded: Search service quota reached - used fallback sources",
            },
        )
        db.add(job)
        db.commit()

        def _recovered_tavily(query: str, max_results: int = 5, *, search_depth: str = "basic"):
            return [{"title": f"Recovered item for {query[:30]}", "url": "https://example.org/recovered", "content": "Verified", "source": "Tavily"}]

        with (
            patch.object(search_service, "_call_tavily_raw", side_effect=_recovered_tavily),
            patch.object(BaseAgent, "call_llm", side_effect=RuntimeError("use deterministic fallback")),
        ):
            resp = client.post(f"/api/generate/{course.id}/retry-research", headers=headers)

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "complete"
        assert data["has_degraded"] is False
        assert data["degraded_agents"] == {}
        for l3 in orchestrator.LAYER3_AGENT_FIELDS:
            assert data["progress"].get(l3) == "complete"
    finally:
        if course is not None:
            search_service.reset_search_run(f"course_{course.id}")
        db.close()


def test_qa_script_sets_coursecraft_qa_guard_without_live_flag():
    qa_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "qa", "run_live_aec01t_verification.py")
    )
    assert os.path.exists(qa_path)
    # Importing qa script without --live-tavily must set COURSECRAFT_QA=1 and NOT enable ALLOW_LIVE_TAVILY
    code = (
        "import os, sys; from pathlib import Path; "
        "os.environ.pop('ALLOW_LIVE_TAVILY', None); "
        "sys.argv = ['qa']; "
        f"src = Path({qa_path!r}).read_text(encoding='utf-8').split('def main(')[0]; "
        f"ns = {{'__file__': {qa_path!r}}}; exec(compile(src, {qa_path!r}, 'exec'), ns); "
        "assert os.environ.get('COURSECRAFT_QA') == '1'; "
        "assert not os.environ.get('ALLOW_LIVE_TAVILY'); "
        "print('QA_GUARD_OK')"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert "QA_GUARD_OK" in res.stdout
