"""Calendar-day helper for the clinic time zone (Asia/Kolkata).

The caller reads the system clock and passes the instant in; nothing here reads it.
The resulting date is what the status engine receives as ``today``.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def today_ist(now: datetime) -> date:
    """Return the Asia/Kolkata calendar date of an aware instant.

    A naive datetime is rejected: its zone is unknown, so the date could be wrong by a day.
    """
    if not isinstance(now, datetime):
        raise TypeError("now must be a datetime")
    if now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(IST).date()
