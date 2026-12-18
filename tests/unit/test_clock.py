from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from app.domain.clock import today_ist


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # IST is UTC+5:30, so 18:30 UTC is exactly midnight IST.
        (datetime(2026, 3, 10, 18, 29, 59, tzinfo=UTC), date(2026, 3, 10)),
        (datetime(2026, 3, 10, 18, 30, 0, tzinfo=UTC), date(2026, 3, 11)),
        (datetime(2026, 3, 10, 0, 0, 0, tzinfo=UTC), date(2026, 3, 10)),
        (datetime(2026, 3, 10, 23, 59, 59, tzinfo=UTC), date(2026, 3, 11)),
        # Year boundary.
        (datetime(2026, 12, 31, 18, 30, tzinfo=UTC), date(2027, 1, 1)),
        # An IST-zoned instant keeps its own day.
        (
            datetime(2026, 3, 10, 23, 59, tzinfo=timezone(timedelta(hours=5, minutes=30))),
            date(2026, 3, 10),
        ),
        # A zone behind UTC: 20:00 at UTC-5 is 01:30 next day IST.
        (datetime(2026, 3, 10, 20, 0, tzinfo=timezone(timedelta(hours=-5))), date(2026, 3, 11)),
    ],
)
def test_today_ist(now: datetime, expected: date) -> None:
    assert today_ist(now) == expected


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        today_ist(datetime(2026, 3, 10, 12, 0))


def test_non_datetime_is_rejected() -> None:
    with pytest.raises(TypeError):
        today_ist(date(2026, 3, 10))  # type: ignore[arg-type]
