"""When no clinic is set, nothing is visible and nothing can be written; audit and compliance
columns are out of the application role's reach; a pooled connection never carries a clinic over.
"""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest
from psycopg import errors
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool

from app.db.tenant import set_clinic
from tests.integration.alembic_helpers import app_url
from tests.integration.conftest import TwoTenants, connect_app, connect_migrator
from tests.integration.tenancy import use_clinic
from tests.integration.tenant_factories import FACTORIES, without_returning
from tests.integration.test_rls_catalog import EXPECTED_TABLE_PRIVILEGES

pytestmark = pytest.mark.integration

TABLES = list(FACTORIES)
CONNECTORS = {"app": connect_app, "migrator": connect_migrator}


def count(conn: psycopg.Connection, table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608 - fixed names
    assert row is not None
    value = row[0]
    assert isinstance(value, int)
    return value


@pytest.mark.parametrize("role", sorted(CONNECTORS))
@pytest.mark.parametrize("table", TABLES)
def test_no_clinic_set_means_no_rows(table: str, role: str, two_tenants: TwoTenants) -> None:
    with CONNECTORS[role](two_tenants.settings) as conn:
        assert conn.execute("SELECT current_setting('app.clinic_id', true)").fetchone() in (
            (None,),
            ("",),
        )
        assert count(conn, table) == 0


@pytest.mark.parametrize("role", sorted(CONNECTORS))
@pytest.mark.parametrize("table", TABLES)
def test_an_empty_setting_left_by_an_earlier_transaction_means_no_rows(
    table: str, role: str, two_tenants: TwoTenants
) -> None:
    with CONNECTORS[role](two_tenants.settings) as conn:
        use_clinic(conn, two_tenants.clinic_a)
        assert count(conn, table) >= 1  # the clinic really is set, and it has rows
        conn.commit()
        # The setting is now empty text, not NULL: the policy must treat both as "no clinic".
        assert conn.execute("SELECT current_setting('app.clinic_id', true)").fetchone() in (
            (None,),
            ("",),
        )
        assert count(conn, table) == 0


@pytest.mark.parametrize("role", sorted(CONNECTORS))
@pytest.mark.parametrize("table", TABLES)
def test_a_setting_that_is_not_a_uuid_gives_an_error_never_rows(
    table: str, role: str, two_tenants: TwoTenants
) -> None:
    with CONNECTORS[role](two_tenants.settings) as conn:
        use_clinic(conn, "not-a-uuid")
        with pytest.raises(errors.InvalidTextRepresentation):
            count(conn, table)


@pytest.mark.parametrize("role", sorted(CONNECTORS))
@pytest.mark.parametrize("table", TABLES)
def test_inserts_fail_when_no_clinic_is_set(table: str, role: str, two_tenants: TwoTenants) -> None:
    holds_insert = role == "migrator" or "INSERT" in EXPECTED_TABLE_PRIVILEGES[table]
    reason = "row-level security" if holds_insert else "permission denied"
    with (
        CONNECTORS[role](two_tenants.settings) as conn,
        pytest.raises(errors.InsufficientPrivilege, match=reason),
        without_returning(),
    ):
        FACTORIES[table](conn, two_tenants.clinic_a, dict(two_tenants.made_a))


# ---------------------------------------------------------------- audit_log


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET action = 'changed'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
def test_the_application_role_cannot_change_or_remove_audit_rows(
    statement: str, two_tenants: TwoTenants
) -> None:
    with connect_app(two_tenants.settings) as conn:
        use_clinic(conn, two_tenants.clinic_a)  # the right clinic, and still refused
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(statement)


def test_the_application_role_can_append_and_read_audit_rows(two_tenants: TwoTenants) -> None:
    with connect_app(two_tenants.settings) as conn:
        use_clinic(conn, two_tenants.clinic_a)
        FACTORIES["audit_log"](conn, two_tenants.clinic_a, {})
        assert count(conn, "audit_log") == 2
        conn.rollback()


# ---------------------------------------------------------------- column-level grants


def update_as_app(two: TwoTenants, table: str, assignment: str) -> None:
    with connect_app(two.settings) as conn:
        use_clinic(conn, two.clinic_a)
        conn.execute(f"UPDATE {table} SET {assignment}")  # noqa: S608 - fixed test strings
        conn.rollback()


def test_a_consent_can_be_withdrawn(two_tenants: TwoTenants) -> None:
    made = two_tenants.made_a
    update_as_app(
        two_tenants, "consents", f"withdrawn_at = now(), withdrawn_by = '{made['users']}'"
    )


@pytest.mark.parametrize(
    "column",
    [
        "id",
        "clinic_id",
        "patient_id",
        "channel",
        "purpose",
        "notice_version",
        "given_at",
        "recorded_by",
    ],
)
def test_no_other_consent_column_can_be_changed(column: str, two_tenants: TwoTenants) -> None:
    with pytest.raises(errors.InsufficientPrivilege):
        update_as_app(two_tenants, "consents", f"{column} = {column}")


def test_non_compliance_clinic_settings_can_be_changed(two_tenants: TwoTenants) -> None:
    update_as_app(two_tenants, "clinic_settings", "matching_paused = true, updated_at = now()")


@pytest.mark.parametrize(
    "column",
    [
        "docintel_mode",
        "training_export_enabled",
        "model_improvement_agreement_signed",
        "id",
        "clinic_id",
    ],
)
def test_compliance_switches_cannot_be_changed_by_the_application_role(
    column: str, two_tenants: TwoTenants
) -> None:
    with pytest.raises(errors.InsufficientPrivilege):
        update_as_app(two_tenants, "clinic_settings", f"{column} = {column}")


def test_the_migration_role_can_change_a_compliance_switch(two_tenants: TwoTenants) -> None:
    """Operations flip these for now, through the migration role."""
    with connect_migrator(two_tenants.settings) as conn:
        use_clinic(conn, two_tenants.clinic_a)
        conn.execute(
            "UPDATE clinic_settings SET model_improvement_agreement_signed = true,"
            " docintel_mode = 'shadow'"
        )
        conn.rollback()


# ---------------------------------------------------------------- pooled connections


@pytest.mark.parametrize("how_it_ends", ["commit", "rollback"])
def test_a_pooled_connection_does_not_carry_a_clinic_into_the_next_transaction(
    how_it_ends: str, two_tenants: TwoTenants
) -> None:
    engine = create_engine(
        app_url(two_tenants.settings), poolclass=QueuePool, pool_size=1, max_overflow=0
    )
    patients_a = text("SELECT count(*) FROM patients")
    try:
        with engine.connect() as first:
            pid_first = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
            set_clinic(first, two_tenants.clinic_a)
            assert first.execute(patients_a).scalar_one() == 1
            if how_it_ends == "commit":
                first.commit()
            else:
                first.rollback()

        with engine.connect() as second:
            assert second.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid_first
            leftover = second.execute(text("SELECT current_setting('app.clinic_id', true)"))
            assert leftover.scalar_one() in (None, "")
            assert second.execute(patients_a).scalar_one() == 0
    finally:
        engine.dispose()


def test_the_clinic_id_helper_works_through_sqlalchemy_as_the_application_role(
    two_tenants: TwoTenants,
) -> None:
    engine = create_engine(app_url(two_tenants.settings))
    try:
        with engine.connect() as conn:
            set_clinic(conn, UUID(str(two_tenants.clinic_b)))
            ids = conn.execute(text("SELECT id FROM patients")).scalars().all()
            assert ids == [two_tenants.made_b["patients"]]
    finally:
        engine.dispose()
