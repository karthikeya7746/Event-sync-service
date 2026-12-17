"""Dates, clock times and timestamps, with explicit timezone and DST handling.

Rules:
- Naive (no timezone) values are interpreted in the configured default timezone.
- Values with an explicit offset are converted: offset -> UTC -> default timezone.
- Local times that occur twice (DST ends) or never (DST starts) keep their
  wall-clock value but get no UTC instant, so they can never act as precise
  matching evidence.
- Nothing is invented: a missing time stays missing.
"""

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.models import DstStatus, TimePoint
from app.normalization.issues import IssueCollector

UTC = timezone.utc

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NUMERIC_DATE = re.compile(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$")
_CLOCK_TIME = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")
_HAS_CLOCK_PART = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}")


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(text: str, field: str, issues: IssueCollector) -> date | None:
    """Parse a calendar date.

    Accepts ISO "YYYY-MM-DD". As a fallback, accepts "A-B-YYYY" / "A/B/YYYY"
    (any mix of - and /) only when exactly one day/month reading is valid,
    e.g. "03-15/2025" can only be 15 March. "03/04/2025" could be either, so it
    is rejected rather than guessed.
    """
    if _ISO_DATE.match(text):
        parsed = _safe_date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
        if parsed is None:
            issues.error("UNPARSEABLE_DATE", field, text, f"'{text}' is not a real calendar date.")
        return parsed

    match = _NUMERIC_DATE.match(text)
    if match:
        first, second, year = (int(g) for g in match.groups())
        readings = {
            d for d in (_safe_date(year, first, second), _safe_date(year, second, first)) if d
        }
        if len(readings) == 1:
            parsed = readings.pop()
            issues.warning("NONSTANDARD_DATE_FORMAT", field, text,
                           f"'{text}' is not in YYYY-MM-DD format; interpreted as {parsed.isoformat()} "
                           "(the only valid day/month reading).")
            return parsed
        if len(readings) == 2:
            issues.error("AMBIGUOUS_DATE", field, text,
                         f"'{text}' could be {sorted(readings)[0].isoformat()} or "
                         f"{sorted(readings)[1].isoformat()}; the date was left unknown.")
            return None

    issues.error("UNPARSEABLE_DATE", field, text, f"'{text}' is not a recognizable date.")
    return None


def parse_clock_time(text: str, field: str, issues: IssueCollector) -> time | None:
    """Parse a 24-hour clock time "HH:MM" or "HH:MM:SS"."""
    match = _CLOCK_TIME.match(text)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        second = int(match.group(3) or 0)
        if hour < 24 and minute < 60 and second < 60:
            return time(hour, minute, second)
    issues.error("INVALID_TIME", field, text, f"'{text}' is not a valid 24-hour time (HH:MM).")
    return None


def resolve_local_time(naive: datetime, tz: ZoneInfo) -> tuple[datetime | None, DstStatus]:
    """Convert a naive local datetime to a UTC instant, detecting DST problems.

    Python marks the two possible readings of a local time with `fold` (0 = first,
    1 = second). If both readings have the same UTC offset the time is unambiguous.
    Otherwise it is either:
    - ambiguous: it really happens twice (clocks go back), or
    - nonexistent: it is skipped (clocks jump forward). A UTC round-trip does not
      return the same wall-clock time in that case.
    """
    first = naive.replace(tzinfo=tz, fold=0)
    second = naive.replace(tzinfo=tz, fold=1)
    if first.utcoffset() == second.utcoffset():
        return first.astimezone(UTC), "ok"
    round_trip = first.astimezone(UTC).astimezone(tz).replace(tzinfo=None)
    return None, ("ambiguous" if round_trip == naive else "nonexistent")


def local_timepoint(
    raw: Any, local_date: date, wall_time: time | None, tz: ZoneInfo, field: str,
    issues: IssueCollector,
) -> TimePoint:
    """A TimePoint for a local date and (optional) clock time with no timezone."""
    if wall_time is None:
        return TimePoint(raw=raw, local_date=local_date, wall_time=None, instant_utc=None,
                         timezone=tz.key, timezone_assumed=False, source_utc_offset=None)

    naive = datetime.combine(local_date, wall_time)
    instant, dst_status = resolve_local_time(naive, tz)
    if dst_status == "ambiguous":
        issues.warning("DST_AMBIGUOUS_LOCAL_TIME", field, raw,
                       f"{naive:%Y-%m-%d %H:%M} happens twice in {tz.key} (daylight saving time ends); "
                       "the exact instant is unknown and will not be used for matching.")
    elif dst_status == "nonexistent":
        issues.warning("DST_NONEXISTENT_LOCAL_TIME", field, raw,
                       f"{naive:%Y-%m-%d %H:%M} does not exist in {tz.key} (clocks jump forward); "
                       "the exact instant is unknown and will not be used for matching.")
    return TimePoint(raw=raw, local_date=local_date, wall_time=wall_time, instant_utc=instant,
                     timezone=tz.key, timezone_assumed=True, source_utc_offset=None,
                     dst_status=dst_status)


def _format_offset(offset: timedelta) -> str:
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    hours, minutes = divmod(abs(total_minutes), 60)
    return f"{sign}{hours:02d}:{minutes:02d}"


def parse_timestamp(text: str, field: str, tz: ZoneInfo, issues: IssueCollector) -> TimePoint | None:
    """Parse an ISO-8601 timestamp such as "2025-03-13T19:00:00Z" or "2025-03-10T14:00:00"."""
    if not _HAS_CLOCK_PART.match(text):
        if _ISO_DATE.match(text):
            local_date = parse_date(text, field, issues)
            if local_date is None:
                return None
            issues.warning("DATE_ONLY_TIMESTAMP", field, text,
                           f"'{text}' has a date but no time; the time was left unknown.")
            return local_timepoint(text, local_date, None, tz, field, issues)
        issues.error("UNPARSEABLE_TIMESTAMP", field, text, f"'{text}' is not an ISO-8601 timestamp.")
        return None

    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        issues.error("UNPARSEABLE_TIMESTAMP", field, text, f"'{text}' is not a valid ISO-8601 timestamp.")
        return None

    offset = parsed.utcoffset()
    if offset is None:  # naive: interpret in the default timezone
        return local_timepoint(text, parsed.date(), parsed.time(), tz, field, issues)

    instant = parsed.astimezone(UTC)
    local = instant.astimezone(tz)
    return TimePoint(raw=text, local_date=local.date(), wall_time=local.time(), instant_utc=instant,
                     timezone=tz.key, timezone_assumed=False, source_utc_offset=_format_offset(offset))
