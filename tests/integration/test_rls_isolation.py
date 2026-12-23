"""Clinic B cannot see, change, delete or create rows of clinic A, in any table, as either role."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import psycopg
import pytest
from psycopg import errors, sql

from tests.integration.conftest import TwoTenants, connect_app, connect_migrator
from tests.integration.tenancy import use_clinic
from tests.integration.tenant_factories import FACTORIES, without_returning
from tests.integration.test_rls_catalog import EXPECTED_TABLE_PRIVILEGES, EXPECTED_UPDATE_COLUMNS

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

pytestmark = pytest.mark.integration

TABLES = list(FACTORIES)
ROLES = {"app": connect_app, "migrator": connect_migrator}
# A column to "touch" with UPDATE ... SET col = col, per table.
TOUCH = {
    "clinics": "name",
    "clinic_settings": "matching_paused",
    "users": "full_name",
    "patients": "full_name",
    "consents": "withdrawn_at",
    "test_orders": "ordered_on",
    "care_tasks": "confirmed_documents",
    "documents": "storage_key",
    "report_matches": "status",
    "corrections": "staff_value",
    "message_templates": "body",
    "messages": "body",
    "secure_links": "opened_count",
    "audit_log": "action",
    "call_attempts": "note",
}


@pytest.fixture(params=sorted(ROLES))
def role(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def conn(role: str, two_tenants: TwoTenants) -> Iterator[psycopg.Connection]:
    connect: Callable[[Any], psycopg.Connection] = ROLES[role]
    with connect(two_tenants.settings) as connection:
        yield connection
        connection.rollback()


def snapshot(two: TwoTenants, table: str, row_id: Any, clinic: Any) -> Any:
    """The row as clinic ``clinic`` sees it, read as the migration role."""
    with connect_migrator(two.settings) as admin:
        use_clinic(admin, clinic)
        row = admin.execute(
            sql.SQL("SELECT to_jsonb(t) FROM {} t WHERE id = %s").format(sql.Identifier(table)),
            [row_id],
        ).fetchone()
    return None if row is None else row[0]


def test_the_registry_has_a_factory_for_every_table(schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        rows = admin.execute(
            "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
            " AND relkind = 'r' AND relname <> 'alembic_version'"
        ).fetchall()
    assert {r[0] for r in rows} == set(FACTORIES)


@pytest.mark.parametrize("table", TABLES)
def test_a_clinic_sees_its_own_row_and_not_the_neighbours(
    table: str, conn: psycopg.Connection, two_tenants: TwoTenants
) -> None:
    mine, theirs = two_tenants.made_a[table], two_tenants.made_b[table]
    query = sql.SQL("SELECT id FROM {} WHERE id = ANY(%s)").format(sql.Identifier(table))
    use_clinic(conn, two_tenants.clinic_a)
    assert [r[0] for r in conn.execute(query, [[mine, theirs]]).fetchall()] == [mine]
    use_clinic(conn, two_tenants.clinic_b)
    assert [r[0] for r in conn.execute(query, [[mine, theirs]]).fetchall()] == [theirs]


@pytest.mark.parametrize("table", TABLES)
def test_b_cannot_select_a_row_by_id_or_by_clinic(
    table: str, conn: psycopg.Connection, two_tenants: TwoTenants
) -> None:
    key = "id" if table == "clinics" else "clinic_id"
    use_clinic(conn, two_tenants.clinic_b)
    for column, value in (("id", two_tenants.made_a[table]), (key, two_tenants.clinic_a)):
        query = sql.SQL("SELECT count(*) FROM {} WHERE {} = %s").format(
            sql.Identifier(table), sql.Identifier(column)
        )
        row = conn.execute(query, [value]).fetchone()
        assert row is not None
        assert row[0] == 0, f"{table}.{column}"


def may_update(role: str, table: str) -> bool:
    """Whether ``role`` holds the UPDATE privilege the test uses, so only the policy can stop it."""
    return (
        role == "migrator"
        or "UPDATE" in EXPECTED_TABLE_PRIVILEGES[table]
        or TOUCH[table] in EXPECTED_UPDATE_COLUMNS.get(table, set())
    )


@pytest.mark.parametrize("table", TABLES)
def test_b_cannot_update_a_row(
    table: str, role: str, conn: psycopg.Connection, two_tenants: TwoTenants
) -> None:
    target = two_tenants.made_a[table]
    before = snapshot(two_tenants, table, target, two_tenants.clinic_a)
    column = sql.Identifier(TOUCH[table])
    query = sql.SQL("UPDATE {} SET {} = {} WHERE id = %s").format(
        sql.Identifier(table), column, column
    )
    use_clinic(conn, two_tenants.clinic_b)
    if may_update(role, table):
        # The privilege is held, so zero rows can only be the policy at work.
        assert conn.execute(query, [target]).rowcount == 0
    else:
        with pytest.raises(errors.InsufficientPrivilege, match="permission denied"):
            conn.execute(query, [target])
    conn.rollback()
    assert snapshot(two_tenants, table, target, two_tenants.clinic_a) == before


@pytest.mark.parametrize("table", TABLES)
def test_the_update_statement_does_work_for_the_owning_clinic_as_migrator(
    table: str, two_tenants: TwoTenants
) -> None:
    """Positive control: the statement above is real, so zero rows means the policy held."""
    column = sql.Identifier(TOUCH[table])
    query = sql.SQL("UPDATE {} SET {} = {} WHERE id = %s").format(
        sql.Identifier(table), column, column
    )
    with connect_migrator(two_tenants.settings) as admin:
        use_clinic(admin, two_tenants.clinic_a)
        assert admin.execute(query, [two_tenants.made_a[table]]).rowcount == 1
        admin.rollback()


@pytest.mark.parametrize("table", TABLES)
def test_b_cannot_delete_a_row(
    table: str, role: str, conn: psycopg.Connection, two_tenants: TwoTenants
) -> None:
    target = two_tenants.made_a[table]
    before = snapshot(two_tenants, table, target, two_tenants.clinic_a)
    query = sql.SQL("DELETE FROM {} WHERE id = %s").format(sql.Identifier(table))
    use_clinic(conn, two_tenants.clinic_b)
    if role == "migrator":
        # The migration role holds DELETE, so only the policy can make this zero.
        assert conn.execute(query, [target]).rowcount == 0
    else:
        with pytest.raises(errors.InsufficientPrivilege, match="permission denied"):
            conn.execute(query, [target])  # the application role has no DELETE on any table
    conn.rollback()
    assert snapshot(two_tenants, table, target, two_tenants.clinic_a) == before


@pytest.mark.parametrize("table", TABLES)
def test_b_cannot_insert_a_row_for_a(
    table: str, role: str, conn: psycopg.Connection, two_tenants: TwoTenants
) -> None:
    """Each factory builds a valid row; the only thing wrong is the clinic it names."""
    made = dict(two_tenants.made_a)
    use_clinic(conn, two_tenants.clinic_b)
    holds_insert = role == "migrator" or "INSERT" in EXPECTED_TABLE_PRIVILEGES[table]
    reason = "row-level security" if holds_insert else "permission denied"
    # Plain INSERT: with RETURNING, the SELECT side of the policy would refuse the row first and
    # hide a missing WITH CHECK.
    with pytest.raises(errors.InsufficientPrivilege, match=reason), without_returning():
        FACTORIES[table](conn, two_tenants.clinic_a, made)


@pytest.mark.parametrize("table", TABLES)
def test_a_clinic_cannot_move_its_own_row_to_another_clinic(
    table: str, role: str, conn: psycopg.Connection, two_tenants: TwoTenants
) -> None:
    """USING lets clinic A reach its row; WITH CHECK must stop the new clinic being B."""
    key = "id" if table == "clinics" else "clinic_id"
    target = two_tenants.made_a[table]
    before = snapshot(two_tenants, table, target, two_tenants.clinic_a)
    query = sql.SQL("UPDATE {} SET {} = %s WHERE id = %s").format(
        sql.Identifier(table), sql.Identifier(key)
    )
    holds_update = role == "migrator" or "UPDATE" in EXPECTED_TABLE_PRIVILEGES[table]
    reason = "row-level security" if holds_update else "permission denied"
    use_clinic(conn, two_tenants.clinic_a)
    with pytest.raises(errors.InsufficientPrivilege, match=reason):
        conn.execute(query, [two_tenants.clinic_b, target])
    conn.rollback()
    assert snapshot(two_tenants, table, target, two_tenants.clinic_a) == before
