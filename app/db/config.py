"""Database connection settings, read from the same environment variables as db-bootstrap."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from sqlalchemy import URL

Role = Literal["migrator", "app"]

_VARIABLES = {
    "migrator": ("DB_MIGRATOR_ROLE", "vaidyaai_migrator", "DB_MIGRATOR_PASSWORD"),
    "app": ("DB_APP_ROLE", "vaidyaai_app", "DB_APP_PASSWORD"),
}


class DatabaseConfigError(ValueError):
    """A required environment variable is missing. The message names it, never a value."""


def database_url(role: Role, env: Mapping[str, str]) -> URL:
    """SQLAlchemy URL for the migration role or the app role (psycopg 3 driver)."""
    if role not in _VARIABLES:
        raise ValueError(f"role must be one of {sorted(_VARIABLES)}")
    role_variable, default_role, password_variable = _VARIABLES[role]
    password = env.get(password_variable)
    if not password:
        raise DatabaseConfigError(f"set the environment variable {password_variable}")
    return URL.create(
        "postgresql+psycopg",
        username=env.get(role_variable, default_role),
        password=password,
        host=env.get("POSTGRES_HOST", "localhost"),
        port=int(env.get("POSTGRES_PORT", "5432")),
        database=env.get("DB_NAME", "vaidyaai"),
    )
