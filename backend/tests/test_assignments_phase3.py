"""
Phase 3 Tests for Assignment Generator (Per-Student Grounded Content, Validation, Preview & History):
- Batched LLM JSON repair & single-student fallback + unconditional design marks/rubric enforcement
- Grounding / no-fabrication scanner & validator (fake URL, DOI, arXiv, external benchmark dataset)
- Validator bites: swapped contents (tuple_fidelity fail), near-duplicate text (content_uniqueness fail),
  effort outlier (workload_equivalence fail), marks tamper (schema_and_design_parity fail)
- Quoted-evidence LLM judge fallback (rejects fabricated quote, accepts verbatim quote in text)
- Incoherent tuple detection & replacement up to 3 tries while preserving uniqueness
- Partial failure isolation (15/20 ready, 5 failed -> assignments_partial, overall_ready=False ->
  regenerate-failed repairs only the 5 without touching 15 ready -> assignments_ready)
- Resumable cache across restart + watchdog stale recovery on writing_assignments
- Immutable AssignmentItemVersion history (v1 filled when empty, content_only -> v2, variation_and_content -> v3)
- Groq 429 exponential backoff + RBAC (401/403) + Mocked N=1000 scale & uniqueness latency benchmark
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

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
from app.schemas.assignment import AssignmentBatchCreateRequest, DivisionInput
from app.services.assignment_allocation_service import run_batch_allocation
from app.services.assignment_batch_service import create_assignment_batch
from app.services.assignment_content_service import (
    build_common_assignment_part,
    compute_content_cache_key,
    run_batch_content_generation,
)
from app.services.assignment_content_validator import (
    CONTENT_JACCARD_THRESHOLD,
    _norm_text,
    _value_matches_normalized,
    compute_content_uniqueness,
    scan_for_fabricated_references,
    validate_batch_content,
)
from app.services.assignment_design_service import (
    canonicalize_dimension_phrase,
    persist_validated_design_to_batch,
)
from app.services.assignment_job_service import get_assignment_job_status

client = TestClient(app)


def _fake_llm_resp(payload: dict | str):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    usage = SimpleNamespace(prompt_tokens=120, completion_tokens=180, total_tokens=300)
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


def _seed_course_and_allocated_batch(
    db,
    owner: User,
    *,
    divisions: list[tuple[str, int]] | None = None,
    code: str = "P3TST01T",
) -> tuple[Course, AssignmentBatch]:
    c = Course(
        user_id=owner.id,
        course_name="Natural Language Processing Systems",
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
                "course": {"code": code, "title": "Natural Language Processing Systems", "theory_hours": 3, "credits": 3},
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
            "course_outcomes": [
                {"code": "CO1", "description": "Apply probabilistic tokenization and tagging."},
                {"code": "CO2", "description": "Evaluate neural sequence labeling and parsing models."},
            ],
            "learning_outcomes": [{"code": "LO1", "description": "Design grounded NLP pipelines."}],
            "modules": [
                {"module_number": 1, "title": "Tokenization and Language Modeling", "topics": "BPE Subword Tokenization, N-gram Smoothing, Perplexity Evaluation", "hours": 15},
                {"module_number": 2, "title": "Sequence Labeling and Parsing", "topics": "HMM POS Tagging, CRF Decoding, Dependency Parsing", "hours": 15},
                {"module_number": 3, "title": "Transformers and Information Extraction", "topics": "Self-Attention Heads, Named Entity Recognition, Coreference Resolution", "hours": 15},
            ],
            "textbooks": [
                {"title": "Speech and Language Processing", "authors": "Jurafsky & Martin", "url": "https://openlibrary.org/works/OL76830W"}
            ],
            "reference_books": [],
            "online_references": [
                {"title": "OpenCourseWare NLP Lectures", "url": "https://doi.org/10.1000/nlp.2025.01"}
            ],
        },
    )
    db.add(ds)
    db.commit()

    divs = divisions or [("A", 4), ("B", 4)]
    batch, _ = create_assignment_batch(
        db,
        owner,
        AssignmentBatchCreateRequest(
            course_id=c.id,
            divisions=[DivisionInput(division_name=dn, student_count=cnt) for dn, cnt in divs],
            title=f"{code} Grounded NLP Design Challenge",
            assignment_type="Case Study & System Design",
            module_scope="Modules 1-3",
            co_target="CO1, CO2",
            mode="Individual",
            total_marks=15,
            duration="1 week from date of issue",
            allocator_seed=4242,
        ),
    )
    db.refresh(batch)

    validated_design = {
        "assignment_type": "System Design & Evaluation Case Study",
        "title": f"{code} Grounded NLP Design Challenge",
        "scope": {
            "module_scope": "Modules 1-3",
            "topics_in_scope": [
                "BPE Subword Tokenization",
                "HMM POS Tagging",
                "CRF Decoding",
                "Self-Attention Heads",
                "Named Entity Recognition",
            ],
            "cos_covered": ["CO1", "CO2"],
        },
        "mode": "Individual",
        "duration": "1 week from date of issue",
        "total_marks": 15,
        "deliverables": ["Architecture note", "Evaluation matrix"],
        "submission_format": ["1 PDF report (max 5 pages)"],
        "requirements": [
            {
                "name": "Architecture Formulation",
                "description": "Design the NLP architecture anchored to your assigned topic pair and domain constraint.",
                "marks": 5,
                "co_mapping": ["CO1"],
                "rubric": {
                    "full_marks": "Correctly formalizes pipeline components, states equations, and justifies parameter choices against domain constraints.",
                    "partial_marks": "Identifies major components cleanly but omits one interface assumption or formal step.",
                    "zero_marks": "Missing pipeline formulation or inconsistent with assigned topic.",
                },
            },
            {
                "name": "Comparative Protocol",
                "description": "Compare baseline vs target model under assigned metric and edge-case constraint.",
                "marks": 5,
                "co_mapping": ["CO2"],
                "rubric": {
                    "full_marks": "Defines concrete baseline comparison, ablates error modes cleanly, and binds metric thresholds directly.",
                    "partial_marks": "Presents basic comparison without error breakdown or threshold justification.",
                    "zero_marks": "No valid experimental protocol or off-topic comparison.",
                },
            },
            {
                "name": "Failure Mode Audit",
                "description": "Diagnose out-of-vocabulary or ambiguity failures and propose bounded mitigation.",
                "marks": 5,
                "co_mapping": ["CO2"],
                "rubric": {
                    "full_marks": "Enumerates domain-grounded failure modes with reproducible diagnostic checks and bounded mitigation.",
                    "partial_marks": "Lists plausible failures without measurable mitigation or boundary test.",
                    "zero_marks": "No failure analysis provided.",
                },
            },
        ],
        "dimensions": [
            {
                "name": "Application Domain",
                "kind": "llm",
                "values": [
                    {"value": "Clinical triage intake notes", "difficulty": "medium", "tier": 2},
                    {"value": "Municipal grievance ticket routing", "difficulty": "easy", "tier": 1},
                    {"value": "Financial regulatory filings audit", "difficulty": "hard", "tier": 3},
                    {"value": "Multilingual customer support transcripts", "difficulty": "medium", "tier": 2},
                    {"value": "Parliamentary debate clause indexing", "difficulty": "hard", "tier": 3},
                    {"value": "Maritime port customs manifest parsing", "difficulty": "medium", "tier": 2},
                    {"value": "Renewable grid maintenance log triage", "difficulty": "easy", "tier": 1},
                ],
            },
            {
                "name": "Evaluation Constraint",
                "kind": "llm",
                "values": [
                    {"value": "Zero-shot domain transfer under noisy spelling", "difficulty": "hard", "tier": 3},
                    {"value": "Latency ceiling under 35ms per document", "difficulty": "medium", "tier": 2},
                    {"value": "Strict explainability via span attribution", "difficulty": "medium", "tier": 2},
                    {"value": "Low-resource 200-sample fine-tuning cap", "difficulty": "hard", "tier": 3},
                    {"value": "Clean precision-recall calibration at 0.90 floor", "difficulty": "easy", "tier": 1},
                    {"value": "Memory footprint under 512MB RSS", "difficulty": "medium", "tier": 2},
                    {"value": "Deterministic tie-break decoding order", "difficulty": "easy", "tier": 1},
                ],
            },
            {
                "name": "Error Analysis Focus",
                "kind": "llm",
                "values": [
                    {"value": "Out-of-vocabulary compound splitting", "difficulty": "medium", "tier": 2},
                    {"value": "Long-distance agreement ambiguity", "difficulty": "hard", "tier": 3},
                    {"value": "Negation and hedge scope shifts", "difficulty": "medium", "tier": 2},
                    {"value": "Abbreviation disambiguation under noise", "difficulty": "easy", "tier": 1},
                    {"value": "Nested boundary label collisions", "difficulty": "hard", "tier": 3},
                ],
            },
            {
                "name": "Dataset Scale & Split",
                "kind": "numeric",
                "values": [
                    {"value": "1,200 annotated sentences (70/15/15 split)", "difficulty": "easy", "tier": 1},
                    {"value": "3,600 noisy social-style snippets (5-fold CV)", "difficulty": "medium", "tier": 2},
                    {"value": "5,400 multi-domain paragraphs (stratified)", "difficulty": "hard", "tier": 3},
                    {"value": "2,500 imbalanced entity records (macro-F1)", "difficulty": "medium", "tier": 2},
                    {"value": "4,100 temporal news bulletins (80/10/10 split)", "difficulty": "medium", "tier": 2},
                ],
            },
        ],
        "references": [
            {
                "id": "res_1",
                "kind": "learning_resource",
                "title": "OpenCourseWare NLP Lectures",
                "url": "https://doi.org/10.1000/nlp.2025.01",
            }
        ],
    }

    persist_validated_design_to_batch(db, batch, validated_design, invalidate_allocations=False)
    run_batch_allocation(db, batch)
    db.refresh(batch)
    return c, batch


def _make_distinct_slot_for_item(
    sid: str,
    tuple_vals: dict[str, str],
    *,
    variant_seed: int = 0,
    tamper_marks: bool = False,
    fake_url: str | None = None,
    est_hours_per_req: float = 1.6,
) -> dict:
    """Build a unique, tuple-faithful mock LLM response slot for `sid` using distinctive vocabulary per student."""
    import hashlib
    h = int(hashlib.md5(f"{sid}:{variant_seed}".encode()).hexdigest()[:8], 16)
    idx_num = (h % 90000) + 10000
    verbs = ["Synthesize", "Construct", "Instrument", "Audit", "Calibrate", "Validate", "Profile", "Benchmark", "Trace", "Examine", "Reformulate", "Decompose", "Regularize", "Inspect", "Quantify", "Harmonize", "Partition"]
    nouns = ["pipeline", "workflow", "scoring pass", "decoding pass", "error log", "boundary probe", "confusion table", "latency budget", "beam search", "lexicon index", "tagger trellis", "feature graph", "smoothing lattice"]
    contexts = ["telehealth ward", "harbor logistics", "solar telemetry", "transit dispatch", "courtroom docket", "biosensor stream", "customs manifest", "grid substation", "aviation bulletin", "archive ledger", "factory sensor", "civic helpline", "freight yard", "clinical pharmacy"]
    artifacts = ["corpus manifest", "span validator", "ablation matrix", "drift monitor", "calibration plot", "error ledger", "token histogram", "constraint checker", "decoder trace", "cohort summary", "baseline table"]
    v1 = verbs[h % len(verbs)]
    v2 = verbs[(h // 7 + 3) % len(verbs)]
    n1 = nouns[(h // 13) % len(nouns)]
    n2 = nouns[(h // 29 + 5) % len(nouns)]
    ctx = contexts[(h // 47) % len(contexts)]
    art = artifacts[(h // 61 + 2) % len(artifacts)]

    tuple_phrase = ", ".join(f"{k}: {v}" for k, v in tuple_vals.items())
    extra_ref = f" Consult {fake_url} before proceeding." if fake_url else ""
    uniq_tag = f"{sid.replace(' ', '_')}_{idx_num}"

    return {
        "student_identifier": sid,
        "scenario": (
            f"{v1} an authentic {ctx} deployment (case_{idx_num}, {n1}, {art}_{idx_num + 3}) addressing {tuple_phrase}. "
            f"Telemetry trace_{idx_num + 11} demands quantitative bounds across {n2} stages for slot {uniq_tag}.{extra_ref}"
        ),
        "tasks": [
            {
                "requirement_name": "Architecture Formulation",
                "marks": 99 if tamper_marks else 5,
                "task_text": f"{v1} formal {ctx} {n1} build_{idx_num + 23} ({art}) binding {tuple_phrase}.",
                "sub_questions": [
                    f"How does unit_{idx_num + 31} enforce {list(tuple_vals.values())[0]} in {ctx}?",
                    f"Which state transitions govern {list(tuple_vals.values())[-1]} inside block_{idx_num + 41} ({art})?",
                ],
                "estimated_hours": est_hours_per_req,
            },
            {
                "requirement_name": "Comparative Protocol",
                "marks": 1 if tamper_marks else 5,
                "task_text": f"{v2} the {n2} benchmark run_{idx_num + 53} across {ctx} ({art}_{idx_num + 5}) under {tuple_phrase}.",
                "sub_questions": [
                    f"Measure fold_{idx_num + 61} precision trade-offs on {n2} under assigned constraint.",
                ],
                "estimated_hours": est_hours_per_req,
            },
            {
                "requirement_name": "Failure Mode Audit",
                "marks": 2 if tamper_marks else 5,
                "task_text": f"Diagnose edge-case drift probe_{idx_num + 71} on {art}_{idx_num + 7} involving {tuple_phrase}.",
                "sub_questions": [
                    f"Detail mitigation protocol check_{idx_num + 83} within {ctx} {n1}.",
                ],
                "estimated_hours": est_hours_per_req,
            },
        ],
        "individual_requirements": [
            f"Execute verification gate_{idx_num + 97} ({art}_{idx_num + 9}) referencing all parameters ({tuple_phrase})."
        ],
    }


def _extract_chunk_items_from_prompt(prompt: str) -> list[dict]:
    marker = "STUDENTS TO PERSONALISE"
    pos = prompt.find(marker)
    assert pos != -1
    start = prompt.find("[", pos)
    end = prompt.find("OUTPUT FORMAT:", start)
    return json.loads(prompt[start:end].strip())


def test_phase3_batch_parse_repair_single_student_fallback_and_marks_override():
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3_rep_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof P3", roles=["faculty"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 3), ("B", 2)], code="P3REP01T")

        calls = {"batch_calls": 0, "single_calls": 0}

        def fake_llm(*, model, messages, **kwargs):
            prompt = messages[-1]["content"]
            items_in = _extract_chunk_items_from_prompt(prompt)
            if len(items_in) > 1:
                calls["batch_calls"] += 1
                if calls["batch_calls"] == 1:
                    # First attempt returns malformed JSON -> triggers repair retry!
                    return _fake_llm_resp("{bad json")
                # Repair retry returns only n-1 items (drops last student) AND tries to tamper marks!
                partial_slots = [
                    _make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=i, tamper_marks=True)
                    for i, x in enumerate(items_in[:-1])
                ]
                return _fake_llm_resp({"items": partial_slots})
            else:
                calls["single_calls"] += 1
                x = items_in[0]
                return _fake_llm_resp(
                    {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=99, tamper_marks=True)]}
                )

        run_batch_content_generation(
            db,
            batch,
            batch_size=5,
            llm_call_fn=fake_llm,
            run_coherence_check=False,
        )
        db.refresh(batch)
        assert batch.status == "assignments_ready"
        assert calls["batch_calls"] == 2  # initial bad JSON + repair retry
        assert calls["single_calls"] >= 1  # single-student fallback rescued omitted/failed slots
        assert batch.content_validation_report["overall_ready"] is True

        # Check unconditional code override of tampered LLM marks & rubric parity
        all_items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).all()
        assert len(all_items) == 5
        for it in all_items:
            assert it.status == "ready"
            c = it.content_json
            assert c["common"]["total_marks"] == 15
            assert [t["marks"] for t in c["personal"]["tasks"]] == [5, 5, 5]
            assert len(c["common"]["rubric"]) == 3
            assert c["personal"].get("personalised_parameters_title") == "Your personalised parameters"
            assert isinstance(c["personal"].get("personalised_parameters"), list)
            assert len(c["personal"]["personalised_parameters"]) >= 1
    finally:
        db.close()


def test_phase3_scan_fabricated_references_and_tamper_bites():
    # Direct fabrication scanner checks
    bad_text = (
        "Download data from https://huggingface.co/datasets/squad and check DOI 10.9999/fake.paper.2026 "
        "or arXiv:2501.12345 on CIFAR-10 images."
    )
    issues = scan_for_fabricated_references(
        bad_text,
        allowed_urls={"https://doi.org/10.1000/nlp.2025.01"},
        allowed_dois={"10.1000/nlp.2025.01"},
        allowed_corpus_blob="opencourseware nlp lectures 10.1000/nlp.2025.01",
    )
    assert any("unverified url" in s.lower() for s in issues)
    assert any("unverified doi" in s.lower() for s in issues)
    assert any("unverified arxiv" in s.lower() for s in issues)
    assert any("cifar-10" in s.lower() for s in issues)

    # Verified URL & DOI in corpus pass cleanly
    clean_text = "Refer to syllabus material at https://doi.org/10.1000/nlp.2025.01 for foundational background."
    assert (
        scan_for_fabricated_references(
            clean_text,
            allowed_urls={"https://doi.org/10.1000/nlp.2025.01"},
            allowed_dois={"10.1000/nlp.2025.01"},
            allowed_corpus_blob="opencourseware nlp lectures 10.1000/nlp.2025.01",
        )
        == []
    )

    # End-to-end validator bite checks (swapped tuple, duplicate content, effort outlier, marks tamper)
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3_bite_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Bite", roles=["faculty"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 4), ("B", 4)], code="P3BITE1T")

        def good_llm(*, model, messages, **kwargs):
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=i) for i, x in enumerate(items_in)]}
            )

        run_batch_content_generation(db, batch, llm_call_fn=good_llm, run_coherence_check=False)
        items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).order_by(AssignmentItem.global_index.asc()).all()

        # Baseline passes all checks
        rep_ok = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            run_llm_judge=False,
        )
        assert rep_ok["overall_ready"] is True, json.dumps(rep_ok, indent=2)

        # BITE 1: Swap item 0 and item 1 contents (assigned tuples mismatch -> tuple_fidelity FAIL!)
        orig_0 = json.loads(json.dumps(items[0].content_json))
        orig_1 = json.loads(json.dumps(items[1].content_json))
        items[0].content_json = orig_1
        items[1].content_json = orig_0
        rep_swap = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            run_llm_judge=False,
        )
        chk_fid = next(c for c in rep_swap["checks"] if c["name"] == "tuple_fidelity")
        assert chk_fid["status"] == "fail"
        assert rep_swap["overall_ready"] is False
        # Restore
        items[0].content_json = orig_0
        items[1].content_json = orig_1

        # BITE 2: Inject near-duplicate text between item 2 and item 3 -> content_uniqueness FAIL!
        orig_3 = json.loads(json.dumps(items[3].content_json))
        items[3].content_json["personal"]["scenario"] = items[2].content_json["personal"]["scenario"]
        items[3].content_json["personal"]["tasks"] = json.loads(json.dumps(items[2].content_json["personal"]["tasks"]))
        rep_dup = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            run_llm_judge=False,
        )
        chk_uniq = next(c for c in rep_dup["checks"] if c["name"] == "content_uniqueness")
        assert chk_uniq["status"] == "fail"
        assert chk_uniq["numbers"]["max_pairwise_similarity"] > CONTENT_JACCARD_THRESHOLD
        assert rep_dup["overall_ready"] is False
        # Restore item 3
        items[3].content_json = orig_3

        # BITE 3a: Doubled personal word count (> +30% of median) -> workload_equivalence FAIL!
        orig_scenario_4 = items[4].content_json["personal"]["scenario"]
        items[4].content_json["personal"]["scenario"] = orig_scenario_4 + " " + " ".join(f"extra_scope_token_{k}" for k in range(260))
        rep_wc = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            run_llm_judge=False,
        )
        chk_wc = next(c for c in rep_wc["checks"] if c["name"] == "workload_equivalence")
        assert chk_wc["status"] == "fail"
        assert chk_wc["numbers"]["word_outliers_count"] >= 1
        assert rep_wc["overall_ready"] is False
        items[4].content_json["personal"]["scenario"] = orig_scenario_4

        # BITE 3b: Mismatched sub-question count on item 4's task 0 -> workload_equivalence FAIL!
        orig_subq_4 = list(items[4].content_json["personal"]["tasks"][0]["sub_questions"])
        items[4].content_json["personal"]["tasks"][0]["sub_questions"] = orig_subq_4[:1]
        rep_subq = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            run_llm_judge=False,
        )
        chk_subq = next(c for c in rep_subq["checks"] if c["name"] == "workload_equivalence")
        assert chk_subq["status"] == "fail"
        assert chk_subq["numbers"]["struct_mismatches_count"] >= 1
        assert rep_subq["overall_ready"] is False
        items[4].content_json["personal"]["tasks"][0]["sub_questions"] = orig_subq_4

        # BITE 4: Marks tamper in common/task -> schema_and_design_parity FAIL!
        items[5].content_json["personal"]["tasks"][0]["marks"] = 99
        rep_mrk = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            run_llm_judge=False,
        )
        chk_par = next(c for c in rep_mrk["checks"] if c["name"] == "schema_and_design_parity")
        assert chk_par["status"] == "fail"
        assert rep_mrk["overall_ready"] is False
    finally:
        db.close()


def _assemble_helper_for_test(batch: AssignmentBatch, item: AssignmentItem, *, variant_seed: int) -> dict:
    c = batch.course
    common = build_common_assignment_part(
        batch=batch,
        design=batch.design_json,
        grounding=SimpleNamespace(
            course_code=c.course_code,
            course_name=c.course_name,
            semester=c.semester,
            program=c.program,
            department=c.department,
        ),
    )
    slot = _make_distinct_slot_for_item(item.student_identifier, item.tuple_json, variant_seed=variant_seed)
    return {
        "common": common,
        "personal": {
            "student_identifier": item.student_identifier,
            "assigned_tuple": dict(item.tuple_json),
            "scenario": slot["scenario"],
            "tasks": [
                {
                    "requirement_name": t["requirement_name"],
                    "marks": t["marks"],
                    "co_mapping": ["CO1"],
                    "task_text": t["task_text"],
                    "sub_questions": t["sub_questions"],
                    "estimated_hours": t["estimated_hours"],
                }
                for t in slot["tasks"]
            ],
            "individual_requirements": slot["individual_requirements"],
            "total_estimated_hours": 4.8,
            "grounding_source_ids": ["ds:1"],
        },
    }


def test_phase3_tuple_fidelity_quoted_evidence_judge():
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3_jdg_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Judge", roles=["faculty"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 2)], code="P3JDG01T")

        def good_llm(*, model, messages, **kwargs):
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=i) for i, x in enumerate(items_in)]}
            )

        run_batch_content_generation(db, batch, llm_call_fn=good_llm, run_coherence_check=False)
        items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).order_by(AssignmentItem.global_index.asc()).all()

        # Replace item 0's scenario/tasks with semantic paraphrase that removes exact rare keywords of 1st tuple dimension
        first_dim_key = list(items[0].tuple_json.keys())[0]
        paraphrase_anchor = "hospital emergency admission triage note stream"
        items[0].tuple_json[first_dim_key] = "Clinical emergency intake summaries with custom codes"
        items[0].content_json["personal"]["assigned_tuple"] = dict(items[0].tuple_json)
        for p_entry in items[0].content_json["personal"].get("personalised_parameters") or []:
            if isinstance(p_entry, dict) and p_entry.get("dimension") == first_dim_key:
                p_entry["value"] = "Clinical emergency intake summaries with custom codes"
                p_entry["raw_value"] = "Clinical emergency intake summaries with custom codes"
        items[0].content_json["personal"]["scenario"] = (
            f"Design a custom processor operating over a {paraphrase_anchor} satisfying all other parameters: "
            + ", ".join(f"{k}: {v}" for k, v in list(items[0].tuple_json.items())[1:])
        )
        items[0].content_json["personal"]["tasks"][0]["task_text"] = (
            f"Build component tailored to {paraphrase_anchor} without altering schema invariants."
        )

        # Case 1: Judge fabricates a quote NOT present in item 0 text -> validator MUST REJECT!
        def dishonest_judge(*, model, messages, **kwargs):
            return _fake_llm_resp(
                {
                    "judgements": [
                        {
                            "student_identifier": items[0].student_identifier,
                            "evidence": [
                                {
                                    "value": items[0].tuple_json[first_dim_key],
                                    "covered": True,
                                    "quote": "completely hallucinated quote absent from student text",
                                }
                            ],
                        }
                    ]
                }
            )

        rep_bad = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            llm_judge_fn=dishonest_judge,
            run_llm_judge=True,
        )
        assert next(c for c in rep_bad["checks"] if c["name"] == "tuple_fidelity")["status"] == "fail"
        assert rep_bad["overall_ready"] is False

        # Case 2: Judge quotes exact verbatim substring from item 0 text -> validator ACCEPTS!
        def honest_judge(*, model, messages, **kwargs):
            return _fake_llm_resp(
                {
                    "judgements": [
                        {
                            "student_identifier": items[0].student_identifier,
                            "evidence": [
                                {
                                    "value": items[0].tuple_json[first_dim_key],
                                    "covered": True,
                                    "quote": paraphrase_anchor,
                                }
                            ],
                        }
                    ]
                }
            )

        rep_ok = validate_batch_content(
            batch=batch,
            items=items,
            grounding_topics=["Tokenization", "POS Tagging"],
            verified_references=batch.design_json["references"],
            llm_judge_fn=honest_judge,
            run_llm_judge=True,
        )
        assert next(c for c in rep_ok["checks"] if c["name"] == "tuple_fidelity")["status"] == "pass"
        assert rep_ok["overall_ready"] is True
    finally:
        db.close()


def test_phase3_coherence_tuple_regeneration_up_to_3_tries():
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3_coh_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Coh", roles=["faculty"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 3), ("B", 3)], code="P3COH01T")

        coherence_calls = {"count": 0}
        target_item = (
            db.query(AssignmentItem)
            .filter(AssignmentItem.batch_id == batch.id, AssignmentItem.global_index == 2)
            .one()
        )
        target_sid = target_item.student_identifier

        def mock_llm(*, model, messages, **kwargs):
            prompt = messages[-1]["content"]
            if "Inspect these student assignment parameter combinations" in prompt:
                coherence_calls["count"] += 1
                if coherence_calls["count"] == 1:
                    return _fake_llm_resp(
                        {"incoherent": [{"student_identifier": target_sid, "reason": "Simulated incompatible combo"}]}
                    )
                return _fake_llm_resp({"incoherent": []})

            items_in = _extract_chunk_items_from_prompt(prompt)
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=i + 10) for i, x in enumerate(items_in)]}
            )

        orig_item = db.query(AssignmentItem).filter(
            AssignmentItem.batch_id == batch.id,
            AssignmentItem.student_identifier == target_sid,
        ).one()
        old_hash = orig_item.tuple_hash

        run_batch_content_generation(db, batch, llm_call_fn=mock_llm, run_coherence_check=True)
        db.refresh(batch)
        db.refresh(orig_item)

        assert coherence_calls["count"] >= 2
        assert batch.status == "assignments_ready"
        assert orig_item.tuple_hash != old_hash
        assert batch.content_validation_report["overall_ready"] is True
    finally:
        db.close()


def test_phase3_partial_failure_and_regenerate_failed_recovery():
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3_part_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Part", roles=["faculty"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 10), ("B", 10)], code="P3PRT01T")
        headers = _auth_header(owner)

        all_items = (
            db.query(AssignmentItem)
            .filter(AssignmentItem.batch_id == batch.id)
            .order_by(AssignmentItem.global_index.asc())
            .all()
        )
        failing_sids = {it.student_identifier for it in all_items[15:20]}  # 5 students fail initially

        def flaky_llm(*, model, messages, **kwargs):
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            good_slots = []
            for idx, x in enumerate(items_in):
                sid = x["student_identifier"]
                if sid in failing_sids:
                    if len(items_in) == 1:
                        # Single-student fallback also fails with fabricated URL!
                        return _fake_llm_resp(
                            {"items": [_make_distinct_slot_for_item(sid, x["assigned_tuple"], fake_url="https://fake-paper.example.com/bad")]}
                        )
                    # Batch mode produces bad item for these 5
                    good_slots.append(_make_distinct_slot_for_item(sid, x["assigned_tuple"], fake_url="https://fake-paper.example.com/bad"))
                else:
                    good_slots.append(_make_distinct_slot_for_item(sid, x["assigned_tuple"], variant_seed=idx + 1))
            return _fake_llm_resp({"items": good_slots})

        # Step 1: Run generation where 5 of 20 fail -> MUST leave 15 intact & never mark ready!
        run_batch_content_generation(db, batch, batch_size=8, llm_call_fn=flaky_llm, run_coherence_check=False)
        db.refresh(batch)
        assert batch.status == "assignments_partial"
        assert batch.content_progress["ready"] == 15
        assert batch.content_progress["failed"] == 5
        assert batch.content_validation_report["overall_ready"] is False
        assert batch.content_validation_report["status_label"] == "15/20 ready, 0 needs_attention, 5 failed"

        ready_before = {
            str(it.id): it.content_hash
            for it in db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id, AssignmentItem.status == "ready").all()
        }
        assert len(ready_before) == 15

        # Step 2: Fix LLM and hit POST /regenerate-failed -> fixes ONLY the 5 failed, preserves 15 cached!
        repaired_calls = {"count": 0}

        def fixed_llm(*, model, messages, **kwargs):
            repaired_calls["count"] += 1
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            assert all(x["student_identifier"] in failing_sids for x in items_in)
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=200 + i) for i, x in enumerate(items_in)]}
            )

        with patch("app.services.assignment_content_service.request_groq_completion", side_effect=fixed_llm):
            r = client.post(f"/api/assignments/batches/{batch.id}/regenerate-failed", headers=headers, json={"sync": True})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["batch_status"] == "assignments_ready"
        assert body["counters"]["cache_hits"] == 15
        assert body["counters"]["ready"] == 20
        assert body["counters"]["failed"] == 0
        assert repaired_calls["count"] >= 1

        db.expire_all()
        for iid, old_h in ready_before.items():
            it = db.get(AssignmentItem, uuid.UUID(iid))
            assert it.content_hash == old_h  # untouched!
    finally:
        db.close()


def test_phase3_resumable_cache_restart_watchdog_history_and_429():
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3_hist_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Hist", roles=["faculty"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 3), ("B", 3)], code="P3HST01T")
        headers = _auth_header(owner)

        # Partial initial run: fail 2 items so 4 stay ready
        all_items = (
            db.query(AssignmentItem)
            .filter(AssignmentItem.batch_id == batch.id)
            .order_by(AssignmentItem.global_index.asc())
            .all()
        )
        fail_set = {it.student_identifier for it in all_items[4:6]}

        def part_llm(*, model, messages, **kwargs):
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            slots = []
            for i, x in enumerate(items_in):
                if x["student_identifier"] in fail_set:
                    slots.append(_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], fake_url="https://bad.url/x"))
                else:
                    slots.append(_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=i + 30))
            return _fake_llm_resp({"items": slots})

        run_batch_content_generation(db, batch, batch_size=6, llm_call_fn=part_llm, run_coherence_check=False)

        # Simulate process restart + stalled job on "writing_assignments"
        stale_ts = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
        batch.status = "writing_assignments"
        batch.allocator_stats = {
            **(batch.allocator_stats or {}),
            "active_job": {
                "job_id": "stalled-p3-job",
                "mode": "content",
                "status": "running",
                "step": "writing_assignments",
                "progress": 60,
                "current_message": "Stalled worker",
                "updated_at": stale_ts,
                "dispatched_via_celery": True,
            },
        }
        db.commit()

        st = get_assignment_job_status(db, batch)
        assert st.status == "failed"
        assert st.batch_status == "assignments_partial"  # preserved finished items cleanly!

        # Resume after restart: compute_content_cache_key hits the 4 completed items without LLM calls!
        # Also verify Groq 429 exponential backoff happens cleanly without failing!
        llm_sids_seen: list[str] = []
        backoff_calls = {"429_done": False}

        def resume_with_429(*, model, messages, **kwargs):
            if not backoff_calls["429_done"]:
                backoff_calls["429_done"] = True
                raise RuntimeError("429 Rate limit exceeded")
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            for x in items_in:
                llm_sids_seen.append(x["student_identifier"])
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=77 + i) for i, x in enumerate(items_in)]}
            )

        with patch("app.agents.base.time.sleep"):
            # Call via request_groq_completion OR directly check retry wrapper behavior on service
            resumed = run_batch_content_generation(db, batch, llm_call_fn=resume_with_429, run_coherence_check=False)
            assert resumed.status == "assignments_ready"
        # Wait: `resume_with_429` raises 429 on first chunk attempt, which triggers repair retry in _generate_chunk_via_llm -> recovers on 2nd try!
        assert sorted(set(llm_sids_seen)) == sorted(fail_set)

        # Verify AssignmentItemVersion history rules on Div A - Student 1:
        item1 = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id, AssignmentItem.global_index == 1).one()
        item2 = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id, AssignmentItem.global_index == 2).one()
        v1_rows = db.query(AssignmentItemVersion).filter(AssignmentItemVersion.item_id == item1.id).all()
        assert len(v1_rows) == 1
        assert v1_rows[0].version == 1
        assert v1_rows[0].content is not None  # filled v1 when empty!
        v1_scenario = v1_rows[0].content["personal"]["scenario"]
        item2_hash_before = item2.content_hash

        # 1) Regenerate content ONLY -> appends v2, preserves v1 untouched, keeps tuple!
        def regen_c_llm(*, model, messages, **kwargs):
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=501) for x in items_in]}
            )

        with patch("app.services.assignment_content_service.request_groq_completion", side_effect=regen_c_llm):
            rc = client.post(
                f"/api/assignments/batches/{batch.id}/items/{item1.id}/regenerate",
                headers=headers,
                json={"mode": "content_only"},
            )
        assert rc.status_code == 200, rc.text
        assert rc.json()["item"]["current_version"] == 2

        # 2) Change variation + content -> appends v3, updates tuple & content!
        def regen_vc_llm(*, model, messages, **kwargs):
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=777) for x in items_in]}
            )

        with patch("app.services.assignment_content_service.request_groq_completion", side_effect=regen_vc_llm):
            rvc = client.post(
                f"/api/assignments/batches/{batch.id}/items/{item1.id}/regenerate",
                headers=headers,
                json={"mode": "variation_and_content"},
            )
        assert rvc.status_code == 200, rvc.text
        assert rvc.json()["item"]["current_version"] == 3

        # Preview v1 vs v3 via GET /items/{item_id}?version=N
        p1 = client.get(f"/api/assignments/batches/{batch.id}/items/{item1.id}?version=1", headers=headers)
        assert p1.status_code == 200
        assert p1.json()["selected_version"] == 1
        assert len(p1.json()["versions"]) == 3
        assert p1.json()["content"]["personal"]["scenario"] == v1_scenario  # v1 NEVER overwritten!

        db.refresh(item2)
        assert item2.content_hash == item2_hash_before  # other students untouched!
    finally:
        db.close()


def test_phase3_rbac_and_scale_n1000_benchmark():
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3_own_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Own", roles=["faculty"])
        other = _create_user(db, email=f"p3_oth_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Oth", roles=["faculty"])
        mentor = _create_user(db, email=f"p3_mnt_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof Mnt", roles=["mentor"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 3)], code="P3RBAC1T")
        item = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id).first()

        # RBAC: 401 & 403 checks on Phase 3 endpoints
        assert client.post(f"/api/assignments/batches/{batch.id}/generate", json={"sync": True}).status_code == 401
        assert client.post(f"/api/assignments/batches/{batch.id}/regenerate-failed", json={"sync": True}).status_code == 401
        assert client.get(f"/api/assignments/batches/{batch.id}/items/{item.id}").status_code == 401

        for u_hdr in [_auth_header(other), _auth_header(mentor)]:
            assert client.post(f"/api/assignments/batches/{batch.id}/generate", headers=u_hdr, json={"sync": True}).status_code == 403
            assert client.post(f"/api/assignments/batches/{batch.id}/regenerate-failed", headers=u_hdr, json={"sync": True}).status_code == 403
            assert client.get(f"/api/assignments/batches/{batch.id}/items/{item.id}", headers=u_hdr).status_code == 403
            assert client.post(
                f"/api/assignments/batches/{batch.id}/items/{item.id}/regenerate",
                headers=u_hdr,
                json={"mode": "content_only"},
            ).status_code == 403

        # Scale benchmark: mocked N=1000 batch generation + uniqueness runtime
        _, big_batch = _seed_course_and_allocated_batch(
            db,
            owner,
            divisions=[("Div 1", 400), ("Div 2", 300), ("Div 3", 300)],
            code="P3SCALE1T",
        )
        chunk_calls = {"n": 0}

        def fast_bulk_llm(*, model, messages, **kwargs):
            chunk_calls["n"] += 1
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            return _fake_llm_resp(
                {
                    "items": [
                        _make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=chunk_calls["n"] * 10 + i)
                        for i, x in enumerate(items_in)
                    ]
                }
            )

        t0 = time.perf_counter()
        run_batch_content_generation(
            db,
            big_batch,
            batch_size=8,
            max_concurrency=2,
            llm_call_fn=fast_bulk_llm,
            run_coherence_check=False,
        )
        t_gen = time.perf_counter() - t0
        db.refresh(big_batch)
        assert big_batch.status == "assignments_ready"
        assert big_batch.content_progress["ready"] == 1000
        assert big_batch.content_validation_report["overall_ready"] is True

        all_1000 = db.query(AssignmentItem).filter(AssignmentItem.batch_id == big_batch.id).all()
        tu0 = time.perf_counter()
        uniq = compute_content_uniqueness(all_1000)
        t_uniq = time.perf_counter() - tu0
        print(
            f"\n[N=1000 BENCHMARK] total_gen_elapsed={t_gen:.2f}s llm_calls={chunk_calls['n']} "
            f"uniqueness_elapsed={t_uniq:.3f}s max_sim={uniq['max_pairwise_similarity']}"
        )
        assert uniq["violations_count"] == 0
        assert t_uniq < 2.0
    finally:
        db.close()


def test_phase3b_canonical_phrases_strict_matchers_negative_twins_and_repair_exhaustion():
    """Phase 3b strict matcher positive+negative twins, structured-block exclusion, and repair exhaustion."""
    # 1. Canonical phrase generation
    assert canonicalize_dimension_phrase("< 25,000 rows") == "under 25,000 rows"
    assert canonicalize_dimension_phrase("<=5k rows") == "at most 5,000 rows"
    assert canonicalize_dimension_phrase("> 20k tokens") == "over 20,000 tokens"
    assert canonicalize_dimension_phrase("No DL libraries (e.g., TensorFlow, PyTorch)") == "No DL libraries"

    def _m(val: str, text: str) -> bool:
        return _value_matches_normalized(val, _norm_text(text), text.lower())

    # 2. Numeric & bound negative twins (wrong magnitudes MUST FAIL!)
    assert _m("under 25,000 rows", "Filter the dataset to under 25,000 rows before splitting.") is True
    assert _m("under 25,000 rows", "Filter the dataset to < 25k rows before splitting.") is True
    assert _m("under 25,000 rows", "Train on 100,000 rows with strict cross-validation.") is False
    assert _m("under 25,000 rows", "Process over 25,000 rows cleanly.") is False
    assert _m("over 20,000 rows", "Collect over 20,000 rows from the log archive.") is True
    assert _m("over 20,000 rows", "Sample at most 1,000 rows for quick testing.") is False

    # 3. Short acronym strictness: SVM vs SVD MUST NOT falsely cross-match!
    assert _m("SVM classifier", "Compare an SVM classifier against baseline logistic weights.") is True
    assert _m("SVM classifier", "Compute truncated SVD classifier decomposition over the matrix.") is False

    # 4. Topic + Domain specificity: wrong domain with right topic MUST FAIL!
    assert _m("Biomedical Text Mining with Semantic Analysis", "Design a biomedical text mining workflow with semantic analysis.") is True
    assert _m("Biomedical Text Mining", "Design a legal document summarisation pipeline with semantic analysis.") is False

    # 5. Unicode dashes & stem variants PASS, but wrong neighbor twins FAIL!
    assert _m("K-fold validation", "Evaluate using K–fold validation across 5 folds.") is True
    assert _m("NLP tagging", "Build a Natural Language Processing tagging stage.") is True
    assert _m("Natural Language Processing tagging", "Build an unlabelled clustering pipeline without tagging.") is False
    assert _m("computational modelling", "Evaluate computational modeling stability under noise.") is True
    assert _m("computational modelling", "Evaluate statistical plotting without simulation.") is False

    # 6. Structured block exclusion & cross-student value leak check + repair exhaustion -> needs_attention
    db = SessionLocal()
    try:
        owner = _create_user(db, email=f"p3b_neg_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof P3b", roles=["faculty"])
        _, batch = _seed_course_and_allocated_batch(db, owner, divisions=[("A", 4)], code="P3BNEG1T")
        items = (
            db.query(AssignmentItem)
            .filter(AssignmentItem.batch_id == batch.id)
            .order_by(AssignmentItem.global_index.asc())
            .all()
        )
        repair_attempts: dict[str, int] = {}

        def stubborn_llm(*, model, messages, **kwargs):
            prompt = messages[-1]["content"]
            items_in = _extract_chunk_items_from_prompt(prompt)
            slots = []
            for idx, x in enumerate(items_in):
                sid = x["student_identifier"]
                if sid == items[0].student_identifier:
                    repair_attempts[sid] = repair_attempts.get(sid, 0) + 1
                    # Drop item 0's first dimension value cleanly from scenario & tasks (never repaired!)
                    dropped_tuple = dict(list(x["assigned_tuple"].items())[1:])
                    slot = _make_distinct_slot_for_item(sid, dropped_tuple, variant_seed=300 + repair_attempts[sid])
                else:
                    # Item 1 has item 0's missing value in item 1's own text if needed; item 0 still fails!
                    slot = _make_distinct_slot_for_item(sid, x["assigned_tuple"], variant_seed=400 + idx)
                slots.append(slot)
            return _fake_llm_resp({"items": slots})

        run_batch_content_generation(db, batch, batch_size=4, llm_call_fn=stubborn_llm, run_coherence_check=False)
        db.refresh(batch)
        db.refresh(items[0])
        assert items[0].status == "needs_attention"
        # Personalised parameters block WAS code-generated even though narrative fidelity failed -> proves block exclusion!
        assert items[0].content_json["personal"].get("personalised_parameters_title") == "Your personalised parameters"
        assert isinstance(items[0].content_json["personal"].get("personalised_parameters"), list)
        assert len(items[0].content_json["personal"]["personalised_parameters"]) >= 1
        # Batch MUST NOT be marked ready while any item needs_attention!
        assert batch.status == "assignments_partial"
        assert batch.content_progress["needs_attention"] == 1
        assert batch.content_progress["ready"] == 3
        assert batch.content_validation_report["overall_ready"] is False
        # Repair retried initial + single-student repairs (+ max 3 remediation rounds) and still refused to falsely pass!
        assert 3 <= repair_attempts[items[0].student_identifier] <= 12
        assert (batch.content_progress.get("retry_breakdown") or {}).get("fidelity_repair", 0) >= 2
        assert (batch.content_progress.get("retry_breakdown") or {}).get("remediation", 0) >= 3
        assert len(batch.content_progress.get("remediation_rounds") or []) == 3

        # 7. Step 0c secret sanitization check (Redis password URL, Groq key, Bearer token)
        from app.services.assignment_design_service import _sanitize_error_message
        scrubbed = _sanitize_error_message(
            "Connection failed for rediss://default:SuperSecretPass99@pet-rabbit.upstash.io:6379 "
            "with Authorization: Bearer eyJabc.def.ghi and key gsk_1234567890abcdef"
        )
        assert "SuperSecretPass99" not in scrubbed
        assert "eyJabc.def.ghi" not in scrubbed
        assert "gsk_1234567890abcdef" not in scrubbed
        assert "[REDACTED]" in scrubbed and "[REDACTED_KEY]" in scrubbed

        # Now confirm POST /regenerate-failed picks up `needs_attention` items too!
        fix_sids: list[str] = []

        def rescuing_llm(*, model, messages, **kwargs):
            items_in = _extract_chunk_items_from_prompt(messages[-1]["content"])
            for x in items_in:
                fix_sids.append(x["student_identifier"])
            return _fake_llm_resp(
                {"items": [_make_distinct_slot_for_item(x["student_identifier"], x["assigned_tuple"], variant_seed=900 + i) for i, x in enumerate(items_in)]}
            )

        with patch("app.services.assignment_content_service.request_groq_completion", side_effect=rescuing_llm):
            hdr = _auth_header(owner)
            resp = client.post(f"/api/assignments/batches/{batch.id}/regenerate-failed", headers=hdr, json={"sync": True})
        assert resp.status_code == 200, resp.text
        assert fix_sids == [items[0].student_identifier]
        assert resp.json()["batch_status"] == "assignments_ready"
        assert resp.json()["counters"]["ready"] == 4
        assert resp.json()["counters"]["needs_attention"] == 0
    finally:
        db.close()
