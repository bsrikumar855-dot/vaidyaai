from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest
from psycopg import sql

from scripts.db_bootstrap import Settings, SettingsError, bootstrap, load_settings, main

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from scripts.db_bootstrap import Connection

ENV = {
    "DB_MIGRATOR_PASSWORD": "migrator-secret-value",
    "DB_APP_PASSWORD": "app-secret-value",
    "POSTGRES_SUPERUSER_PASSWORD": "admin-secret-value",
}


class FakeCursor:
    def __init__(self, row: tuple[object, ...] | None) -> None:
        self._row = row

    def fetchone(self) -> tuple[object, ...] | None:
        return self._row


class FakeConnection:
    """Records every statement; reports which roles and databases already exist."""

    def __init__(self, log: list[tuple[str, str, str]], roles: set[str], databases: set[str]):
        self.log = log
        self.roles = roles
        self.databases = databases
        self.name = ""

    def execute(
        self, query: sql.SQL | sql.Composed, params: Sequence[object] | None = None
    ) -> FakeCursor:
        text = query.as_string()
        self.log.append((self.name, text, "" if params is None else str(params[0])))
        if params is not None and "pg_roles" in text:
            return FakeCursor((1,) if params[0] in self.roles else None)
        if params is not None and "pg_database" in text:
            return FakeCursor((1,) if params[0] in self.databases else None)
        return FakeCursor(None)


def run(
    env: dict[str, str], *, roles: set[str] | None = None, databases: set[str] | None = None
) -> list[tuple[str, str, str]]:
    log: list[tuple[str, str, str]] = []
    conn = FakeConnection(log, roles or set(), databases or set())

    @contextmanager
    def connect(dbname: str) -> Iterator[Connection]:
        conn.name = dbname
        yield conn

    bootstrap(load_settings(env), connect)
    return log


def statements(log: list[tuple[str, str, str]]) -> list[str]:
    return [text for _, text, _ in log]


def test_fresh_server_creates_roles_database_and_locks_down_the_schema() -> None:
    log = run(ENV)
    text = statements(log)
    assert any(s.startswith('CREATE ROLE "vaidyaai_migrator"') for s in text)
    assert any(s.startswith('CREATE ROLE "vaidyaai_app"') for s in text)
    assert 'CREATE DATABASE "vaidyaai" OWNER "vaidyaai_migrator"' in text
    assert 'REVOKE ALL ON DATABASE "vaidyaai" FROM PUBLIC' in text
    assert 'GRANT CONNECT ON DATABASE "vaidyaai" TO "vaidyaai_app"' in text
    schema = [(db, s) for db, s, _ in log if "SCHEMA" in s]
    assert schema == [
        ("vaidyaai", 'ALTER SCHEMA public OWNER TO "vaidyaai_migrator"'),
        ("vaidyaai", "REVOKE ALL ON SCHEMA public FROM PUBLIC"),
        ("vaidyaai", 'GRANT USAGE ON SCHEMA public TO "vaidyaai_app"'),
    ]


def test_roles_can_never_be_superusers_or_bypass_row_security() -> None:
    role_statements = [s for s in statements(run(ENV)) if " ROLE " in s]
    assert len(role_statements) == 2
    for statement in role_statements:
        assert "NOSUPERUSER" in statement
        assert "NOBYPASSRLS" in statement
        assert "NOCREATEROLE" in statement
        assert "NOCREATEDB" in statement
        assert "NOREPLICATION" in statement
        assert statement.split(" ")[3] == "LOGIN"


def test_running_again_alters_existing_roles_and_keeps_the_database() -> None:
    log = run(ENV, roles={"vaidyaai_migrator", "vaidyaai_app"}, databases={"vaidyaai"})
    text = statements(log)
    assert any(s.startswith('ALTER ROLE "vaidyaai_migrator"') for s in text)
    assert any(s.startswith('ALTER ROLE "vaidyaai_app"') for s in text)
    assert not any(s.startswith("CREATE") for s in text)


def test_only_the_missing_role_is_created() -> None:
    text = statements(run(ENV, roles={"vaidyaai_app"}))
    assert any(s.startswith('CREATE ROLE "vaidyaai_migrator"') for s in text)
    assert any(s.startswith('ALTER ROLE "vaidyaai_app"') for s in text)


def test_passwords_appear_only_in_role_statements() -> None:
    for _, text, _ in run(ENV):
        has_password = "PASSWORD" in text
        assert has_password == (" ROLE " in text)
        assert "admin-secret-value" not in text


def test_a_password_with_quotes_is_escaped() -> None:
    env = {**ENV, "DB_APP_PASSWORD": "it's-a-pass'; DROP ROLE x; --"}
    app_statement = next(
        s for s in statements(run(env)) if s.startswith('CREATE ROLE "vaidyaai_app"')
    )
    assert "''" in app_statement
    assert "PASSWORD 'it''s-a-pass''; DROP ROLE x; --'" in app_statement


def test_defaults_and_overrides() -> None:
    settings = load_settings(ENV)
    assert (settings.host, settings.port, settings.superuser) == ("localhost", "5432", "postgres")
    assert settings.db_name == "vaidyaai"
    custom = load_settings({**ENV, "POSTGRES_HOST": "db", "POSTGRES_PORT": "5544", "DB_NAME": "x"})
    assert (custom.host, custom.port, custom.db_name) == ("db", "5544", "x")


def test_conninfo_omits_an_empty_superuser_password() -> None:
    with_password = load_settings(ENV).conninfo("postgres")
    assert "password" in with_password
    assert "dbname=postgres" in with_password
    without = load_settings({k: v for k, v in ENV.items() if k != "POSTGRES_SUPERUSER_PASSWORD"})
    assert "password" not in without.conninfo("postgres")


@pytest.mark.parametrize("name", ["DB_MIGRATOR_PASSWORD", "DB_APP_PASSWORD"])
def test_missing_password_is_reported_by_name(name: str) -> None:
    env = {k: v for k, v in ENV.items() if k != name}
    with pytest.raises(SettingsError, match=name):
        load_settings(env)


@pytest.mark.parametrize("name", ["DB_NAME", "DB_MIGRATOR_ROLE", "DB_APP_ROLE"])
@pytest.mark.parametrize("bad", ["Upper", "has space", 'quote"', "semi;colon", "1leading", ""])
def test_unsafe_names_are_rejected(name: str, bad: str) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({**ENV, name: bad})


def test_roles_must_differ() -> None:
    with pytest.raises(SettingsError, match="must differ"):
        load_settings({**ENV, "DB_MIGRATOR_ROLE": "same", "DB_APP_ROLE": "same"})


@pytest.mark.parametrize(
    "name", ["POSTGRES_SUPERUSER_PASSWORD", "DB_MIGRATOR_PASSWORD", "DB_APP_PASSWORD"]
)
def test_placeholder_passwords_are_rejected(name: str) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({**ENV, name: "change-me"})


def test_main_reports_success_without_printing_passwords(
    capsys: pytest.CaptureFixture[str],
) -> None:
    @contextmanager
    def connect(_dbname: str) -> Iterator[Connection]:
        yield FakeConnection([], set(), set())

    assert main(ENV, connect) == 0
    out = capsys.readouterr()
    assert "db-bootstrap: ok" in out.out
    assert "secret" not in out.out + out.err


def test_main_exits_2_on_bad_settings(capsys: pytest.CaptureFixture[str]) -> None:
    assert main({}) == 2
    err = capsys.readouterr().err
    assert "DB_MIGRATOR_PASSWORD" in err


def test_settings_is_frozen() -> None:
    settings: Settings = load_settings(ENV)
    with pytest.raises(AttributeError):
        settings.db_name = "other"  # type: ignore[misc]
