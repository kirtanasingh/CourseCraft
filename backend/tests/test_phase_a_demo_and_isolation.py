"""
Phase A Tests:
- Hard guard aborts when test DB/schema does not contain 'test'
- Demo seed (`seed_demo_data` / `remove_demo_data`) idempotency & clean removal
- Department-filtered & alphabetically sorted `/api/reviews/clusters`
"""
from __future__ import annotations

import uuid
from fastapi.testclient import TestClient
import pytest

from main import app
from app.core.database import SessionLocal, assert_test_database_guard
from app.core.security import create_access_token
from app.models.course import Course
from app.models.review import Cluster
from app.models.user import User
from app.services.demo_seed import remove_demo_data, seed_demo_data
from app.services.review_workflow_service import create_cluster_and_assign_member, normalize_department

client = TestClient(app)


def test_test_database_guard_passes_in_isolated_schema_and_blocks_public():
    db_name, schema_name = assert_test_database_guard()
    assert "test" in schema_name.lower() or "test" in db_name.lower()

    class _FakeConn:
        def execute(self, _stmt):
            class _Res:
                def fetchone(self):
                    return ("postgres", "public")

            return _Res()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeEngine:
        def connect(self):
            return _FakeConn()

    with pytest.raises(RuntimeError, match="does not contain 'test'"):
        assert_test_database_guard(_FakeEngine())


def test_demo_seed_idempotent_and_removable():
    db = SessionLocal()
    try:
        res1 = seed_demo_data(db)
        assert res1["clusters"] == 8
        assert db.query(Cluster).filter(Cluster.is_demo.is_(True)).count() == 8
        assert db.query(User).filter(User.is_demo.is_(True)).count() == 3
        pcit = db.query(Course).filter(Course.course_code == "PCIT15T", Course.is_demo.is_(True)).first()
        assert pcit is not None
        assert pcit.course_name == "Machine Learning"

        # Running seed a second time is idempotent
        seed_demo_data(db)
        assert db.query(Cluster).filter(Cluster.is_demo.is_(True)).count() == 8
        assert db.query(User).filter(User.is_demo.is_(True)).count() == 3

        removed = remove_demo_data(db)
        assert removed["clusters"] == 8
        assert removed["users"] == 3
        assert db.query(Cluster).filter(Cluster.is_demo.is_(True)).count() == 0
        assert db.query(User).filter(User.is_demo.is_(True)).count() == 0
    finally:
        db.close()


def test_cluster_dropdown_filters_by_department_and_sorts_alphabetically():
    assert normalize_department("INFT") == "Information Technology"
    assert normalize_department("IT") == "Information Technology"

    db = SessionLocal()
    try:
        fac = User(
            id=uuid.uuid4(),
            email=f"itfac_{uuid.uuid4().hex[:6]}@vit.edu",
            hashed_password="x",
            full_name="Prof. Meera Iyer",
            department="INFT",
            roles=["faculty"],
            token_version=1,
        )
        cs_mentor = User(
            id=uuid.uuid4(),
            email=f"csmen_{uuid.uuid4().hex[:6]}@vit.edu",
            hashed_password="x",
            full_name="Dr. CS Mentor",
            department="Computer Engineering",
            roles=["cluster_mentor"],
            token_version=1,
        )
        db.add_all([fac, cs_mentor])
        db.flush()

        create_cluster_and_assign_member(db, cluster_name="Operating Systems", department="Information Technology")
        create_cluster_and_assign_member(db, cluster_name="Cyber Security", department="IT")
        create_cluster_and_assign_member(db, cluster_name="Compiler Design", department="Computer Engineering", user=cs_mentor, member_role="mentor")
        db.commit()

        tok = create_access_token({"sub": str(fac.id), "token_version": fac.token_version})
        r = client.get("/api/clusters", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200
        names = [c["name"] for c in r.json()]
        assert "Compiler Design" not in names
        assert names == ["Cyber Security", "Operating Systems"]
    finally:
        db.close()
