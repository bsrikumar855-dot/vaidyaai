"""The care_tasks CHECK constraints and the Task constructor must agree exactly."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

import psycopg
import pytest
from psycopg import errors
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.loaders import task_from_row
from app.db.models import CareTask
from app.db.tenant import set_clinic
from app.domain.status_engine import (
    CloseReason,
    InvalidTaskError,
    Status,
    Task,
    TaskType,
)
from scripts.db_bootstrap import Settings
from tests.integration import seed
from tests.integration.alembic_helpers import migrator_engine
from tests.integration.tenancy import use_clinic
from tests.unit.test_status_engine import INVALID_TASKS, MATRIX

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.integration

R_FROM, R_TO, EXPECTED_BY = date(2026, 3, 10), date(2026, 3, 20), date(2026, 3, 15)
MOMENT = datetime(2026, 3, 16, 9, 0, tzinfo=UTC)
MIRRORED_CHECKS = [
    "ck_care_tasks_type_status",
    "ck_care_tasks_type_fields",
    "ck_care_tasks_recurrence_not_blank",
    "ck_care_tasks_close_fields",
    "ck_care_tasks_before_close_valid",
    "ck_care_tasks_close_reason_valid",
    "ck_care_tasks_documents_by_status",
    "ck_care_tasks_acknowledged_state",
    "ck_care_tasks_informed_needs_ack",
]


@dataclass(frozen=True)
class Ids:
    clinic_a: UUID
    user_a: UUID
    patient_a: UUID
    order_a: UUID
    clinic_b: UUID
    user_b: UUID
    patient_b: UUID


@pytest.fixture(scope="module")
def ids(schema_db: Settings) -> Ids:
    with psycopg.connect(schema_db.conninfo(schema_db.db_name), autocommit=True) as conn:
        clinic_a, clinic_b = seed.clinic(conn, "Clinic A"), seed.clinic(conn, "Clinic B")
        user_a = seed.user(conn, clinic_a, "+919000000001")
        user_b = seed.user(conn, clinic_b, "+919000000002")
        patient_a, patient_b = seed.patient(conn, clinic_a), seed.patient(conn, clinic_b)
        order_a = seed.order(conn, clinic_a, patient_a, user_a)
    return Ids(clinic_a, user_a, patient_a, order_a, clinic_b, user_b, patient_b)


@pytest.fixture
def conn(schema_db: Settings, ids: Ids) -> Iterator[psycopg.Connection]:
    """A migrator connection working as clinic A, whose work is always rolled back."""
    with psycopg.connect(schema_db.conninfo(schema_db.db_name)) as connection:
        use_clinic(connection, ids.clinic_a)
        yield connection
        connection.rollback()


# ------------------------------------------------------------------ row building

INSERT = """
INSERT INTO care_tasks (
  clinic_id, patient_id, owner_user_id, order_id, type, status, due_from, due_to, expected_by,
  confirmed_documents, acknowledged, patient_informed, recurrence, status_before_close,
  close_reason, next_step, acknowledged_by, acknowledged_at, informed_by, informed_at,
  closed_by, closed_at)
VALUES (
  %(clinic_id)s, %(patient_id)s, %(owner_user_id)s, %(order_id)s, %(type)s, %(status)s,
  %(due_from)s, %(due_to)s, %(expected_by)s, %(confirmed_documents)s, %(acknowledged)s,
  %(patient_informed)s, %(recurrence)s, %(status_before_close)s, %(close_reason)s,
  %(next_step)s, %(acknowledged_by)s, %(acknowledged_at)s, %(informed_by)s, %(informed_at)s,
  %(closed_by)s, %(closed_at)s)
RETURNING id
"""


def text_or_none(value: object) -> str | None:
    return None if value is None else str(value)


def row_for(kwargs: dict[str, Any], ids: Ids) -> dict[str, Any]:
    """Database columns for Task keyword arguments; the audit columns follow the flags."""
    acknowledged = kwargs.get("acknowledged", False)
    informed = kwargs.get("patient_informed", False)
    closed = kwargs.get("status") == Status.CLOSED
    user = ids.user_a
    return {
        "clinic_id": ids.clinic_a,
        "patient_id": ids.patient_a,
        "owner_user_id": user,
        "order_id": ids.order_a if kwargs["type"] != TaskType.REVIEW else None,
        "type": text_or_none(kwargs["type"]),
        "status": text_or_none(kwargs["status"]),
        "due_from": kwargs.get("due_from"),
        "due_to": kwargs.get("due_to"),
        "expected_by": kwargs.get("expected_by"),
        "confirmed_documents": kwargs.get("confirmed_documents", 0),
        "acknowledged": acknowledged,
        "patient_informed": informed,
        "recurrence": kwargs.get("recurrence"),
        "status_before_close": text_or_none(kwargs.get("status_before_close")),
        "close_reason": text_or_none(kwargs.get("close_reason")),
        "next_step": "call_patient" if acknowledged else None,
        "acknowledged_by": user if acknowledged else None,
        "acknowledged_at": MOMENT if acknowledged else None,
        "informed_by": user if informed else None,
        "informed_at": MOMENT if informed else None,
        "closed_by": user if closed else None,
        "closed_at": MOMENT if closed else None,
    }


def constructor_accepts(kwargs: dict[str, Any]) -> bool:
    try:
        Task(**kwargs)
    except InvalidTaskError:
        return False
    return True


def database_accepts(conn: psycopg.Connection, kwargs: dict[str, Any], ids: Ids) -> bool:
    try:
        with conn.transaction(force_rollback=True):
            conn.execute(INSERT, row_for(kwargs, ids))
    except errors.CheckViolation:
        return False
    return True


def disagreements(
    conn: psycopg.Connection, cases: list[dict[str, Any]], ids: Ids, *, invalid_only: bool = False
) -> list[dict[str, Any]]:
    found = []
    for kwargs in cases:
        constructor_ok = constructor_accepts(kwargs)
        if invalid_only and constructor_ok:
            continue
        if constructor_ok != database_accepts(conn, kwargs, ids):
            found.append(kwargs)
    return found


# ------------------------------------------------------------------ the case space

REVIEW_DATES = {"due_from": R_FROM, "due_to": R_TO}
INVESTIGATION_DATES = {"expected_by": EXPECTED_BY}


def dates_for(task_type: TaskType) -> dict[str, Any]:
    return REVIEW_DATES if task_type is TaskType.REVIEW else INVESTIGATION_DATES


def core_cases() -> list[dict[str, Any]]:
    """Every combination of status, previous status, documents, flags and close reason."""
    cases = []
    for task_type, status, before, docs, ack, informed, reason in itertools.product(
        TaskType,
        Status,
        [None, *Status],
        (0, 1, 2),
        (False, True),
        (False, True),
        (None, CloseReason.DECLINED),
    ):
        cases.append(
            {
                "type": task_type,
                "status": status,
                **dates_for(task_type),
                "confirmed_documents": docs,
                "acknowledged": ack,
                "patient_informed": informed,
                "status_before_close": before,
                "close_reason": reason,
            }
        )
    return cases


def valid_bases() -> list[dict[str, Any]]:
    bases: list[tuple[TaskType, Status, dict[str, Any]]] = [
        (TaskType.REVIEW, Status.SCHEDULED, {}),
        (TaskType.REVIEW, Status.DUE, {"recurrence": "monthly"}),
        (TaskType.REVIEW, Status.OVERDUE, {}),
        (
            TaskType.REVIEW,
            Status.CLOSED,
            {"status_before_close": Status.DUE, "close_reason": CloseReason.COMPLETED},
        ),
        (TaskType.INVESTIGATION, Status.SCHEDULED, {}),
        (TaskType.INVESTIGATION, Status.AWAITING_REPORT, {}),
        (TaskType.INVESTIGATION, Status.REPORT_RECEIVED, {"confirmed_documents": 2}),
        (
            TaskType.INVESTIGATION,
            Status.AWAITING_PATIENT_INFORM,
            {"confirmed_documents": 1, "acknowledged": True, "patient_informed": True},
        ),
        (
            TaskType.INVESTIGATION,
            Status.CLOSED,
            {
                "confirmed_documents": 1,
                "acknowledged": True,
                "status_before_close": Status.AWAITING_PATIENT_INFORM,
                "close_reason": CloseReason.DECLINED,
            },
        ),
    ]
    return [{"type": t, "status": st, **dates_for(t), **extra} for t, st, extra in bases]


DATE_VARIANTS: list[dict[str, Any]] = [
    {"due_from": R_TO, "due_to": R_FROM, "expected_by": None},
    {"due_from": R_FROM, "due_to": None, "expected_by": None},
    {"due_from": None, "due_to": R_TO, "expected_by": None},
    {"due_from": None, "due_to": None, "expected_by": None},
    {"due_from": R_FROM, "due_to": R_TO, "expected_by": EXPECTED_BY},
    {"due_from": R_FROM, "due_to": R_FROM, "expected_by": None},
    {"due_from": None, "due_to": None, "expected_by": EXPECTED_BY},
    {"due_from": R_FROM, "due_to": None, "expected_by": EXPECTED_BY},
    {"due_from": None, "due_to": R_TO, "expected_by": EXPECTED_BY},
]
SINGLE_FIELD_VARIANTS: list[dict[str, Any]] = [
    {"recurrence": " "},
    {"recurrence": "\t\n"},
    {"recurrence": "monthly"},
    {"confirmed_documents": -1},
    {"type": "bogus"},
    {"status": "bogus"},
    {"status_before_close": "bogus"},
    {"close_reason": "bogus"},
    {"acknowledged": True},
    {"patient_informed": True},
    *[{"close_reason": reason} for reason in CloseReason],
    {"status_before_close": Status.DUE},
    {"status_before_close": Status.CLOSED},
]


def edge_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for base in valid_bases():
        cases.append(base)
        cases += [{**base, **variant} for variant in DATE_VARIANTS + SINGLE_FIELD_VARIANTS]
    return cases


# Python-only problems: the database column types cannot even hold these values.
PYTHON_ONLY = {
    "review due_from is a datetime",
    "investigation expected_by is a datetime",
    "review recurrence not a string",
    "boolean documents",
    "fractional documents",
    "status is a plain string, even a valid one",
    "status_before_close is a plain string, even a valid one",
}


def table_cases() -> list[dict[str, Any]]:
    return [k for name, k in INVALID_TASKS if name not in PYTHON_ONLY]


def engine_states() -> list[dict[str, Any]]:
    fields = [
        "type", "status", "due_from", "due_to", "expected_by", "confirmed_documents",
        "acknowledged", "patient_informed", "recurrence", "status_before_close", "close_reason",
    ]  # fmt: skip
    return [{f: getattr(task, f) for f in fields} for _, task, _, _ in MATRIX]


def all_cases() -> list[dict[str, Any]]:
    return core_cases() + edge_cases() + table_cases() + engine_states()


# ------------------------------------------------------------------ the tests


def test_the_case_space_is_a_few_thousand_and_covers_both_outcomes() -> None:
    cases = all_cases()
    accepted = sum(constructor_accepts(k) for k in cases)
    assert 2500 <= len(cases) <= 6000
    assert accepted >= 40
    assert len(cases) - accepted >= 2000


def test_constructor_and_check_constraints_agree_on_every_case(
    conn: psycopg.Connection, ids: Ids
) -> None:
    assert disagreements(conn, all_cases(), ids) == []


@pytest.mark.parametrize("constraint", MIRRORED_CHECKS)
def test_every_mirrored_check_constraint_is_needed(
    constraint: str, conn: psycopg.Connection, ids: Ids
) -> None:
    """Dropping any one CHECK lets the database accept something the constructor rejects."""
    conn.execute(f"ALTER TABLE care_tasks DROP CONSTRAINT {constraint}")
    assert disagreements(conn, all_cases(), ids, invalid_only=True) != []


def test_the_mirrored_list_is_every_check_that_mirrors_the_task(conn: psycopg.Connection) -> None:
    rows = conn.execute(
        "SELECT conname FROM pg_constraint"
        " WHERE conrelid = 'care_tasks'::regclass AND contype = 'c'"
    ).fetchall()
    others = {r[0] for r in rows} - set(MIRRORED_CHECKS)
    assert others == {
        "ck_care_tasks_next_step_valid",
        "ck_care_tasks_ack_record",
        "ck_care_tasks_informed_record",
        "ck_care_tasks_closed_record",
        "ck_care_tasks_order_link",
    }


def valid_awaiting_inform() -> dict[str, Any]:
    return {
        "type": TaskType.INVESTIGATION,
        "status": Status.AWAITING_PATIENT_INFORM,
        "expected_by": EXPECTED_BY,
        "confirmed_documents": 1,
        "acknowledged": True,
        "patient_informed": True,
    }


@pytest.mark.parametrize(
    ("constraint", "change"),
    [
        ("ck_care_tasks_next_step_valid", {"next_step": "bogus"}),
        ("ck_care_tasks_ack_record", {"acknowledged_by": None}),
        ("ck_care_tasks_ack_record", {"acknowledged_at": None}),
        ("ck_care_tasks_ack_record", {"next_step": None}),
        ("ck_care_tasks_informed_record", {"informed_by": None}),
        ("ck_care_tasks_informed_record", {"informed_at": None}),
        ("ck_care_tasks_order_link", {"order_id": None}),
    ],
)
def test_database_only_checks_reject_inconsistent_records(
    constraint: str, change: dict[str, Any], conn: psycopg.Connection, ids: Ids
) -> None:
    row = {**row_for(valid_awaiting_inform(), ids), **change}
    with pytest.raises(errors.CheckViolation) as info:
        conn.execute(INSERT, row)
    assert info.value.diag.constraint_name == constraint


@pytest.mark.parametrize(
    "next_step", ["no_action", "repeat_test", "review_visit", "refer", "call_patient"]
)
def test_every_allowed_next_step_is_accepted(
    next_step: str, conn: psycopg.Connection, ids: Ids
) -> None:
    row = {**row_for(valid_awaiting_inform(), ids), "next_step": next_step}
    conn.execute(INSERT, row)


@pytest.mark.parametrize(
    ("constraint", "kwargs", "change"),
    [
        (
            "ck_care_tasks_closed_record",
            {
                "type": TaskType.REVIEW,
                "status": Status.CLOSED,
                **REVIEW_DATES,
                "status_before_close": Status.DUE,
                "close_reason": CloseReason.DECLINED,
            },
            {"closed_by": None},
        ),
        (
            "ck_care_tasks_closed_record",
            {"type": TaskType.REVIEW, "status": Status.DUE, **REVIEW_DATES},
            {"closed_at": MOMENT},
        ),
        (
            "ck_care_tasks_order_link",
            {"type": TaskType.REVIEW, "status": Status.DUE, **REVIEW_DATES},
            {"order_id": "SET"},
        ),
    ],
)
def test_closed_and_order_records_must_match_the_task(
    constraint: str,
    kwargs: dict[str, Any],
    change: dict[str, Any],
    conn: psycopg.Connection,
    ids: Ids,
) -> None:
    row = {**row_for(kwargs, ids), **change}
    if row["order_id"] == "SET":
        row["order_id"] = ids.order_a
    with pytest.raises(errors.CheckViolation) as info:
        conn.execute(INSERT, row)
    assert info.value.diag.constraint_name == constraint


def test_an_invalid_row_makes_the_loader_raise(schema_db: Settings, ids: Ids) -> None:
    """Even if bad data got in (a CHECK dropped, a manual edit), the constructor refuses it."""
    kwargs = {
        "type": TaskType.INVESTIGATION,
        "status": Status.SCHEDULED,
        "expected_by": EXPECTED_BY,
        "patient_informed": True,  # informed without acknowledged: invalid for the Task
    }
    row = row_for(kwargs, ids)
    with psycopg.connect(schema_db.conninfo(schema_db.db_name)) as plain:
        use_clinic(plain, ids.clinic_a)
        with pytest.raises(errors.CheckViolation):
            plain.execute(INSERT, row)
        plain.rollback()

    engine = migrator_engine(schema_db)
    with engine.connect() as connection:
        transaction = connection.begin()
        set_clinic(connection, ids.clinic_a)
        checks = connection.execute(
            text(
                "SELECT conname FROM pg_constraint"
                " WHERE conrelid = 'care_tasks'::regclass AND contype = 'c'"
            )
        ).scalars()
        for name in list(checks):
            connection.exec_driver_sql(f'ALTER TABLE care_tasks DROP CONSTRAINT "{name}"')
        connection.execute(text(INSERT.replace("%(", ":").replace(")s", "")), row)
        with Session(bind=connection) as session:
            loaded = session.scalars(select(CareTask)).one()
            assert loaded.patient_informed is True
            with pytest.raises(InvalidTaskError):
                task_from_row(loaded)
        transaction.rollback()
    engine.dispose()


@pytest.mark.parametrize(
    "change",
    [
        {"patient_id": "patient_b"},
        {"owner_user_id": "user_b"},
        {"order_id": "order_b"},
    ],
)
def test_a_task_cannot_reference_another_clinics_rows(
    change: dict[str, str], conn: psycopg.Connection, ids: Ids
) -> None:
    """Clinic A's task pointing at clinic B's patient, user or order is rejected by the key."""
    other_order = seed.order(conn, ids.clinic_b, ids.patient_b, ids.user_b)
    use_clinic(conn, ids.clinic_a)  # seeding clinic B's order switched the clinic; switch back
    replacements = {
        "patient_b": ids.patient_b,
        "user_b": ids.user_b,
        "order_b": other_order,
    }
    kwargs = {
        "type": TaskType.INVESTIGATION,
        "status": Status.SCHEDULED,
        "expected_by": EXPECTED_BY,
    }
    row = row_for(kwargs, ids)
    ((column, key),) = change.items()
    row[column] = replacements[key]
    with pytest.raises(errors.ForeignKeyViolation):
        conn.execute(INSERT, row)


def test_the_same_task_in_its_own_clinic_is_accepted(conn: psycopg.Connection, ids: Ids) -> None:
    kwargs = {
        "type": TaskType.INVESTIGATION,
        "status": Status.SCHEDULED,
        "expected_by": EXPECTED_BY,
    }
    assert conn.execute(INSERT, row_for(kwargs, ids)).fetchone() is not None
