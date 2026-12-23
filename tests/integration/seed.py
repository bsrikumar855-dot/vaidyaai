"""Minimal valid rows for tests. Each function returns the new row's id."""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import psycopg

from tests.integration.tenancy import clinic_scope


def _one(conn: psycopg.Connection, query: str, params: dict[str, Any], as_clinic: UUID) -> UUID:
    """Run an INSERT ... RETURNING id as ``as_clinic``: row-level security applies to every role."""
    with clinic_scope(conn, as_clinic):
        row = conn.execute(query, params).fetchone()
    assert row is not None
    value = row[0]
    assert isinstance(value, UUID)
    return value


def clinic(conn: psycopg.Connection, name: str) -> UUID:
    clinic_id = uuid4()  # chosen here because the clinics policy compares id with the clinic set
    return _one(
        conn,
        "INSERT INTO clinics (id, name) VALUES (%(id)s, %(name)s) RETURNING id",
        {"id": clinic_id, "name": name},
        clinic_id,
    )


def user(conn: psycopg.Connection, clinic_id: UUID, phone: str, role: str = "doctor") -> UUID:
    return _one(
        conn,
        "INSERT INTO users (clinic_id, full_name, role, phone)"
        " VALUES (%(c)s, 'Test User', %(role)s, %(phone)s) RETURNING id",
        {"c": clinic_id, "role": role, "phone": phone},
        clinic_id,
    )


def patient(conn: psycopg.Connection, clinic_id: UUID, name: str = "Test Patient") -> UUID:
    return _one(
        conn,
        "INSERT INTO patients (clinic_id, full_name, sex, age_years)"
        " VALUES (%(c)s, %(name)s, 'female', 40) RETURNING id",
        {"c": clinic_id, "name": name},
        clinic_id,
    )


def order(conn: psycopg.Connection, clinic_id: UUID, patient_id: UUID, user_id: UUID) -> UUID:
    return _one(
        conn,
        "INSERT INTO test_orders"
        " (clinic_id, patient_id, ordered_by, tests, ordered_on, expected_by)"
        " VALUES (%(c)s, %(p)s, %(u)s, %(tests)s::jsonb, %(on)s, %(by)s) RETURNING id",
        {
            "c": clinic_id,
            "p": patient_id,
            "u": user_id,
            "tests": json.dumps([{"name": "HbA1c"}]),
            "on": date(2026, 3, 1),
            "by": date(2026, 3, 15),
        },
        clinic_id,
    )
