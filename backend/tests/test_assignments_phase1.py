"""
Phase 1 Tests for Assignment Generator:
- Identifier generation for 1, 3 (60/55/45=160), and 200+ students
- Validation errors (0, negative, empty divisions, duplicate division names, > 1000 cap)
- Auto-fetched course info (with/without Confirmed ISA + Approved Detailed Syllabus; zero 'Faculty to enter')
- RBAC (401 unauthenticated, 403 mentor-only, 403 cross-faculty isolation)
- Clean Phase 2 stubs returning HTTP 501
- Pure deterministic Seeded Allocator on synthetic DAV-like dimensions (N=160),
  single-student equivalent-tier regeneration, and tiny-dimension capacity-exceeded errors.
"""
from __future__ import annotations

import uuid
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token, hash_password
from app.models.assignment import AssignmentBatch, AssignmentItem, AssignmentItemVersion
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.user import User
from app.schemas.assignment import MAX_BATCH_STUDENTS
from app.services.assignment_allocator import (
    CapacityExceededError,
    allocate_student_tuples,
    regenerate_student_tuple,
)

client = TestClient(app)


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


def _create_course(
    db,
    owner: User,
    *,
    code: str = "TST101T",
    name: str = "Distributed Systems",
    with_isa: int | None = 20,
    with_ds: bool = True,
) -> Course:
    snapshot: dict = {}
    if with_isa is not None:
        snapshot["confirmed_structure_facts"] = {
            "confirmed": True,
            "course": {"code": code, "title": name, "theory_hours": 3, "credits": 3},
            "assessment": {"isa": with_isa, "mse": 30, "ese": 50, "total": 100},
        }
    course = Course(
        user_id=owner.id,
        course_name=name,
        course_code=code,
        semester="VII",
        program="B.Tech",
        department="Information Technology",
        academic_year="2026-27",
        teaching_hours=45,
        credits=3,
        context_snapshot=snapshot,
    )
    db.add(course)
    db.commit()
    db.refresh(course)

    if with_ds:
        ds = DetailedSyllabus(
            course_id=course.id,
            user_id=owner.id,
            version=1,
            status="Approved",
            course_code=code,
            title=name,
            content={
                "modules": [
                    {"module_number": 1, "title": "Core Architecture", "hours": 15},
                    {"module_number": 2, "title": "Consensus & Fault Tolerance", "hours": 15},
                    {"module_number": 3, "title": "Replication & Consistency", "hours": 15},
                ],
                "course_outcomes": [
                    {"code": "CO1", "description": "Explain distributed architectures"},
                    {"code": "CO2", "description": "Analyze consensus protocols"},
                ],
                "learning_outcomes": [
                    {"code": "LO1", "description": "Classify clocks"},
                    {"code": "LO2", "description": "Compare Raft and Paxos"},
                    {"code": "LO3", "description": "Evaluate consistency models"},
                ],
                "textbooks": ["Tanenbaum & Van Steen, Distributed Systems"],
                "reference_books": ["Kleppmann, Designing Data-Intensive Applications"],
                "online_references": [{"title": "MIT 6.824", "url": "https://pdos.csail.mit.edu/6.824/"}],
            },
        )
        db.add(ds)
        db.commit()
    return course


def test_allocator_synthetic_dav_like_160_students_balanced_and_unique():
    """Verify balanced counts, zero duplicate tuples, neighbor distance, and deterministic replay."""
    dims = [
        {
            "name": "Topic Focus",
            "values": [
                {"value": f"Topic {i}", "tier": 1.0 + (i % 2) * 0.5}
                for i in range(1, 5)
            ],
        },
        {
            "name": "Application Domain",
            "values": [
                {"value": f"Domain {i}", "tier": 1.0 + (i % 3) * 0.25}
                for i in range(1, 21)
            ],
        },
        {
            "name": "Synthesis Link",
            "values": [
                {"value": f"Link {i}", "tier": 1.5}
                for i in range(1, 7)
            ],
        },
        {
            "name": "Design Constraint",
            "values": [
                {"value": f"Constraint {i}", "tier": 1.0 + (i % 2) * 0.5}
                for i in range(1, 18)
            ],
        },
    ]

    res1 = allocate_student_tuples(dims, total_students=160, seed=1337)
    res2 = allocate_student_tuples(dims, total_students=160, seed=1337)

    assert len(res1.slots) == 160
    assert res1.capacity == 4 * 20 * 6 * 17
    assert [s.tuple_key for s in res1.slots] == [s.tuple_key for s in res2.slots]

    # Strict uniqueness: zero duplicate tuples
    unique_keys = {s.tuple_key for s in res1.slots}
    assert len(unique_keys) == 160

    # Strict floor/ceil balance across every dimension
    for d in dims:
        dname = d["name"]
        k = len(d["values"])
        counts = list(res1.per_dimension_counts[dname].values())
        assert sum(counts) == 160
        assert min(counts) == 160 // k
        assert max(counts) == (160 // k + (1 if 160 % k else 0))

    print(
        f"\n[Allocator 160-cohort telemetry] capacity={res1.capacity} unique={len(unique_keys)}/160 "
        f"avg_neighbor_diff={res1.avg_neighbor_diff}/4 min_neighbor_diff={res1.min_neighbor_diff}"
    )
    assert res1.avg_neighbor_diff >= 3.0

    # Single-student regeneration keeps uniqueness and matches equivalent tier cleanly
    existing = [s.values for s in res1.slots]
    regen = regenerate_student_tuple(
        existing,
        dims,
        target_index=10,
        seed=99,
        target_tier=res1.slots[10].difficulty_tier,
    )
    assert regen.tuple_key not in unique_keys
    assert abs(regen.difficulty_tier - res1.slots[10].difficulty_tier) <= 0.5


def test_allocator_tiny_dimensions_capacity_exceeded():
    """Verify clear structured CapacityExceededError naming smallest dimensions."""
    tiny_dims = [
        {"name": "Theme", "values": ["Alpha", "Beta"]},
        {"name": "Context", "values": ["C1", "C2", "C3"]},
    ]
    with pytest.raises(CapacityExceededError) as exc_info:
        allocate_student_tuples(tiny_dims, total_students=10, seed=7)

    err = exc_info.value
    assert err.capacity == 6
    assert err.requested == 10
    assert err.smallest_dimensions[0] == {"name": "Theme", "count": 2}
    assert err.smallest_dimensions[1] == {"name": "Context", "count": 3}
    assert "Theme (2)" in str(err)


def test_assignment_identifier_generation_1_160_and_220_and_versions():
    db = SessionLocal()
    try:
        fac = _create_user(db, email=f"fac_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof. Asha Rao", roles=["faculty"])
        course = _create_course(db, fac, with_isa=20, with_ds=True)
        headers = _auth_header(fac)

        info_resp = client.get(f"/api/assignments/courses/{course.id}/info", headers=headers)
        assert info_resp.status_code == 200, info_resp.text
        info_data = info_resp.json()
        assert info_data["modules_count"] == 3
        assert info_data["cos_count"] == 2
        assert info_data["los_count"] == 3
        assert info_data["verified_resources_count"] == 3
        assert info_data["default_total_marks"] == 20
        assert info_data["marks_suggested"] is False
        assert info_data["marks_source"] == "programme_structure_isa"

        # 1. Single student
        resp_one = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={"course_id": str(course.id), "divisions": [{"division_name": "Division 1", "student_count": 1}]},
        )
        assert resp_one.status_code == 201, resp_one.text
        data_one = resp_one.json()
        assert data_one["total_students"] == 1
        assert [i["student_identifier"] for i in data_one["items"]] == ["Division 1 \u2013 Student 1"]
        assert data_one["total_marks"] == 20
        assert data_one["marks_suggested"] is False
        assert data_one["marks_source"] == "programme_structure_isa"

        # 2. Three divisions (60 + 55 + 45 = 160)
        resp_160 = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "divisions": [
                    {"division_name": "Division A", "student_count": 60},
                    {"division_name": "Division B", "student_count": 55},
                    {"division_name": "Division C", "student_count": 45},
                ],
            },
        )
        assert resp_160.status_code == 201, resp_160.text
        data_160 = resp_160.json()
        assert data_160["total_students"] == 160
        idents_160 = [i["student_identifier"] for i in data_160["items"]]
        assert len(idents_160) == 160
        assert len(set(idents_160)) == 160
        assert idents_160[0] == "Division A \u2013 Student 1"
        assert idents_160[59] == "Division A \u2013 Student 60"
        assert idents_160[60] == "Division B \u2013 Student 1"
        assert idents_160[114] == "Division B \u2013 Student 55"
        assert idents_160[115] == "Division C \u2013 Student 1"
        assert idents_160[159] == "Division C \u2013 Student 45"

        # Verify immutable v1 history rows persisted for all 160 slots
        batch_uuid = uuid.UUID(data_160["id"])
        ver_count = (
            db.query(AssignmentItemVersion)
            .join(AssignmentItem, AssignmentItem.id == AssignmentItemVersion.item_id)
            .filter(AssignmentItem.batch_id == batch_uuid)
            .count()
        )
        assert ver_count == 160

        # 3. 200+ students (110 + 110 = 220)
        resp_220 = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "divisions": [
                    {"division_name": "Div 1", "student_count": 110},
                    {"division_name": "Div 2", "student_count": 110},
                ],
            },
        )
        assert resp_220.status_code == 201, resp_220.text
        data_220 = resp_220.json()
        assert data_220["total_students"] == 220
        assert len({i["student_identifier"] for i in data_220["items"]}) == 220
    finally:
        db.close()


def test_assignment_validation_errors_and_cap_1000():
    db = SessionLocal()
    try:
        fac = _create_user(db, email=f"val_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Prof. Val", roles=["faculty"])
        course = _create_course(db, fac, with_isa=None, with_ds=False)
        headers = _auth_header(fac)

        # Missing DS / confirmed ISA yields honest notes and zero 'Faculty to enter'
        info_resp = client.get(f"/api/assignments/courses/{course.id}/info", headers=headers)
        assert info_resp.status_code == 200
        info = info_resp.json()
        assert info["marks_suggested"] is True
        assert info["marks_source"] == "suggested"
        assert len(info["missing_notes"]) >= 2
        assert "faculty to enter" not in info_resp.text.lower()

        bad_payloads = [
            {"course_id": str(course.id), "divisions": []},
            {"course_id": str(course.id), "divisions": [{"division_name": "Div 1", "student_count": 0}]},
            {"course_id": str(course.id), "divisions": [{"division_name": "Div 1", "student_count": -5}]},
            {
                "course_id": str(course.id),
                "divisions": [
                    {"division_name": "Division 1", "student_count": 10},
                    {"division_name": "division 1", "student_count": 10},
                ],
            },
            {
                "course_id": str(course.id),
                "divisions": [
                    {"division_name": "Division 1", "student_count": 600},
                    {"division_name": "Division 2", "student_count": 401},
                ],
            },
        ]
        for payload in bad_payloads:
            r = client.post("/api/assignments/batches", headers=headers, json=payload)
            assert r.status_code == 422, f"Expected 422 for {payload}, got {r.status_code}: {r.text}"

        # Boundary: exact cap MAX_BATCH_STUDENTS (1000) succeeds
        r_ok = client.post(
            "/api/assignments/batches",
            headers=headers,
            json={
                "course_id": str(course.id),
                "divisions": [
                    {"division_name": "Div 1", "student_count": 500},
                    {"division_name": "Div 2", "student_count": MAX_BATCH_STUDENTS - 500},
                ],
            },
        )
        assert r_ok.status_code == 201
        assert r_ok.json()["total_students"] == MAX_BATCH_STUDENTS
    finally:
        db.close()


def test_assignment_rbac_and_phase2_stubs():
    db = SessionLocal()
    try:
        fac1 = _create_user(db, email=f"f1_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Fac One", roles=["faculty"])
        fac2 = _create_user(db, email=f"f2_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Fac Two", roles=["faculty"])
        mentor = _create_user(db, email=f"m_{uuid.uuid4().hex[:6]}@vit.edu", full_name="Mentor Only", roles=["cluster_mentor"])

        course = _create_course(db, fac1)
        h1, h2, hm = _auth_header(fac1), _auth_header(fac2), _auth_header(mentor)

        # Create batch as fac1
        created = client.post(
            "/api/assignments/batches",
            headers=h1,
            json={"course_id": str(course.id), "divisions": [{"division_name": "A", "student_count": 5}]},
        )
        assert created.status_code == 201
        batch_id = created.json()["id"]
        item_id = created.json()["items"][0]["id"]

        # Unauthenticated -> 401
        assert client.get("/api/assignments/batches").status_code == 401
        assert client.get(f"/api/assignments/courses/{course.id}/info").status_code == 401
        assert client.post("/api/assignments/batches", json={"course_id": str(course.id), "divisions": []}).status_code == 401

        # Mentor-only -> 403
        assert client.get("/api/assignments/batches", headers=hm).status_code == 403
        assert client.get(f"/api/assignments/courses/{course.id}/info", headers=hm).status_code == 403
        assert client.post(
            "/api/assignments/batches",
            headers=hm,
            json={"course_id": str(course.id), "divisions": [{"division_name": "A", "student_count": 5}]},
        ).status_code == 403
        assert client.get(f"/api/assignments/batches/{batch_id}", headers=hm).status_code == 403

        # Other faculty -> 403 on owned resources, empty list on /batches
        assert client.get(f"/api/assignments/courses/{course.id}/info", headers=h2).status_code == 403
        assert client.get(f"/api/assignments/batches/{batch_id}", headers=h2).status_code == 403
        assert client.delete(f"/api/assignments/batches/{batch_id}", headers=h2).status_code == 403
        assert client.get("/api/assignments/batches", headers=h2).json() == []

        # Allocate before Design -> 400 (Phase 2 active route)
        assert client.post(f"/api/assignments/batches/{batch_id}/allocate", headers=h1).status_code == 400
        # Generate content before Allocation (without include_design_and_allocate) -> 400 (Phase 3 active route)
        assert client.post(f"/api/assignments/batches/{batch_id}/generate", headers=h1).status_code == 400
        # Phase 4 active export endpoints -> 409/404 when batch has no generated content yet
        assert client.get(f"/api/assignments/batches/{batch_id}/download-zip", headers=h1).status_code == 409
        assert client.get(f"/api/assignments/batches/{batch_id}/download-excel", headers=h1).status_code == 409
        assert client.get(f"/api/assignments/items/{item_id}/pdf", headers=h1).status_code in (404, 409)
    finally:
        db.close()
