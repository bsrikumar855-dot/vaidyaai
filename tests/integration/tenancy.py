"""Helpers for choosing the clinic a raw psycopg connection works as.

Row-level security reads ``app.clinic_id``, set per transaction. The application does this through
``app.db.tenant.set_clinic``; these helpers do the same for plain psycopg connections in tests.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from collections.abc import Iterator

    import psycopg

SET_CLINIC = "SELECT set_config('app.clinic_id', %s, true)"


def use_clinic(conn: psycopg.Connection, clinic_id: UUID | str) -> None:
    """Work as ``clinic_id`` until the end of the current transaction."""
    conn.execute(SET_CLINIC, [str(clinic_id)])


@contextmanager
def clinic_scope(conn: psycopg.Connection, clinic_id: UUID | str) -> Iterator[None]:
    """A transaction (or savepoint) that works as ``clinic_id``; also right for autocommit."""
    with conn.transaction():
        use_clinic(conn, clinic_id)
        yield
