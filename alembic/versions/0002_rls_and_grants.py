"""Row-level security on every table, and least-privilege grants for the application role.

Tenant isolation lives here. Every table is ENABLEd and FORCEd for row-level security, so the
policy applies to the table owner (the migration role) as well as to the application role. The
policy compares the row's clinic with the transaction-local setting ``app.clinic_id``, which the
application sets from the verified token through ``app.db.tenant.set_clinic``:

  * no setting, or an empty one, gives NULL, so no row matches and no row can be written;
  * a setting that is not a UUID makes the cast fail, so the query errors instead of returning rows.

The application role is named by the environment variable DB_APP_ROLE. There is no default: the
migration stops if it is unset, and the name is quoted as an identifier.

Revision ID: 0002
Revises: 0001
"""

import os

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# (table, column that holds the clinic). The clinics table is its own tenant: its key is its id.
TENANT_TABLES = (
    ("clinics", "id"),
    ("clinic_settings", "clinic_id"),
    ("users", "clinic_id"),
    ("patients", "clinic_id"),
    ("consents", "clinic_id"),
    ("test_orders", "clinic_id"),
    ("care_tasks", "clinic_id"),
    ("documents", "clinic_id"),
    ("report_matches", "clinic_id"),
    ("corrections", "clinic_id"),
    ("message_templates", "clinic_id"),
    ("messages", "clinic_id"),
    ("secure_links", "clinic_id"),
    ("audit_log", "clinic_id"),
    ("call_attempts", "clinic_id"),
)

# NULLIF turns the empty text left behind by an earlier transaction into NULL before the cast.
CLINIC_TEST = "{column} = NULLIF(current_setting('app.clinic_id', true), '')::uuid"

# What the application role may do ({role} is replaced by the quoted role name). Nothing is
# granted to PUBLIC. There is no DELETE, TRUNCATE, REFERENCES or TRIGGER on any table.
GRANTS = (
    "GRANT SELECT ON clinics TO {role}",
    # Compliance switches (docintel_mode, training_export_enabled,
    # model_improvement_agreement_signed) are not updatable by the application role: operations
    # change them through the migration role until there is an admin flow.
    "GRANT SELECT ON clinic_settings TO {role}",
    "GRANT UPDATE (matching_paused, updated_at) ON clinic_settings TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON users TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON patients TO {role}",
    # Consent rows are evidence: once given, only the withdrawal columns may change.
    "GRANT SELECT, INSERT ON consents TO {role}",
    "GRANT UPDATE (withdrawn_at, withdrawn_by) ON consents TO {role}",
    "GRANT SELECT, INSERT ON test_orders TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON care_tasks TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON documents TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON report_matches TO {role}",
    "GRANT SELECT, INSERT ON corrections TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON message_templates TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON messages TO {role}",
    "GRANT SELECT, INSERT, UPDATE ON secure_links TO {role}",
    # The audit trail is append-only for the application role.
    "GRANT SELECT, INSERT ON audit_log TO {role}",
    "GRANT SELECT, INSERT ON call_attempts TO {role}",
)

ALL_TABLES = (*(table for table, _ in TENANT_TABLES), "alembic_version")


def app_role() -> str:
    """The quoted name of the application role, from DB_APP_ROLE (no default)."""
    name = os.environ.get("DB_APP_ROLE", "").strip()
    if not name:
        raise RuntimeError(
            "DB_APP_ROLE is not set. Name the application role the grants are for "
            "(see .env.example); there is no default."
        )
    preparer = op.get_bind().dialect.identifier_preparer
    return str(preparer.quote_identifier(name))


def upgrade() -> None:
    role = app_role()
    connection = op.get_bind()

    for table, column in TENANT_TABLES:
        test = CLINIC_TEST.format(column=column)
        connection.exec_driver_sql(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        connection.exec_driver_sql(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        connection.exec_driver_sql(
            f"CREATE POLICY tenant_isolation ON {table} FOR ALL USING ({test}) WITH CHECK ({test})"
        )

    for table in ALL_TABLES:
        connection.exec_driver_sql(f"REVOKE ALL ON {table} FROM PUBLIC")
        connection.exec_driver_sql(f"REVOKE ALL ON {table} FROM {role}")
    for grant in GRANTS:
        connection.exec_driver_sql(grant.format(role=role))


def downgrade() -> None:
    role = app_role()
    connection = op.get_bind()

    for table in ALL_TABLES:
        connection.exec_driver_sql(f"REVOKE ALL ON {table} FROM {role}")
    for table, _ in reversed(TENANT_TABLES):
        connection.exec_driver_sql(f"DROP POLICY tenant_isolation ON {table}")
        connection.exec_driver_sql(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        connection.exec_driver_sql(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
