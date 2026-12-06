import os
import re

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings

IS_TESTING = os.getenv("COURSECRAFT_TESTING") == "1"
TEST_SCHEMA = os.getenv("TEST_SCHEMA", "coursecraft_test").strip()
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "").strip()


def _resolve_database_url() -> str:
    if IS_TESTING and TEST_DATABASE_URL:
        return TEST_DATABASE_URL
    return settings.DATABASE_URL


def _validate_test_identifier(val: str) -> None:
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", val or ""):
        raise RuntimeError(f"Invalid TEST_SCHEMA identifier: {val!r}")


ACTIVE_DATABASE_URL = _resolve_database_url()
if ACTIVE_DATABASE_URL.startswith("sqlite"):
    engine = create_engine(ACTIVE_DATABASE_URL, pool_pre_ping=True)
else:
    engine = create_engine(
        ACTIVE_DATABASE_URL,
        pool_pre_ping=True,
        pool_size=4,
        max_overflow=4,
        pool_timeout=15,
        pool_recycle=300,
    )

if IS_TESTING:
    if not TEST_DATABASE_URL:
        _validate_test_identifier(TEST_SCHEMA)
        if "test" not in TEST_SCHEMA.lower() or TEST_SCHEMA.lower() == "public":
            raise RuntimeError(
                f"ABORTING: TEST_SCHEMA={TEST_SCHEMA!r} must contain 'test' and must never be 'public'."
            )

        @event.listens_for(engine, "connect")
        def _set_test_search_path_on_connect(dbapi_conn, _conn_record):
            cur = dbapi_conn.cursor()
            cur.execute(f"SET search_path TO {TEST_SCHEMA}, extensions")
            cur.close()

        @event.listens_for(engine, "checkout")
        def _set_test_search_path_on_checkout(dbapi_conn, _conn_record, _conn_proxy):
            cur = dbapi_conn.cursor()
            cur.execute(f"SET search_path TO {TEST_SCHEMA}, extensions")
            cur.close()

        from pgvector.sqlalchemy import Vector
        from sqlalchemy.ext.compiler import compiles

        @compiles(Vector, "postgresql")
        def _compile_pgvector_for_test_schema(element, compiler, **kw):
            if element.dim is None:
                return "public.vector"
            return f"public.vector({int(element.dim)})"


def assert_test_database_guard(target_engine: Engine = engine) -> tuple[str, str]:
    """
    Aborts unless the active PostgreSQL database name or active non-public schema contains 'test'.
    Prevents automated tests from ever reading or mutating the production/real database.
    """
    with target_engine.connect() as conn:
        row = conn.execute(text("SELECT current_database(), current_schema()")).fetchone()
    db_name = str(row[0] or "") if row else ""
    schema_name = str(row[1] or "") if row else ""
    if "test" not in db_name.lower() and (
        "test" not in schema_name.lower() or schema_name.lower() == "public"
    ):
        raise RuntimeError(
            f"ABORTING TESTS: active database ({db_name!r}, schema={schema_name!r}) does not contain 'test'."
        )
    return db_name, schema_name


SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()