"""Alembic environment: online migrations only, as the migration role.

The URL comes from the ``sqlalchemy.url`` option when set (tests do this), otherwise from the
environment variables described in .env.example.
"""

import os
from logging.config import fileConfig

from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from alembic import context
from app.db.config import database_url
from app.db.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

if context.is_offline_mode():
    raise RuntimeError("offline migrations are not supported; run against a database")

url = config.get_main_option("sqlalchemy.url") or database_url("migrator", os.environ)
engine = create_engine(url, poolclass=NullPool)

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
