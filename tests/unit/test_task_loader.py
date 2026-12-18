from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest

from app.db.loaders import task_from_row
from app.domain.status_engine import CloseReason, InvalidTaskError, Status, Task, TaskType
from tests.unit.test_status_engine import INVALID_TASKS, MATRIX


@dataclass
class Row:
    """Stands in for an ORM object or a SQLAlchemy Row: attribute access by column name."""

    type: str
    status: str
    due_from: date | None = None
    due_to: date | None = None
    expected_by: date | None = None
    confirmed_documents: int = 0
    acknowledged: bool = False
    patient_informed: bool = False
    recurrence: str | None = None
    status_before_close: str | None = None
    close_reason: str | None = None


def row_of(task: Task) -> Row:
    return Row(
        type=str(task.type),
        status=str(task.status),
        due_from=task.due_from,
        due_to=task.due_to,
        expected_by=task.expected_by,
        confirmed_documents=task.confirmed_documents,
        acknowledged=task.acknowledged,
        patient_informed=task.patient_informed,
        recurrence=task.recurrence,
        status_before_close=None
        if task.status_before_close is None
        else str(task.status_before_close),
        close_reason=None if task.close_reason is None else str(task.close_reason),
    )


@pytest.mark.parametrize(("task"), [t for _, t, _, _ in MATRIX], ids=[i for i, *_ in MATRIX])
def test_every_engine_state_round_trips_through_the_loader(task: Task) -> None:
    assert task_from_row(row_of(task)) == task


def test_recurring_review_round_trips() -> None:
    task = Task(
        type=TaskType.REVIEW,
        status=Status.DUE,
        due_from=date(2026, 3, 10),
        due_to=date(2026, 3, 20),
        recurrence="every 3 months",
    )
    assert task_from_row(row_of(task)) == task


def _kwargs_to_row(kwargs: dict[str, Any]) -> Row:
    values: dict[str, Any] = dict(kwargs)
    for key in ("type", "status", "status_before_close", "close_reason"):
        if values.get(key) is not None:
            values[key] = str(values[key])
    return Row(**values)


# Rows whose problem is a Python type the database column cannot hold are not loader cases.
# (Plain strings are such a type: the loader turns stored text into enums before it builds a Task.)
PYTHON_ONLY = {
    "review due_from is a datetime",
    "investigation expected_by is a datetime",
    "review recurrence not a string",
    "boolean documents",
    "fractional documents",
    "status is a plain string, even a valid one",
    "status_before_close is a plain string, even a valid one",
}


@pytest.mark.parametrize(
    "kwargs",
    [k for name, k in INVALID_TASKS if name not in PYTHON_ONLY],
    ids=[n for n, _ in INVALID_TASKS if n not in PYTHON_ONLY],
)
def test_invalid_rows_raise_through_the_constructor(kwargs: dict[str, Any]) -> None:
    with pytest.raises(InvalidTaskError):
        task_from_row(_kwargs_to_row(kwargs))


@pytest.mark.parametrize("field", ["type", "status", "status_before_close", "close_reason"])
def test_unknown_enum_text_raises_invalid_task(field: str) -> None:
    row = row_of(
        Task(
            type=TaskType.REVIEW,
            status=Status.CLOSED,
            due_from=date(2026, 3, 10),
            due_to=date(2026, 3, 20),
            status_before_close=Status.DUE,
            close_reason=CloseReason.DECLINED,
        )
    )
    setattr(row, field, "bogus")
    with pytest.raises(InvalidTaskError, match=field):
        task_from_row(row)
