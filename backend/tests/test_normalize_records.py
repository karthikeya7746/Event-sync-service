"""Whole-record normalization for each source, using synthetic records."""

from datetime import date, time

from app.normalization.calendar import flag_mixed_timezone_styles, normalize_calendar_record
from app.normalization.crm import normalize_crm_record
from tests.factories import calendar_row, codes, crm_row, raw_calendar, raw_crm, settings

SETTINGS = settings()


def crm(**overrides):  # type: ignore[no-untyped-def]
    return normalize_crm_record(raw_crm(crm_row(**overrides)), SETTINGS)


def cal(**overrides):  # type: ignore[no-untyped-def]
    return normalize_calendar_record(raw_calendar(calendar_row(**overrides)), SETTINGS)


# ---- CRM ----------------------------------------------------------------------------

def test_valid_crm_record() -> None:
    record = crm()
    assert record.issues == []
    assert record.start and record.start.local_date == date(2025, 3, 10)
    assert record.start.wall_time == time(14, 0) and record.start.timezone_assumed
    assert record.client_identity == "named" and record.client_name_norm == "ada lovelace"
    assert record.owner_name_norm == "grace hopper"
    assert (record.status_raw, record.status) == ("Confirmed", "confirmed")
    assert record.location.modality == "in_person"
    assert record.location.modality_basis == "location_text_and_meeting_type"
    assert record.classification.value == "client" and record.matchable


def test_crm_missing_time_keeps_date_and_invents_nothing() -> None:
    record = crm(meeting_time=None)
    assert record.start and record.start.wall_time is None and record.start.instant_utc is None
    assert record.matchable and codes(record) == ["MISSING_TIME"]


def test_crm_unusable_date_makes_record_unmatchable_but_keeps_it() -> None:
    record = crm(meeting_date="03/04/2025")
    assert record.start is None and not record.matchable
    assert codes(record) == ["AMBIGUOUS_DATE"]
    assert record.raw["meeting_date"] == "03/04/2025"


def test_crm_missing_date() -> None:
    record = crm(meeting_date=None)
    assert not record.matchable and "MISSING_DATE" in codes(record)


def test_crm_missing_values_and_blank_strings() -> None:
    record = crm(location=None, notes="", client_company="   ", status=None)
    assert record.location.text_norm is None
    assert record.notes is None and record.client_company is None
    # Order-independent, but checks every issue's code, field, kind and raw value
    # (not just the codes), and that a missing location raises no issue at all.
    assert sorted((i.code, i.field, i.kind, i.raw_value) for i in record.issues) == [
        ("EMPTY_STRING_AS_MISSING", "client_company", "data_quality_warning", "   "),
        ("EMPTY_STRING_AS_MISSING", "notes", "data_quality_warning", ""),
        ("MISSING_STATUS", "status", "data_quality_warning", None),
    ]
    assert record.status == "unknown" and record.status_raw is None


def test_crm_wrong_field_type_is_an_error_not_a_crash() -> None:
    record = crm(subject=123)
    assert record.title is None
    assert codes(record) == ["INVALID_FIELD_TYPE", "MISSING_TITLE"]


def test_crm_placeholders() -> None:
    multi = crm(client_name="Multiple")
    unknown = crm(client_name="TBD", meeting_type="Virtual", location=None)
    assert (multi.client_identity, multi.client_name_norm, multi.classification.value) == (
        "multi_party_placeholder", None, "multi_client")
    assert (unknown.client_identity, unknown.classification.value) == ("unknown_placeholder", "unknown")
    assert codes(multi) == ["MULTI_PARTY_PLACEHOLDER"] and codes(unknown) == ["UNKNOWN_IDENTITY_PLACEHOLDER"]


def test_crm_internal_meeting_and_modality_from_type() -> None:
    internal = crm(meeting_type="Internal", client_name=None, client_company=None)
    virtual = crm(meeting_type="Virtual", location=None)
    assert internal.classification.value == "internal"
    assert internal.location.modality == "in_person"  # from the room text, not from "Internal"
    assert (virtual.location.modality, virtual.location.modality_basis) == ("virtual", "meeting_type")


def test_crm_inconsistent_modality_is_flagged() -> None:
    record = crm(meeting_type="In-Person", location="Zoom")
    assert record.location.modality == "unknown" and codes(record) == ["MODALITY_INCONSISTENT"]


# ---- Calendar ---------------------------------------------------------------------------

def test_valid_calendar_record() -> None:
    record = cal()
    assert record.issues == []
    assert record.start and record.end and record.end.wall_time == time(15, 0)
    assert record.organizer and record.organizer.is_internal
    assert [a.email for a in record.attendees] == ["grace.hopper@firma.com", "ada.lovelace@analytical.example"]
    assert record.classification.value == "client"
    assert (record.location.platform, record.is_recurring) == ("zoom", False)


def test_calendar_empty_attendee_list() -> None:
    record = cal(attendees=[])
    assert record.attendee_list_status == "empty" and record.classification.value == "unknown"
    assert codes(record) == ["EMPTY_ATTENDEE_LIST"]


def test_calendar_attendees_not_a_list() -> None:
    record = cal(attendees="ada@example.com")
    assert record.attendee_list_status == "invalid" and codes(record) == ["INVALID_FIELD_TYPE"]


def test_calendar_end_before_start_is_not_used() -> None:
    record = cal(end_time="2025-03-10T13:00:00")
    assert record.end is None and codes(record) == ["END_BEFORE_START"]


def test_calendar_missing_start_is_unmatchable() -> None:
    record = cal(start_time=None)
    assert not record.matchable and "MISSING_START" in codes(record)


def test_calendar_invalid_is_recurring() -> None:
    record = cal(is_recurring="yes")
    assert record.is_recurring is None and codes(record) == ["INVALID_FIELD_TYPE"]


def test_malformed_location_url_does_not_stop_normalization_pipeline() -> None:
    """A bad URL on one record must warn and leave later records unaffected."""
    bad = cal(event_id="CAL-BAD", location="Zoom - https://[bad")
    good = cal(event_id="CAL-OK", location="HQ - Conference Room B")
    assert "MALFORMED_LOCATION_URL" in codes(bad)
    assert bad.raw["location"] == "Zoom - https://[bad"
    assert bad.location.platform == "zoom" and bad.location.url is None
    assert codes(good) == []
    assert good.location.text_norm == "hq conference room b"
    assert good.location.modality == "in_person"


def test_mixed_timezone_styles_flag_the_minority() -> None:
    records = [cal(event_id=f"CAL-{i}") for i in range(3)]
    records.append(cal(event_id="CAL-Z", start_time="2025-03-10T18:00:00Z", end_time="2025-03-10T19:00:00Z"))
    flag_mixed_timezone_styles(records)
    assert [codes(r) for r in records] == [[], [], [], ["MIXED_TIMEZONE_FORMAT"]]


def test_consistent_timezone_styles_are_not_flagged() -> None:
    records = [cal(event_id=f"CAL-{i}") for i in range(3)]
    flag_mixed_timezone_styles(records)
    assert all(codes(r) == [] for r in records)
