"""One row factory per table, so isolation tests can fill every table for two clinics.

``FACTORIES`` must have an entry for every table in the database: a test fails if a table is added
without one, so a new table cannot slip past the isolation tests.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import psycopg

from tests.integration.tenancy import clinic_scope

Made = dict[str, UUID]
Factory = Callable[[psycopg.Connection, UUID, Made], UUID]

GIVEN_AT = datetime(2026, 3, 1, 9, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))


_RETURNING = ContextVar("returning", default=True)


@contextmanager
def without_returning() -> Iterator[None]:
    """Run factories as plain INSERTs. RETURNING also needs the new row to pass the SELECT side of
    the policy, which would hide a missing WITH CHECK; tests of WITH CHECK must not use it."""
    token = _RETURNING.set(False)
    try:
        yield
    finally:
        _RETURNING.reset(token)


def _insert(conn: psycopg.Connection, query: str, params: dict[str, Any]) -> UUID:
    if not _RETURNING.get():
        conn.execute(query.replace(" RETURNING id", ""), params)
        return UUID(int=0)
    row = conn.execute(query, params).fetchone()
    assert row is not None
    value = row[0]
    assert isinstance(value, UUID)
    return value


def clinics(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO clinics (id, name) VALUES (%(c)s, 'Factory Clinic') RETURNING id",
        {"c": clinic},
    )


def clinic_settings(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn, "INSERT INTO clinic_settings (clinic_id) VALUES (%(c)s) RETURNING id", {"c": clinic}
    )


def users(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    phone = f"+9{uuid4().int % 10**12:012d}"
    return _insert(
        conn,
        "INSERT INTO users (clinic_id, full_name, role, phone)"
        " VALUES (%(c)s, 'Factory User', 'doctor', %(phone)s) RETURNING id",
        {"c": clinic, "phone": phone},
    )


def patients(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO patients (clinic_id, full_name, sex, age_years)"
        " VALUES (%(c)s, 'Factory Patient', 'female', 40) RETURNING id",
        {"c": clinic},
    )


def consents(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO consents (clinic_id, patient_id, channel, purpose, notice_version, given_at,"
        " recorded_by) VALUES (%(c)s, %(p)s, 'sms', 'reminders', 'v1', %(at)s, %(u)s)"
        " RETURNING id",
        {"c": clinic, "p": made["patients"], "u": made["users"], "at": GIVEN_AT},
    )


def test_orders(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO test_orders (clinic_id, patient_id, ordered_by, tests, ordered_on,"
        " expected_by) VALUES (%(c)s, %(p)s, %(u)s, %(t)s::jsonb, '2026-03-01', '2026-03-15')"
        " RETURNING id",
        {
            "c": clinic,
            "p": made["patients"],
            "u": made["users"],
            "t": json.dumps([{"name": "HbA1c"}]),
        },
    )


def care_tasks(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO care_tasks (clinic_id, patient_id, owner_user_id, type, status, due_from,"
        " due_to) VALUES (%(c)s, %(p)s, %(u)s, 'review', 'scheduled', '2026-03-10', '2026-03-20')"
        " RETURNING id",
        {"c": clinic, "p": made["patients"], "u": made["users"]},
    )


def documents(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO documents (clinic_id, uploaded_by, storage_key, sha256, content_type,"
        " size_bytes) VALUES (%(c)s, %(u)s, %(k)s, %(sha)s, 'application/pdf', 10) RETURNING id",
        {"c": clinic, "u": made["users"], "k": uuid4().hex, "sha": uuid4().hex * 2},
    )


def report_matches(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO report_matches (clinic_id, document_id, source, candidates, status)"
        " VALUES (%(c)s, %(d)s, 'model', '[]'::jsonb, 'suggested') RETURNING id",
        {"c": clinic, "d": made["documents"]},
    )


def corrections(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO corrections (clinic_id, document_id, field_path, staff_value, edited_by)"
        " VALUES (%(c)s, %(d)s, 'tests[0].value', '7.1', %(u)s) RETURNING id",
        {"c": clinic, "d": made["documents"], "u": made["users"]},
    )


def message_templates(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO message_templates (clinic_id, name, channel, language, body)"
        " VALUES (%(c)s, 'reminder', 'sms', 'en', 'text') RETURNING id",
        {"c": clinic},
    )


def messages(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO messages (clinic_id, patient_id, task_id, template_id, channel, purpose,"
        " due_window, body, send_after) VALUES (%(c)s, %(p)s, %(t)s, %(m)s, 'sms', 'reminders',"
        " '2026-03-10', 'text', now()) RETURNING id",
        {
            "c": clinic,
            "p": made["patients"],
            "t": made["care_tasks"],
            "m": made["message_templates"],
        },
    )


def secure_links(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO secure_links (clinic_id, patient_id, created_by, token_hash, expires_at)"
        " VALUES (%(c)s, %(p)s, %(u)s, %(h)s, now() + interval '7 days') RETURNING id",
        {"c": clinic, "p": made["patients"], "u": made["users"], "h": uuid4().hex * 2},
    )


def audit_log(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO audit_log (clinic_id, action, entity_type)"
        " VALUES (%(c)s, 'read', 'patient') RETURNING id",
        {"c": clinic},
    )


def call_attempts(conn: psycopg.Connection, clinic: UUID, made: Made) -> UUID:
    return _insert(
        conn,
        "INSERT INTO call_attempts (clinic_id, task_id, patient_id, called_by, outcome)"
        " VALUES (%(c)s, %(t)s, %(p)s, %(u)s, 'reached') RETURNING id",
        {"c": clinic, "t": made["care_tasks"], "p": made["patients"], "u": made["users"]},
    )


# Order matters: each factory may use the rows made before it.
FACTORIES: dict[str, Factory] = {
    "clinics": clinics,
    "clinic_settings": clinic_settings,
    "users": users,
    "patients": patients,
    "consents": consents,
    "test_orders": test_orders,
    "care_tasks": care_tasks,
    "documents": documents,
    "report_matches": report_matches,
    "corrections": corrections,
    "message_templates": message_templates,
    "messages": messages,
    "secure_links": secure_links,
    "audit_log": audit_log,
    "call_attempts": call_attempts,
}


def populate(admin: psycopg.Connection, clinic: UUID) -> Made:
    """Create one row in every table for ``clinic`` (as the migration role) and return the ids."""
    made: Made = {}
    with clinic_scope(admin, clinic):
        for table, factory in FACTORIES.items():
            made[table] = factory(admin, clinic, made)
    return made
