"""Regression & property tests for Assignment Generator reliability fixes."""

from __future__ import annotations

import math
import random
import time
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from app.services.assignment_allocator import (
    CapacityExceededError,
    TierFeasibilityError,
    allocate_student_tuples,
    analyze_tier_feasibility,
)
from app.services.assignment_fairness_validator import validate_batch_fairness_and_uniqueness


def _make_dims(ks: List[int], mode: str, rng: random.Random) -> List[Dict[str, Any]]:
    dims: List[Dict[str, Any]] = []
    num_dims = len(ks)
    for j, k in enumerate(ks):
        vals: List[Dict[str, Any]] = []
        for vi in range(k):
            if mode == "balanced":
                t = float((vi % 3) + 1)
            elif mode == "single_dim_skew":
                t = float(1 + (vi % 3)) if j == num_dims - 1 else 2.0
            elif mode == "skewed":
                t = rng.choices([1.0, 2.0, 3.0], weights=[1, 2, 5])[0]
            else:
                t = rng.choice([1.0, 2.0, 3.0])
            vals.append({"value": f"D{j}_V{vi}", "tier": t})
        dims.append({"name": f"Dim_{j}", "kind": "llm", "values": vals})
    return dims


def _run_validator(dims: List[Dict[str, Any]], n: int, res) -> Dict[str, Any]:
    div = SimpleNamespace(id="d1", division_name="Div 1", student_count=n)
    items = [
        SimpleNamespace(
            global_index=i + 1,
            division_id="d1",
            division_student_index=i + 1,
            student_identifier=f"Div 1 \u2013 Student {i + 1}",
            difficulty_tier=s.difficulty_tier,
            tuple_json=s.values,
        )
        for i, s in enumerate(res.slots)
    ]
    design = {
        "assignment_type": "Written assignment",
        "title": "ReliabilityTest",
        "scope": {"topics_in_scope": ["D0_V0"], "cos_covered": ["CO1"]},
        "total_marks": 10,
        "requirements": [
            {
                "name": "R1",
                "description": "Use your assigned Dim_0",
                "marks": 5,
                "co_mapping": ["CO1"],
                "rubric": {
                    "full_marks": "Demonstrates exhaustive mathematical rigor using the selected parameter bounds and error bounds.",
                    "partial_marks": "Partial analysis of bounds.",
                    "zero_marks": "Requirement R1 omitted.",
                },
            },
            {
                "name": "R2",
                "description": "Compare against remaining criteria",
                "marks": 5,
                "co_mapping": ["CO1"],
                "rubric": {
                    "full_marks": "Provides empirical ablation benchmarks with throughput tables and comparative complexity plots.",
                    "partial_marks": "Incomplete table without plots.",
                    "zero_marks": "Requirement R2 omitted.",
                },
            },
        ],
        "dimensions": dims,
    }
    return validate_batch_fairness_and_uniqueness(
        total_students=n,
        design=design,
        divisions=[div],
        items=items,
    )


def test_regression_previously_hanging_single_dim_skew():
    """CFG #2 from stress test (ks=[6,8,15,8], N=160, single varying dim) must finish rapidly (<1s)."""
    dims = _make_dims([6, 8, 15, 8], "single_dim_skew", random.Random(2))
    t0 = time.perf_counter()
    res = allocate_student_tuples(dims, 160, seed=42)
    dt = time.perf_counter() - t0
    assert dt < 1.0, f"Single-dim skew took too long: {dt:.2f}s"
    assert len(res.slots) == 160
    assert len({s.tuple_key for s in res.slots}) == 160
    rep = _run_validator(dims, 160, res)
    assert rep["overall_ready"], rep


def test_impossible_configurations_proven_and_skip_restarts():
    """Stored batch a441f887 tier mix & per-value pigeonhole configs are flagged impossible without wasteful restarts."""
    # Exact tier distribution of failed batch a441f887 (2 constant dim=2.0, 1 dim k=12 with {1:2, 2:5, 3:5})
    dims_a441 = [
        {"name": "Anchor Topic", "values": [{"value": f"T{i}", "tier": 2.0} for i in range(4)]},
        {"name": "Topic Cross-Link Pair", "values": [{"value": f"P{i}", "tier": 2.0} for i in range(6)]},
        {
            "name": "Application Domain",
            "values": (
                [{"value": f"D1_{i}", "tier": 1.0} for i in range(2)]
                + [{"value": f"D2_{i}", "tier": 2.0} for i in range(5)]
                + [{"value": f"D3_{i}", "tier": 3.0} for i in range(5)]
            ),
        },
    ]
    feas = analyze_tier_feasibility(dims_a441, 160)
    assert feas["is_impossible"] is True
    assert feas["tolerance"] == 1.2
    assert feas["exact_min_dev"] > 1.2

    with pytest.raises(TierFeasibilityError) as exc_info:
        allocate_student_tuples(dims_a441, 160, seed=1441148670, fail_on_impossible=True)
    assert exc_info.value.error_code == "TIER_IMPOSSIBLE"

    # Without fail_on_impossible, skips extra restarts (runs only 1)
    res_skip = allocate_student_tuples(dims_a441, 160, seed=1441148670, fail_on_impossible=False)
    assert res_skip.restarts_used == 1

    # Per-value pigeonhole bound (CFG #173: N=870, dim1 has two tier-1.0 values -> 108 forced, only 84 valid)
    dims_pigeon = [
        {
            "name": "D0",
            "values": [{"value": f"A{i}", "tier": 2.0} for i in range(3)]
            + [{"value": f"B{i}", "tier": 3.0} for i in range(14)],
        },
        {
            "name": "D1",
            "values": [{"value": "L0", "tier": 1.0}, {"value": "L1", "tier": 1.0}]
            + [{"value": f"M{i}", "tier": 2.0} for i in range(2)]
            + [{"value": f"H{i}", "tier": 3.0} for i in range(12)],
        },
        {
            "name": "D2",
            "values": [{"value": "X0", "tier": 2.0}, {"value": "X1", "tier": 2.0}]
            + [{"value": f"Y{i}", "tier": 3.0} for i in range(3)],
        },
    ]
    feas_pigeon = analyze_tier_feasibility(dims_pigeon, 870)
    assert feas_pigeon["is_impossible"] is True
    assert "pigeonhole" in feas_pigeon["reason"].lower()
    res_pigeon = allocate_student_tuples(dims_pigeon, 870, seed=99)
    assert res_pigeon.restarts_used == 1


def test_tight_capacity_and_exact_capacity_allocations():
    """Tight capacities (including N == capacity and fallback path) terminate quickly with 100% unique tuples."""
    # Exact capacity N == 60 = 3 * 4 * 5: when all 60 [1,2,3]^3 tuples are taken, (3,3,3)=9 is unavoidable
    dims_exact = _make_dims([3, 4, 5], "balanced", random.Random(101))
    feas_exact = analyze_tier_feasibility(dims_exact, 60)
    assert feas_exact["is_impossible"] is True
    res_exact = allocate_student_tuples(dims_exact, 60, seed=7)
    assert len(res_exact.slots) == 60
    assert len({s.tuple_key for s in res_exact.slots}) == 60

    # Exact capacity N == 60 with feasible tight tiers passes validator cleanly
    dims_exact_ok = [
        {"name": f"D{j}", "kind": "llm", "values": [{"value": f"D{j}_V{i}", "tier": 1.0 if i % 2 == 0 else 1.5} for i in range(k)]}
        for j, k in enumerate((3, 4, 5))
    ]
    res_exact_ok = allocate_student_tuples(dims_exact_ok, 60, seed=7)
    assert len({s.tuple_key for s in res_exact_ok.slots}) == 60
    rep_ok = _run_validator(dims_exact_ok, 60, res_exact_ok)
    assert rep_ok["overall_ready"], rep_ok

    # Very high density N = 315 / 320
    dims_dense = _make_dims([2, 2, 4, 20], "balanced", random.Random(202))
    t0 = time.perf_counter()
    res_dense = allocate_student_tuples(dims_dense, 315, seed=19)
    assert time.perf_counter() - t0 < 3.0
    assert len({s.tuple_key for s in res_dense.slots}) == 315

    # Exceeding capacity still raises CapacityExceededError
    with pytest.raises(CapacityExceededError):
        allocate_student_tuples(dims_exact, 61, seed=7)


def test_allocator_determinism_and_normal_batches():
    """Repeated calls with same inputs and seed return identical tuples, and standard N=160 meets internal target."""
    dims = _make_dims([6, 6, 8, 8], "random", random.Random(303))
    r1 = allocate_student_tuples(dims, 160, seed=12345)
    r2 = allocate_student_tuples(dims, 160, seed=12345)
    assert [s.tuple_hash for s in r1.slots] == [s.tuple_hash for s in r2.slots]
    assert r1.seed == r2.seed
    assert r1.restarts_used == r2.restarts_used
    assert r1.worst_tier_deviation <= r1.internal_target
    rep = _run_validator(dims, 160, r1)
    assert rep["overall_ready"], rep


def test_allocator_100_random_configurations_property():
    """Property check over 100 randomized configurations: zero unexplained validator failures."""
    rng = random.Random(998877)
    unexplained: List[Any] = []
    for cfg_idx in range(100):
        num_dims = rng.choice([3, 4, 5])
        ks = [rng.randint(2, 16) for _ in range(num_dims)]
        cap = math.prod(ks)
        n = 160 if (cfg_idx % 20 == 1 and cap >= 160) else rng.randint(1, min(cap, 600))
        mode = rng.choice(["balanced", "skewed", "random", "single_dim_skew"])
        dims = _make_dims(ks, mode, rng)
        seed = rng.randint(1, 2_000_000_000)
        res = allocate_student_tuples(dims, n, seed=seed)
        assert len(res.slots) == n
        assert len({s.tuple_key for s in res.slots}) == n
        rep = _run_validator(dims, n, res)
        if not rep["overall_ready"]:
            feas = analyze_tier_feasibility(dims, n)
            if not feas["is_impossible"]:
                unexplained.append((cfg_idx, n, ks, mode, feas, res.worst_tier_deviation))
    assert not unexplained, f"Unexplained allocator failures: {unexplained}"


def test_bulk_batch_creation_and_allocation_eliminate_n_plus_one(caplog):
    """Verify POST /api/assignments/batches uses bulk multi-row inserts (<=25 SQL queries vs 330/2009 previously)."""
    import logging
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    from app.core.database import SessionLocal
    from tests.test_assignments_phase2 import _create_user, _create_course_with_ds, _auth_header

    client = TestClient(app)
    db = SessionLocal()
    try:
        fac = _create_user(db, email=f"rel_bulk_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Bulk Fac", roles=["faculty"])
        course = _create_course_with_ds(db, fac)
        hdr = _auth_header(fac)

        caplog.set_level(logging.INFO, logger="coursecraft.http")
        caplog.clear()
        t0 = time.perf_counter()
        r160 = client.post(
            "/api/assignments/batches",
            headers=hdr,
            json={
                "course_id": str(course.id),
                "divisions": [
                    {"division_name": "Div A", "student_count": 60},
                    {"division_name": "Div B", "student_count": 55},
                    {"division_name": "Div C", "student_count": 45},
                ],
            },
        )
        dt160 = time.perf_counter() - t0
        assert r160.status_code == 201, r160.text
        assert r160.json()["total_students"] == 160
        assert dt160 < 2.0, f"N=160 bulk batch creation took {dt160:.3f}s"

        # Check SQL query count logged by middleware
        req_logs = [rec.getMessage() for rec in caplog.records if "/api/assignments/batches" in rec.getMessage() and "POST" in rec.getMessage()]
        assert req_logs, "Expected HTTP timing log for POST /api/assignments/batches"
        last_log = req_logs[-1]
        assert "sql_queries=" in last_log
        q_count = int(last_log.split("sql_queries=")[-1].split()[0])
        assert q_count <= 25, f"Expected <= 25 SQL queries after bulk insert, got {q_count}: {last_log}"
    finally:
        db.close()


def test_job_auto_retry_plain_errors_log_line_and_fast_retry_endpoint(caplog):
    """
    Verify:
    1. Background job auto-retries once on allocation_failed.
    2. Persistent failure emits [ASSIGNMENT_JOB_FAILED] ERROR log line and stores clean user_message without jargon.
    3. POST /batches/{id}/retry keeps stored design_json, skips design LLM, rotates seed, and recovers rapidly.
    """
    import copy
    import json as json_mod
    import logging
    import uuid
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from main import app
    from app.core.database import SessionLocal
    from app.models.assignment import AssignmentBatch
    from app.services.assignment_job_service import execute_assignment_job_sync
    from tests.test_assignments_phase2 import _create_user, _create_course_with_ds, _auth_header, _sample_valid_llm_design, _fake_llm_resp

    client = TestClient(app)
    db = SessionLocal()
    try:
        fac = _create_user(db, email=f"rel_ret_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Retry Fac", roles=["faculty"])
        course = _create_course_with_ds(db, fac)
        hdr = _auth_header(fac)

        created = client.post(
            "/api/assignments/batches",
            headers=hdr,
            json={
                "course_id": str(course.id),
                "divisions": [{"division_name": "Div 1", "student_count": 30}],
            },
        ).json()
        batch_id = created["id"]
        b_uuid = uuid.UUID(batch_id)

        # Populate valid design cleanly
        with patch("app.services.assignment_design_service.request_groq_completion", return_value=_fake_llm_resp(_sample_valid_llm_design())):
            r_des = client.post(f"/api/assignments/batches/{batch_id}/design", headers=hdr, json={"sync": True})
            assert r_des.status_code == 200

        # 1) Auto-retry succeeds on attempt 2
        call_counter = {"n": 0}
        real_alloc = __import__("app.services.assignment_allocation_service", fromlist=["run_batch_allocation"]).run_batch_allocation

        def _fail_then_pass(db_s, b_obj, **kw):
            call_counter["n"] += 1
            if call_counter["n"] == 1:
                b_obj.status = "allocation_failed"
                b_obj.error = "Difficulty tier skew exceeded tolerance: worst deviation 1.237 > tolerance 1.2 (Div 1 – Student 5, mean=6.237)."
                b_obj.error_code = "DIFFICULTY_BALANCE_FAILED"
                b_obj.user_message = "We couldn't balance the difficulty evenly across all students. Click Try again to assign a fresh balanced set."
                b_obj.technical_detail = b_obj.error
                db_s.commit()
                return b_obj
            return real_alloc(db_s, b_obj, **kw)

        with patch("app.services.assignment_job_service.run_batch_allocation", side_effect=_fail_then_pass):
            info_auto = execute_assignment_job_sync(batch_id, mode="allocate")
            assert call_counter["n"] == 2
            assert info_auto.status == "complete"
            assert info_auto.batch_status == "allocation_ready"

        # 2) Persistent allocation failure emits [ASSIGNMENT_JOB_FAILED] log & stores jargon-free user_message
        caplog.set_level(logging.ERROR, logger="app.services.assignment_job_service")
        caplog.clear()

        def _always_fail(db_s, b_obj, **kw):
            b_obj.status = "allocation_failed"
            b_obj.error = "Difficulty tier skew exceeded tolerance: worst deviation 1.25 > tolerance 1.2 (Div 1 – Student 1)."
            b_obj.technical_detail = b_obj.error
            db_s.commit()
            return b_obj

        with patch("app.services.assignment_job_service.run_batch_allocation", side_effect=_always_fail):
            info_fail = execute_assignment_job_sync(batch_id, mode="allocate")
            assert info_fail.status == "failed"
            assert info_fail.error_code == "DIFFICULTY_BALANCE_FAILED"
            um = (info_fail.user_message or "").lower()
            assert um
            for banned in ("tier", "tolerance", "deviation", "seed", "div "):
                assert banned not in um, f"User message leaked technical term '{banned}': {info_fail.user_message}"

        err_logs = [r.getMessage() for r in caplog.records if "[ASSIGNMENT_JOB_FAILED]" in r.getMessage()]
        assert err_logs, "Expected [ASSIGNMENT_JOB_FAILED] log line on job failure"
        assert batch_id in err_logs[0] and "error_code=DIFFICULTY_BALANCE_FAILED" in err_logs[0]

        # 3) Fast /retry endpoint reuses stored design_json (0 design LLM calls), rotates seed, completes in seconds
        b_row = db.get(AssignmentBatch, b_uuid)
        old_seed = int(b_row.allocator_seed)
        old_design = copy.deepcopy(b_row.design_json)

        with patch("app.services.assignment_job_service.run_design_step_for_batch", side_effect=AssertionError("Design LLM must NOT be called on /retry")):
            t0 = time.perf_counter()
            r_ret = client.post(f"/api/assignments/batches/{batch_id}/retry", headers=hdr, json={"sync": True})
            dt_ret = time.perf_counter() - t0
            assert r_ret.status_code == 200, r_ret.text
            j_ret = r_ret.json()
            assert j_ret["status"] == "complete"
            assert j_ret["batch_status"] == "allocation_ready"
            assert dt_ret < 5.0

        db.expire_all()
        b_after = db.get(AssignmentBatch, b_uuid)
        assert b_after.design_json["title"] == old_design["title"]
        assert int(b_after.allocator_seed) != old_seed
    finally:
        db.close()


def test_tier_rebalance_fallback_and_targeted_column_repair():
    """Verify rebalance_design_dimension_tiers rescues a441f887-like 1-varying-dim skew and targeted repair preserves other items."""
    import json as json_mod
    from types import SimpleNamespace as NS
    from app.services.assignment_design_service import (
        _repair_missing_columns_targeted,
        rebalance_design_dimension_tiers,
    )

    skew_design = {
        "title": "Rebalance Test",
        "dimensions": [
            {"name": "Anchor Topic", "kind": "syllabus", "values": [{"value": f"T{i}", "difficulty": "medium", "tier": 2.0} for i in range(4)]},
            {"name": "Topic Cross-Link Pair", "kind": "syllabus", "values": [{"value": f"P{i}", "difficulty": "medium", "tier": 2.0} for i in range(6)]},
            {
                "name": "Application Domain",
                "kind": "llm",
                "values": (
                    [{"value": f"D1_{i}", "difficulty": "easy", "tier": 1.0} for i in range(2)]
                    + [{"value": f"D2_{i}", "difficulty": "medium", "tier": 2.0} for i in range(5)]
                    + [{"value": f"D3_{i}", "difficulty": "hard", "tier": 3.0} for i in range(5)]
                ),
            },
        ],
    }
    assert analyze_tier_feasibility(skew_design["dimensions"], 160)["is_impossible"] is True

    retagged = {
        "dimensions": [
            {
                "name": "Anchor Topic",
                "values": [
                    {"value": "T0", "difficulty": "easy"},
                    {"value": "T1", "difficulty": "medium"},
                    {"value": "T2", "difficulty": "medium"},
                    {"value": "T3", "difficulty": "hard"},
                ],
            },
            {
                "name": "Topic Cross-Link Pair",
                "values": [
                    {"value": "P0", "difficulty": "easy"},
                    {"value": "P1", "difficulty": "easy"},
                    {"value": "P2", "difficulty": "medium"},
                    {"value": "P3", "difficulty": "medium"},
                    {"value": "P4", "difficulty": "hard"},
                    {"value": "P5", "difficulty": "hard"},
                ],
            },
            {
                "name": "Application Domain",
                "values": [
                    {"value": f"D{g}_{i}", "difficulty": ("easy" if i < 4 else ("medium" if i < 8 else "hard"))}
                    for g, i in [(1, 0), (1, 1), (2, 0), (2, 1), (2, 2), (2, 3), (2, 4), (3, 0), (3, 1), (3, 2), (3, 3), (3, 4)]
                ],
            },
        ]
    }
    fake_resp = NS(choices=[NS(message=NS(content=json_mod.dumps(retagged)))], usage=NS(prompt_tokens=100, completion_tokens=80, total_tokens=180))
    updated_design, tok = rebalance_design_dimension_tiers(skew_design, total_students=160, llm_call_fn=lambda **kw: fake_resp)
    assert tok["total_tokens"] == 180
    assert analyze_tier_feasibility(updated_design["dimensions"], 160)["is_impossible"] is False
    alloc = allocate_student_tuples(updated_design["dimensions"], 160, seed=1441148670)
    assert alloc.worst_tier_deviation <= alloc.tier_tolerance

    # Targeted missing-column repair touches ONLY missing column item
    parsed_draft = {
        "dimensions": [{"name": "Application Domain", "kind": "llm", "values": [{"value": "Healthcare", "difficulty": "easy"}]}],
        "questions": [
            {"question_number": 1, "title": "Q1", "style": "Theory / Conceptual", "question_text": "Explain theory cleanly."},
            {"question_number": 2, "title": "Q2", "style": "Real-World Scenario", "question_text": "Apply to your assigned Application Domain."},
        ],
    }
    captured_prompts: List[str] = []

    def _mock_repair(**kw):
        captured_prompts.append(kw["messages"][1]["content"])
        return NS(
            choices=[NS(message=NS(content=json_mod.dumps({"updates": [{"item_index": 1, "text": "Explain theory using your assigned Anchor Topic."}]})))],
            usage=NS(prompt_tokens=50, completion_tokens=30, total_tokens=80),
        )

    toks = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    ok = _repair_missing_columns_targeted(
        parsed_draft,
        syllabus_dims=[{"name": "Anchor Topic", "values": [{"value": "V1"}]}],
        call_fn=_mock_repair,
        model_name="dummy",
        design_tokens=toks,
    )
    assert ok is True
    assert toks["total_tokens"] == 80
    assert "your assigned Anchor Topic" in parsed_draft["questions"][0]["question_text"]
    assert parsed_draft["questions"][1]["question_text"] == "Apply to your assigned Application Domain."
    assert '"item_index": 2' not in captured_prompts[0]
