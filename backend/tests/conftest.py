"""
Global pytest fixtures & test database isolation guard.

Guarantees that automated tests NEVER touch the real `public` PostgreSQL database.
Tests run in an isolated schema (`coursecraft_test`) or an explicit `TEST_DATABASE_URL`
whose database/schema name contains `"test"`, and every test's created rows are wiped
on teardown.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine, text
from sqlalchemy.ext.compiler import compiles

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["COURSECRAFT_TESTING"] = "1"
os.environ.setdefault("TEST_SCHEMA", "coursecraft_test")

# Ensure `VECTOR(dim)` resolves against `public.vector` while keeping `search_path`
# isolated strictly to `coursecraft_test, extensions` (never `public`).
@compiles(Vector, "postgresql")
def _compile_pgvector_for_test_schema(element, compiler, **kw):
    if element.dim is None:
        return "public.vector"
    return f"public.vector({int(element.dim)})"

# Import after setting COURSECRAFT_TESTING=1 so engine binds search_path to test schema.
from app.core.config import settings  # noqa: E402
from app.core.database import (  # noqa: E402
    ACTIVE_DATABASE_URL,
    Base,
    TEST_DATABASE_URL,
    TEST_SCHEMA,
    assert_test_database_guard,
    engine,
)
import app.models  # noqa: E402,F401  - ensure every model is registered


def _ensure_test_schema_ready() -> None:
    if not TEST_DATABASE_URL:
        if "test" not in TEST_SCHEMA.lower() or TEST_SCHEMA.lower() == "public":
            pytest.exit(
                f"ABORTING: TEST_SCHEMA={TEST_SCHEMA!r} does not contain 'test'.",
                returncode=1,
            )
        bootstrap = create_engine(settings.DATABASE_URL, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
        try:
            with bootstrap.connect() as conn:
                conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {TEST_SCHEMA}"))
        finally:
            bootstrap.dispose()

    try:
        assert_test_database_guard(engine)
    except Exception as exc:
        pytest.exit(f"ABORTING TEST SUITE: {exc}", returncode=1)


_ensure_test_schema_ready()


@pytest.fixture(scope="session", autouse=True)
def _bootstrap_test_tables():
    """Recreates the isolated test schema cleanly once per session."""
    assert_test_database_guard(engine)
    if not TEST_DATABASE_URL:
        with engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE"))
            conn.execute(text(f"CREATE SCHEMA {TEST_SCHEMA}"))
    else:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    _truncate_all_test_tables()


def _truncate_all_test_tables() -> None:
    assert_test_database_guard(engine)
    from sqlalchemy import inspect as sa_inspect

    reversed_tables = [t.name for t in reversed(Base.metadata.sorted_tables) if t.name != "alembic_version"]
    if not reversed_tables:
        return
    with engine.begin() as conn:
        existing = set(sa_inspect(conn).get_table_names())
        for tname in reversed_tables:
            if tname in existing:
                conn.execute(text(f'DELETE FROM "{tname}"'))


@pytest.fixture(scope="class", autouse=True)
def _cleanup_after_class(request):
    """Cleans up class-level setup (e.g. unittest.TestCase.setUpClass) after the class completes."""
    yield
    if request.cls is not None:
        _truncate_all_test_tables()


@pytest.fixture(autouse=True)
def _cleanup_after_each_test(request):
    """Cleans up anything created by standalone pytest functions so tests stay isolated."""
    yield
    if request.cls is None:
        _truncate_all_test_tables()
