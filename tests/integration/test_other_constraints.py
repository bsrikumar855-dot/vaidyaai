"""Every CHECK and UNIQUE rule outside care_tasks rejects what it should, by name."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import errors, sql
from psycopg.types.json import Jsonb

from scripts.db_bootstrap import Settings
from tests.integration import seed
from tests.integration.tenancy import clinic_scope, use_clinic

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 16, 9, 0, tzinfo=UTC)
SHA_A, SHA_B = "a" * 64, "b" * 64


@dataclass(frozen=True)
class World:
    clinic: UUID
    user: UUID
    other_phone: str
    patient: UUID
    order: UUID
    document: UUID
    task: UUID
    template: UUID


def insert(conn: psycopg.Connection, table: str, row: dict[str, Any]) -> None:
    columns = sql.SQL(", ").join(sql.Identifier(c) for c in row)
    values = sql.SQL(", ").join(sql.Placeholder(c) for c in row)
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table), columns, values
    )
    # Row-level security applies to the migration role too: work as the clinic the row belongs to.
    use_clinic(conn, row["id"] if table == "clinics" else row["clinic_id"])
    conn.execute(query, row)


@pytest.fixture(scope="module")
def world(schema_db: Settings) -> World:
    with psycopg.connect(schema_db.conninfo(schema_db.db_name), autocommit=True) as conn:
        clinic = seed.clinic(conn, "Constraint Clinic")
        user = seed.user(conn, clinic, "+919100000001")
        seed.user(conn, seed.clinic(conn, "Neighbour Clinic"), "+919100000002")
        patient = seed.patient(conn, clinic)
        order = seed.order(conn, clinic, patient, user)
        with clinic_scope(conn, clinic):
            document = conn.execute(
                "INSERT INTO documents (clinic_id, uploaded_by, storage_key, sha256, content_type,"
                " size_bytes) VALUES (%s, %s, 'k', %s, 'application/pdf', 10) RETURNING id",
                [clinic, user, SHA_A],
            ).fetchone()
            task = conn.execute(
                "INSERT INTO care_tasks (clinic_id, patient_id, owner_user_id, type, status,"
                " due_from, due_to)"
                " VALUES (%s, %s, %s, 'review', 'scheduled', '2026-03-10', '2026-03-20')"
                " RETURNING id",
                [clinic, patient, user],
            ).fetchone()
            template = conn.execute(
                "INSERT INTO message_templates (clinic_id, name, channel, language, body)"
                " VALUES (%s, 'reminder', 'sms', 'en', 'text') RETURNING id",
                [clinic],
            ).fetchone()
    assert document is not None
    assert task is not None
    assert template is not None
    return World(clinic, user, "+919100000002", patient, order, document[0], task[0], template[0])


@pytest.fixture
def conn(schema_db: Settings) -> Iterator[psycopg.Connection]:
    with psycopg.connect(schema_db.conninfo(schema_db.db_name)) as connection:
        yield connection
        connection.rollback()


def valid_rows(w: World) -> dict[str, dict[str, Any]]:
    c = w.clinic
    return {
        "clinics": {"id": uuid4(), "name": "Another Clinic"},
        "clinic_settings": {"clinic_id": c},
        "users": {"clinic_id": c, "full_name": "Staff", "role": "staff", "phone": "+919100000099"},
        "patients": {"clinic_id": c, "full_name": "Pat", "sex": "male", "age_years": 30},
        "consents": {
            "clinic_id": c, "patient_id": w.patient, "channel": "sms", "purpose": "reminders",
            "notice_version": "v1", "given_at": NOW, "recorded_by": w.user,
        },
        "test_orders": {
            "clinic_id": c, "patient_id": w.patient, "ordered_by": w.user,
            "tests": Jsonb([{"name": "HbA1c"}]), "ordered_on": date(2026, 3, 1),
            "expected_by": date(2026, 3, 15),
        },
        "documents": {
            "clinic_id": c, "uploaded_by": w.user, "storage_key": "k2", "sha256": SHA_B,
            "content_type": "image/png", "size_bytes": 100,
        },
        "report_matches": {
            "clinic_id": c, "document_id": w.document, "source": "model",
            "candidates": Jsonb([]), "status": "suggested",
        },
        "corrections": {
            "clinic_id": c, "document_id": w.document, "field_path": "tests[0].value",
            "staff_value": "7.1", "edited_by": w.user,
        },
        "message_templates": {
            "clinic_id": c, "name": "other", "channel": "sms", "language": "ta", "body": "text",
        },
        "messages": {
            "clinic_id": c, "patient_id": w.patient, "task_id": w.task, "template_id": w.template,
            "channel": "sms", "purpose": "reminders", "due_window": date(2026, 3, 10),
            "body": "text", "send_after": NOW,
        },
        "secure_links": {
            "clinic_id": c, "patient_id": w.patient, "created_by": w.user, "token_hash": SHA_A,
            "expires_at": datetime.now(UTC) + timedelta(days=7),
        },
        "audit_log": {"clinic_id": c, "action": "read", "entity_type": "patient"},
        "call_attempts": {
            "clinic_id": c, "task_id": w.task, "patient_id": w.patient, "called_by": w.user,
            "outcome": "reached",
        },
    }  # fmt: skip


def confirmed(w: World) -> dict[str, Any]:
    return {
        "status": "confirmed", "patient_id": w.patient, "order_id": w.order,
        "confirmed_by": w.user, "confirmed_at": NOW,
    }  # fmt: skip


# (table, constraint, how to break the valid row). "twice" inserts the valid row two times.
Break = Callable[[World], dict[str, Any] | str]
CASES: list[tuple[str, str, Break]] = [
    ("clinics", "ck_clinics_name_not_blank", lambda w: {"name": "  "}),
    ("clinic_settings", "ck_clinic_settings_mode", lambda w: {"docintel_mode": "bogus"}),
    (
        "clinic_settings",
        "ck_clinic_settings_agreement_needed",
        lambda w: {"docintel_mode": "shadow"},
    ),
    (
        "clinic_settings",
        "ck_clinic_settings_agreement_needed",
        lambda w: {"training_export_enabled": True},
    ),
    ("clinic_settings", "uq_clinic_settings_clinic", lambda w: "twice"),
    ("users", "ck_users_role", lambda w: {"role": "bogus"}),
    ("users", "ck_users_phone_format", lambda w: {"phone": "12345"}),
    ("users", "uq_users_phone", lambda w: {"phone": w.other_phone}),
    ("patients", "ck_patients_name_not_blank", lambda w: {"full_name": " "}),
    ("patients", "ck_patients_sex", lambda w: {"sex": "bogus"}),
    ("patients", "ck_patients_age_range", lambda w: {"age_years": 131}),
    ("patients", "ck_patients_age_known", lambda w: {"age_years": None}),
    ("patients", "ck_patients_phone_format", lambda w: {"phone": "abc"}),
    ("patients", "ck_patients_language", lambda w: {"preferred_language": "fr"}),
    ("consents", "ck_consents_purpose", lambda w: {"purpose": "bogus"}),
    ("consents", "ck_consents_channel_for_purpose", lambda w: {"purpose": "model_improvement"}),
    ("consents", "ck_consents_channel_for_purpose", lambda w: {"channel": "none"}),
    ("consents", "ck_consents_notice_version", lambda w: {"notice_version": " "}),
    (
        "consents",
        "ck_consents_withdrawal",
        lambda w: {"withdrawn_at": NOW - timedelta(days=1), "withdrawn_by": w.user},
    ),
    ("consents", "ck_consents_withdrawal", lambda w: {"withdrawn_at": NOW, "withdrawn_by": None}),
    ("consents", "ux_consents_active", lambda w: "twice"),
    ("test_orders", "ck_test_orders_tests_listed", lambda w: {"tests": Jsonb([])}),
    ("test_orders", "ck_test_orders_tests_listed", lambda w: {"tests": Jsonb({"a": 1})}),
    ("test_orders", "ck_test_orders_dates", lambda w: {"expected_by": date(2026, 2, 1)}),
    ("documents", "ck_documents_sha256", lambda w: {"sha256": "xyz"}),
    ("documents", "ck_documents_content_type", lambda w: {"content_type": "text/plain"}),
    ("documents", "ck_documents_size", lambda w: {"size_bytes": 0}),
    ("documents", "ck_documents_size", lambda w: {"size_bytes": 20 * 1024 * 1024 + 1}),
    ("documents", "ck_documents_intake_state", lambda w: {"intake_state": "bogus"}),
    ("report_matches", "ck_report_matches_source", lambda w: {"source": "bogus"}),
    ("report_matches", "ck_report_matches_candidates", lambda w: {"candidates": Jsonb({})}),
    ("report_matches", "ck_report_matches_confidence", lambda w: {"confidence": 1.5}),
    ("report_matches", "ck_report_matches_status_fields", lambda w: {"status": "bogus"}),
    ("report_matches", "ck_report_matches_status_fields", lambda w: {"status": "confirmed"}),
    (
        "report_matches",
        "ck_report_matches_status_fields",
        lambda w: {**confirmed(w), "confirmed_by": None},
    ),
    (
        "report_matches",
        "ck_report_matches_status_fields",
        lambda w: {**confirmed(w), "status": "reversed", "reversed_by": w.user, "reversed_at": NOW},
    ),
    (
        "report_matches",
        "ck_report_matches_status_fields",
        lambda w: {
            **confirmed(w),
            "status": "reversed",
            "reversed_by": w.user,
            "reversed_at": NOW,
            "reversal_reason": "  ",
        },
    ),
    (
        "report_matches",
        "ck_report_matches_status_fields",
        lambda w: {"reversal_reason": "wrong patient"},
    ),
    ("report_matches", "ux_report_matches_confirmed", lambda w: {**confirmed(w), "twice": True}),
    ("corrections", "ck_corrections_field_path", lambda w: {"field_path": " "}),
    ("message_templates", "ck_message_templates_channel", lambda w: {"channel": "bogus"}),
    ("message_templates", "ck_message_templates_language", lambda w: {"language": "fr"}),
    ("message_templates", "uq_message_templates_variant", lambda w: "twice"),
    ("messages", "ck_messages_channel", lambda w: {"channel": "bogus"}),
    ("messages", "ck_messages_purpose", lambda w: {"purpose": "bogus"}),
    ("messages", "ck_messages_status", lambda w: {"status": "bogus"}),
    ("messages", "ck_messages_attempts", lambda w: {"attempts": -1}),
    ("messages", "ck_messages_sent_at", lambda w: {"status": "sent"}),
    ("messages", "ck_messages_sent_at", lambda w: {"sent_at": NOW}),
    ("messages", "uq_messages_idempotency", lambda w: "twice"),
    ("secure_links", "ck_secure_links_token_hash", lambda w: {"token_hash": "short"}),
    (
        "secure_links",
        "ck_secure_links_expiry",
        lambda w: {"expires_at": datetime.now(UTC) - timedelta(days=1)},
    ),
    ("secure_links", "ck_secure_links_opened_count", lambda w: {"opened_count": -1}),
    ("secure_links", "uq_secure_links_token_hash", lambda w: "twice"),
    ("audit_log", "ck_audit_log_action", lambda w: {"action": " "}),
    ("audit_log", "ck_audit_log_entity_type", lambda w: {"entity_type": " "}),
    ("call_attempts", "ck_call_attempts_outcome", lambda w: {"outcome": "bogus"}),
]


VALID_TABLES = [
    "clinics", "clinic_settings", "users", "patients", "consents", "test_orders", "documents",
    "report_matches", "corrections", "message_templates", "messages", "secure_links", "audit_log",
    "call_attempts",
]  # fmt: skip


@pytest.mark.parametrize("table", VALID_TABLES)
def test_the_valid_row_for_each_table_is_accepted(
    table: str, conn: psycopg.Connection, world: World
) -> None:
    insert(conn, table, valid_rows(world)[table])


def insert_for_case(
    conn: psycopg.Connection, table: str, base: dict[str, Any], change: dict[str, Any] | str
) -> None:
    """Insert the broken row; "twice" inserts the row two times to hit a UNIQUE rule."""
    if isinstance(change, str):
        insert(conn, table, base)
        insert(conn, table, base)
    elif change.pop("twice", False):
        insert(conn, table, {**base, **change})
        insert(conn, table, {**base, **change})
    else:
        insert(conn, table, {**base, **change})


@pytest.mark.parametrize(
    ("table", "constraint", "breaker"),
    CASES,
    ids=[f"{t}:{c}:{i}" for i, (t, c, _) in enumerate(CASES)],
)
def test_each_rule_rejects_what_it_should(
    table: str, constraint: str, breaker: Break, conn: psycopg.Connection, world: World
) -> None:
    base = valid_rows(world)[table]
    change = breaker(world)
    with pytest.raises((errors.CheckViolation, errors.UniqueViolation)) as info:
        insert_for_case(conn, table, base, change)
    assert info.value.diag.constraint_name == constraint


def test_a_withdrawn_consent_can_be_granted_again(conn: psycopg.Connection, world: World) -> None:
    base = valid_rows(world)["consents"]
    insert(conn, "consents", {**base, "withdrawn_at": NOW, "withdrawn_by": world.user})
    insert(conn, "consents", base)


def test_a_reversed_match_keeps_its_row_and_a_new_confirmation_is_allowed(
    conn: psycopg.Connection, world: World
) -> None:
    base = valid_rows(world)["report_matches"]
    reversed_row = {
        **base, **confirmed(world), "status": "reversed", "reversed_by": world.user,
        "reversed_at": NOW, "reversal_reason": "wrong patient",
    }  # fmt: skip
    insert(conn, "report_matches", reversed_row)
    insert(conn, "report_matches", {**base, **confirmed(world)})


def test_every_check_and_unique_rule_outside_care_tasks_has_a_case(
    conn: psycopg.Connection,
) -> None:
    rows = conn.execute(
        "SELECT k.conname FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid"
        " WHERE c.relnamespace = 'public'::regnamespace AND k.contype IN ('c', 'u')"
        " AND c.relname <> 'care_tasks' AND k.conname NOT LIKE %s",
        ["uq\\_%\\_clinic\\_id\\_id"],
    ).fetchall()
    indexes = conn.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND indexname LIKE 'ux\\_%'"
    ).fetchall()
    required = {r[0] for r in rows} | {r[0] for r in indexes}
    assert required - {name for _, name, _ in CASES} == set()
