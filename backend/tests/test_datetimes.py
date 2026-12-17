from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.normalization.datetimes import (
    local_timepoint,
    parse_clock_time,
    parse_date,
    parse_timestamp,
    resolve_local_time,
)
from app.normalization.issues import IssueCollector

NY = ZoneInfo("America/New_York")


def collector() -> IssueCollector:
    return IssueCollector("crm", "crm:TEST")


# ---- dates -----------------------------------------------------------------

def test_iso_date() -> None:
    issues = collector()
    assert parse_date("2025-03-10", "meeting_date", issues) == date(2025, 3, 10)
    assert issues.issues == []


@pytest.mark.parametrize("text", ["03-15/2025", "15-03/2025", "03/15/2025", "15/3/2025"])
def test_nonstandard_date_with_only_one_valid_reading(text: str) -> None:
    issues = collector()
    assert parse_date(text, "meeting_date", issues) == date(2025, 3, 15)
    assert [i.code for i in issues.issues] == ["NONSTANDARD_DATE_FORMAT"]
    assert issues.issues[0].raw_value == text


def test_same_day_and_month_is_not_ambiguous() -> None:
    issues = collector()
    assert parse_date("03/03/2025", "meeting_date", issues) == date(2025, 3, 3)
    assert [i.code for i in issues.issues] == ["NONSTANDARD_DATE_FORMAT"]


def test_ambiguous_date_is_not_guessed() -> None:
    issues = collector()
    assert parse_date("03/04/2025", "meeting_date", issues) is None
    assert [i.code for i in issues.issues] == ["AMBIGUOUS_DATE"]
    assert issues.issues[0].kind == "processing_error"


@pytest.mark.parametrize("text", ["2025-02-30", "next tuesday", "13/13/2025", "2025/03/10"])
def test_unparseable_dates(text: str) -> None:
    issues = collector()
    assert parse_date(text, "meeting_date", issues) is None
    assert [i.code for i in issues.issues] == ["UNPARSEABLE_DATE"]


# ---- clock times -------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [("14:00", time(14, 0)), ("8:30", time(8, 30)),
                                           ("23:59:59", time(23, 59, 59))])
def test_valid_clock_times(text: str, expected: time) -> None:
    assert parse_clock_time(text, "meeting_time", collector()) == expected


@pytest.mark.parametrize("text", ["24:00", "2pm", "12:60", "noon"])
def test_invalid_clock_times(text: str) -> None:
    issues = collector()
    assert parse_clock_time(text, "meeting_time", issues) is None
    assert [i.code for i in issues.issues] == ["INVALID_TIME"]


def test_missing_time_is_not_invented() -> None:
    point = local_timepoint({}, date(2025, 3, 18), None, NY, "meeting_time", collector())
    assert point.local_date == date(2025, 3, 18)
    assert point.wall_time is None and point.instant_utc is None


# ---- timestamps and timezones ----------------------------------------------

def test_utc_timestamp_converted_with_daylight_saving_time() -> None:
    # 2025-03-13 is after US DST began (2025-03-09): New York is UTC-4.
    point = parse_timestamp("2025-03-13T19:00:00Z", "start_time", NY, collector())
    assert point is not None
    assert point.wall_time == time(15, 0)
    assert point.instant_utc == datetime(2025, 3, 13, 19, 0, tzinfo=timezone.utc)
    assert point.source_utc_offset == "+00:00" and point.timezone_assumed is False


def test_utc_timestamp_converted_before_daylight_saving_time() -> None:
    # 2025-03-07 is before DST: New York is UTC-5.
    point = parse_timestamp("2025-03-07T19:00:00Z", "start_time", NY, collector())
    assert point is not None and point.wall_time == time(14, 0)


def test_explicit_non_utc_offset() -> None:
    point = parse_timestamp("2025-03-10T14:00:00-05:00", "start_time", NY, collector())
    assert point is not None
    assert point.instant_utc == datetime(2025, 3, 10, 19, 0, tzinfo=timezone.utc)
    assert point.wall_time == time(15, 0)  # 19:00 UTC is 15:00 EDT on 3/10
    assert point.source_utc_offset == "-05:00"


def test_naive_timestamp_uses_default_timezone() -> None:
    point = parse_timestamp("2025-03-10T14:00:00", "start_time", NY, collector())
    assert point is not None
    assert point.timezone_assumed is True and point.source_utc_offset is None
    assert point.instant_utc == datetime(2025, 3, 10, 18, 0, tzinfo=timezone.utc)


def test_timestamp_without_seconds_is_accepted() -> None:
    issues = collector()
    point = parse_timestamp("2025-03-14T20:00", "end_time", NY, issues)
    assert point is not None and point.wall_time == time(20, 0) and issues.issues == []


def test_date_only_timestamp_does_not_invent_a_time() -> None:
    issues = collector()
    point = parse_timestamp("2025-03-14", "start_time", NY, issues)
    assert point is not None and point.local_date == date(2025, 3, 14) and point.wall_time is None
    assert [i.code for i in issues.issues] == ["DATE_ONLY_TIMESTAMP"]


@pytest.mark.parametrize("text", ["tomorrow 10am", "2025-13-01T10:00:00", "2025-03-10T25:00:00"])
def test_unparseable_timestamps(text: str) -> None:
    issues = collector()
    assert parse_timestamp(text, "start_time", NY, issues) is None
    assert [i.code for i in issues.issues] == ["UNPARSEABLE_TIMESTAMP"]


# ---- daylight saving time edge cases ---------------------------------------

def test_ambiguous_fall_back_time_has_no_instant() -> None:
    issues = collector()
    # 2025-11-02 01:30 happens twice in New York (clocks go back at 02:00).
    point = parse_timestamp("2025-11-02T01:30:00", "start_time", NY, issues)
    assert point is not None
    assert point.dst_status == "ambiguous" and point.instant_utc is None
    assert point.wall_time == time(1, 30)  # wall-clock value preserved
    assert [i.code for i in issues.issues] == ["DST_AMBIGUOUS_LOCAL_TIME"]


def test_nonexistent_spring_forward_time_has_no_instant() -> None:
    issues = collector()
    # 2025-03-09 02:30 never happens in New York (clocks jump from 02:00 to 03:00).
    point = parse_timestamp("2025-03-09T02:30:00", "start_time", NY, issues)
    assert point is not None
    assert point.dst_status == "nonexistent" and point.instant_utc is None
    assert [i.code for i in issues.issues] == ["DST_NONEXISTENT_LOCAL_TIME"]


def test_resolve_local_time_ordinary_time() -> None:
    instant, status = resolve_local_time(datetime(2025, 7, 1, 9, 0), NY)
    assert status == "ok" and instant == datetime(2025, 7, 1, 13, 0, tzinfo=timezone.utc)


def test_elapsed_time_across_dst_change_uses_utc_instants() -> None:
    # Wall clock says 5 hours apart, but only 4 real hours pass (one hour is skipped).
    before = parse_timestamp("2025-03-08T23:00:00", "start_time", NY, collector())
    after = parse_timestamp("2025-03-09T04:00:00", "start_time", NY, collector())
    assert before and after and before.instant_utc and after.instant_utc
    assert after.instant_utc - before.instant_utc == timedelta(hours=4)
