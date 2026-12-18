"""Status engine: the only place that decides a care task's status.

Pure functions over frozen values. No database, no web framework, no I/O, and no clock
reads: ``today`` is always passed in (see ``app.domain.clock.today_ist``).

Two entry points:

* ``evaluate(task, today)``: time-based states only (scheduled, due, overdue,
  awaiting_report), derived from dates, so running it twice gives the same result.
  report_received, awaiting_patient_inform and closed are sticky and never change here.
* ``apply(task, event, today)``: one event, one ``Outcome``. ``apply`` evaluates the task
  against ``today`` first, so a stale stored status (nightly job not yet run) never makes a
  legal event fail, and ``status_before_close`` always holds the evaluated status.
  Illegal transitions raise ``IllegalTransition``.

Role checks (only a doctor acknowledges, who may close or reopen, and so on) belong to the
API layer, not here. The engine only knows what is legal for the task's own state.
Effects are requests to the caller (for example, create a follow-up review in the same
transaction); the engine performs none of them.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from typing import cast


class TaskType(StrEnum):
    REVIEW = "review"
    INVESTIGATION = "investigation"


class Status(StrEnum):
    SCHEDULED = "scheduled"
    DUE = "due"
    OVERDUE = "overdue"
    AWAITING_REPORT = "awaiting_report"
    REPORT_RECEIVED = "report_received"
    AWAITING_PATIENT_INFORM = "awaiting_patient_inform"
    CLOSED = "closed"


class CloseReason(StrEnum):
    COMPLETED = "completed"
    TRANSFERRED = "transferred"
    DECLINED = "declined"
    DECEASED = "deceased"
    ENTERED_IN_ERROR = "entered_in_error"


class NextStep(StrEnum):
    NO_ACTION = "no_action"
    REPEAT_TEST = "repeat_test"
    REVIEW_VISIT = "review_visit"
    REFER = "refer"
    CALL_PATIENT = "call_patient"


_REVIEW_STATUSES = frozenset({Status.SCHEDULED, Status.DUE, Status.OVERDUE, Status.CLOSED})
_INVESTIGATION_STATUSES = frozenset(
    {
        Status.SCHEDULED,
        Status.AWAITING_REPORT,
        Status.REPORT_RECEIVED,
        Status.AWAITING_PATIENT_INFORM,
        Status.CLOSED,
    }
)
_TIME_BASED = frozenset({Status.SCHEDULED, Status.DUE, Status.OVERDUE, Status.AWAITING_REPORT})
_OPEN_WITHOUT_DOCUMENTS = _TIME_BASED
_OPEN_WITH_DOCUMENTS = frozenset({Status.REPORT_RECEIVED, Status.AWAITING_PATIENT_INFORM})


class IllegalTransition(Exception):  # noqa: N818 - name fixed by the T0.2 spec and used by callers
    """The event is not allowed in the task's current state."""


class InvalidTaskError(ValueError):
    """The field combination does not describe a valid task."""


def _is_plain_date(value: object) -> bool:
    # datetime is a subclass of date; a time of day must never slip in as a calendar day.
    return isinstance(value, date) and not isinstance(value, datetime)


def _require_today(today: object) -> None:
    if not _is_plain_date(today):
        raise TypeError("today must be a date, not a datetime")


@dataclass(frozen=True, kw_only=True)
class Task:
    type: TaskType
    status: Status
    due_from: date | None = None
    due_to: date | None = None
    expected_by: date | None = None
    confirmed_documents: int = 0
    acknowledged: bool = False
    patient_informed: bool = False
    recurrence: str | None = None
    status_before_close: Status | None = None
    close_reason: CloseReason | None = None

    def __post_init__(self) -> None:
        self._check_enums()
        self._check_documents_count()
        if self.type is TaskType.REVIEW:
            self._check_review_fields()
        else:
            self._check_investigation_fields()
        self._check_closure()
        self._check_progress()

    def _check_enums(self) -> None:
        # Plain strings are not accepted: loaders convert stored text to the enums first.
        if not isinstance(self.type, TaskType):
            raise InvalidTaskError("type must be a TaskType")
        if not isinstance(self.status, Status):
            raise InvalidTaskError("status must be a Status")
        before = self.status_before_close
        if before is not None and not isinstance(before, Status):
            raise InvalidTaskError("status_before_close must be a Status or None")
        reason = self.close_reason
        if reason is not None and not isinstance(reason, CloseReason):
            raise InvalidTaskError("close_reason must be a CloseReason or None")

    def _check_documents_count(self) -> None:
        count = self.confirmed_documents
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise InvalidTaskError("confirmed_documents must be an integer of at least 0")

    def _check_review_fields(self) -> None:
        if not (_is_plain_date(self.due_from) and _is_plain_date(self.due_to)):
            raise InvalidTaskError("a review needs due_from and due_to as dates")
        if self.expected_by is not None:
            raise InvalidTaskError("a review has no expected_by")
        if self.due_from is not None and self.due_to is not None and self.due_from > self.due_to:
            raise InvalidTaskError("a review needs due_from on or before due_to")
        if self.recurrence is not None and not (
            isinstance(self.recurrence, str) and self.recurrence.strip()
        ):
            raise InvalidTaskError("recurrence must be a non-empty string or None")

    def _check_investigation_fields(self) -> None:
        if not _is_plain_date(self.expected_by):
            raise InvalidTaskError("an investigation needs expected_by as a date")
        if self.due_from is not None or self.due_to is not None:
            raise InvalidTaskError("an investigation has no due_from or due_to")
        if self.recurrence is not None:
            raise InvalidTaskError("only a review can recur")

    def _check_closure(self) -> None:
        allowed = _REVIEW_STATUSES if self.type is TaskType.REVIEW else _INVESTIGATION_STATUSES
        if self.status not in allowed:
            raise InvalidTaskError(f"status {self.status} is not valid for a {self.type}")
        if self.status is Status.CLOSED:
            before = self.status_before_close
            if self.close_reason is None or before is None:
                raise InvalidTaskError("a closed task needs close_reason and status_before_close")
            if before is Status.CLOSED or before not in allowed:
                raise InvalidTaskError(f"status_before_close {before} is not valid here")
        elif self.close_reason is not None or self.status_before_close is not None:
            raise InvalidTaskError("close_reason and status_before_close are only for closed tasks")

    def _check_progress(self) -> None:
        # A closed task is checked against the state it would be reopened into.
        effective = self.status_before_close if self.status is Status.CLOSED else self.status
        has_documents = self.confirmed_documents > 0
        if effective in _OPEN_WITHOUT_DOCUMENTS and has_documents:
            raise InvalidTaskError(f"status {effective} needs 0 confirmed documents")
        if effective in _OPEN_WITH_DOCUMENTS and not has_documents:
            raise InvalidTaskError(f"status {effective} needs at least 1 confirmed document")
        if self.acknowledged != (effective is Status.AWAITING_PATIENT_INFORM):
            raise InvalidTaskError("acknowledged is set exactly when awaiting_patient_inform")
        if self.patient_informed and not self.acknowledged:
            raise InvalidTaskError("patient_informed needs acknowledged")


@dataclass(frozen=True)
class DocumentMatchConfirmed:
    pass


@dataclass(frozen=True)
class DocumentMatchReversed:
    pass


@dataclass(frozen=True)
class Acknowledged:
    next_step: NextStep

    def __post_init__(self) -> None:
        if not isinstance(self.next_step, NextStep):
            raise TypeError("next_step is required and must be a NextStep")


@dataclass(frozen=True)
class PatientInformed:
    pass


@dataclass(frozen=True)
class Close:
    reason: CloseReason

    def __post_init__(self) -> None:
        if not isinstance(self.reason, CloseReason):
            raise TypeError("reason is required and must be a CloseReason")


@dataclass(frozen=True)
class Reopen:
    pass


Event = (
    DocumentMatchConfirmed | DocumentMatchReversed | Acknowledged | PatientInformed | Close | Reopen
)


@dataclass(frozen=True)
class CreateFollowUpReview:
    """The caller creates a review task in the same transaction as this status change."""


@dataclass(frozen=True)
class CreateNextRecurrence:
    """The caller creates the next recurring review; a doctor must confirm it."""

    needs_confirmation: bool = True


Effect = CreateFollowUpReview | CreateNextRecurrence


@dataclass(frozen=True)
class Outcome:
    task: Task
    effects: tuple[Effect, ...] = ()


def _time_status(task: Task, today: date) -> Status:
    """Status derived from dates alone, for an open task with no confirmed report.

    Task guarantees that a review has due_from and due_to, that an investigation has
    expected_by, and that a scheduled or awaiting_report task has 0 confirmed documents,
    so the date fields can be read without further checks.
    """
    if task.type is TaskType.REVIEW:
        if today < cast(date, task.due_from):
            return Status.SCHEDULED
        if today <= cast(date, task.due_to):
            return Status.DUE
        return Status.OVERDUE
    if today > cast(date, task.expected_by):
        return Status.AWAITING_REPORT
    return Status.SCHEDULED


def evaluate(task: Task, today: date) -> Task:
    """Return the task with its time-based status recomputed for ``today``."""
    _require_today(today)
    if task.status not in _TIME_BASED:
        return task
    status = _time_status(task, today)
    return task if status is task.status else replace(task, status=status)


def _illegal(task: Task, event: Event) -> IllegalTransition:
    return IllegalTransition(
        f"{type(event).__name__} is not allowed on a {task.type} in status {task.status}"
    )


def _on_match_confirmed(task: Task, event: Event, _today: date) -> Outcome:
    if task.type is not TaskType.INVESTIGATION:
        raise _illegal(task, event)
    if task.status in (Status.SCHEDULED, Status.AWAITING_REPORT):
        return Outcome(
            replace(task, status=Status.REPORT_RECEIVED, confirmed_documents=1),
        )
    if task.status is Status.REPORT_RECEIVED:
        return Outcome(replace(task, confirmed_documents=task.confirmed_documents + 1))
    raise _illegal(task, event)


def _on_match_reversed(task: Task, event: Event, today: date) -> Outcome:
    # Only an investigation can hold a confirmed document, so the status check covers the type.
    if task.status not in _OPEN_WITH_DOCUMENTS:
        raise _illegal(task, event)
    remaining = task.confirmed_documents - 1
    # Any reversal voids the acknowledgement: the engine cannot tell which document the
    # doctor relied on, so the doctor must acknowledge again.
    if remaining > 0:
        return Outcome(
            replace(
                task,
                status=Status.REPORT_RECEIVED,
                confirmed_documents=remaining,
                acknowledged=False,
                patient_informed=False,
            )
        )
    # evaluate does not touch sticky states, so leave them first, then derive from dates.
    reset = replace(
        task,
        status=Status.SCHEDULED,
        confirmed_documents=0,
        acknowledged=False,
        patient_informed=False,
    )
    return Outcome(evaluate(reset, today))


def _on_acknowledged(task: Task, event: Acknowledged, _today: date) -> Outcome:
    # report_received exists only on investigations, so the status check covers the type.
    if task.status is not Status.REPORT_RECEIVED:
        raise _illegal(task, event)
    updated = replace(task, status=Status.AWAITING_PATIENT_INFORM, acknowledged=True)
    effects: tuple[Effect, ...] = (
        (CreateFollowUpReview(),) if event.next_step is NextStep.REVIEW_VISIT else ()
    )
    return Outcome(updated, effects)


def _on_patient_informed(task: Task, event: Event, _today: date) -> Outcome:
    if task.status is not Status.AWAITING_PATIENT_INFORM or task.patient_informed:
        raise _illegal(task, event)
    return Outcome(replace(task, patient_informed=True))


def _on_close(task: Task, event: Close, _today: date) -> Outcome:
    if task.status is Status.CLOSED:
        raise _illegal(task, event)
    if event.reason is CloseReason.COMPLETED:
        if task.type is TaskType.REVIEW:
            allowed = task.status in (Status.DUE, Status.OVERDUE)
        else:
            # Task guarantees patient_informed is set only in awaiting_patient_inform (FR-16).
            allowed = task.patient_informed
        if not allowed:
            raise _illegal(task, event)
    closed = replace(
        task,
        status=Status.CLOSED,
        status_before_close=task.status,
        close_reason=event.reason,
    )
    effects: tuple[Effect, ...] = ()
    if (
        event.reason is CloseReason.COMPLETED
        and task.type is TaskType.REVIEW
        and task.recurrence is not None
    ):
        effects = (CreateNextRecurrence(needs_confirmation=True),)
    return Outcome(closed, effects)


def _on_reopen(task: Task, event: Event, today: date) -> Outcome:
    if task.status is not Status.CLOSED:
        raise _illegal(task, event)
    restored = replace(
        task,
        # Task guarantees a closed task has status_before_close.
        status=cast(Status, task.status_before_close),
        status_before_close=None,
        close_reason=None,
    )
    return Outcome(evaluate(restored, today))


def apply(task: Task, event: Event, today: date) -> Outcome:
    """Apply one event to the task as of ``today``; raise ``IllegalTransition`` if not allowed."""
    current = evaluate(task, today)
    match event:
        case DocumentMatchConfirmed():
            return _on_match_confirmed(current, event, today)
        case DocumentMatchReversed():
            return _on_match_reversed(current, event, today)
        case Acknowledged():
            return _on_acknowledged(current, event, today)
        case PatientInformed():
            return _on_patient_informed(current, event, today)
        case Close():
            return _on_close(current, event, today)
        case Reopen():
            return _on_reopen(current, event, today)
        case _:
            raise TypeError(f"unknown event type {type(event).__name__}")
