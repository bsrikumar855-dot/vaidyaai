from __future__ import annotations

import os
import secrets
import subprocess
import sys
from dataclasses import replace
from typing import TYPE_CHECKING

import psycopg
import pytest
from psycopg import errors, sql

from scripts.db_bootstrap import Settings, bootstrap
from tests.integration.conftest import connect_as

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.integration

OUTSIDER = "vaidyaai_bt_outsider"


@pytest.fixture
def settings(server_settings: Settings, superuser: psycopg.Connection) -> Iterator[Settings]:
    """Own database and role names, so this test never touches the real development database."""
    isolated = replace(
        server_settings,
        db_name="vaidyaai_bt",
        migrator_role="vaidyaai_bt_migrator",
        app_role="vaidyaai_bt_app",
    )

    def clean() -> None:
        superuser.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(isolated.db_name)
            )
        )
        for role in (isolated.migrator_role, isolated.app_role, OUTSIDER):
            superuser.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))

    clean()
    yield isolated
    clean()


def run_bootstrap(settings: Settings) -> None:
    def connect(dbname: str) -> psycopg.Connection:
        return psycopg.connect(settings.conninfo(dbname), autocommit=True)

    bootstrap(settings, connect)


def test_roles_have_no_dangerous_attributes(
    settings: Settings, superuser: psycopg.Connection
) -> None:
    run_bootstrap(settings)
    rows = superuser.execute(
        "SELECT rolname, rolcanlogin, rolsuper, rolcreaterole, rolcreatedb, rolreplication,"
        " rolbypassrls FROM pg_roles WHERE rolname = ANY(%s) ORDER BY rolname",
        [[settings.migrator_role, settings.app_role]],
    ).fetchall()
    assert rows == [
        (settings.app_role, True, False, False, False, False, False),
        (settings.migrator_role, True, False, False, False, False, False),
    ]


def test_migration_role_owns_the_database_and_schema(
    settings: Settings, superuser: psycopg.Connection
) -> None:
    run_bootstrap(settings)
    owner = superuser.execute(
        "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = %s", [settings.db_name]
    ).fetchone()
    assert owner == (settings.migrator_role,)
    with psycopg.connect(settings.conninfo(settings.db_name)) as conn:
        schema_owner = conn.execute(
            "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'public'"
        ).fetchone()
        assert schema_owner == (settings.migrator_role,)
        # No entry starting with "=" means PUBLIC has no privileges on the schema.
        acl = conn.execute(
            "SELECT nspacl::text FROM pg_namespace WHERE nspname = 'public'"
        ).fetchone()
    assert acl is not None
    assert "{=" not in acl[0]
    assert ",=" not in acl[0]


def test_migration_role_can_create_tables_and_app_role_cannot(settings: Settings) -> None:
    run_bootstrap(settings)
    with connect_as(
        settings, settings.migrator_role, settings.migrator_password, settings.db_name
    ) as conn:
        conn.execute("CREATE TABLE probe (id int)")
        conn.rollback()
    with connect_as(settings, settings.app_role, settings.app_password, settings.db_name) as conn:
        assert conn.execute("SELECT current_user").fetchone() == (settings.app_role,)
        usage = conn.execute("SELECT has_schema_privilege(current_user, 'public', 'USAGE')")
        assert usage.fetchone() == (True,)
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("CREATE TABLE probe (id int)")
        conn.rollback()
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("CREATE ROLE sneaky")
        conn.rollback()


def test_other_roles_cannot_connect_to_the_database(
    settings: Settings, superuser: psycopg.Connection
) -> None:
    run_bootstrap(settings)
    password = secrets.token_hex(8)
    superuser.execute(
        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            sql.Identifier(OUTSIDER), sql.Literal(password)
        )
    )
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        psycopg.connect(
            host=settings.host,
            port=settings.port,
            user=OUTSIDER,
            dbname=settings.db_name,
            password=password,
        )


def test_running_twice_keeps_the_same_result(
    settings: Settings, superuser: psycopg.Connection
) -> None:
    run_bootstrap(settings)
    run_bootstrap(settings)
    count = superuser.execute(
        "SELECT count(*) FROM pg_roles"
        " WHERE rolname = ANY(%s) AND NOT rolbypassrls AND NOT rolsuper",
        [[settings.migrator_role, settings.app_role]],
    ).fetchone()
    assert count == (2,)


def test_command_line_entry_point(settings: Settings) -> None:
    env = {
        **os.environ,
        "DB_NAME": settings.db_name,
        "DB_MIGRATOR_ROLE": settings.migrator_role,
        "DB_APP_ROLE": settings.app_role,
    }
    result = subprocess.run(
        [sys.executable, "-m", "scripts.db_bootstrap"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "db-bootstrap: ok" in result.stdout
    assert settings.app_password not in result.stdout + result.stderr
    assert settings.migrator_password not in result.stdout + result.stderr
