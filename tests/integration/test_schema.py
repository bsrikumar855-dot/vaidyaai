from __future__ import annotations

from typing import TYPE_CHECKING, Any

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.db.models import Base
from scripts.db_bootstrap import Settings
from tests.integration.alembic_helpers import downgrade, migrator_engine, upgrade
from tests.integration.conftest import make_database
from tests.unit.test_db_models import TABLES

if TYPE_CHECKING:
    from collections.abc import Sequence

pytestmark = pytest.mark.integration


def connect(settings: Settings) -> psycopg.Connection:
    return psycopg.connect(settings.conninfo(settings.db_name), autocommit=True)


def table_names(settings: Settings) -> set[str]:
    with connect(settings) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        ).fetchall()
    return {r[0] for r in rows}


def test_upgrade_creates_every_table(schema_db: Settings) -> None:
    assert table_names(schema_db) == TABLES | {"alembic_version"}


def test_upgrade_downgrade_upgrade_works(
    server_settings: Settings, schema_admin: psycopg.Connection
) -> None:
    settings = make_database(server_settings, "vaidyaai_b_roundtrip")
    upgrade(settings, "head")
    assert table_names(settings) == TABLES | {"alembic_version"}
    downgrade(settings, "base")
    assert table_names(settings) == {"alembic_version"}
    upgrade(settings, "head")
    assert table_names(settings) == TABLES | {"alembic_version"}


def test_orm_metadata_matches_the_migrated_schema(schema_db: Settings) -> None:
    engine = migrator_engine(schema_db)
    with engine.connect() as conn:
        context = MigrationContext.configure(
            conn, opts={"compare_type": True, "compare_server_default": True}
        )
        diff = compare_metadata(context, Base.metadata)
    engine.dispose()
    assert diff == []


CATALOG_QUERIES = {
    "columns": """
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
               pg_get_expr(d.adbin, d.adrelid)
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE n.nspname = 'public' AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
          AND c.relname <> 'alembic_version'
        ORDER BY 1, 2""",
    "constraints": """
        SELECT c.relname, k.conname, k.contype::text, pg_get_constraintdef(k.oid)
        FROM pg_constraint k
        JOIN pg_class c ON c.oid = k.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname <> 'alembic_version'
        ORDER BY 1, 2""",
    "indexes": """
        SELECT tablename, indexname, indexdef FROM pg_indexes
        WHERE schemaname = 'public' AND tablename <> 'alembic_version' ORDER BY 1, 2""",
}


def catalog(settings: Settings) -> dict[str, Sequence[tuple[Any, ...]]]:
    with connect(settings) as conn:
        return {name: conn.execute(q).fetchall() for name, q in CATALOG_QUERIES.items()}


def test_migration_and_models_produce_the_same_catalog(
    server_settings: Settings, schema_db: Settings, schema_admin: psycopg.Connection
) -> None:
    """Columns, defaults, every CHECK, key and index match between Alembic and the models."""
    models_db = make_database(server_settings, "vaidyaai_b_models")
    engine = migrator_engine(models_db)
    Base.metadata.create_all(engine)
    engine.dispose()
    migrated, from_models = catalog(schema_db), catalog(models_db)
    for part in CATALOG_QUERIES:
        assert migrated[part] == from_models[part], part


def test_every_table_has_a_clinic_id_except_clinics_which_has_id(schema_db: Settings) -> None:
    with connect(schema_db) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public'"
            " AND column_name = 'clinic_id' AND is_nullable = 'NO'"
        ).fetchall()
    assert {r[0] for r in rows} == TABLES - {"clinics"}


def test_foreign_keys_between_tenant_tables_are_composite_on_clinic_id(schema_db: Settings) -> None:
    query = """
        SELECT k.conname, c.relname, p.relname,
               (SELECT a.attname FROM pg_attribute a
                 WHERE a.attrelid = k.conrelid AND a.attnum = k.conkey[1]),
               (SELECT a.attname FROM pg_attribute a
                 WHERE a.attrelid = k.confrelid AND a.attnum = k.confkey[1]),
               cardinality(k.conkey),
               EXISTS (SELECT 1 FROM pg_constraint u
                        WHERE u.conrelid = k.confrelid AND u.contype IN ('u', 'p')
                          AND u.conkey = k.confkey)
        FROM pg_constraint k
        JOIN pg_class c ON c.oid = k.conrelid
        JOIN pg_class p ON p.oid = k.confrelid
        WHERE k.contype = 'f' AND c.relnamespace = 'public'::regnamespace AND p.relname <> 'clinics'
    """
    with connect(schema_db) as conn:
        rows = conn.execute(query).fetchall()
    assert rows, "expected composite foreign keys"
    for name, _child, _parent, child_first, parent_first, width, parent_unique in rows:
        assert (child_first, parent_first, width) == ("clinic_id", "clinic_id", 2), name
        assert parent_unique, f"{name}: parent has no matching unique key"
