"""Choosing the clinic for row-level security.

Every table's policy compares its clinic with ``app.clinic_id``. This module is the one place that
sets it. The id comes from the verified token, never from a request body, and the setting lasts for
the current transaction only, so a pooled connection never carries it into the next request.
"""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import TextClause, text

# The third argument must be true: it makes the setting transaction-local. False would keep it for
# the whole session, and the next request on the same pooled connection would act as this clinic.
_SET_CLINIC = text("SELECT set_config('app.clinic_id', :clinic_id, true)")


class InvalidClinicIdError(ValueError):
    """The clinic id is not a canonical UUID."""


class _Executor(Protocol):
    """A SQLAlchemy ``Connection`` or ``Session``."""

    def execute(self, statement: TextClause, parameters: dict[str, str], /) -> object: ...


def _canonical(clinic_id: Any) -> str:
    if isinstance(clinic_id, UUID):
        return str(clinic_id)
    if not isinstance(clinic_id, str):
        raise InvalidClinicIdError("clinic id must be a UUID or its text form")
    try:
        parsed = UUID(clinic_id)
    except ValueError:
        raise InvalidClinicIdError("clinic id is not a UUID") from None
    # UUID() also takes braces, urn: prefixes and dashless text; accept only the canonical form.
    if str(parsed) != clinic_id.lower():
        raise InvalidClinicIdError("clinic id is not in canonical UUID form")
    return str(parsed)


def set_clinic(connection: _Executor, clinic_id: UUID | str) -> None:
    """Make the rest of this transaction act as ``clinic_id``.

    SQLAlchemy opens the transaction on the first statement, so this works as the first call on a
    fresh connection or session. On an AUTOCOMMIT connection the setting would vanish at once; the
    policy then sees no clinic and returns nothing, so that mistake fails closed.
    """
    value = _canonical(clinic_id)
    connection.execute(_SET_CLINIC, {"clinic_id": value})
