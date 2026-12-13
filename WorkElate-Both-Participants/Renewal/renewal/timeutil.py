"""Timestamp parsing and formatting utilities (IST output, offset-aware comparisons)."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def parse_ts(value: str) -> datetime:
    """Parse an ISO-8601 timestamp with explicit UTC offset (supports 'Z' on Python 3.9+)."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Invalid timestamp: {value!r}")
    normalized = value.strip()
    if normalized.endswith(("Z", "z")):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"Timestamp must include timezone offset: {value!r}")
    return dt


def fmt_ist(dt: datetime) -> str:
    """Format a timezone-aware datetime in IST to minute precision."""
    if dt.tzinfo is None:
        raise ValueError("Cannot format naive datetime")
    return dt.astimezone(IST).isoformat(timespec="minutes")
