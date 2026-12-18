from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from app.domain.status_engine import (
    Acknowledged,
    Close,
    CloseReason,
    CreateFollowUpReview,
    CreateNextRecurrence,
    DocumentMatchConfirmed,
    DocumentMatchReversed,
    Event,
    IllegalTransition,
    InvalidTaskError,
    NextStep,
    Outcome,
    PatientInformed,
    Reopen,
    Status,
    Task,
    TaskType,
    apply,
    evaluate,
)

R_FROM = date(2026, 3, 10)
R_TO = date(2026, 3, 20)
EXPECTED_BY = date(2026, 3, 15)
DAY = timedelta(days=1)

S = Status
NON_COMPLETED_REASONS = [r for r in CloseReason if r is not CloseReason.COMPLETED]


def review(status: Status = S.SCHEDULED, **kw: Any) -> Task:
    return Task(type=TaskType.REVIEW, status=status, due_from=R_FROM, due_to=R_TO, **kw)


def investigation(status: Status = S.SCHEDULED, **kw: Any) -> Task:
    return Task(type=TaskType.INVESTIGATION, status=status, expected_by=EXPECTED_BY, **kw)


def received(docs: int = 1) -> Task:
    return investigation(S.REPORT_RECEIVED, confirmed_documents=docs)


def awaiting_inform(docs: int = 1, *, informed: bool = False) -> Task:
    return investigation(
        S.AWAITING_PATIENT_INFORM,
        confirmed_documents=docs,
        acknowledged=True,
        patient_informed=informed,
    )


def closed(task: Task, reason: CloseReason = CloseReason.TRANSFERRED) -> Task:
    """Build a closed task directly (not via apply) from an open one."""
    return Task(
        type=task.type,
        status=S.CLOSED,
        due_from=task.due_from,
        due_to=task.due_to,
        expected_by=task.expected_by,
        confirmed_documents=task.confirmed_documents,
        acknowledged=task.acknowledged,
        patient_informed=task.patient_informed,
        recurrence=task.recurrence,
        status_before_close=task.status,
        close_reason=reason,
    )


# ---------------------------------------------------------------- construction


def _kw(**kwargs: Any) -> dict[str, Any]:
    return kwargs


INVALID_TASKS: list[tuple[str, dict[str, Any]]] = [
    ("review without due_from", _kw(type=TaskType.REVIEW, status=S.SCHEDULED, due_to=R_TO)),
    ("review without due_to", _kw(type=TaskType.REVIEW, status=S.SCHEDULED, due_from=R_FROM)),
    (
        "review due_from after due_to",
        _kw(type=TaskType.REVIEW, status=S.SCHEDULED, due_from=R_TO, due_to=R_FROM),
    ),
    (
        "review with expected_by",
        _kw(
            type=TaskType.REVIEW,
            status=S.SCHEDULED,
            due_from=R_FROM,
            due_to=R_TO,
            expected_by=EXPECTED_BY,
        ),
    ),
    (
        "review due_from is a datetime",
        _kw(
            type=TaskType.REVIEW, status=S.SCHEDULED, due_from=datetime(2026, 3, 10, 9), due_to=R_TO
        ),
    ),
    (
        "review recurrence blank",
        _kw(
            type=TaskType.REVIEW, status=S.SCHEDULED, due_from=R_FROM, due_to=R_TO, recurrence="  "
        ),
    ),
    (
        "review recurrence not a string",
        _kw(type=TaskType.REVIEW, status=S.SCHEDULED, due_from=R_FROM, due_to=R_TO, recurrence=5),
    ),
    ("investigation without expected_by", _kw(type=TaskType.INVESTIGATION, status=S.SCHEDULED)),
    (
        "investigation expected_by is a datetime",
        _kw(type=TaskType.INVESTIGATION, status=S.SCHEDULED, expected_by=datetime(2026, 3, 15, 9)),
    ),
    (
        "investigation with due_from",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.SCHEDULED,
            expected_by=EXPECTED_BY,
            due_from=R_FROM,
        ),
    ),
    (
        "investigation with due_to",
        _kw(type=TaskType.INVESTIGATION, status=S.SCHEDULED, expected_by=EXPECTED_BY, due_to=R_TO),
    ),
    (
        "investigation with recurrence",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.SCHEDULED,
            expected_by=EXPECTED_BY,
            recurrence="monthly",
        ),
    ),
    (
        "negative documents",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.SCHEDULED,
            expected_by=EXPECTED_BY,
            confirmed_documents=-1,
        ),
    ),
    (
        "boolean documents",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.REPORT_RECEIVED,
            expected_by=EXPECTED_BY,
            confirmed_documents=True,
        ),
    ),
    (
        "fractional documents",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.REPORT_RECEIVED,
            expected_by=EXPECTED_BY,
            confirmed_documents=1.5,
        ),
    ),
    (
        "review with documents",
        _kw(
            type=TaskType.REVIEW,
            status=S.DUE,
            due_from=R_FROM,
            due_to=R_TO,
            confirmed_documents=1,
        ),
    ),
    (
        "review in an investigation status",
        _kw(type=TaskType.REVIEW, status=S.AWAITING_REPORT, due_from=R_FROM, due_to=R_TO),
    ),
    (
        "investigation in a review status",
        _kw(type=TaskType.INVESTIGATION, status=S.DUE, expected_by=EXPECTED_BY),
    ),
    (
        "scheduled investigation with a document",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.SCHEDULED,
            expected_by=EXPECTED_BY,
            confirmed_documents=1,
        ),
    ),
    (
        "awaiting_report with a document",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.AWAITING_REPORT,
            expected_by=EXPECTED_BY,
            confirmed_documents=1,
        ),
    ),
    (
        "report_received without a document",
        _kw(type=TaskType.INVESTIGATION, status=S.REPORT_RECEIVED, expected_by=EXPECTED_BY),
    ),
    (
        "awaiting_patient_inform without a document",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.AWAITING_PATIENT_INFORM,
            expected_by=EXPECTED_BY,
            acknowledged=True,
        ),
    ),
    (
        "acknowledged while report_received",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.REPORT_RECEIVED,
            expected_by=EXPECTED_BY,
            confirmed_documents=1,
            acknowledged=True,
        ),
    ),
    (
        "awaiting_patient_inform not acknowledged",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.AWAITING_PATIENT_INFORM,
            expected_by=EXPECTED_BY,
            confirmed_documents=1,
        ),
    ),
    (
        "patient_informed without acknowledged",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.REPORT_RECEIVED,
            expected_by=EXPECTED_BY,
            confirmed_documents=1,
            patient_informed=True,
        ),
    ),
    (
        "closed without close_reason",
        _kw(
            type=TaskType.REVIEW,
            status=S.CLOSED,
            due_from=R_FROM,
            due_to=R_TO,
            status_before_close=S.DUE,
        ),
    ),
    (
        "closed without status_before_close",
        _kw(
            type=TaskType.REVIEW,
            status=S.CLOSED,
            due_from=R_FROM,
            due_to=R_TO,
            close_reason=CloseReason.DECLINED,
        ),
    ),
    (
        "closed from closed",
        _kw(
            type=TaskType.REVIEW,
            status=S.CLOSED,
            due_from=R_FROM,
            due_to=R_TO,
            close_reason=CloseReason.DECLINED,
            status_before_close=S.CLOSED,
        ),
    ),
    (
        "closed from a status the type cannot have",
        _kw(
            type=TaskType.REVIEW,
            status=S.CLOSED,
            due_from=R_FROM,
            due_to=R_TO,
            close_reason=CloseReason.DECLINED,
            status_before_close=S.AWAITING_REPORT,
        ),
    ),
    (
        "closed from scheduled with documents",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.CLOSED,
            expected_by=EXPECTED_BY,
            close_reason=CloseReason.DECLINED,
            status_before_close=S.SCHEDULED,
            confirmed_documents=1,
        ),
    ),
    (
        "closed from awaiting_patient_inform not acknowledged",
        _kw(
            type=TaskType.INVESTIGATION,
            status=S.CLOSED,
            expected_by=EXPECTED_BY,
            close_reason=CloseReason.DECLINED,
            status_before_close=S.AWAITING_PATIENT_INFORM,
            confirmed_documents=1,
        ),
    ),
    (
        "open task with close_reason",
        _kw(
            type=TaskType.REVIEW,
            status=S.DUE,
            due_from=R_FROM,
            due_to=R_TO,
            close_reason=CloseReason.DECLINED,
        ),
    ),
    (
        "task type is not a TaskType",
        _kw(type="bogus", status=S.SCHEDULED, expected_by=EXPECTED_BY),
    ),
    (
        "status is not a Status",
        _kw(type=TaskType.REVIEW, status="bogus", due_from=R_FROM, due_to=R_TO),
    ),
    (
        "status is a plain string, even a valid one",
        _kw(type=TaskType.REVIEW, status="due", due_from=R_FROM, due_to=R_TO),
    ),
    (
        "status_before_close is a plain string, even a valid one",
        _kw(
            type=TaskType.REVIEW,
            status=S.CLOSED,
            due_from=R_FROM,
            due_to=R_TO,
            close_reason=CloseReason.DECLINED,
            status_before_close="due",
        ),
    ),
    (
        "status_before_close is not a Status",
        _kw(
            type=TaskType.REVIEW,
            status=S.CLOSED,
            due_from=R_FROM,
            due_to=R_TO,
            close_reason=CloseReason.DECLINED,
            status_before_close="bogus",
        ),
    ),
    (
        "close_reason is not a CloseReason",
        _kw(
            type=TaskType.REVIEW,
            status=S.CLOSED,
            due_from=R_FROM,
            due_to=R_TO,
            close_reason="bogus",
            status_before_close=S.DUE,
        ),
    ),
    (
        "open task with status_before_close",
        _kw(
            type=TaskType.REVIEW,
            status=S.DUE,
            due_from=R_FROM,
            due_to=R_TO,
            status_before_close=S.SCHEDULED,
        ),
    ),
]


@pytest.mark.parametrize("kwargs", [k for _, k in INVALID_TASKS], ids=[i for i, _ in INVALID_TASKS])
def test_invalid_task_is_rejected(kwargs: dict[str, Any]) -> None:
    with pytest.raises(InvalidTaskError):
        Task(**kwargs)


def test_single_day_review_window_is_valid() -> None:
    task = Task(type=TaskType.REVIEW, status=S.DUE, due_from=R_FROM, due_to=R_FROM)
    assert evaluate(task, R_FROM - DAY).status is S.SCHEDULED
    assert evaluate(task, R_FROM).status is S.DUE
    assert evaluate(task, R_FROM + DAY).status is S.OVERDUE


def test_task_is_frozen() -> None:
    task = review()
    with pytest.raises(FrozenInstanceError):
        task.status = S.DUE  # type: ignore[misc]


# -------------------------------------------------------------------- evaluate


@pytest.mark.parametrize("start", [S.SCHEDULED, S.DUE, S.OVERDUE])
@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (R_FROM - 5 * DAY, S.SCHEDULED),
        (R_FROM - DAY, S.SCHEDULED),
        (R_FROM, S.DUE),
        (R_FROM + DAY, S.DUE),
        (R_TO, S.DUE),
        (R_TO + DAY, S.OVERDUE),
        (R_TO + 30 * DAY, S.OVERDUE),
    ],
)
def test_evaluate_review_boundaries(start: Status, today: date, expected: Status) -> None:
    # The result depends on the dates only, never on the stored status.
    assert evaluate(review(start), today).status is expected


@pytest.mark.parametrize("start", [S.SCHEDULED, S.AWAITING_REPORT])
@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (EXPECTED_BY - 5 * DAY, S.SCHEDULED),
        (EXPECTED_BY - DAY, S.SCHEDULED),
        (EXPECTED_BY, S.SCHEDULED),
        (EXPECTED_BY + DAY, S.AWAITING_REPORT),
        (EXPECTED_BY + 30 * DAY, S.AWAITING_REPORT),
    ],
)
def test_evaluate_investigation_boundaries(start: Status, today: date, expected: Status) -> None:
    assert evaluate(investigation(start), today).status is expected


OPEN_TASKS = [
    review(S.SCHEDULED),
    review(S.DUE),
    review(S.OVERDUE),
    investigation(S.SCHEDULED),
    investigation(S.AWAITING_REPORT),
]
STICKY_TASKS = [
    received(),
    received(2),
    awaiting_inform(),
    awaiting_inform(informed=True),
    closed(review(S.DUE)),
    closed(investigation(S.SCHEDULED)),
    closed(received()),
    closed(awaiting_inform(informed=True), CloseReason.COMPLETED),
]
SWEEP = [date(2026, 3, 1) + n * DAY for n in range(0, 45)]


@pytest.mark.parametrize("task", OPEN_TASKS, ids=lambda t: f"{t.type}-{t.status}")
def test_evaluate_twice_equals_once(task: Task) -> None:
    for today in SWEEP:
        once = evaluate(task, today)
        assert evaluate(once, today) == once


@pytest.mark.parametrize(
    "task", STICKY_TASKS, ids=lambda t: f"{t.type}-{t.status}-{t.confirmed_documents}"
)
def test_sticky_states_never_change_in_evaluate(task: Task) -> None:
    for today in SWEEP:
        assert evaluate(task, today) == task


@pytest.mark.parametrize("bad_today", [datetime(2026, 3, 12, 9, 0), "2026-03-12", None])
def test_today_must_be_a_plain_date(bad_today: Any) -> None:
    with pytest.raises(TypeError):
        evaluate(review(), bad_today)
    with pytest.raises(TypeError):
        apply(review(), Close(CloseReason.DECLINED), bad_today)


@pytest.mark.parametrize("task", STICKY_TASKS, ids=lambda t: f"{t.type}-{t.status}")
def test_today_type_is_checked_even_when_the_status_is_sticky(task: Task) -> None:
    with pytest.raises(TypeError):
        evaluate(task, datetime(2026, 3, 12, 9, 0))


# ----------------------------------------------------- transition matrix (PRD)

EVENTS: dict[str, Event] = {
    "confirm": DocumentMatchConfirmed(),
    "reverse": DocumentMatchReversed(),
    "ack": Acknowledged(NextStep.CALL_PATIENT),
    "informed": PatientInformed(),
    "close_completed": Close(CloseReason.COMPLETED),
    "close_transferred": Close(CloseReason.TRANSFERRED),
    "close_declined": Close(CloseReason.DECLINED),
    "close_deceased": Close(CloseReason.DECEASED),
    "close_entered_in_error": Close(CloseReason.ENTERED_IN_ERROR),
    "reopen": Reopen(),
}
ANY_NON_COMPLETED_CLOSE = {
    name: S.CLOSED for name in EVENTS if name.startswith("close_") and name != "close_completed"
}
ANY_CLOSE = {**ANY_NON_COMPLETED_CLOSE, "close_completed": S.CLOSED}

# (id, task, today, legal events -> resulting status). Anything not listed must raise.
# This table is written from the PRD, not derived from the engine.
MATRIX: list[tuple[str, Task, date, dict[str, Status]]] = [
    ("review-scheduled", review(S.SCHEDULED), R_FROM - DAY, {**ANY_NON_COMPLETED_CLOSE}),
    ("review-due", review(S.DUE), R_FROM, {**ANY_CLOSE}),
    ("review-overdue", review(S.OVERDUE), R_TO + DAY, {**ANY_CLOSE}),
    (
        "review-closed-from-scheduled",
        closed(review(S.SCHEDULED)),
        R_FROM - DAY,
        {"reopen": S.SCHEDULED},
    ),
    ("review-closed-from-due", closed(review(S.DUE)), R_FROM, {"reopen": S.DUE}),
    ("review-closed-from-overdue", closed(review(S.OVERDUE)), R_TO + DAY, {"reopen": S.OVERDUE}),
    (
        "inv-scheduled",
        investigation(S.SCHEDULED),
        EXPECTED_BY,
        {"confirm": S.REPORT_RECEIVED, **ANY_NON_COMPLETED_CLOSE},
    ),
    (
        "inv-awaiting-report",
        investigation(S.AWAITING_REPORT),
        EXPECTED_BY + DAY,
        {"confirm": S.REPORT_RECEIVED, **ANY_NON_COMPLETED_CLOSE},
    ),
    (
        "inv-report-received",
        received(),
        EXPECTED_BY + DAY,
        {
            "confirm": S.REPORT_RECEIVED,
            "reverse": S.AWAITING_REPORT,
            "ack": S.AWAITING_PATIENT_INFORM,
            **ANY_NON_COMPLETED_CLOSE,
        },
    ),
    (
        "inv-awaiting-inform",
        awaiting_inform(),
        EXPECTED_BY + DAY,
        {
            "reverse": S.AWAITING_REPORT,
            "informed": S.AWAITING_PATIENT_INFORM,
            **ANY_NON_COMPLETED_CLOSE,
        },
    ),
    (
        "inv-informed",
        awaiting_inform(informed=True),
        EXPECTED_BY + DAY,
        {"reverse": S.AWAITING_REPORT, **ANY_CLOSE},
    ),
    (
        "inv-closed-from-scheduled",
        closed(investigation(S.SCHEDULED)),
        EXPECTED_BY,
        {"reopen": S.SCHEDULED},
    ),
    (
        "inv-closed-from-awaiting-report",
        closed(investigation(S.AWAITING_REPORT)),
        EXPECTED_BY + DAY,
        {"reopen": S.AWAITING_REPORT},
    ),
    (
        "inv-closed-from-report-received",
        closed(received()),
        EXPECTED_BY + DAY,
        {"reopen": S.REPORT_RECEIVED},
    ),
    (
        "inv-closed-from-awaiting-inform",
        closed(awaiting_inform()),
        EXPECTED_BY + DAY,
        {"reopen": S.AWAITING_PATIENT_INFORM},
    ),
    (
        "inv-closed-completed",
        closed(awaiting_inform(informed=True), CloseReason.COMPLETED),
        EXPECTED_BY + DAY,
        {"reopen": S.AWAITING_PATIENT_INFORM},
    ),
]
MATRIX_CASES = [
    pytest.param(task, today, name, legal.get(name), id=f"{row_id}:{name}")
    for row_id, task, today, legal in MATRIX
    for name in EVENTS
]


@pytest.mark.parametrize(("task", "today", "event_name", "expected"), MATRIX_CASES)
def test_transition_matrix(
    task: Task, today: date, event_name: str, expected: Status | None
) -> None:
    event = EVENTS[event_name]
    if expected is None:
        with pytest.raises(IllegalTransition):
            apply(task, event, today)
        return
    outcome = apply(task, event, today)
    assert outcome.task.status is expected
    assert outcome.effects == ()
    # Applying never edits the input (frozen) and the result obeys every invariant
    # (Task validates on construction), including after a chain of events.
    assert outcome.task.type is task.type


def test_matrix_covers_every_status_for_both_types() -> None:
    seen = {(t.type, t.status if t.status is not S.CLOSED else S.CLOSED) for _, t, _, _ in MATRIX}
    assert seen == {(TaskType.REVIEW, s) for s in (S.SCHEDULED, S.DUE, S.OVERDUE, S.CLOSED)} | {
        (TaskType.INVESTIGATION, s)
        for s in (
            S.SCHEDULED,
            S.AWAITING_REPORT,
            S.REPORT_RECEIVED,
            S.AWAITING_PATIENT_INFORM,
            S.CLOSED,
        )
    }


# -------------------------------------------------------- document events


def test_first_document_moves_to_report_received_and_counts() -> None:
    for start in (investigation(S.SCHEDULED), investigation(S.AWAITING_REPORT)):
        task = apply(start, DocumentMatchConfirmed(), EXPECTED_BY + DAY).task
        assert (task.status, task.confirmed_documents) == (S.REPORT_RECEIVED, 1)


def test_further_documents_increment_without_a_status_change() -> None:
    task = received(1)
    for expected_count in (2, 3):
        task = apply(task, DocumentMatchConfirmed(), EXPECTED_BY + DAY).task
        assert (task.status, task.confirmed_documents) == (S.REPORT_RECEIVED, expected_count)


def test_document_on_a_review_is_rejected() -> None:
    with pytest.raises(IllegalTransition):
        apply(review(S.DUE), DocumentMatchConfirmed(), R_FROM)


def test_document_after_acknowledgement_is_rejected() -> None:
    # Open question 2: the API must park it as unmatched and flag it for staff.
    for task in (awaiting_inform(), awaiting_inform(informed=True)):
        with pytest.raises(IllegalTransition):
            apply(task, DocumentMatchConfirmed(), EXPECTED_BY + DAY)


@pytest.mark.parametrize("start_kind", ["received", "inform", "informed"])
@pytest.mark.parametrize(
    ("today", "expected"), [(EXPECTED_BY, S.SCHEDULED), (EXPECTED_BY + DAY, S.AWAITING_REPORT)]
)
def test_reversal_at_zero_documents_returns_to_the_time_based_status(
    start_kind: str, today: date, expected: Status
) -> None:
    start = {
        "received": received(1),
        "inform": awaiting_inform(1),
        "informed": awaiting_inform(1, informed=True),
    }[start_kind]
    task = apply(start, DocumentMatchReversed(), today).task
    assert task.status is expected
    assert task.confirmed_documents == 0
    assert (task.acknowledged, task.patient_informed) == (False, False)


@pytest.mark.parametrize("start_kind", ["received", "inform", "informed"])
def test_reversal_with_documents_left_returns_to_report_received(start_kind: str) -> None:
    start = {
        "received": received(3),
        "inform": awaiting_inform(3),
        "informed": awaiting_inform(3, informed=True),
    }[start_kind]
    task = apply(start, DocumentMatchReversed(), EXPECTED_BY + DAY).task
    assert task.status is S.REPORT_RECEIVED
    assert task.confirmed_documents == 2
    assert (task.acknowledged, task.patient_informed) == (False, False)


def test_doctor_can_acknowledge_again_after_a_reversal() -> None:
    task = apply(awaiting_inform(2, informed=True), DocumentMatchReversed(), EXPECTED_BY).task
    again = apply(task, Acknowledged(NextStep.NO_ACTION), EXPECTED_BY)
    assert again.task.status is S.AWAITING_PATIENT_INFORM
    assert again.task.acknowledged
    assert not again.task.patient_informed


def test_reversal_on_a_closed_task_needs_a_reopen_first() -> None:
    with pytest.raises(IllegalTransition):
        apply(closed(received()), DocumentMatchReversed(), EXPECTED_BY + DAY)
    reopened = apply(closed(received()), Reopen(), EXPECTED_BY + DAY).task
    assert apply(reopened, DocumentMatchReversed(), EXPECTED_BY + DAY).task.confirmed_documents == 0


# --------------------------------------------- acknowledge and patient informed


@pytest.mark.parametrize("next_step", list(NextStep))
def test_acknowledged_effects_only_for_review_visit(next_step: NextStep) -> None:
    outcome = apply(received(), Acknowledged(next_step), EXPECTED_BY + DAY)
    assert outcome.task.status is S.AWAITING_PATIENT_INFORM
    assert outcome.task.acknowledged
    assert not outcome.task.patient_informed
    expected = (CreateFollowUpReview(),) if next_step is NextStep.REVIEW_VISIT else ()
    assert outcome.effects == expected


def test_next_step_is_required() -> None:
    with pytest.raises(TypeError):
        Acknowledged(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Acknowledged("no_action")  # type: ignore[arg-type]


def test_patient_informed_sets_the_flag_and_keeps_the_status() -> None:
    task = apply(awaiting_inform(), PatientInformed(), EXPECTED_BY + DAY).task
    assert task.status is S.AWAITING_PATIENT_INFORM
    assert task.patient_informed


def test_patient_informed_twice_is_rejected() -> None:
    with pytest.raises(IllegalTransition):
        apply(awaiting_inform(informed=True), PatientInformed(), EXPECTED_BY + DAY)


# --------------------------------------------------------------------- closing


def test_close_stores_reason_and_status_before_close() -> None:
    task = apply(review(S.DUE), Close(CloseReason.DECLINED), R_FROM).task
    assert (task.status, task.close_reason, task.status_before_close) == (
        S.CLOSED,
        CloseReason.DECLINED,
        S.DUE,
    )


def test_close_keeps_acknowledgement_facts() -> None:
    task = apply(awaiting_inform(2, informed=True), Close(CloseReason.COMPLETED), EXPECTED_BY).task
    assert (task.acknowledged, task.patient_informed, task.confirmed_documents) == (True, True, 2)


def test_closing_a_closed_task_is_rejected() -> None:
    for reason in CloseReason:
        with pytest.raises(IllegalTransition):
            apply(closed(review(S.DUE)), Close(reason), R_FROM)


def test_close_reason_is_required() -> None:
    with pytest.raises(TypeError):
        Close(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Close("completed")  # type: ignore[arg-type]


INVESTIGATION_OPEN = {
    "scheduled": (investigation(S.SCHEDULED), EXPECTED_BY),
    "awaiting_report": (investigation(S.AWAITING_REPORT), EXPECTED_BY + DAY),
    "report_received": (received(), EXPECTED_BY + DAY),
    "awaiting_inform_not_informed": (awaiting_inform(), EXPECTED_BY + DAY),
    "awaiting_inform_informed": (awaiting_inform(informed=True), EXPECTED_BY + DAY),
}


@pytest.mark.parametrize("reason", list(CloseReason))
@pytest.mark.parametrize("state", list(INVESTIGATION_OPEN))
def test_fr16_close_matrix_for_investigations(state: str, reason: CloseReason) -> None:
    task, today = INVESTIGATION_OPEN[state]
    completed_allowed = state == "awaiting_inform_informed"
    if reason is CloseReason.COMPLETED and not completed_allowed:
        with pytest.raises(IllegalTransition):
            apply(task, Close(reason), today)
    else:
        assert apply(task, Close(reason), today).task.close_reason is reason


@pytest.mark.parametrize(
    ("status", "today", "completed_allowed"),
    [
        (S.SCHEDULED, R_FROM - DAY, False),
        (S.DUE, R_FROM, True),
        (S.OVERDUE, R_TO + DAY, True),
    ],
)
@pytest.mark.parametrize("reason", list(CloseReason))
def test_close_matrix_for_reviews(
    status: Status, today: date, completed_allowed: bool, reason: CloseReason
) -> None:
    if reason is CloseReason.COMPLETED and not completed_allowed:
        with pytest.raises(IllegalTransition):
            apply(review(status), Close(reason), today)
    else:
        assert apply(review(status), Close(reason), today).task.close_reason is reason


@pytest.mark.parametrize("reason", list(CloseReason))
def test_recurrence_effect_only_for_a_completed_review(reason: CloseReason) -> None:
    outcome = apply(review(S.DUE, recurrence="every 3 months"), Close(reason), R_FROM)
    expected = (
        (CreateNextRecurrence(needs_confirmation=True),) if reason is CloseReason.COMPLETED else ()
    )
    assert outcome.effects == expected


def test_completed_review_without_recurrence_has_no_effect() -> None:
    assert apply(review(S.DUE), Close(CloseReason.COMPLETED), R_FROM).effects == ()


def test_completed_investigation_has_no_effect() -> None:
    outcome = apply(awaiting_inform(informed=True), Close(CloseReason.COMPLETED), EXPECTED_BY)
    assert outcome.effects == ()


def test_recurrence_effect_asks_for_confirmation() -> None:
    assert CreateNextRecurrence().needs_confirmation is True


# ----------------------------------------------- apply evaluates first (stale)


def test_stale_scheduled_review_can_complete_and_records_the_evaluated_status() -> None:
    stored = review(S.SCHEDULED)  # nightly job has not run yet
    task = apply(stored, Close(CloseReason.COMPLETED), R_FROM + DAY).task
    assert task.status_before_close is S.DUE


def test_stale_due_review_records_overdue_before_close() -> None:
    task = apply(review(S.DUE), Close(CloseReason.COMPLETED), R_TO + DAY).task
    assert task.status_before_close is S.OVERDUE


def test_stored_due_review_is_not_completable_before_due_from() -> None:
    with pytest.raises(IllegalTransition):
        apply(review(S.DUE), Close(CloseReason.COMPLETED), R_FROM - DAY)


def test_stale_investigation_records_awaiting_report_before_close() -> None:
    task = apply(investigation(S.SCHEDULED), Close(CloseReason.DECLINED), EXPECTED_BY + DAY).task
    assert task.status_before_close is S.AWAITING_REPORT


def test_apply_does_not_modify_its_input() -> None:
    stored = review(S.SCHEDULED)
    apply(stored, Close(CloseReason.DECLINED), R_FROM)
    assert stored == review(S.SCHEDULED)


# ---------------------------------------------------------------------- reopen


def test_reopen_restores_status_and_clears_close_fields() -> None:
    task = apply(
        closed(awaiting_inform(informed=True), CloseReason.COMPLETED), Reopen(), EXPECTED_BY
    ).task
    assert task == awaiting_inform(informed=True)
    assert task.close_reason is None
    assert task.status_before_close is None


@pytest.mark.parametrize(
    ("task", "today", "expected"),
    [
        (closed(review(S.SCHEDULED)), R_FROM + DAY, S.DUE),
        (closed(review(S.SCHEDULED)), R_TO + DAY, S.OVERDUE),
        (closed(review(S.OVERDUE)), R_FROM - DAY, S.SCHEDULED),
        (closed(investigation(S.SCHEDULED)), EXPECTED_BY + DAY, S.AWAITING_REPORT),
        (closed(investigation(S.AWAITING_REPORT)), EXPECTED_BY, S.SCHEDULED),
        (closed(received()), EXPECTED_BY + 30 * DAY, S.REPORT_RECEIVED),
    ],
)
def test_reopen_re_evaluates_for_today(task: Task, today: date, expected: Status) -> None:
    assert apply(task, Reopen(), today).task.status is expected


def test_reopen_with_a_recurrence_emits_no_effect() -> None:
    done = closed(review(S.DUE, recurrence="monthly"), CloseReason.COMPLETED)
    assert apply(done, Reopen(), R_FROM).effects == ()


# ----------------------------------------------------------------- misc / shape


def test_unknown_event_type_is_rejected() -> None:
    with pytest.raises(TypeError):
        apply(review(S.DUE), object(), R_FROM)  # type: ignore[arg-type]


def test_outcome_is_frozen_and_defaults_to_no_effects() -> None:
    outcome = Outcome(review())
    assert outcome.effects == ()
    with pytest.raises(FrozenInstanceError):
        outcome.effects = ()  # type: ignore[misc]


def test_full_investigation_life_cycle() -> None:
    today = EXPECTED_BY + DAY
    task = investigation()
    task = apply(task, DocumentMatchConfirmed(), today).task
    outcome = apply(task, Acknowledged(NextStep.REVIEW_VISIT), today)
    assert outcome.effects == (CreateFollowUpReview(),)
    task = apply(outcome.task, PatientInformed(), today).task
    task = apply(task, Close(CloseReason.COMPLETED), today).task
    assert task.status is S.CLOSED
    assert task.close_reason is CloseReason.COMPLETED
