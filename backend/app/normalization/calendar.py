"""Normalize one Calendar record, plus a source-wide timezone-consistency check."""

from collections import Counter
from typing import Any
from zoneinfo import ZoneInfo

from app.config import Settings
from app.models import Attendee, AttendeeListStatus, Issue, NormalizedCalendarRecord, RawRecord
from app.normalization.classification import classify_calendar
from app.normalization.datetimes import parse_timestamp
from app.normalization.issues import IssueCollector
from app.normalization.locations import parse_location
from app.normalization.people import parse_attendee
from app.normalization.statuses import normalize_status
from app.normalization.values import normalize_text, read_text


def _attendees(data: dict[str, Any], internal_domains: tuple[str, ...],
               issues: IssueCollector) -> tuple[list[Attendee], AttendeeListStatus]:
    value = data.get("attendees")
    if value is None:
        issues.warning("MISSING_ATTENDEES", "attendees", None, "No attendee list given.")
        return [], "missing"
    if not isinstance(value, list):
        issues.error("INVALID_FIELD_TYPE", "attendees", value,
                     f"Expected a list of attendees but found {type(value).__name__}; not used.")
        return [], "invalid"
    if not value:
        issues.warning("EMPTY_ATTENDEE_LIST", "attendees", value,
                       "Attendee list is empty; it gives no evidence about who attends.")
        return [], "empty"
    return [parse_attendee(entry, f"attendees[{i}]", internal_domains, issues)
            for i, entry in enumerate(value)], "present"


def _is_recurring(data: dict[str, Any], issues: IssueCollector) -> bool | None:
    value = data.get("is_recurring")
    if value is None or isinstance(value, bool):
        return value
    issues.error("INVALID_FIELD_TYPE", "is_recurring", value,
                 f"Expected true/false but found {type(value).__name__}; not used.")
    return None


def normalize_calendar_record(raw: RawRecord, settings: Settings) -> NormalizedCalendarRecord:
    data: dict = raw.data
    issues = IssueCollector("calendar", raw.record_key)
    tz = ZoneInfo(settings.default_timezone)

    title = read_text(data, "title", issues)
    if title is None:
        issues.warning("MISSING_TITLE", "title", data.get("title"), "No title given.")

    start_text = read_text(data, "start_time", issues)
    start = parse_timestamp(start_text, "start_time", tz, issues) if start_text else None
    if start_text is None:
        issues.error("MISSING_START", "start_time", data.get("start_time"),
                     "No start time; this record cannot be matched automatically.")

    end_text = read_text(data, "end_time", issues)
    end = parse_timestamp(end_text, "end_time", tz, issues) if end_text else None
    if end_text is None:
        issues.warning("MISSING_END", "end_time", data.get("end_time"), "No end time given.")
    if start and end and start.instant_utc and end.instant_utc and end.instant_utc < start.instant_utc:
        issues.error("END_BEFORE_START", "end_time", end_text,
                     "End time is before the start time; the end time is not used.")
        end = None

    organizer_text = read_text(data, "organizer", issues)
    organizer = (parse_attendee(organizer_text, "organizer", settings.internal_domains, issues)
                 if organizer_text else None)
    if organizer_text is None:
        issues.warning("MISSING_ORGANIZER", "organizer", data.get("organizer"), "No organizer given.")

    attendees, list_status = _attendees(data, settings.internal_domains, issues)
    status_raw = read_text(data, "status", issues)

    return NormalizedCalendarRecord(
        record_key=raw.record_key,
        source_id=raw.source_id,
        position=raw.position,
        raw=data,
        title=title,
        title_norm=normalize_text(title) if title else None,
        start=start,
        end=end,
        location=parse_location(read_text(data, "location", issues), issues),
        status_raw=status_raw,
        status=normalize_status(status_raw, "status", issues),
        notes=read_text(data, "description", issues),
        classification=classify_calendar(attendees, list_status),
        matchable=start is not None and start.local_date is not None,
        organizer=organizer,
        attendees=attendees,
        attendee_list_status=list_status,
        is_recurring=_is_recurring(data, issues),
        issues=[*raw.issues, *issues.issues],
    )


def flag_mixed_timezone_styles(records: list[NormalizedCalendarRecord]) -> None:
    """If a source mixes timestamps with and without an explicit offset, warn on the
    records that use the less common style (ties: the explicit-offset style).

    This is a source-wide check, so it runs after every record is normalized."""
    def style(point: Any) -> str:
        return "explicit_offset" if point.source_utc_offset else "no_timezone"

    per_record = {
        r.record_key: [style(p) for p in (r.start, r.end) if p is not None and p.wall_time is not None]
        for r in records
    }
    counts = Counter(s for styles in per_record.values() for s in styles)
    if len(counts) < 2:
        return
    minority = ("explicit_offset" if counts["explicit_offset"] <= counts["no_timezone"]
                else "no_timezone")
    if minority == "explicit_offset":
        message = ("This record's timestamps carry an explicit UTC offset, while most timestamps in "
                   "this source have no timezone. Both were converted to the default timezone, but "
                   "the inconsistency may indicate a timezone interpretation problem.")
    else:
        message = ("This record's timestamps have no timezone, while most timestamps in this source "
                   "carry an explicit UTC offset. The default timezone was assumed for them.")

    for record in records:
        if minority in per_record[record.record_key]:
            record.issues.append(Issue(
                kind="data_quality_warning", code="MIXED_TIMEZONE_FORMAT", source="calendar",
                record_key=record.record_key, field="start_time/end_time",
                raw_value=[record.raw.get("start_time"), record.raw.get("end_time")],
                message=message,
            ))
