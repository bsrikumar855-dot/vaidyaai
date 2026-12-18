"""Create the Postgres roles and database for local development, CI and integration tests.

Run as the Postgres superuser: ``make db-bootstrap``. Safe to run again (it re-applies role
attributes and passwords). Not for production: hosting provisions roles there.

Two login roles, neither a superuser and neither able to bypass row-level security:

* the migration role owns the database and the schema, and runs Alembic;
* the app role owns nothing. Table privileges are granted to it by migrations.

Passwords come from the environment and are never printed.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import LiteralString, Protocol

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_PLACEHOLDER_PREFIX = "change-me"
_ROLE_ATTRIBUTES = sql.SQL("LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")


class SettingsError(ValueError):
    """The environment does not describe a usable bootstrap."""


@dataclass(frozen=True)
class Settings:
    host: str
    port: str
    superuser: str
    superuser_password: str
    db_name: str
    migrator_role: str
    migrator_password: str
    app_role: str
    app_password: str

    def conninfo(self, dbname: str) -> str:
        """Conninfo for the superuser on ``dbname``; the password is omitted when empty."""
        params = {"host": self.host, "port": self.port, "user": self.superuser, "dbname": dbname}
        if self.superuser_password:
            params["password"] = self.superuser_password
        return make_conninfo(**params)


def load_settings(env: Mapping[str, str]) -> Settings:
    """Read settings from ``env``. Error messages name variables, never values."""
    missing = [n for n in ("DB_MIGRATOR_PASSWORD", "DB_APP_PASSWORD") if not env.get(n)]
    if missing:
        raise SettingsError(f"set these environment variables: {', '.join(missing)}")
    settings = Settings(
        host=env.get("POSTGRES_HOST", "localhost"),
        port=env.get("POSTGRES_PORT", "5432"),
        superuser=env.get("POSTGRES_SUPERUSER", "postgres"),
        # Empty is allowed: CI's throwaway service container uses trust authentication.
        superuser_password=env.get("POSTGRES_SUPERUSER_PASSWORD", ""),
        db_name=env.get("DB_NAME", "vaidyaai"),
        migrator_role=env.get("DB_MIGRATOR_ROLE", "vaidyaai_migrator"),
        migrator_password=env["DB_MIGRATOR_PASSWORD"],
        app_role=env.get("DB_APP_ROLE", "vaidyaai_app"),
        app_password=env["DB_APP_PASSWORD"],
    )
    for label, name in (
        ("DB_NAME", settings.db_name),
        ("DB_MIGRATOR_ROLE", settings.migrator_role),
        ("DB_APP_ROLE", settings.app_role),
    ):
        if not _NAME.fullmatch(name):
            raise SettingsError(f"{label} must be lower-case letters, digits and underscores")
    if settings.migrator_role == settings.app_role:
        raise SettingsError("DB_MIGRATOR_ROLE and DB_APP_ROLE must differ")
    for label, password in (
        ("POSTGRES_SUPERUSER_PASSWORD", settings.superuser_password),
        ("DB_MIGRATOR_PASSWORD", settings.migrator_password),
        ("DB_APP_PASSWORD", settings.app_password),
    ):
        if password.startswith(_PLACEHOLDER_PREFIX):
            raise SettingsError(f"{label} still has the .env.example placeholder value")
    return settings


class Cursor(Protocol):
    def fetchone(self) -> tuple[object, ...] | None: ...


class Connection(Protocol):
    def execute(
        self, query: sql.SQL | sql.Composed, params: Sequence[object] | None = None
    ) -> Cursor: ...


Connect = Callable[[str], AbstractContextManager[Connection]]


def _exists(conn: Connection, query: LiteralString, name: str) -> bool:
    return conn.execute(sql.SQL(query), [name]).fetchone() is not None


def _ensure_role(conn: Connection, role: str, password: str) -> None:
    verb = "ALTER" if _exists(conn, "SELECT 1 FROM pg_roles WHERE rolname = %s", role) else "CREATE"
    conn.execute(
        sql.SQL("{verb} ROLE {role} {attributes} PASSWORD {password}").format(
            verb=sql.SQL(verb),
            role=sql.Identifier(role),
            attributes=_ROLE_ATTRIBUTES,
            password=sql.Literal(password),
        )
    )


def bootstrap(settings: Settings, connect: Connect) -> None:
    """Create or refresh both roles and the database, then lock down its public schema."""
    database = sql.Identifier(settings.db_name)
    migrator = sql.Identifier(settings.migrator_role)
    app = sql.Identifier(settings.app_role)
    with connect("postgres") as admin:
        _ensure_role(admin, settings.migrator_role, settings.migrator_password)
        _ensure_role(admin, settings.app_role, settings.app_password)
        if not _exists(admin, "SELECT 1 FROM pg_database WHERE datname = %s", settings.db_name):
            admin.execute(
                sql.SQL("CREATE DATABASE {database} OWNER {migrator}").format(
                    database=database, migrator=migrator
                )
            )
        admin.execute(
            sql.SQL("REVOKE ALL ON DATABASE {database} FROM PUBLIC").format(database=database)
        )
        admin.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {database} TO {app}").format(
                database=database, app=app
            )
        )
    with connect(settings.db_name) as target:
        target.execute(sql.SQL("ALTER SCHEMA public OWNER TO {migrator}").format(migrator=migrator))
        target.execute(sql.SQL("REVOKE ALL ON SCHEMA public FROM PUBLIC"))
        target.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {app}").format(app=app))


def _psycopg_connect(settings: Settings) -> Connect:
    def connect(dbname: str) -> AbstractContextManager[Connection]:
        return psycopg.connect(settings.conninfo(dbname), autocommit=True)

    return connect


def main(env: Mapping[str, str] | None = None, connect: Connect | None = None) -> int:
    try:
        settings = load_settings(os.environ if env is None else env)
    except SettingsError as error:
        print(f"db-bootstrap: {error}", file=sys.stderr)
        return 2
    bootstrap(settings, connect or _psycopg_connect(settings))
    print(
        f"db-bootstrap: ok (database {settings.db_name}, "
        f"roles {settings.migrator_role} and {settings.app_role})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
