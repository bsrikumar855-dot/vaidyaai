"""Rows to domain objects. Every Task built from stored data goes through the constructor."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Protocol

from app.domain.status_engine import CloseReason, InvalidTaskError, Status, Task, TaskType


class CareTaskRow(Protocol):
    """What the loader reads: an ORM CareTask or a SQLAlchemy Row, by column name."""

    type: str
    status: str
    due_from: date | None
    due_to: date | None
    expected_by: date | None
    confirmed_documents: int
    acknowledged: bool
    patient_informed: bool
    recurrence: str | None
    status_before_close: str | None
    close_reason: str | None


def _enum[E: StrEnum](kind: type[E], field: str, value: str) -> E:
    try:
        return kind(value)
    except ValueError:
        raise InvalidTaskError(f"stored {field} is not a known value") from None


def _optional_enum[E: StrEnum](kind: type[E], field: str, value: str | None) -> E | None:
    return None if value is None else _enum(kind, field, value)


def task_from_row(row: CareTaskRow) -> Task:
    """Build the Task for a stored row; raises InvalidTaskError if the row is not a valid task."""
    return Task(
        type=_enum(TaskType, "type", row.type),
        status=_enum(Status, "status", row.status),
        due_from=row.due_from,
        due_to=row.due_to,
        expected_by=row.expected_by,
        confirmed_documents=row.confirmed_documents,
        acknowledged=row.acknowledged,
        patient_informed=row.patient_informed,
        recurrence=row.recurrence,
        status_before_close=_optional_enum(Status, "status_before_close", row.status_before_close),
        close_reason=_optional_enum(CloseReason, "close_reason", row.close_reason),
    )
