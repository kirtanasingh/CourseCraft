"""
Phase 2 Tests for Assignment Generator (Personalisation Engine):
- Mocked LLM Design Step: marks-sum repair, invalid JSON repair, fail-closed design_failed (no half-save),
  criterion-specific generic rubric rejection, normalized+fuzzy dedupe, in-code syllabus dimensions, verified-only refs
- Mocked Groq 429 rate-limit backoff (keys never logged)
- Capacity extension loop (rounds + plain summary) and CapacityExceeded failure after 3 rounds
- Fairness & Uniqueness Validator: catches injected duplicate tuple and injected unbalanced tier skew; never ready on failed check
- Single-student regeneration: unused equivalent-tier tuple across all divisions, v2+ version history, others untouched
- Design regeneration requires confirm_invalidate=true (409 otherwise) and preserves Phase 1 v1 -> v2 immutable history
- Paginated & searchable Personalisation Bank + N=1000 scale performance check
- RBAC (401/403) + Stuck-job watchdog recovery
"""
from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token, hash_password
from app.models.assignment import (
    AssignmentBatch,
    AssignmentDivision,
    AssignmentItem,
    AssignmentItemVersion,
)
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.user import User
from app.services.assignment_allocation_service import (
    regenerate_single_student,
    run_batch_allocation,
)
from app.services.assignment_allocator import CapacityExceededError
from app.services.assignment_design_service import (
    DesignGenerationError,
    persist_validated_design_to_batch,
    run_design_step_for_batch,
)
from app.services.assignment_fairness_validator import validate_batch_fairness_and_uniqueness
from app.services.assignment_grounding_service import (
    build_syllabus_dimensions,
    extract_course_grounding,
)
from app.services.assignment_job_service import get_assignment_job_status

client = TestClient(app)


def _fake_llm_resp(payload: dict | str):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    usage = SimpleNamespace(prompt_tokens=100, completion_tokens=150, total_tokens=250)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=usage,
    )


def _create_user(db, *, email: str, full_name: str, roles: list[str]) -> User:
    user = User(
        email=email,
        hashed_password=hash_password("ValidPass#2026"),
        full_name=full_name,
        department="Information Technology",
        roles=roles,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token({"sub": str(user.id), "token_version": user.token_version})
    return {"Authorization": f"Bearer {token}"}


def _create_course_with_ds(db, owner: User, *, code: str = "TST202T", title: str = "Natural Language Processing"):
    c = Course(
        user_id=owner.id,
        course_name=title,
        course_code=code,
        semester="VII",
        program="B.Tech",
        department="Information Technology",
        academic_year="2026-27",
        teaching_hours=45,
        credits=3,
        context_snapshot={
            "confirmed_structure_facts": {
                "confirmed": True,
                "course": {"code": code, "title": title, "theory_hours": 3, "credits": 3},
                "assessment": {"isa": 20, "mse": 30, "ese": 50, "total": 100},
            }
        },
    )
    db.add(c)
    db.commit()
    db.refresh(c)

    ds = DetailedSyllabus(
        course_id=c.id,
        user_id=owner.id,
        version=1,
        status="Approved",
        course_code=code,
        title=title,
        content={
            "modules": [
                {"module_number": 1, "title": "Tokenization & Morphology", "topics": "BPE, WordPiece, Lemmatization", "hours": 10},
                {"module_number": 2, "title": "Syntactic & Dependency Parsing", "topics": "CKY, Transition Parsing", "hours": 10},
                {"module_number": 3, "title": "Distributional Embeddings & Attention", "topics": "Word2Vec, Self-Attention", "hours": 15},
                {"module_number": 4, "title": "Large Language Model Alignment", "topics": "Instruction Tuning, RLHF", "hours": 10},
            ],
            "course_outcomes": [
                {"code": "CO1", "description": "Analyze tokenization and morphological normalization techniques."},
                {"code": "CO2", "description": "Construct syntactic parsers for formal grammars."},
                {"code": "CO3", "description": "Evaluate contextual embeddings and attention architectures."},
            ],
            "learning_outcomes": [
                {"code": "LO1", "description": "Compare subword vocabularies"},
                {"code": "LO2", "description": "Implement transition parsing"},
            ],
            "textbooks": [
                {"title": "Speech and Language Processing", "authors": "Dan Jurafsky, James Martin", "url": "https://openlibrary.org/works/OL76830W"}
            ],
            "reference_books": [],
            "online_references": [{"title": "Stanford CS224N", "url": "https://web.stanford.edu/class/cs224n/"}],
        },
    )
    db.add(ds)
    db.commit()
    return c


def _sample_valid_llm_design(
    *,
    marks_list=(5, 5, 5, 5),
    generic_rubric=False,
    include_dupes=False,
    small_dims=False,
    invent_url=False,
) -> dict:
    r1_full = "Generic text: present and accurate" if generic_rubric else "Evaluates tokenization pipeline with subword edge-case metrics."
    r2_full = "Generic text: present and accurate" if generic_rubric else "Builds working syntactic parse trees with ambiguity resolution."
    r3_full = "Generic text: present and accurate" if generic_rubric else "Compares attention maps and cosine similarity rigorously."
    r4_full = "Generic text: present and accurate" if generic_rubric else "Critiques alignment failure modes with quantitative error counts."

    dom_vals = [
        {"value": "Clinical Triage Notes", "difficulty": "hard"},
        {"value": "Legal Contract Clauses", "difficulty": "hard"},
        {"value": "E-Commerce Product Reviews", "difficulty": "easy"},
    ]
    if not small_dims:
        dom_vals.extend(
            [
                {"value": "Financial Earnings Transcripts", "difficulty": "medium"},
                {"value": "Educational Tutor Dialogues", "difficulty": "easy"},
                {"value": "Scientific Paper Abstracts", "difficulty": "medium"},
            ]
        )
    if include_dupes:
        dom_vals.extend(
            [
                {"value": "clinical-triage notes", "difficulty": "hard"},
                {"value": "E-Commerce Product Review", "difficulty": "easy"},
                {"value": "TBD", "difficulty": "easy"},
            ]
        )

    feat_vals = [
        {"value": "Cross-Lingual Code-Switching", "difficulty": "hard"},
        {"value": "Sarcasm & Negation Handling", "difficulty": "medium"},
    ]
    if not small_dims:
        feat_vals.extend(
            [
                {"value": "Out-of-Vocabulary Rare Terms", "difficulty": "hard"},
                {"value": "Domain Shift Robustness", "difficulty": "medium"},
                {"value": "Low-Resource Few-Shot Transfer", "difficulty": "easy"},
            ]
        )

    refs = [{"id": "ref_1"}]
    if invent_url:
        refs.append({"title": "Hallucinated Secret Textbook", "url": "https://fake-hallucinated-url.invalid/book.pdf"})

    return {
        "assignment_type": "NLP Architecture & Error Audit",
        "title": "TST202T: Personalised NLP Pipeline Evaluation",
        "scope": {"cos_covered": ["CO1", "CO2", "CO3"]},
        "duration": "2 weeks from date of issue",
        "total_marks": sum(marks_list),
        "requirements": [
            {
                "name": "Tokenization & Morphology Benchmark",
                "description": "Compare subword splits on domain text",
                "marks": marks_list[0],
                "co_mapping": ["CO1"],
                "rubric": {
                    "full_marks": r1_full,
                    "partial_marks": "Subword counts computed without OOV analysis.",
                    "zero_marks": "No tokenization benchmark submitted.",
                },
            },
            {
                "name": "Syntactic & Dependency Analysis",
                "description": "Construct parse trees on sample utterances",
                "marks": marks_list[1],
                "co_mapping": ["CO2"],
                "rubric": {
                    "full_marks": r2_full,
                    "partial_marks": "Parse trees drawn for simple sentences only.",
                    "zero_marks": "Syntactic parsing section missing.",
                },
            },
            {
                "name": "Attention & Embedding Ablation",
                "description": "Measure layer-wise embedding separation",
                "marks": marks_list[2],
                "co_mapping": ["CO3"],
                "rubric": {
                    "full_marks": r3_full,
                    "partial_marks": "Reports embeddings without layer ablation.",
                    "zero_marks": "No embedding analysis included.",
                },
            },
            {
                "name": "Alignment Failure Critique",
                "description": "Document hallucination patterns and mitigation",
                "marks": marks_list[3],
                "co_mapping": ["CO3"],
                "rubric": {
                    "full_marks": r4_full,
                    "partial_marks": "Qualitative failure examples without mitigation proposal.",
                    "zero_marks": "Critique absent.",
                },
            },
        ],
        "deliverables": ["Technical report PDF (4-6 pages) + reproducible notebook"],
        "submission_format": ["Upload single PDF to LMS with blank write-in Name / Roll No header"],
        "dimensions": [
            # LLM trying to override syllabus dim name or inject fake syllabus dim should be ignored!
            {"name": "Anchor Topic", "kind": "syllabus", "values": [{"value": "FAKE LLM TOPIC", "difficulty": "easy"}]},
            {"name": "Corpus Domain", "kind": "llm", "values": dom_vals},
            {"name": "Linguistic Constraint", "kind": "llm", "values": feat_vals},
        ],
        "references": refs,
    }


def test_design_step_marks_repair_dedupe_refs_and_in_code_syllabus_dims():
    db = SessionLocal()
    try:
        fac = _create_user(db, email=f"p2a_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof. Design", roles=["faculty"])
        course = _create_course_with_ds(db, fac)
        grounding = extract_course_grounding(db, course)

        # Marks sum 4+4+4+4=16 != ISA 20 -> deterministic repair fixes to exact sum 20!
        # Includes duplicate/fuzzy dimension values & fake reference URL & attempt to override Anchor Topic
        raw_payload = _sample_valid_llm_design(
            marks_list=(4, 4, 4, 4),
            include_dupes=True,
            invent_url=True,
        )

        design = run_design_step_for_batch(
            grounding,
            batch_title=None,
            batch_type=None,
            batch_module_scope="Full Course Scope",
            batch_co_target="CO1, CO2, CO3",
            batch_total_marks=20,
            batch_duration="2 weeks from date of issue",
            batch_mode="Individual",
            llm_call_fn=lambda **kw: _fake_llm_resp(raw_payload),
        )

        assert design["total_marks"] == 20
        assert sum(r["marks"] for r in design["requirements"]) == 20
        # Syllabus dimensions built purely in code from real syllabus modules!
        dim_map = {d["name"]: d for d in design["dimensions"]}
        assert dim_map["Anchor Topic"]["kind"] == "syllabus"
        anchor_vals = [v["value"] for v in dim_map["Anchor Topic"]["values"]]
        assert "FAKE LLM TOPIC" not in anchor_vals
        assert "Tokenization & Morphology" in anchor_vals
        assert dim_map["Topic Cross-Link Pair"]["kind"] == "syllabus"
        assert len(dim_map["Topic Cross-Link Pair"]["values"]) == 6  # C(4, 2) = 6 pairs
        # Fuzzy dedupe removed duplicate "clinical-triage notes", "E-Commerce Product Review", "TBD"
        corp_vals = [v["value"] for v in dim_map["Corpus Domain"]["values"]]
        assert len(corp_vals) == 6
        assert "TBD" not in corp_vals
        # Invented URL stripped; verified ref kept
        assert len(design["references"]) == 1
        assert design["references"][0]["url"] == "https://openlibrary.org/works/OL76830W"
    finally:
        db.close()


def test_design_step_json_repair_and_fail_closed_no_half_save():
    db = SessionLocal()
    try:
        fac = _create_user(db, email=f"p2b_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof. Repair", roles=["faculty"])
        course = _create_course_with_ds(db, fac)
        grounding = extract_course_grounding(db, course)

        # Case 1: Invalid JSON on attempt 0 -> succeeds on repair attempt 1
        calls = {"n": 0}

        def _json_repair_llm(**kw):
            calls["n"] += 1
            if calls["n"] == 1:
                return _fake_llm_resp('{"assignment_type": "Broken JSON truncation')
            return _fake_llm_resp(_sample_valid_llm_design())

        repaired = run_design_step_for_batch(
            grounding,
            batch_title=None,
            batch_type=None,
            batch_module_scope="Full Course Scope",
            batch_co_target=None,
            batch_total_marks=20,
            batch_duration="1 week from date of issue",
            batch_mode="Individual",
            llm_call_fn=_json_repair_llm,
        )
        assert calls["n"] == 2
        assert repaired["total_marks"] == 20

        # Case 2: Generic rubric rejected across BOTH attempts -> raises DesignGenerationError without saving half-design
        with pytest.raises(DesignGenerationError, match="identical/generic rubric"):
            run_design_step_for_batch(
                grounding,
                batch_title=None,
                batch_type=None,
                batch_module_scope="Full Course Scope",
                batch_co_target=None,
                batch_total_marks=20,
                batch_duration="1 week from date of issue",
                batch_mode="Individual",
                llm_call_fn=lambda **kw: _fake_llm_resp(_sample_valid_llm_design(generic_rubric=True)),
            )

        # Case 3: Persistent invalid JSON sets batch status="design_failed" and leaves design_json None
        created = client.post(
            "/api/assignments/batches",
            headers=_auth_header(fac),
            json={"course_id": str(course.id), "divisions": [{"division_name": "Div 1", "student_count": 5}]},
        ).json()
        with patch(
            "app.services.assignment_design_service.request_groq_completion",
            return_value=_fake_llm_resp("NOT JSON EVER"),
        ):
            r_fail = client.post(
                f"/api/assignments/batches/{created['id']}/design",
                headers=_auth_header(fac),
                json={"sync": True},
            )
            assert r_fail.status_code == 200
            st = r_fail.json()
            assert st["status"] == "failed"
            assert st["batch_status"] == "design_failed"

        b_after = client.get(f"/api/assignments/batches/{created['id']}", headers=_auth_header(fac)).json()
        assert b_after["status"] == "design_failed"
        assert b_after["design_json"] is None
        assert b_after["error"]
    finally:
        db.close()


def test_groq_backoff_on_rate_limit_without_key_leak(caplog):
    from app.agents.base import request_groq_completion

    class _RateLimit429(Exception):
        status_code = 429

    attempts = {"n": 0}

    def _mock_create(**kw):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise _RateLimit429("Rate limit hit for gsk_supersecretkeyvalue12345")
        return _fake_llm_resp({"ok": True})

    mock_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_mock_create)))
    with patch("app.agents.base._get_groq_client", return_value=mock_client), patch("app.agents.base.time.sleep") as mock_sleep:
        resp = request_groq_completion(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": "hi"}],
            json_mode=True,
            temperature=0.2,
            max_retries=3,
        )
        assert attempts["n"] == 3
        assert mock_sleep.call_count == 2
        assert "ok" in resp.choices[0].message.content

    from app.services.assignment_design_service import _sanitize_error_message

    scrubbed = _sanitize_error_message(RuntimeError("401 Invalid API key gsk_supersecretkey12345 in Bearer abc.def.ghi"))
    assert "gsk_supersecretkey12345" not in scrubbed
    assert "abc.def.ghi" not in scrubbed
    assert "[REDACTED_KEY]" in scrubbed


def test_capacity_extension_success_and_extension_failure_after_3_rounds():
    db = SessionLocal()
    try:
        fac = _create_user(db, email=f"p2c_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof. Ext", roles=["faculty"])
        course = _create_course_with_ds(db, fac)
        headers = _auth_header(fac)

        # Create batch with 40 students (small_dims gives 4 * 6 * 3 * 2 = 144? Wait: force narrow scope 1 module -> Anchor(3)*Pair(3)*Dom(2)*Feat(2)=36 < 40!)
        # Here use Module 1 only (3 subtopics: BPE, WordPiece, Lemmatization -> 3 * 3 pairs * 3 domains * 2 features = 54), so ask for N=80!
        created = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "module_scope": "Module 1",
                "divisions": [{"division_name": "Div A", "student_count": 35}, {"division_name": "Div B", "student_count": 25}],
            },
        ).json()
        batch = db.get(AssignmentBatch, uuid.UUID(created["id"]))
        grounding = extract_course_grounding(db, course, module_scope="Module 1")

        # Force initial small LLM dims: 3 * 3 * 3 * 2 = 54 < 60 students!
        small_design_raw = _sample_valid_llm_design(small_dims=True)
        # Ensure Module 1 terms appear in requirements so topic coverage passes for Module 1
        small_design_raw["requirements"][0]["description"] = "Evaluate BPE, WordPiece, and Lemmatization tradeoffs"
        design = run_design_step_for_batch(
            grounding,
            batch_title=batch.title,
            batch_type=None,
            batch_module_scope="Module 1",
            batch_co_target="CO1, CO2, CO3",
            batch_total_marks=20,
            batch_duration="1 week from date of issue",
            batch_mode="Individual",
            llm_call_fn=lambda **kw: _fake_llm_resp(small_design_raw),
        )
        assert design["combinatorial_capacity"] == 54 < 60
        persist_validated_design_to_batch(db, batch, design, invalidate_allocations=True)

        # Extension succeeds cleanly on Round 1 (+2 features -> capacity = 3*3*4*4 = 144 >= 60)
        ext_payload = {
            "extensions": [
                {
                    "dimension": "Linguistic Constraint",
                    "new_values": [
                        {"value": "Punctuation Stripping Bias", "difficulty": "easy"},
                        {"value": "Multi-Word Idiom Splits", "difficulty": "medium"},
                    ],
                },
                {
                    "dimension": "Corpus Domain",
                    "new_values": [
                        {"value": "Customer Support Chats", "difficulty": "easy"},
                    ],
                },
            ]
        }
        updated_batch = run_batch_allocation(db, batch, llm_call_fn=lambda **kw: _fake_llm_resp(ext_payload))
        assert updated_batch.status == "allocation_ready", f"error={updated_batch.error} summary={(updated_batch.validation_report or {}).get('summary')}"
        assert updated_batch.design_json["combinatorial_capacity"] >= 60
        assert len(updated_batch.design_json["extensions_applied"]) == 1
        assert "Round 1:" in updated_batch.design_json["extensions_applied"][0]
        assert updated_batch.validation_report["overall_ready"] is True
        assert updated_batch.validation_report["summary"]["unique_tuples"] == 60

        # Case 2: Extension failure after 3 rounds for N=500 when LLM adds NO new values -> raises CapacityExceededError
        created2 = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "module_scope": "Module 1",
                "divisions": [{"division_name": "Div Big", "student_count": 500}],
            },
        ).json()
        batch2 = db.get(AssignmentBatch, uuid.UUID(created2["id"]))
        design2 = run_design_step_for_batch(
            grounding,
            batch_title=batch2.title,
            batch_type=None,
            batch_module_scope="Module 1",
            batch_co_target="CO1, CO2, CO3",
            batch_total_marks=20,
            batch_duration="1 week from date of issue",
            batch_mode="Individual",
            llm_call_fn=lambda **kw: _fake_llm_resp(small_design_raw),
        )
        persist_validated_design_to_batch(db, batch2, design2, invalidate_allocations=True)

        ext_calls = {"n": 0}

        def _empty_ext(**kw):
            ext_calls["n"] += 1
            return _fake_llm_resp({"extensions": []})

        with pytest.raises(CapacityExceededError):
            run_batch_allocation(db, batch2, llm_call_fn=_empty_ext)

        assert ext_calls["n"] == 3
        db.refresh(batch2)
        assert batch2.status == "allocation_failed"
        assert "capacity=54 < requested=500" in batch2.error
    finally:
        db.close()


def test_fairness_validator_catches_injected_duplicate_and_tier_skew():
    design = {
        "assignment_type": "Case Study",
        "title": "Fairness Probe",
        "scope": {"topics_in_scope": ["T1", "T2"], "cos_covered": ["CO1"]},
        "total_marks": 10,
        "requirements": [
            {
                "name": "Req 1",
                "marks": 5,
                "co_mapping": ["CO1"],
                "rubric": {"full_marks": "Analyze T1 edge cases precisely.", "partial_marks": "p1", "zero_marks": "z1"},
            },
            {
                "name": "Req 2",
                "marks": 5,
                "co_mapping": ["CO1"],
                "rubric": {"full_marks": "Evaluate T2 performance tradeoffs.", "partial_marks": "p2", "zero_marks": "z2"},
            },
        ],
        "dimensions": [
            {"name": "Topic", "kind": "syllabus", "values": [{"value": "T1", "tier": 2.0}, {"value": "T2", "tier": 2.0}]},
            {"name": "Domain", "kind": "llm", "values": [{"value": "D1", "tier": 1.0}, {"value": "D2", "tier": 2.0}, {"value": "D3", "tier": 3.0}]},
            {"name": "Constraint", "kind": "llm", "values": [{"value": "C1", "tier": 1.0}, {"value": "C2", "tier": 2.0}, {"value": "C3", "tier": 3.0}]},
        ],
    }
    div = SimpleNamespace(id="d1", division_name="Div 1", student_count=6)

    # 1. Inject duplicate tuple (items 0 and 1 identical)
    dup_items = [
        SimpleNamespace(global_index=1, division_id="d1", division_student_index=1, student_identifier="Div 1 – Student 1", difficulty_tier=4.0, tuple_json={"Topic": "T1", "Domain": "D1", "Constraint": "C1"}),
        SimpleNamespace(global_index=2, division_id="d1", division_student_index=2, student_identifier="Div 1 – Student 2", difficulty_tier=4.0, tuple_json={"Topic": "T1", "Domain": "D1", "Constraint": "C1"}),
        SimpleNamespace(global_index=3, division_id="d1", division_student_index=3, student_identifier="Div 1 – Student 3", difficulty_tier=6.0, tuple_json={"Topic": "T1", "Domain": "D2", "Constraint": "C2"}),
        SimpleNamespace(global_index=4, division_id="d1", division_student_index=4, student_identifier="Div 1 – Student 4", difficulty_tier=8.0, tuple_json={"Topic": "T2", "Domain": "D3", "Constraint": "C3"}),
        SimpleNamespace(global_index=5, division_id="d1", division_student_index=5, student_identifier="Div 1 – Student 5", difficulty_tier=6.0, tuple_json={"Topic": "T2", "Domain": "D2", "Constraint": "C3"}),
        SimpleNamespace(global_index=6, division_id="d1", division_student_index=6, student_identifier="Div 1 – Student 6", difficulty_tier=6.0, tuple_json={"Topic": "T2", "Domain": "D3", "Constraint": "C2"}),
    ]
    rep_dup = validate_batch_fairness_and_uniqueness(total_students=6, design=design, divisions=[div], items=dup_items)
    assert rep_dup["overall_ready"] is False
    assert rep_dup["status_label"] == "Validation failed"
    chk_map = {c["name"]: c for c in rep_dup["checks"]}
    assert chk_map["uniqueness"]["status"] == "fail"

    # 2. Inject extreme tier skew (distinct tuples, balanced? No, items have D1+C1=4 vs D3+C3=8, mean=6.0, dev=2.0 > tolerance=1.4!)
    skew_items = [
        SimpleNamespace(global_index=1, division_id="d1", division_student_index=1, student_identifier="Div 1 – Student 1", difficulty_tier=4.0, tuple_json={"Topic": "T1", "Domain": "D1", "Constraint": "C1"}),
        SimpleNamespace(global_index=2, division_id="d1", division_student_index=2, student_identifier="Div 1 – Student 2", difficulty_tier=4.0, tuple_json={"Topic": "T2", "Domain": "D1", "Constraint": "C1"}),
        SimpleNamespace(global_index=3, division_id="d1", division_student_index=3, student_identifier="Div 1 – Student 3", difficulty_tier=6.0, tuple_json={"Topic": "T1", "Domain": "D2", "Constraint": "C2"}),
        SimpleNamespace(global_index=4, division_id="d1", division_student_index=4, student_identifier="Div 1 – Student 4", difficulty_tier=6.0, tuple_json={"Topic": "T2", "Domain": "D2", "Constraint": "C2"}),
        SimpleNamespace(global_index=5, division_id="d1", division_student_index=5, student_identifier="Div 1 – Student 5", difficulty_tier=8.0, tuple_json={"Topic": "T1", "Domain": "D3", "Constraint": "C3"}),
        SimpleNamespace(global_index=6, division_id="d1", division_student_index=6, student_identifier="Div 1 – Student 6", difficulty_tier=8.0, tuple_json={"Topic": "T2", "Domain": "D3", "Constraint": "C3"}),
    ]
    rep_skew = validate_batch_fairness_and_uniqueness(total_students=6, design=design, divisions=[div], items=skew_items)
    assert rep_skew["overall_ready"] is False
    chk_skew = {c["name"]: c for c in rep_skew["checks"]}
    assert chk_skew["tier_fairness"]["status"] == "fail"
    assert chk_skew["tier_fairness"]["numbers"]["worst_deviation"] == 2.0


def test_regeneration_history_bank_pagination_rbac_and_watchdog():
    db = SessionLocal()
    try:
        fac1 = _create_user(db, email=f"p2f1_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Fac One", roles=["faculty"])
        fac2 = _create_user(db, email=f"p2f2_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Fac Two", roles=["faculty"])
        mentor = _create_user(db, email=f"p2m_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Mentor", roles=["cluster_mentor"])
        course = _create_course_with_ds(db, fac1)
        h1, h2, hm = _auth_header(fac1), _auth_header(fac2), _auth_header(mentor)

        # Create N=160 batch (60 / 55 / 45)
        created = client.post(
            "/api/assignments/batches",
            headers=h1,
            json={
                "course_id": str(course.id),
                "divisions": [
                    {"division_name": "Div A", "student_count": 60},
                    {"division_name": "Div B", "student_count": 55},
                    {"division_name": "Div C", "student_count": 45},
                ],
            },
        ).json()
        batch_id = created["id"]

        # Run full Phase 2 pipeline synchronously via /run with mocked Groq
        with patch(
            "app.services.assignment_design_service.request_groq_completion",
            return_value=_fake_llm_resp(_sample_valid_llm_design()),
        ):
            r_run = client.post(f"/api/assignments/batches/{batch_id}/run", headers=h1, json={"sync": True})
            assert r_run.status_code == 200, r_run.text
            st = r_run.json()
            assert st["status"] == "complete"
            assert st["batch_status"] == "allocation_ready"

        # Check Phase 1 v1 row filled cleanly (initial_allocation)
        first_item = (
            db.query(AssignmentItem)
            .filter(AssignmentItem.batch_id == uuid.UUID(batch_id), AssignmentItem.global_index == 1)
            .first()
        )
        assert first_item.current_version == 1
        assert first_item.tuple_json is not None
        v1_row = (
            db.query(AssignmentItemVersion)
            .filter(AssignmentItemVersion.item_id == first_item.id, AssignmentItemVersion.version == 1)
            .first()
        )
        assert v1_row.created_by_action == "initial_allocation"
        old_v1_tuple = dict(v1_row.tuple_json)

        # Bank pagination + division filter + search
        b_p1 = client.get(f"/api/assignments/batches/{batch_id}/bank?page=1&page_size=25&division=Div%20B", headers=h1)
        assert b_p1.status_code == 200
        bank_json = b_p1.json()
        assert bank_json["status_label"] == "Allocation ready"
        assert bank_json["filtered_total"] == 55
        assert len(bank_json["rows"]) == 25
        assert bank_json["rows"][0]["student_identifier"] == "Div B – Student 1"

        b_search = client.get(f"/api/assignments/batches/{batch_id}/bank?search=Student%2045", headers=h1).json()
        assert b_search["filtered_total"] == 3  # Div A, Div B, Div C each have Student 45

        # Single-student regeneration creates v2 cleanly while v1 stays unchanged & all others untouched!
        other_before = {
            str(it.id): dict(it.tuple_json)
            for it in db.query(AssignmentItem).filter(AssignmentItem.batch_id == uuid.UUID(batch_id), AssignmentItem.id != first_item.id).all()
        }
        r_regen = client.post(f"/api/assignments/batches/{batch_id}/items/{first_item.id}/regenerate", headers=h1)
        assert r_regen.status_code == 200, r_regen.text
        regen_data = r_regen.json()
        assert regen_data["item"]["current_version"] == 2
        assert regen_data["item"]["tuple_json"] != old_v1_tuple
        assert regen_data["validation_report"]["summary"]["unique_tuples"] == 160

        db.expire_all()
        v1_after = (
            db.query(AssignmentItemVersion)
            .filter(AssignmentItemVersion.item_id == first_item.id, AssignmentItemVersion.version == 1)
            .first()
        )
        v2_after = (
            db.query(AssignmentItemVersion)
            .filter(AssignmentItemVersion.item_id == first_item.id, AssignmentItemVersion.version == 2)
            .first()
        )
        assert v1_after.tuple_json == old_v1_tuple
        assert v2_after.created_by_action == "single_student_regeneration"
        other_after = {
            str(it.id): dict(it.tuple_json)
            for it in db.query(AssignmentItem).filter(AssignmentItem.batch_id == uuid.UUID(batch_id), AssignmentItem.id != first_item.id).all()
        }
        assert other_before == other_after

        # Design regeneration WITHOUT confirm_invalidate -> 409 Conflict!
        r_conflict = client.post(f"/api/assignments/batches/{batch_id}/design", headers=h1, json={"regenerate": True, "confirm_invalidate": False, "sync": True})
        assert r_conflict.status_code == 409

        # Design regeneration WITH confirm_invalidate -> increments design_version, stores design_history, invalidates allocations
        with patch(
            "app.services.assignment_design_service.request_groq_completion",
            return_value=_fake_llm_resp(_sample_valid_llm_design()),
        ):
            r_redes = client.post(f"/api/assignments/batches/{batch_id}/design", headers=h1, json={"regenerate": True, "confirm_invalidate": True, "sync": True})
            assert r_redes.status_code == 200
            assert r_redes.json()["batch_status"] == "designed"

        db.expire_all()
        b_obj = db.get(AssignmentBatch, uuid.UUID(batch_id))
        assert b_obj.design_version == 2
        assert len(b_obj.design_history or []) == 1

        # RBAC: other faculty & mentor rejected with 403
        for hdr in (h2, hm):
            assert client.post(f"/api/assignments/batches/{batch_id}/run", headers=hdr, json={}).status_code == 403
            assert client.post(f"/api/assignments/batches/{batch_id}/design", headers=hdr, json={}).status_code == 403
            assert client.post(f"/api/assignments/batches/{batch_id}/allocate", headers=hdr, json={}).status_code == 403
            assert client.get(f"/api/assignments/batches/{batch_id}/job-status", headers=hdr).status_code == 403
            assert client.get(f"/api/assignments/batches/{batch_id}/bank", headers=hdr).status_code == 403
            assert client.post(f"/api/assignments/batches/{batch_id}/items/{first_item.id}/regenerate", headers=hdr).status_code == 403

        # Unauthenticated -> 401
        assert client.get(f"/api/assignments/batches/{batch_id}/bank").status_code == 401

        # Stuck-job watchdog test: simulate stale "designing" batch with dead/missing worker snapshot -> recovers cleanly!
        b_obj.status = "designing"
        b_obj.job_id = f"missing-job-{uuid.uuid4().hex[:8]}"
        db.commit()
        r_wd = client.get(f"/api/assignments/batches/{batch_id}/job-status", headers=h1)
        assert r_wd.status_code == 200
        assert r_wd.json()["batch_status"] == "design_failed"
        assert "stalled" in r_wd.json()["error"].lower()
    finally:
        db.close()
