from __future__ import annotations

import uuid
from fastapi.testclient import TestClient

from main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token, hash_password
from app.models.aap_section import AAPSection
from app.models.assignment import AssignmentBatch, AssignmentDivision, AssignmentItem
from app.models.course import Course
from app.models.question_paper import QuestionPaper
from app.models.review import ReviewComment, ReviewSubmission
from app.models.user import User
from app.services.demo_seed import seed_demo_data


client = TestClient(app)


def _headers(u: User) -> dict[str, str]:
    tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
    return {"Authorization": f"Bearer {tok}"}


def test_analytics_workspace_empty_user():
    db = SessionLocal()
    try:
        empty_user = User(
            id=uuid.uuid4(),
            email=f"empty_{uuid.uuid4().hex[:8]}@vit.edu",
            hashed_password=hash_password("Pass123!"),
            full_name="Empty Analytics User",
            token_version=1,
        )
        db.add(empty_user)
        db.commit()

        r = client.get("/api/analytics/workspace", headers=_headers(empty_user))
        assert r.status_code == 200
        data = r.json()
        assert data["empty"] is True
        assert data["courses"] == []
        assert data["selected_course"] is None
    finally:
        db.close()


def test_analytics_workspace_data_equality_and_cache():
    db = SessionLocal()
    try:
        owner = User(
            id=uuid.uuid4(),
            email=f"owner_{uuid.uuid4().hex[:8]}@vit.edu",
            hashed_password=hash_password("Pass123!"),
            full_name="Analytics Owner",
            token_version=1,
        )
        other = User(
            id=uuid.uuid4(),
            email=f"other_{uuid.uuid4().hex[:8]}@vit.edu",
            hashed_password=hash_password("Pass123!"),
            full_name="Other Faculty",
            token_version=1,
        )
        db.add_all([owner, other])
        db.commit()

        derived_mappings = {
            "total_los": 12,
            "co_keys": ["CO1", "CO2", "CO3"],
            "co_po": {
                "CO1": {"PO1": "3/12", "PO2": "1/12"},
                "CO2": {"PO2": "2/12", "PO3": "2/12"},
                "CO3": {"PO1": "1/12", "PO5": "3/12"},
            },
            "co_pso": {
                "CO1": {"PSO1": "4/12"},
                "CO2": {"PSO2": "4/12"},
                "CO3": {"PSO1": "2/12", "PSO2": "2/12"},
            },
            "co_modules": {"CO1": [1], "CO2": [2], "CO3": [3]},
            "LOs": [
                {"lo_id": "LO 1.1", "statement": "Explain core syntax.", "co_tags": ["CO1"], "pi_tags": ["1.1.1"], "primary_pi": "1.1.1", "pso": "PSO1"},
                {"lo_id": "LO 2.1", "statement": "Apply normalization.", "co_tags": ["CO2"], "pi_tags": ["2.1.2"], "primary_pi": "2.1.2", "pso": "PSO2"},
            ],
        }

        structure_facts = {
            "course": {"credits": 4, "theory_hours": 3, "practical_hours": 2, "tutorial_hours": 0, "vertical": "AI & Data"},
            "assessment": {
                "theory": {"isa": 20, "mse": 30, "ese": 50, "total": 100},
                "practical": {"isa": 25, "mse": 0, "ese": 25, "total": 50},
            },
        }

        canonical_modules = [
            {"module_no": 1, "title": "Foundations", "hours": 10, "topics": ["Overview", "Tokens"]},
            {"module_no": 2, "title": "Language Models", "hours": 14, "topics": ["N-grams", "Smoothing"]},
            {"module_no": 3, "title": "Embeddings", "hours": 16, "topics": ["Word2Vec", "Transformers"]},
        ]

        c1 = Course(
            id=uuid.uuid4(),
            user_id=owner.id,
            course_name="Natural Language Processing",
            course_code="PEIT41T",
            semester="VII",
            program="B.Tech IT",
            department="Information Technology",
            credits=4,
            teaching_hours=40,
            context_snapshot={
                "derived_mappings": derived_mappings,
                "confirmed_structure_facts": structure_facts,
                "canonical_modules": canonical_modules,
            },
        )
        c2 = Course(
            id=uuid.uuid4(),
            user_id=owner.id,
            course_name="Data Mining",
            course_code="PCIT15T",
            semester="V",
            program="B.Tech IT",
            department="Information Technology",
            credits=3,
            teaching_hours=36,
            context_snapshot={"canonical_modules": canonical_modules[:2]},
        )
        db.add_all([c1, c2])
        db.commit()

        # Course Outcomes & Section 4 Resources & Audit Bloom table
        db.add_all([
            AAPSection(
                id=uuid.uuid4(),
                course_id=c1.id,
                document_type="aap",
                section_key="course_outcomes",
                status="approved",
                approved=True,
                content=[
                    {"co_id": "CO1", "statement": "Explain foundations", "blooms_level": "Understand"},
                    {"co_id": "CO2", "statement": "Apply language models", "blooms_level": "Apply"},
                    {"co_id": "CO3", "statement": "Analyze transformer representations", "blooms_level": "Analyze"},
                ],
            ),
            AAPSection(
                id=uuid.uuid4(),
                course_id=c1.id,
                document_type="aap",
                section_key="section_4_resources",
                status="approved",
                approved=True,
                content={
                    "textbooks": [
                        {"title": "Speech and Language Processing", "url": "https://web.stanford.edu/~jurafsky/slp3/", "verified": True},
                        {"title": "Broken Book", "url": "", "verified": False},
                    ],
                    "web_links": [
                        {"title": "NPTEL NLP", "url": "https://nptel.ac.in/courses/106105158", "verified": True},
                    ],
                },
            ),
            AAPSection(
                id=uuid.uuid4(),
                course_id=c1.id,
                document_type="audit",
                section_key="part_a2_blooms_table",
                status="approved",
                approved=True,
                content=[
                    {"level": "Remember", "actual_marks": 4, "target_pct": 10},
                    {"level": "Understand", "actual_marks": 16, "target_pct": 25},
                    {"level": "Apply", "actual_marks": 30, "target_pct": 40},
                    {"level": "Analyze", "actual_marks": 10, "target_pct": 15},
                    {"level": "Evaluate", "actual_marks": 0, "target_pct": 5},
                    {"level": "Create", "actual_marks": 0, "target_pct": 5},
                ],
            ),
        ])

        qp = QuestionPaper(
            id=uuid.uuid4(),
            course_id=c1.id,
            title="MSE Question Paper",
            total_marks=30,
            questions=[
                {"q_no": 1, "text": "Define tokenization.", "marks": 4, "blooms_level": "Remember", "co_mapped": "CO1", "module": 1},
                {"q_no": 2, "text": "Explain Kneser-Ney smoothing.", "marks": 10, "blooms_level": "Understand", "co_mapped": "CO2", "module": 2},
                {"q_no": 3, "text": "Apply BPE subword merge.", "marks": 16, "blooms_level": "Apply", "co_mapped": "CO2", "module": 2},
            ],
        )
        db.add(qp)

        batch = AssignmentBatch(
            id=uuid.uuid4(),
            course_id=c1.id,
            user_id=owner.id,
            title="Module 2 NLP Cohort Batch",
            assignment_type="Written assignment",
            status="ready",
            total_students=4,
            total_marks=20,
            allocator_seed=42,
            co_target="CO2",
            validation_report={
                "overall_ready": True,
                "summary": {"avg_neighbor_diff": 3.0, "min_neighbor_diff": 2, "passed_hard": 4, "failed_hard": 0},
                "checks": [{"name": "uniqueness", "severity": "hard", "status": "pass", "message": "All 4 tuples distinct"}],
            },
        )
        db.add(batch)
        db.flush()

        div1 = AssignmentDivision(id=uuid.uuid4(), batch_id=batch.id, division_name="Division 1", division_index=1, student_count=4)
        db.add(div1)
        db.flush()

        for idx, dom in enumerate(("Healthcare", "Finance", "Legal", "Education"), start=1):
            db.add(
                AssignmentItem(
                    id=uuid.uuid4(),
                    batch_id=batch.id,
                    division_id=div1.id,
                    global_index=idx,
                    division_student_index=idx,
                    student_identifier=f"Div1-S0{idx}",
                    difficulty_tier=2 + (idx % 2),
                    tuple_json={"Application Domain": dom},
                    content_json={"prompt": f"Analyze {dom} corpus tokens in detail " * 5},
                )
            )

        db.commit()

        # 1. Exact API payload & data-equality check
        r1 = client.get(f"/api/analytics/workspace?course_id={c1.id}", headers=_headers(owner))
        assert r1.status_code == 200
        payload = r1.json()
        assert payload["empty"] is False
        assert payload["selected_course"]["course_code"] == "PEIT41T"
        assert len(payload["courses"]) == 2

        # Exact CO-PO matrix equality
        copo = payload["co_po_matrix"]
        assert copo["total_los"] == 12
        po_lookup = {(c["co"], c["col"]): c["raw"] for c in copo["po_cells"]}
        assert po_lookup[("CO1", "PO1")] == "3/12"
        assert po_lookup[("CO2", "PO3")] == "2/12"
        assert po_lookup[("CO3", "PO5")] == "3/12"

        # Exact hours & assessment weightage equality
        hw = payload["hours_and_weightage"]
        assert hw["total_hours"] == 40
        assert hw["credits"] == 4.0
        assert len(hw["modules"]) == 3
        comp_map = {c["component"]: c for c in hw["assessment_components"]}
        assert comp_map["Theory"]["isa"] == 20
        assert comp_map["Theory"]["mse"] == 30
        assert comp_map["Theory"]["ese"] == 50

        # Exact Bloom's audit equality + gap detection
        bloom = payload["bloom_analytics"]
        tva = {r["level"]: r for r in bloom["target_vs_actual"]}
        assert tva["Apply"]["actual_marks"] == 30.0
        assert "Evaluate" in bloom["gaps"]
        assert "Create" in bloom["gaps"]

        # Exact Section 4 verified counts
        rq = payload["resource_quality"]
        assert rq["total_verified"] == 2
        assert rq["total_items"] == 3

        # Exact Assignment batch counts & dimensions
        batches = payload["assignment_analytics"]["batches"]
        assert len(batches) == 1
        assert batches[0]["total_students"] == 4
        assert batches[0]["overall_ready"] is True
        assert batches[0]["dimensions"][0]["name"] == "Application Domain"
        assert batches[0]["dimensions"][0]["unique_count"] == 4

        # 2. Content-hash cache hit on repeat call
        r2 = client.get(f"/api/analytics/workspace?course_id={c1.id}", headers=_headers(owner))
        assert r2.status_code == 200
        assert r2.json()["cached"] is True
        assert r2.json()["content_hash"] == payload["content_hash"]

        # 3. RBAC isolation: other faculty gets 403 on owner's course
        r_forbid = client.get(f"/api/analytics/workspace?course_id={c1.id}", headers=_headers(other))
        assert r_forbid.status_code == 403
    finally:
        db.close()


def test_analytics_workspace_mentor_rbac_and_seeded_portfolio():
    db = SessionLocal()
    try:
        seed_demo_data(db)
        faculty_only = db.query(User).filter(User.email == "meera.iyer@vit.edu").one()
        mentor_only = db.query(User).filter(User.email == "kavita.rao@vit.edu").one()

        # Faculty-only user denied mentor scope
        r_fac_mentor = client.get("/api/analytics/workspace?scope=mentor", headers=_headers(faculty_only))
        assert r_fac_mentor.status_code == 403

        # Mentor user allowed on mentor scope and sees submitted cluster course(s)
        r_mentor = client.get("/api/analytics/workspace?scope=mentor", headers=_headers(mentor_only))
        assert r_mentor.status_code == 200
        m_data = r_mentor.json()
        assert m_data["scope"] == "mentor"
        if not m_data["empty"]:
            assert len(m_data["courses"]) >= 1

        # Mentor cannot read unsubmitted faculty-owned non-cluster course in faculty scope without ownership
        unsub_course = (
            db.query(Course)
            .filter(Course.user_id == faculty_only.id)
            .filter(~Course.id.in_(db.query(ReviewSubmission.course_id)))
            .first()
        )
        if unsub_course is not None:
            r_m_deny = client.get(
                f"/api/analytics/workspace?scope=mentor&course_id={unsub_course.id}",
                headers=_headers(mentor_only),
            )
            assert r_m_deny.status_code == 403
    finally:
        db.close()
