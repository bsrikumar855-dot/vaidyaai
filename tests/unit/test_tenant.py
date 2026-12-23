"""``set_clinic`` is the only way the application chooses a clinic for row-level security."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest

from app.db.tenant import InvalidClinicIdError, set_clinic

CLINIC = UUID("0b6f0c0e-5a43-4a4e-8f1c-1d2f3a4b5c6d")


class FakeConnection:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def execute(self, statement: Any, parameters: Any = None, /) -> object:
        self.calls.append((str(statement), parameters))
        return object()


def test_sets_the_clinic_for_this_transaction_only() -> None:
    connection = FakeConnection()
    set_clinic(connection, CLINIC)
    # The third argument must stay true: false would last for the whole session, and a pooled
    # connection would carry one clinic's id into the next request.
    assert connection.calls == [
        ("SELECT set_config('app.clinic_id', :clinic_id, true)", {"clinic_id": str(CLINIC)})
    ]


def test_accepts_a_uuid_or_its_canonical_text_and_passes_lowercase_text() -> None:
    connection = FakeConnection()
    set_clinic(connection, str(CLINIC).upper())
    set_clinic(connection, uuid4())
    assert connection.calls[0][1] == {"clinic_id": str(CLINIC)}
    assert len(connection.calls) == 2


@pytest.mark.parametrize(
    "value",
    [
        "",
        " ",
        "not-a-uuid",
        "0b6f0c0e5a434a4e8f1c1d2f3a4b5c6d",  # no dashes
        "{0b6f0c0e-5a43-4a4e-8f1c-1d2f3a4b5c6d}",
        "urn:uuid:0b6f0c0e-5a43-4a4e-8f1c-1d2f3a4b5c6d",
        "0b6f0c0e-5a43-4a4e-8f1c-1d2f3a4b5c6d ",
        "0b6f0c0e-5a43-4a4e-8f1c-1d2f3a4b5c6d'; DROP TABLE patients; --",
        "00000000-0000-0000-0000-00000000000g",
        None,
        123,
        b"0b6f0c0e-5a43-4a4e-8f1c-1d2f3a4b5c6d",
    ],
)
def test_rejects_anything_that_is_not_a_canonical_uuid(value: Any) -> None:
    connection = FakeConnection()
    with pytest.raises(InvalidClinicIdError):
        set_clinic(connection, value)
    assert connection.calls == []
