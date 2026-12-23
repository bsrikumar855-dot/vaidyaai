from __future__ import annotations

import os
from pathlib import Path
from unittest import mock

from alembic.config import Config
from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.pool import NullPool

from alembic import command
from scripts.db_bootstrap import Settings

ROOT = Path(__file__).resolve().parents[2]


def migrator_url(settings: Settings) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=settings.migrator_role,
        password=settings.migrator_password,
        host=settings.host,
        port=int(settings.port),
        database=settings.db_name,
    )


def app_url(settings: Settings) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=settings.app_role,
        password=settings.app_password,
        host=settings.host,
        port=int(settings.port),
        database=settings.db_name,
    )


def migrator_engine(settings: Settings) -> Engine:
    return create_engine(migrator_url(settings), poolclass=NullPool)


def config(settings: Settings) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    url = migrator_url(settings).render_as_string(hide_password=False)
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def upgrade(settings: Settings, revision: str, *, app_role: str | None = None) -> None:
    """Migrate as the migration role. Revision 0002 grants to the role named in DB_APP_ROLE."""
    with mock.patch.dict(os.environ, {"DB_APP_ROLE": app_role or settings.app_role}):
        command.upgrade(config(settings), revision)


def downgrade(settings: Settings, revision: str, *, app_role: str | None = None) -> None:
    with mock.patch.dict(os.environ, {"DB_APP_ROLE": app_role or settings.app_role}):
        command.downgrade(config(settings), revision)
