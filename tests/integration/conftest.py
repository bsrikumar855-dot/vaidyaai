from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import sql

from scripts.db_bootstrap import Settings, SettingsError, bootstrap, load_settings
from tests.integration.alembic_helpers import upgrade
from tests.integration.tenant_factories import populate

if TYPE_CHECKING:
    from collections.abc import Iterator

REQUIRED = ("DB_MIGRATOR_PASSWORD", "DB_APP_PASSWORD")


@pytest.fixture(scope="session")
def server_settings() -> Settings:
    """Connection settings for the Postgres server, from the environment.

    Missing variables fail the run: a skipped integration test would look like a pass.
    """
    try:
        return load_settings(os.environ)
    except SettingsError as error:
        pytest.fail(
            f"integration tests need a Postgres server and a configured environment "
            f"(see .env.example, make db-up, make db-bootstrap): {error}",
            pytrace=False,
        )


def connect_as(settings: Settings, role: str, password: str, dbname: str) -> psycopg.Connection:
    return psycopg.connect(
        host=settings.host, port=settings.port, user=role, password=password, dbname=dbname
    )


@pytest.fixture
def superuser(server_settings: Settings) -> Iterator[psycopg.Connection]:
    with psycopg.connect(server_settings.conninfo("postgres"), autocommit=True) as conn:
        yield conn


# ---------------------------------------------------------------- schema databases (group b)

SCHEMA_ROLES = {"migrator_role": "vaidyaai_b_migrator", "app_role": "vaidyaai_b_app"}
SCHEMA_DATABASES = (
    "vaidyaai_b_main",
    "vaidyaai_b_roundtrip",
    "vaidyaai_b_models",
    "vaidyaai_b_downgrade",
    "vaidyaai_b_norole",
    "vaidyaai_b_oddrole",
    "vaidyaai_b_cli",
    "vaidyaai_b_defaults",
)
# A role name that breaks naive SQL: quotes, a semicolon, a space and upper case.
ODD_ROLE = 'Odd "Role"; x'


def _drop_everything(admin: psycopg.Connection) -> None:
    for database in SCHEMA_DATABASES:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database))
        )
    for role in (*SCHEMA_ROLES.values(), ODD_ROLE):
        admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))


@pytest.fixture(scope="session")
def schema_admin(server_settings: Settings) -> Iterator[psycopg.Connection]:
    """Superuser connection that owns creation and cleanup of the group (b) databases."""
    with psycopg.connect(server_settings.conninfo("postgres"), autocommit=True) as admin:
        _drop_everything(admin)
        yield admin
        _drop_everything(admin)


def make_database(server_settings: Settings, database: str) -> Settings:
    """Create ``database`` owned by the group (b) migration role (roles are created if needed)."""
    settings = replace(server_settings, db_name=database, **SCHEMA_ROLES)

    def connect(dbname: str) -> psycopg.Connection:
        return psycopg.connect(settings.conninfo(dbname), autocommit=True)

    bootstrap(settings, connect)
    return settings


@pytest.fixture(scope="session")
def schema_db(server_settings: Settings, schema_admin: psycopg.Connection) -> Settings:
    """A database migrated to head by Alembic, shared by the read-only schema tests."""
    settings = make_database(server_settings, "vaidyaai_b_main")
    upgrade(settings, "head")
    return settings


# ---------------------------------------------------------------- tenant isolation (group c)


def connect_app(settings: Settings) -> psycopg.Connection:
    """A connection as the application role (no ownership, no BYPASSRLS)."""
    return connect_as(settings, settings.app_role, settings.app_password, settings.db_name)


def connect_migrator(settings: Settings) -> psycopg.Connection:
    """A connection as the migration role, which owns every table (FORCE applies to it)."""
    return connect_as(
        settings, settings.migrator_role, settings.migrator_password, settings.db_name
    )


@dataclass(frozen=True)
class TwoTenants:
    """Two clinics with one row in every table each."""

    settings: Settings
    clinic_a: UUID
    clinic_b: UUID
    made_a: dict[str, UUID]
    made_b: dict[str, UUID]


@pytest.fixture(scope="session")
def two_tenants(schema_db: Settings) -> TwoTenants:
    clinic_a, clinic_b = uuid4(), uuid4()
    with connect_migrator(schema_db) as admin:
        made_a = populate(admin, clinic_a)
        made_b = populate(admin, clinic_b)
    return TwoTenants(schema_db, clinic_a, clinic_b, made_a, made_b)
