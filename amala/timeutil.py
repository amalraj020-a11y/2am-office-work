"""IST-aware time helpers. All schedule logic is expressed in Asia/Kolkata."""
from __future__ import annotations

import datetime as dt

try:
    from zoneinfo import ZoneInfo
    IST = ZoneInfo("Asia/Kolkata")
except Exception:  # tzdata missing: IST has no DST so a fixed offset is exact
    IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")

UTC = dt.timezone.utc


def now_utc() -> dt.datetime:
    return dt.datetime.now(UTC)


def to_ist(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        raise ValueError("naive datetime is not allowed")
    return value.astimezone(IST)


def iso(value: dt.datetime) -> str:
    """Canonical UTC ISO string; lexicographically comparable."""
    return value.astimezone(UTC).isoformat(timespec="seconds")


def parse_iso(text: str) -> dt.datetime:
    value = dt.datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError("timestamp must carry a UTC offset")
    return value


def slot_instant(day: dt.date, hhmm: str) -> dt.datetime:
    hour, minute = (int(part) for part in hhmm.split(":"))
    return dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)
