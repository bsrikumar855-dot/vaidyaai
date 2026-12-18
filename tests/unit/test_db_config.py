from __future__ import annotations

import pytest

from app.db.config import DatabaseConfigError, database_url

ENV = {
    "POSTGRES_HOST": "db.internal",
    "POSTGRES_PORT": "6543",
    "DB_NAME": "clinic",
    "DB_MIGRATOR_ROLE": "owner_role",
    "DB_MIGRATOR_PASSWORD": "owner-pass",
    "DB_APP_ROLE": "service_role",
    "DB_APP_PASSWORD": "service-pass",
}


def test_migrator_url_uses_the_migration_role() -> None:
    url = database_url("migrator", ENV)
    assert url.drivername == "postgresql+psycopg"
    assert (url.username, url.password) == ("owner_role", "owner-pass")
    assert (url.host, url.port, url.database) == ("db.internal", 6543, "clinic")


def test_app_url_uses_the_app_role() -> None:
    url = database_url("app", ENV)
    assert (url.username, url.password) == ("service_role", "service-pass")


def test_defaults_match_the_bootstrap_script() -> None:
    url = database_url("app", {"DB_APP_PASSWORD": "x-pass", "DB_MIGRATOR_PASSWORD": "y-pass"})
    assert (url.host, url.port, url.database) == ("localhost", 5432, "vaidyaai")
    assert url.username == "vaidyaai_app"


def test_password_with_url_special_characters_survives_rendering() -> None:
    odd = "p@ss:/word%"
    url = database_url("app", {**ENV, "DB_APP_PASSWORD": odd})
    assert url.password == odd
    assert odd not in url.render_as_string()


@pytest.mark.parametrize("name", ["DB_MIGRATOR_PASSWORD", "DB_APP_PASSWORD"])
def test_missing_password_is_reported_by_name_only(name: str) -> None:
    env = {k: v for k, v in ENV.items() if k != name}
    with pytest.raises(DatabaseConfigError, match=name) as info:
        database_url("migrator" if "MIGRATOR" in name else "app", env)
    assert "pass" not in str(info.value).replace(name, "")


def test_unknown_role_is_rejected() -> None:
    with pytest.raises(ValueError, match="role"):
        database_url("superuser", ENV)  # type: ignore[arg-type]
