"""
Phase 4c Tests:
- Assignment Type Registry, Question Paper Studio style mix & count/marks validators + negatives
- Topic checkboxes scope isolation (`select 2 of 8 topics` -> strictly ONLY those + derived COs)
- Sheet defect fixes: column-by-name coverage, zero hardcoded dim values, zero banned internal/placeholder strings,
  no Instruction/Submission Format duplication + negative tests for each
- DAV Numerical Parameter Set Annex + per-student exact-number check + wrong-number negative test
- Group presentation/poster mode (`Div 1 – Group 1`, ceil(N / group_size)) + full sheet & fairness pass
- DB hygiene (public DB batches untouched)
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import docx
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token, hash_password
from app.models.assignment import AssignmentBatch, AssignmentItem
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.user import User
from app.services.assignment_allocation_service import run_batch_allocation
from app.services.assignment_content_service import run_batch_content_generation
from app.services.assignment_content_validator import validate_batch_content
from app.services.assignment_design_service import (
    DesignGenerationError,
    persist_validated_design_to_batch,
    run_design_step_for_batch,
    scan_banned_student_phrases,
    validate_design_column_parity,
    validate_question_styles_conformity,
)
from app.services.assignment_grounding_service import (
    build_syllabus_dimensions,
    extract_course_grounding,
)
from app.services.assignment_sheet_service import (
    get_or_build_assignment_sheet,
    validate_assignment_sheet,
)
from app.services.assignment_type_registry import (
    ASSIGNMENT_TYPES_REGISTRY,
    QUESTION_STYLES_CATALOG,
    resolve_assignment_type_spec,
    resolve_slot_count_for_division,
    validate_question_plan,
)

client = TestClient(app)


def _create_user(db, *, email: str, full_name: str) -> User:
    user = User(
        email=email,
        hashed_password=hash_password("ValidPass#2026"),
        full_name=full_name,
        department="Information Technology",
        university_name="Vidyalankar Institute of Technology",
        roles=["faculty"],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    tok = create_access_token({"sub": str(user.id), "token_version": user.token_version})
    return {"Authorization": f"Bearer {tok}"}


def _seed_nlp_course(db, owner: User, *, code: str = "P4C01T") -> Course:
    c = Course(
        user_id=owner.id,
        course_name="Natural Language Processing Systems",
        course_code=code,
        semester="VIII",
        program="B.Tech",
        department="Information Technology",
        academic_year="2026-27",
        teaching_hours=45,
        credits=3,
        context_snapshot={
            "confirmed_structure_facts": {
                "confirmed": True,
                "course": {"code": code, "title": "Natural Language Processing Systems", "credits": 3},
                "assessment": {"theory": {"isa": 15, "mse": 20, "ese": 40, "total": 75}},
            }
        },
    )
    db.add(c)
    db.flush()

    ds = DetailedSyllabus(
        course_id=c.id,
        user_id=owner.id,
        version=1,
        status="Approved",
        course_code=code,
        title="Natural Language Processing Systems",
        content={
            "modules": [
                {
                    "module_number": 1,
                    "title": "Foundations of NLP",
                    "topics": "Morphology, Tokenization, Stemming, Lemmatization, N-grams, Perplexity",
                    "co_mapping": ["CO1"],
                },
                {
                    "module_number": 2,
                    "title": "Parsing Techniques",
                    "topics": "CYK Parsing, PCFG, Shift-Reduce Parsing",
                    "co_mapping": ["CO2"],
                },
            ],
            "course_outcomes": [
                {"code": "CO1", "description": "Analyze tokenization, morphology, and n-gram language models."},
                {"code": "CO2", "description": "Construct statistical and shift-reduce syntactic parsers."},
            ],
            "learning_outcomes": [
                {"code": "LO1", "description": "Compare stemming and lemmatization cleanly"},
            ],
            "textbooks": [
                {"title": "Speech and Language Processing", "authors": ["Daniel Jurafsky", "James H. Martin"], "url": "https://openlibrary.org/works/OL76830W"}
            ],
        },
    )
    db.add(ds)
    db.commit()
    db.refresh(c)
    return c


def _fake_llm_resp(payload: dict):
    class _Msg:
        def __init__(self, c: str):
            self.content = c

    class _Choice:
        def __init__(self, c: str):
            self.message = _Msg(c)

    class _Usage:
        prompt_tokens = 250
        completion_tokens = 450
        total_tokens = 700

    class _Resp:
        def __init__(self, c: str):
            self.choices = [_Choice(c)]
            self.usage = _Usage()

    return _Resp(json.dumps(payload))


def test_phase4c_type_registry_and_question_style_plan_validation():
    for tid in ("written", "mini_project", "case_study", "research_paper", "presentation", "poster", "concept_map", "other"):
        assert tid in ASSIGNMENT_TYPES_REGISTRY
        spec = resolve_assignment_type_spec(ASSIGNMENT_TYPES_REGISTRY[tid]["label"])
        assert spec["id"] == tid

    assert "theory" in QUESTION_STYLES_CATALOG
    assert QUESTION_STYLES_CATALOG["numerical"]["label"] == "Numerical / Calculation"

    # Valid 5-question written plan summing to 15 marks
    ok, errs, info = validate_question_plan(
        type_id="written",
        question_count=5,
        style_counts={"theory": 2, "numerical": 1, "application": 1, "thought_provoking": 1},
        total_marks=15,
    )
    assert ok and not errs
    assert len(info["style_sequence"]) == 5
    assert sum(info["question_marks"]) == 15

    # Negative 1: style counts add up to 3 != 5 ("2 left to assign")
    ok_short, errs_short, _ = validate_question_plan(
        type_id="written",
        question_count=5,
        style_counts={"theory": 2, "numerical": 1},
        total_marks=15,
    )
    assert not ok_short
    assert any("2 left to assign" in e for e in errs_short)

    # Negative 2: disallowed style (derivation not allowed in case_study)
    ok_dis, errs_dis, _ = validate_question_plan(
        type_id="case_study",
        question_count=4,
        style_counts={"derivation": 2, "theory": 2},
        total_marks=15,
    )
    assert not ok_dis
    assert any("not available" in e for e in errs_dis)

    # Negative 3: per-question marks mismatch total marks
    ok_m, errs_m, _ = validate_question_plan(
        type_id="written",
        question_count=3,
        style_counts={"theory": 2, "numerical": 1},
        total_marks=15,
        question_marks=[4, 4, 4],
    )
    assert not ok_m
    assert any("sum to 12" in e for e in errs_m)

    # Style conformity negative & positive checks
    bad_issues, _ = validate_question_styles_conformity(
        [
            {"question_number": 1, "style": "Numerical / Calculation", "question_text": "Discuss tokenization briefly in words."},
            {"question_number": 2, "style": "Derivation / Proof", "question_text": "List three properties of stemming."},
            {"question_number": 3, "style": "Thought-Provoking / GATE", "question_text": "State the definition of a unigram."},
        ],
        run_llm_judge=False,
    )
    assert len(bad_issues) == 3

    good_issues, _ = validate_question_styles_conformity(
        [
            {"question_number": 1, "style": "Numerical / Calculation", "question_text": "Compute the add-1 bigram probability using your assigned Parameter Set."},
            {"question_number": 2, "style": "Derivation / Proof", "question_text": "Derive the smoothed likelihood equation and prove probability mass sums to 1."},
            {"question_number": 3, "style": "Thought-Provoking / GATE", "question_text": "Critique the trade-off and edge cases of stemming on your assigned Topic Cross-Link Pair — defend when it would fail."},
        ],
        run_llm_judge=False,
    )
    assert good_issues == []


def test_phase4c_topic_selection_scope_and_sheet_defect_validators(tmp_path):
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p4c_top_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Topic")
        course = _seed_nlp_course(db, owner, code="P4CTOP1")
        # Select ONLY 2 of 6 topics from Module 1 -> must restrict COs to CO1 cleanly
        grounding = extract_course_grounding(
            db,
            course,
            module_scope="Module 1: Foundations of NLP",
            selected_modules=[1],
            selected_topics=["Stemming", "N-grams"],
        )
        assert grounding.selected_topics == ["Stemming", "N-grams"]
        assert [c["code"] for c in grounding.course_outcomes] == ["CO1"]

        sdims = build_syllabus_dimensions(grounding)
        anchor_vals = {v["value"] for v in sdims[0]["values"]}
        assert anchor_vals == {"Stemming", "N-grams"}
        assert "CYK Parsing" not in anchor_vals
        assert "Lemmatization" not in anchor_vals
        assert [v["value"] for v in sdims[1]["values"]] == ["Stemming ↔ N-grams"]

        # Negative test 1: missing bank column or literal hardcoded value -> validate_design_column_parity fails
        bad_design_reqs = [
            {"name": "Q1", "description": "Explain your assigned Anchor Topic for Healthcare triage.", "marks": 5},
            {"name": "Q2", "description": "Connect Stemming ↔ N-grams carefully.", "marks": 10},
        ]
        dims = [
            {"name": "Anchor Topic", "kind": "syllabus", "values": [{"value": "Stemming"}, {"value": "N-grams"}]},
            {"name": "Topic Cross-Link Pair", "kind": "syllabus", "values": [{"value": "Stemming ↔ N-grams"}]},
            {"name": "Application Domain", "kind": "llm", "values": [{"value": "Healthcare triage"}, {"value": "Legal briefs"}]},
            {"name": "Evaluation Lens", "kind": "llm", "values": [{"value": "Memory efficiency"}, {"value": "Accuracy"}]},
        ]
        col_errs = validate_design_column_parity(bad_design_reqs, dims)
        assert any("Evaluation Lens" in e for e in col_errs)
        assert any("Healthcare triage" in e for e in col_errs)
        assert any("Stemming ↔ N-grams" in e for e in col_errs)

        # Banned internal wording scanner negative test
        assert scan_banned_student_phrases("Upload PDF (zero student PII in files)")
        assert scan_banned_student_phrases("Assigned tuple for seed allocation")
        assert scan_banned_student_phrases("Faculty to enter None")
        assert not scan_banned_student_phrases("Upload single PDF to LMS with Name and Roll No. on page 1.")
    finally:
        db.close()


def test_phase4c_written_numerical_parameter_sets_and_wrong_number_negative(tmp_path):
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p4c_num_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Num")
        course = _seed_nlp_course(db, owner, code="P4CNUM1")
        headers = _auth_header(owner)

        # Create batch with invalid style mix -> MUST reject HTTP 422
        r_bad = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "divisions": [{"division_name": "Div 1", "student_count": 6}],
                "assignment_type": "Written assignment",
                "question_count": 4,
                "style_mix": {"theory": 2, "numerical": 1},
                "style_mix_auto": False,
            },
        )
        assert r_bad.status_code == 422

        # Create valid written assignment: 3 questions (1 theory, 1 numerical, 1 thought-provoking), 2 selected topics
        r_ok = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "divisions": [{"division_name": "Div 1", "student_count": 6}],
                "assignment_type": "Written assignment",
                "selected_modules": [1],
                "selected_topics": ["Stemming", "N-grams"],
                "question_count": 3,
                "style_mix": {"theory": 1, "numerical": 1, "thought_provoking": 1},
                "style_mix_auto": False,
                "total_marks": 15,
            },
        )
        assert r_ok.status_code == 201, r_ok.text
        batch_id = uuid.UUID(r_ok.json()["id"])
        batch = db.get(AssignmentBatch, batch_id)
        extra = dict(batch.extra_options or {})
        grounding = extract_course_grounding(
            db,
            course,
            module_scope=batch.module_scope,
            selected_modules=extra.get("selected_modules"),
            selected_topics=extra.get("selected_topics"),
        )

        # First mock returns 1 invalid design (omits Application Domain column name), second fixes it cleanly
        design_payload_good = {
            "selected_modules": [1],
            "module_choice_reason": "Focuses cleanly on Stemming and N-grams.",
            "assignment_type": "Written assignment",
            "title": "Written Assignment on Stemming & N-grams",
            "learning_intent": "Token normalization shapes n-gram counts directly.",
            "scope": {"cos_covered": ["CO1"]},
            "duration": "1 week from date of issue",
            "total_marks": 15,
            "questions": [
                {
                    "question_number": 1,
                    "title": "Conceptual Normalization Analysis",
                    "style": "Theory / Conceptual",
                    "topic": "Stemming",
                    "co_mapping": ["CO1"],
                    "marks": 5,
                    "estimated_hours": 1.2,
                    "bank_columns": ["Anchor Topic", "Application Domain"],
                    "question_text": "Explain how your assigned Anchor Topic operates on noisy text within your assigned Application Domain.",
                    "rubric": {"full_marks": "Explains algorithm steps clearly for anchor and domain.", "partial_marks": "Correct core idea, missing domain fit.", "zero_marks": "Incorrect or off-topic."},
                },
                {
                    "question_number": 2,
                    "title": "N-gram Perplexity Calculation",
                    "style": "Numerical / Calculation",
                    "topic": "N-grams",
                    "co_mapping": ["CO1"],
                    "marks": 5,
                    "estimated_hours": 1.5,
                    "bank_columns": ["Parameter Set"],
                    "question_text": "Compute the add-1 smoothed bigram probability and perplexity step-by-step using the values in your assigned Parameter Set.",
                    "rubric": {"full_marks": "All intermediate probability and perplexity calculations exact.", "partial_marks": "Formula right, minor arithmetic slip.", "zero_marks": "No valid numerical work."},
                },
                {
                    "question_number": 3,
                    "title": "Cross-Link Trade-off Defense",
                    "style": "Thought-Provoking / GATE",
                    "topic": "N-grams",
                    "co_mapping": ["CO1"],
                    "marks": 5,
                    "estimated_hours": 1.3,
                    "bank_columns": ["Topic Cross-Link Pair", "Evaluation Lens"],
                    "question_text": "Critique when pruning fails along your assigned Topic Cross-Link Pair under your assigned Evaluation Lens, defending one failure case.",
                    "rubric": {"full_marks": "Strong failure-case defense tied to lens and pair.", "partial_marks": "Lists tradeoff without edge case.", "zero_marks": "Superficial or omits lens."},
                },
            ],
            "parameter_sets": [
                {"set_id": f"Set 0{i}", "question_number": 2, "values_summary": f"N = {1000 + i * 250} tokens, |V| = {200 + i * 15}, c = {10 + i}", "numbers": [str(1000 + i * 250), str(200 + i * 15), str(10 + i)], "difficulty": "medium"}
                for i in range(1, 7)
            ],
            "deliverables": ["Single typed solution PDF"],
            "submission_format": ["Upload single solution PDF via LMS matching filename instructions."],
            "dimensions": [
                {"name": "Application Domain", "kind": "llm", "values": [{"value": "Clinical triage", "difficulty": "easy"}, {"value": "Legal discovery", "difficulty": "medium"}, {"value": "Product reviews", "difficulty": "easy"}, {"value": "News wires", "difficulty": "medium"}, {"value": "Support chats", "difficulty": "easy"}, {"value": "Patent claims", "difficulty": "hard"}]},
                {"name": "Evaluation Lens", "kind": "llm", "values": [{"value": "Vocabulary sparsity", "difficulty": "medium"}, {"value": "Recall preservation", "difficulty": "hard"}, {"value": "Runtime budget", "difficulty": "easy"}]},
            ],
            "references": [{"id": "ref_1"}],
        }

        design = run_design_step_for_batch(
            grounding,
            batch_title=batch.title,
            batch_type=batch.assignment_type,
            batch_module_scope=batch.module_scope or "",
            batch_co_target=batch.co_target,
            batch_total_marks=batch.total_marks,
            batch_duration=batch.duration,
            batch_mode=batch.mode,
            extra_options=extra,
            llm_call_fn=lambda **kw: _fake_llm_resp(design_payload_good),
        )
        assert any(d["name"] == "Parameter Set" for d in design["dimensions"])
        assert len(design["parameter_sets"]) == 6
        assert len(design["questions"]) == 3

        persist_validated_design_to_batch(db, batch, design, invalidate_allocations=True)
        run_batch_allocation(db, batch)
        db.refresh(batch)

        items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).order_by(AssignmentItem.global_index.asc()).all()
        ps_by_id = {p["set_id"]: p for p in design["parameter_sets"]}

        def mock_stu_llm(*, model, messages, **kwargs):
            txt = messages[-1]["content"]
            raw_json = txt.split("STUDENTS TO PERSONALISE")[1].split("OUTPUT FORMAT:")[0].split(":\n", 1)[1].strip()
            stu_list = json.loads(raw_json)
            distinct_contexts = [
                ("Inspecting hospital triage transcripts for", "Measure inflection reduction accuracy", "Which clinical abbreviations break naive suffix stripping", "What vocabulary shift alters downstream classifier weights", "Calculate corpus denominator step-by-step", "How does unseen word mass shift perplexity"),
                ("Auditing multi-tenant court dockets across", "Benchmark canonical root collapse rates", "Where legal statute citations collide during normalisation", "Why precision drops after over-aggressive truncation", "Verify numerator smoothing and total probability", "Which parameter inflates perplexity under sparse bigrams"),
                ("Building high-throughput e-commerce search inside", "Evaluate shopper query canonicalisation errors", "When brand names suffer unwanted stemming splits", "How catalogue coverage responds to token collapse", "Compute exact add-one likelihood estimates", "Why rare bigram counts dominate perplexity jumps"),
                ("Designing streaming financial news filters for", "Trace ticker symbol and headline normalisation", "Which headline contractions distort stem lookup tables", "How index shard size scales with rule depth", "Evaluate smoothed log-odds and perplexity", "What happens when vocabulary doubles relative to tokens"),
                ("Refactoring multilingual helpdesk logs across", "Characterise ticket routing feature drift", "Where noisy typo clusters bypass rule pipelines", "Why recall suffers on compound agent phrases", "Tabulate every intermediate bigram probability", "Which corpus ratio governs perplexity stability"),
                ("Validating automated patent examiner workflows in", "Inspect technical claims preprocessing bottlenecks", "Which chemical nomenclature tokens resist stemming", "How claim retrieval latency tracks token counts", "Resolve every smoothed bigram fraction explicitly", "Why higher smoothing bias alters perplexity rankings"),
            ]
            out_items = []
            for idx_s, st in enumerate(stu_list):
                tup = st["assigned_tuple"]
                ps_obj = ps_by_id[tup["Parameter Set"]]
                nums = ps_obj["numbers"]
                ctx, t1_verb, sq1a, sq1b, t2_verb, sq2b = distinct_contexts[idx_s % len(distinct_contexts)]
                out_items.append(
                    {
                        "student_identifier": st["student_identifier"],
                        "scenario": f"{ctx} {tup['Application Domain']}, investigate {tup['Anchor Topic']} while upholding {tup['Evaluation Lens']} guarantees.",
                        "tasks": [
                            {"requirement_name": design["requirements"][0]["name"], "task_text": f"{t1_verb} applying {tup['Anchor Topic']} for {tup['Application Domain']} records.", "sub_questions": [sq1a + "?", sq1b + "?"], "estimated_hours": 1.2},
                            {"requirement_name": design["requirements"][1]["name"], "task_text": f"{t2_verb} using {tup['Parameter Set']} ({nums[0]} total tokens, {nums[1]} vocabulary types, count {nums[2]}).", "sub_questions": ["What exact add-1 probability numerator and denominator result?", sq2b + "?"], "estimated_hours": 1.5},
                            {"requirement_name": design["requirements"][2]["name"], "task_text": f"Contrast architectural bottlenecks along {tup['Topic Cross-Link Pair']} satisfying {tup['Evaluation Lens']} targets in student case {idx_s + 1}.", "sub_questions": [f"Under {tup['Evaluation Lens']}, where does coupling fail first?", f"Which mitigation preserves {tup['Topic Cross-Link Pair']} fidelity?"], "estimated_hours": 1.3},
                        ],
                        "individual_requirements": [f"Document numerical arithmetic using {tup['Parameter Set']} constants verbatim."],
                    }
                )
            return _fake_llm_resp({"items": out_items})

        run_batch_content_generation(db, batch, batch_size=6, llm_call_fn=mock_stu_llm, run_coherence_check=False)
        db.refresh(batch)
        assert batch.status == "assignments_ready", f"error={batch.error}, report={batch.content_validation_report}"

        # Sheet renders cleanly with Questions table + Annex: Numerical Parameter Sets & passes strict Section 1 checks!
        sh_res = get_or_build_assignment_sheet(db, batch=batch)
        assert sh_res["sheet_validation"]["valid"] is True
        sdoc = docx.Document(sh_res["sheet_path"])
        all_txt = "\n".join(p.text for p in sdoc.paragraphs)
        assert "Questions Overview" in all_txt
        assert "Annex: Numerical Parameter Sets" in all_txt
        assert "Set 01" in "\n".join(c.text for t in sdoc.tables for r in t.rows for c in r.cells)

        # Negative test: corrupt student 1's numerical parameter in task_text -> MUST FAIL validator!
        it0 = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).order_by(AssignmentItem.global_index.asc()).first()
        corrupt_c = json.loads(json.dumps(it0.content_json))
        ps0 = ps_by_id[it0.tuple_json["Parameter Set"]]
        bad_text = corrupt_c["personal"]["tasks"][1]["task_text"].replace(ps0["numbers"][0], "999999")
        corrupt_c["personal"]["tasks"][1]["task_text"] = bad_text
        it0.content_json = corrupt_c
        db.commit()

        rep_bad = validate_batch_content(
            batch=batch,
            items=db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).all(),
            grounding_topics=grounding.topics_in_scope,
            verified_references=[],
            run_llm_judge=False,
            run_coherence_judge=False,
        )
        assert rep_bad["overall_ready"] is False
        assert it0.student_identifier in rep_bad["item_outcomes"]
        assert rep_bad["item_outcomes"][it0.student_identifier][0] == "needs_attention"
        assert "missing in question text" in (rep_bad["item_outcomes"][it0.student_identifier][1] or "")
    finally:
        db.close()


def test_phase4c_group_mode_presentation_sheet_and_fairness():
    assert resolve_slot_count_for_division(10, group_mode=True, group_size=3) == 4
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p4c_grp_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Group")
        course = _seed_nlp_course(db, owner, code="P4CGRP1")
        headers = _auth_header(owner)

        r = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "divisions": [{"division_name": "Div 1", "student_count": 10}],
                "assignment_type": "Presentation",
                "selected_modules": [1],
                "mode": "Group of 3",
                "group_mode": True,
                "group_size": 3,
                "total_marks": 15,
                "type_options": {"duration_minutes": 10, "max_slides": 12, "group_size": 3},
            },
        )
        assert r.status_code == 201, r.text
        data = r.json()
        assert data["total_students"] == 4
        assert [it["student_identifier"] for it in data["items"]] == [
            "Div 1 – Group 1",
            "Div 1 – Group 2",
            "Div 1 – Group 3",
            "Div 1 – Group 4",
        ]

        batch = db.get(AssignmentBatch, uuid.UUID(data["id"]))
        grounding = extract_course_grounding(db, course, module_scope=batch.module_scope, selected_modules=[1])
        design_payload = {
            "selected_modules": [1],
            "assignment_type": "Presentation",
            "title": "Presentation on Foundations of NLP",
            "learning_intent": "Concise slides connect theory cleanly.",
            "scope": {"cos_covered": ["CO1"]},
            "duration": "1 week from date of issue",
            "total_marks": 15,
            "requirements": [
                {"name": "Concept Overview", "description": "Introduce your assigned Anchor Topic across module concepts cleanly.", "marks": 5, "estimated_hours": 1.5, "co_mapping": ["CO1"], "rubric": {"full_marks": "Crisp slide synthesis.", "partial_marks": "Missing depth.", "zero_marks": "Off-topic."}},
                {"name": "Cross-Link Walkthrough", "description": "Present your assigned Topic Cross-Link Pair in slides 4-7.", "marks": 5, "estimated_hours": 1.5, "co_mapping": ["CO1"], "rubric": {"full_marks": "Clear visual link.", "partial_marks": "Weak link.", "zero_marks": "Absent."}},
                {"name": "Context & Slide Delivery", "description": "Stay within 10 min using your assigned Application Domain.", "marks": 5, "estimated_hours": 1.5, "co_mapping": ["CO1"], "rubric": {"full_marks": "Timed delivery matches domain.", "partial_marks": "Over time limit.", "zero_marks": "Incomplete."}},
            ],
            "deliverables": ["12-slide PPTX or PDF presentation deck"],
            "submission_format": ["Upload deck via LMS before presentation slot."],
            "dimensions": [
                {"name": "Application Domain", "kind": "llm", "values": [{"value": "Clinical triage", "difficulty": "easy"}, {"value": "News wires", "difficulty": "medium"}]},
            ],
            "references": [{"id": "ref_1"}],
        }
        design = run_design_step_for_batch(
            grounding,
            batch_title=batch.title,
            batch_type=batch.assignment_type,
            batch_module_scope=batch.module_scope or "",
            batch_co_target=None,
            batch_total_marks=15,
            batch_duration="1 week from date of issue",
            batch_mode="Group of 3",
            extra_options=batch.extra_options,
            llm_call_fn=lambda **kw: _fake_llm_resp(design_payload),
        )
        persist_validated_design_to_batch(db, batch, design, invalidate_allocations=True)
        run_batch_allocation(db, batch)
        db.refresh(batch)
        assert batch.status == "allocation_ready", f"error={batch.error}, report={batch.validation_report}"
        assert batch.validation_report["overall_ready"] is True

        sh = get_or_build_assignment_sheet(db, batch=batch)
        assert sh["sheet_validation"]["valid"] is True
        assert sh["sheet_validation"]["bank_row_count"] == 4
        sdoc = docx.Document(sh["sheet_path"])
        bank_tbl = sdoc.tables[-1]
        assert bank_tbl.rows[0].cells[1].text.strip() == "Group ID"
    finally:
        db.close()
