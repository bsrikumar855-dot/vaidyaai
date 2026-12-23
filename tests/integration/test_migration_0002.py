"""How revision 0002 behaves as a migration: it needs the role name, quotes it, and reverses."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql

from alembic import command
from tests.integration.alembic_helpers import ROOT, config, downgrade, upgrade
from tests.integration.conftest import ODD_ROLE, make_database
from tests.integration.test_rls_catalog import EXPECTED_TABLE_PRIVILEGES

pytestmark = pytest.mark.integration


def test_the_migration_fails_loudly_when_the_application_role_is_not_named(
    server_settings: Any, schema_admin: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = make_database(server_settings, "vaidyaai_b_norole")
    upgrade(settings, "0001")
    monkeypatch.delenv("DB_APP_ROLE", raising=False)
    with pytest.raises(RuntimeError, match="DB_APP_ROLE"):
        command.upgrade(config(settings), "head")
    with psycopg.connect(settings.conninfo(settings.db_name)) as conn:
        enabled = conn.execute(
            "SELECT count(*) FROM pg_class WHERE relrowsecurity AND relnamespace ="
            " 'public'::regnamespace"
        ).fetchone()
    assert enabled == (0,)  # nothing was half applied


def test_an_empty_application_role_name_is_refused_too(
    server_settings: Any, schema_admin: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = make_database(server_settings, "vaidyaai_b_norole")
    monkeypatch.setenv("DB_APP_ROLE", "  ")
    with pytest.raises(RuntimeError, match="DB_APP_ROLE"):
        command.upgrade(config(settings), "head")


def test_the_role_name_is_quoted_as_an_identifier(
    server_settings: Any, schema_admin: psycopg.Connection
) -> None:
    schema_admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(ODD_ROLE)))
    settings = make_database(server_settings, "vaidyaai_b_oddrole")
    upgrade(settings, "head", app_role=ODD_ROLE)
    with psycopg.connect(settings.conninfo(settings.db_name)) as conn:
        row = conn.execute(
            "SELECT has_table_privilege(%s, 'patients', 'SELECT'),"
            " has_table_privilege(%s, 'patients', 'DELETE')",
            [ODD_ROLE, ODD_ROLE],
        ).fetchone()
    assert row == (True, False)


def test_downgrading_removes_the_policies_and_every_grant(
    server_settings: Any, schema_admin: psycopg.Connection
) -> None:
    settings = make_database(server_settings, "vaidyaai_b_downgrade")
    upgrade(settings, "head")
    downgrade(settings, "0001")
    with psycopg.connect(settings.conninfo(settings.db_name)) as conn:
        policies = conn.execute("SELECT count(*) FROM pg_policy").fetchone()
        protected = conn.execute(
            "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace"
            " AND (relrowsecurity OR relforcerowsecurity)"
        ).fetchone()
        granted = [
            table
            for table in EXPECTED_TABLE_PRIVILEGES
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")
            if (
                conn.execute(
                    "SELECT has_table_privilege(%s, %s, %s)",
                    [settings.app_role, table, privilege],
                ).fetchone()
                == (True,)
            )
        ]
        columns = conn.execute(
            "SELECT count(*) FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid"
            " WHERE c.relnamespace = 'public'::regnamespace AND a.attacl IS NOT NULL"
        ).fetchone()
    assert policies == (0,)
    assert protected == (0,)
    assert granted == []
    assert columns == (0,)


def test_the_alembic_command_runs_from_the_environment_alone(
    server_settings: Any, schema_admin: psycopg.Connection
) -> None:
    """What ``make migrate`` does: the `alembic` script, the .env variables, no test helpers."""
    settings = make_database(server_settings, "vaidyaai_b_cli")
    env = {
        "PATH": str(Path(sys.executable).parent),
        "POSTGRES_HOST": settings.host,
        "POSTGRES_PORT": str(settings.port),
        "DB_NAME": settings.db_name,
        "DB_MIGRATOR_ROLE": settings.migrator_role,
        "DB_MIGRATOR_PASSWORD": settings.migrator_password,
        "DB_APP_ROLE": settings.app_role,
        "DB_APP_PASSWORD": settings.app_password,
    }
    result = subprocess.run(  # noqa: S603 - fixed arguments
        [str(Path(sys.executable).parent / "alembic"), "upgrade", "head"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    with psycopg.connect(settings.conninfo(settings.db_name)) as conn:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    assert row == ("0002",)


def test_default_privileges_cannot_leave_extra_access_behind(
    server_settings: Any, schema_admin: psycopg.Connection
) -> None:
    """If default privileges hand every new table to PUBLIC and the application role, 0002 takes
    the access away again before it grants what is wanted."""
    settings = make_database(server_settings, "vaidyaai_b_defaults")
    with psycopg.connect(settings.conninfo(settings.db_name), autocommit=True) as admin:
        admin.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public"
                " GRANT ALL ON TABLES TO PUBLIC, {}"
            ).format(sql.Identifier(settings.migrator_role), sql.Identifier(settings.app_role))
        )
    upgrade(settings, "head")
    with psycopg.connect(settings.conninfo(settings.db_name)) as conn:
        for table, expected in EXPECTED_TABLE_PRIVILEGES.items():
            granted = {
                privilege
                for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "TRIGGER")
                if conn.execute(
                    "SELECT has_table_privilege(%s, %s, %s)",
                    [settings.app_role, table, privilege],
                ).fetchone()
                == (True,)
            }
            assert granted == expected, table
        public = conn.execute(
            "SELECT count(*) FROM pg_class c, LATERAL aclexplode(c.relacl) a"
            " WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'"
            " AND a.grantee = 0"
        ).fetchone()
    assert public == (0,)
