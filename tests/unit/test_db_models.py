"""Static checks on the table definitions; no database needed."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    Table,
    UniqueConstraint,
    Uuid,
)

from app.db.models import Base

TABLES = {
    "clinics",
    "clinic_settings",
    "users",
    "patients",
    "consents",
    "test_orders",
    "care_tasks",
    "documents",
    "report_matches",
    "corrections",
    "message_templates",
    "messages",
    "secure_links",
    "audit_log",
    "call_attempts",
}
ALL = sorted(Base.metadata.sorted_tables, key=lambda t: t.name)
TENANT = [t for t in ALL if t.name != "clinics"]


def test_the_table_list_is_the_agreed_fifteen() -> None:
    assert {t.name for t in ALL} == TABLES


@pytest.mark.parametrize("table", ALL, ids=lambda t: t.name)
def test_primary_key_is_a_uuid_id_generated_by_the_database(table: Table) -> None:
    assert [c.name for c in table.primary_key.columns] == ["id"]
    id_column = table.c.id
    assert isinstance(id_column.type, Uuid)
    assert id_column.server_default is not None
    assert "gen_random_uuid()" in str(getattr(id_column.server_default, "arg", ""))


@pytest.mark.parametrize("table", TENANT, ids=lambda t: t.name)
def test_every_tenant_table_has_a_required_clinic_id_referencing_clinics(table: Table) -> None:
    column = table.c.clinic_id
    assert not column.nullable
    assert "clinics.id" in {fk.target_fullname for fk in column.foreign_keys}


def _unique_column_sets(table: Table) -> set[tuple[str, ...]]:
    sets = {
        tuple(c.name for c in con.columns)
        for con in table.constraints
        if isinstance(con, UniqueConstraint)
    }
    sets.add(tuple(c.name for c in table.primary_key.columns))
    return sets


@pytest.mark.parametrize("table", TENANT, ids=lambda t: t.name)
def test_foreign_keys_to_other_tenant_tables_are_composite_on_clinic_id(table: Table) -> None:
    for fk in (c for c in table.constraints if isinstance(c, ForeignKeyConstraint)):
        parent = fk.referred_table
        if parent.name == "clinics":
            continue
        assert next(c.name for c in fk.columns) == "clinic_id", fk.name
        assert next(e.column.name for e in fk.elements) == "clinic_id", fk.name
        assert len(fk.columns) == 2, fk.name
        referred = tuple(e.column.name for e in fk.elements)
        assert referred in _unique_column_sets(parent), f"{fk.name} needs UNIQUE {referred}"


@pytest.mark.parametrize("table", ALL, ids=lambda t: t.name)
def test_every_constraint_and_index_has_a_short_explicit_name(table: Table) -> None:
    named: list[Any] = [
        c
        for c in table.constraints
        if isinstance(
            c, CheckConstraint | ForeignKeyConstraint | UniqueConstraint | PrimaryKeyConstraint
        )
    ]
    named += list(table.indexes)
    for item in named:
        name = item.name
        assert isinstance(name, str), f"unnamed {item!r} on {table.name}"
        assert name, f"unnamed {item!r} on {table.name}"
        assert len(name) <= 63, name


def test_constraint_names_are_unique_across_the_schema() -> None:
    names: list[str] = []
    for table in ALL:
        for con in table.constraints:
            if isinstance(con, CheckConstraint | ForeignKeyConstraint | UniqueConstraint):
                names.append(str(con.name))
        names += [str(i.name) for i in table.indexes if isinstance(i, Index)]
    assert len(names) == len(set(names))


def test_user_phone_is_unique_across_all_clinics() -> None:
    users = Base.metadata.tables["users"]
    assert ("phone",) in _unique_column_sets(users)


def test_care_tasks_has_the_check_constraints_that_mirror_the_task_invariants() -> None:
    names = {
        str(c.name)
        for c in Base.metadata.tables["care_tasks"].constraints
        if isinstance(c, CheckConstraint)
    }
    assert {
        "ck_care_tasks_type_status",
        "ck_care_tasks_type_fields",
        "ck_care_tasks_recurrence_not_blank",
        "ck_care_tasks_close_fields",
        "ck_care_tasks_before_close_valid",
        "ck_care_tasks_close_reason_valid",
        "ck_care_tasks_documents_by_status",
        "ck_care_tasks_acknowledged_state",
        "ck_care_tasks_informed_needs_ack",
    } <= names


def test_care_tasks_stores_status_before_close_and_the_closing_record() -> None:
    columns = set(Base.metadata.tables["care_tasks"].c.keys())
    assert {"status_before_close", "close_reason", "closed_by", "closed_at", "next_step"} <= columns


def test_documents_and_corrections_carry_the_shadow_and_correction_fields() -> None:
    documents = Base.metadata.tables["documents"].c
    assert {"shadow", "model_versions", "sha256"} <= set(documents.keys())
    corrections = Base.metadata.tables["corrections"].c
    assert {"document_id", "field_path", "ocr_value", "staff_value", "edited_by", "at"} <= set(
        corrections.keys()
    )


def test_report_matches_records_candidates_confidence_version_and_reversal() -> None:
    columns = set(Base.metadata.tables["report_matches"].c.keys())
    assert {
        "candidates",
        "confidence",
        "model_version",
        "reversal_reason",
        "reversed_by",
    } <= columns
