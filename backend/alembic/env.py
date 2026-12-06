from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool, text

from app.core.config import settings
from app.core.database import Base, _resolve_database_url, _validate_test_identifier
import app.models  # noqa: F401 - register all SQLAlchemy models

config = context.config
_db_url = _resolve_database_url()
config.set_main_option("sqlalchemy.url", _db_url.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _target_schema() -> str:
    if os.getenv("COURSECRAFT_TESTING") == "1":
        schema = os.getenv("TEST_SCHEMA", "coursecraft_test").strip()
        _validate_test_identifier(schema)
        return schema
    override = os.getenv("ALEMBIC_SCHEMA", "").strip()
    if override:
        _validate_test_identifier(override)
        return override
    return ""


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    schema = _target_schema()
    if schema and _db_url.startswith("postgresql") and not os.getenv("COURSECRAFT_TESTING") == "1":
        from pgvector.sqlalchemy import Vector
        from sqlalchemy.ext.compiler import compiles

        @compiles(Vector, "postgresql")
        def _compile_pgvector_alembic(element, compiler, **kw):
            return "public.vector" if element.dim is None else f"public.vector({int(element.dim)})"
    with connectable.connect() as connection:
        if schema and connection.dialect.name == "postgresql":
            connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
            connection.execute(text(f"SET search_path TO {schema}, extensions"))
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table_schema=schema or None,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
