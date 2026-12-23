"""What the catalog says: RLS on every table, the policy text, the grant matrix, role limits."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from psycopg import errors, sql

from tests.integration.conftest import TwoTenants, connect_app, connect_migrator
from tests.integration.tenancy import use_clinic
from tests.integration.tenant_factories import FACTORIES

pytestmark = pytest.mark.integration

TABLES = list(FACTORIES)
PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")

# What the application role may do. Everything not listed is refused. No DELETE or TRUNCATE.
EXPECTED_TABLE_PRIVILEGES: dict[str, set[str]] = {
    "clinics": {"SELECT"},
    "clinic_settings": {"SELECT"},  # UPDATE only on the columns below
    "users": {"SELECT", "INSERT", "UPDATE"},
    "patients": {"SELECT", "INSERT", "UPDATE"},
    "consents": {"SELECT", "INSERT"},  # UPDATE only on the withdrawal columns
    "test_orders": {"SELECT", "INSERT"},
    "care_tasks": {"SELECT", "INSERT", "UPDATE"},
    "documents": {"SELECT", "INSERT", "UPDATE"},
    "report_matches": {"SELECT", "INSERT", "UPDATE"},
    "corrections": {"SELECT", "INSERT"},
    "message_templates": {"SELECT", "INSERT", "UPDATE"},
    "messages": {"SELECT", "INSERT", "UPDATE"},
    "secure_links": {"SELECT", "INSERT", "UPDATE"},
    "audit_log": {"SELECT", "INSERT"},
    "call_attempts": {"SELECT", "INSERT"},
    "alembic_version": set(),
}
# Tables where UPDATE is granted per column: the columns the application role may change.
EXPECTED_UPDATE_COLUMNS: dict[str, set[str]] = {
    "consents": {"withdrawn_at", "withdrawn_by"},
    # docintel_mode (shadow), training_export_enabled and
    # model_improvement_agreement_signed are compliance switches: operations only, via the
    # migration role, until there is an admin flow.
    "clinic_settings": {"matching_paused", "updated_at"},
}

# Postgres's own rendering of the policy expression (a different spelling would not match).
POLICY_EXPRESSION = (
    "({key} = (NULLIF(current_setting('app.clinic_id'::text, true), ''::text))::uuid)"
)


def rls_problems(conn: psycopg.Connection) -> list[str]:
    """Every table that lacks RLS, FORCE, a policy, the tenant column or the exact policy text."""
    problems: list[str] = []
    tables = conn.execute(
        "SELECT c.oid, c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
        " WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')"
        " AND c.relname <> 'alembic_version' ORDER BY 2"
    ).fetchall()
    for oid, name, enabled, forced in tables:
        key = "id" if name == "clinics" else "clinic_id"
        column = conn.execute(
            "SELECT 1 FROM pg_attribute WHERE attrelid = %s AND attname = %s AND NOT attisdropped"
            " AND attnotnull",
            [oid, key],
        ).fetchone()
        if column is None:
            problems.append(f"{name}: no NOT NULL {key} column")
        if not enabled:
            problems.append(f"{name}: row level security is not enabled")
        if not forced:
            problems.append(f"{name}: row level security is not forced")
        policies = conn.execute(
            "SELECT polname, polcmd, polroles::text, pg_get_expr(polqual, polrelid),"
            " pg_get_expr(polwithcheck, polrelid) FROM pg_policy WHERE polrelid = %s",
            [oid],
        ).fetchall()
        if not policies:
            problems.append(f"{name}: no policy")
        expected = POLICY_EXPRESSION.format(key=key)
        for polname, command, roles, using, check in policies:
            if command != "*":
                problems.append(f"{name}.{polname}: not FOR ALL")
            if roles != "{0}":
                problems.append(f"{name}.{polname}: limited to some roles")
            if using != expected:
                problems.append(f"{name}.{polname}: USING is {using!r}")
            if check != expected:
                problems.append(f"{name}.{polname}: WITH CHECK is {check!r}")
    return problems


def test_every_table_has_forced_row_level_security_and_the_tenant_policy(schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        assert rls_problems(admin) == []


def test_a_table_without_row_level_security_is_reported(schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        admin.execute("CREATE TABLE unprotected (id uuid, clinic_id uuid NOT NULL)")
        problems = rls_problems(admin)
        admin.rollback()
    assert "unprotected: row level security is not enabled" in problems
    assert "unprotected: row level security is not forced" in problems
    assert "unprotected: no policy" in problems


def test_a_policy_that_does_not_use_the_clinic_setting_is_reported(schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        admin.execute("CREATE TABLE leaky (id uuid, clinic_id uuid NOT NULL)")
        admin.execute("ALTER TABLE leaky ENABLE ROW LEVEL SECURITY")
        admin.execute("ALTER TABLE leaky FORCE ROW LEVEL SECURITY")
        admin.execute("CREATE POLICY open ON leaky USING (true) WITH CHECK (true)")
        problems = rls_problems(admin)
        admin.rollback()
    assert any(p.startswith("leaky.open: USING") for p in problems)
    assert any(p.startswith("leaky.open: WITH CHECK") for p in problems)


# ---------------------------------------------------------------- grants


def test_the_expected_grants_cover_every_table(schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        rows = admin.execute(
            "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
            " AND relkind IN ('r', 'p')"
        ).fetchall()
    assert {r[0] for r in rows} == set(EXPECTED_TABLE_PRIVILEGES)


@pytest.mark.parametrize("table", sorted(EXPECTED_TABLE_PRIVILEGES))
def test_the_application_role_has_exactly_the_expected_table_privileges(
    table: str, schema_db: Any
) -> None:
    granted = {}
    with connect_migrator(schema_db) as admin:
        for privilege in PRIVILEGES:
            row = admin.execute(
                "SELECT has_table_privilege(%s, %s, %s)", [schema_db.app_role, table, privilege]
            ).fetchone()
            assert row is not None
            granted[privilege] = row[0]
    assert {p for p, yes in granted.items() if yes} == EXPECTED_TABLE_PRIVILEGES[table]


@pytest.mark.parametrize("table", sorted(EXPECTED_TABLE_PRIVILEGES))
def test_update_is_granted_on_exactly_the_expected_columns(table: str, schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        columns = [
            r[0]
            for r in admin.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0"
                " AND NOT attisdropped",
                [f"public.{table}"],
            ).fetchall()
        ]
        updatable = set()
        for column in columns:
            row = admin.execute(
                "SELECT has_column_privilege(%s, %s::regclass, %s, 'UPDATE')",
                [schema_db.app_role, f"public.{table}", column],
            ).fetchone()
            assert row is not None
            if row[0]:
                updatable.add(column)
    if "UPDATE" in EXPECTED_TABLE_PRIVILEGES[table]:
        assert updatable == set(columns)
    else:
        assert updatable == EXPECTED_UPDATE_COLUMNS.get(table, set())


def test_nothing_is_granted_to_public(schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        rows = admin.execute(
            "SELECT c.relname, a.privilege_type FROM pg_class c,"
            " LATERAL aclexplode(c.relacl) a"
            " WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')"
            " AND a.grantee = 0"
        ).fetchall()
    assert rows == []


# ---------------------------------------------------------------- the application role's limits


def test_the_application_role_is_not_privileged_and_owns_nothing(schema_db: Any) -> None:
    with connect_migrator(schema_db) as admin:
        role = admin.execute(
            "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles"
            " WHERE rolname = %s",
            [schema_db.app_role],
        ).fetchone()
        owned = admin.execute(
            "SELECT relname FROM pg_class WHERE relowner = %s::regrole::oid"
            " AND relnamespace = 'public'::regnamespace",
            [schema_db.app_role],
        ).fetchall()
        schema_owner = admin.execute(
            "SELECT nspowner = %s::regrole::oid FROM pg_namespace WHERE nspname = 'public'",
            [schema_db.app_role],
        ).fetchone()
    assert role == (False, False, False, False)
    assert owned == []
    assert schema_owner == (False,)


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("statement", ["DISABLE", "NO FORCE", "ENABLE"])
def test_the_application_role_cannot_change_row_level_security(
    table: str, statement: str, schema_db: Any
) -> None:
    with connect_app(schema_db) as app, pytest.raises(errors.InsufficientPrivilege):
        app.execute(f"ALTER TABLE {table} {statement} ROW LEVEL SECURITY")


def test_the_application_role_cannot_drop_a_policy(schema_db: Any) -> None:
    with connect_app(schema_db) as app, pytest.raises(errors.InsufficientPrivilege):
        app.execute("DROP POLICY tenant_isolation ON patients")


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("role", ["app", "migrator"])
def test_turning_row_security_off_does_not_expose_another_clinic(
    table: str, role: str, two_tenants: TwoTenants
) -> None:
    """Either Postgres refuses the query or it returns nothing of clinic A's."""
    connect = connect_app if role == "app" else connect_migrator
    key = "id" if table == "clinics" else "clinic_id"
    with connect(two_tenants.settings) as conn:
        use_clinic(conn, two_tenants.clinic_b)
        conn.execute("SET row_security = off")
        try:
            query = sql.SQL("SELECT count(*) FROM {} WHERE {} = %s").format(
                sql.Identifier(table), sql.Identifier(key)
            )
            row = conn.execute(query, [two_tenants.clinic_a]).fetchone()
        except (errors.InsufficientPrivilege, errors.ConfigurationLimitExceeded):
            return
        assert row == (0,)
