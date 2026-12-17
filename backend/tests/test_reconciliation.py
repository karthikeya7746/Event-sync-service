"""Unified meeting construction and field-level reconciliation (synthetic records)."""

import random
from typing import Any

from app.duplicates import detect_duplicates
from app.matching.assignment import match_records
from app.pipeline import normalize_sources
from app.reconciliation.build import build_reconciliation, meeting_id
from app.reconciliation.models import ReconciliationResult, UnifiedMeeting
from tests.factories import calendar_row, crm_row, settings

ROOM = "HQ - Room 1"


def reconcile(crm_rows: list[Any], cal_rows: list[Any]) -> ReconciliationResult:
    normalization = normalize_sources(crm_rows, cal_rows, settings())
    matching = match_records(normalization.crm_records, normalization.calendar_records)
    duplicates = detect_duplicates(normalization.crm_records, normalization.calendar_records)
    return build_reconciliation(normalization, matching, duplicates)


def matched(crm_kw: dict | None = None, cal_kw: dict | None = None) -> UnifiedMeeting:
    """Reconcile one CRM row with one Calendar row that match (default factory rows do)."""
    result = reconcile([crm_row(**(crm_kw or {}))], [calendar_row(**(cal_kw or {}))])
    [meeting] = [m for m in result.meetings if m.composition == "matched"]
    return meeting


# ---- meeting construction ------------------------------------------------------------------------

def test_accepted_pair_becomes_one_meeting_with_stable_id() -> None:
    meeting = matched()
    assert [sr.source_id for sr in meeting.source_records] == ["CRM-T1", "CAL-T1"]
    assert meeting.id == meeting_id(["calendar:CAL-T1", "crm:CRM-T1"])
    assert meeting.match is not None and meeting.match.pair.score == 90.0
    assert "heuristic, not a probability" in "\n".join(meeting.match.explanation)


def test_unmatched_records_stay_separate_and_keep_their_reason() -> None:
    result = reconcile([crm_row(client_name="Nobody Known", client_company=None)], [calendar_row()])
    assert sorted(m.composition for m in result.meetings) == ["calendar_only", "crm_only"]
    assert all(m.match is None and m.matching_note for m in result.meetings)


def test_possible_match_is_a_relationship_not_a_merge() -> None:
    result = reconcile([crm_row()], [calendar_row(event_id="K1"), calendar_row(event_id="K2")])  # exact tie
    assert len(result.meetings) == 3 and all(m.composition != "matched" for m in result.meetings)
    assert len(result.possible_matches) == 2
    crm_meeting = next(m for m in result.meetings if m.composition == "crm_only")
    assert sorted(link.kind for link in crm_meeting.links) == ["possible_match", "possible_match"]
    assert crm_meeting.flags.has_possible_match


def test_potential_duplicates_stay_separate_meetings_linked_both_ways() -> None:
    later = calendar_row(event_id="K2", title="Ada - Q1 Update",
                         start_time="2025-03-10T14:30:00", end_time="2025-03-10T15:30:00")
    result = reconcile([], [calendar_row(event_id="K1"), later])
    assert len(result.meetings) == 2 and len(result.duplicates) == 1
    for meeting in result.meetings:
        [link] = meeting.links
        assert link.kind == "possible_duplicate" and link.relationship_id == result.duplicates[0].relationship_id
        assert meeting.flags.has_possible_duplicate
    assert result.summary.duplicate_relationships == 1  # counted once, not once per meeting


def test_unprocessable_entries_are_diagnostics_not_meetings() -> None:
    result = reconcile([crm_row(), "garbage"], [calendar_row()])
    assert len(result.unprocessable_records) == 1 and result.unprocessable_records[0].raw == "garbage"
    assert result.summary.source_records_total == 3 and result.summary.processable_records == 2


# ---- field preference and fallback --------------------------------------------------------------------

def test_field_source_preferences() -> None:
    f = matched().fields
    assert (f["title"].value, f["title"].value_source) == ("Analytical Engines - Quarterly Review", "calendar")
    assert f["title"].values["crm"].raw == "Quarterly Review"  # CRM subject kept alongside
    assert (f["start"].value_source, f["location"].value_source) == ("calendar", "calendar")
    assert (f["status"].value, f["status"].value_source) == ("confirmed", "crm")
    assert (f["client_name"].value, f["client_name"].value_source) == ("Ada Lovelace", "crm")
    assert f["organizer"].value == "grace.hopper@firma.com"
    assert "display policy, not proof of correctness" in f["title"].note


def test_missing_preferred_value_falls_back_to_other_source() -> None:
    f = matched(crm_kw={"location": ROOM}, cal_kw={"location": None, "title": None}).fields
    assert (f["location"].value, f["location"].value_source) == (ROOM, "crm")
    assert (f["title"].value, f["title"].value_source) == ("Quarterly Review", "crm")
    assert "Calendar has no value" in f["location"].note


def test_calendar_only_meeting_does_not_invent_client() -> None:
    result = reconcile([], [calendar_row()])
    f = result.meetings[0].fields
    assert f["client_name"].value is None and f["client_name"].values == {}
    assert "not inferred from attendees" in f["client_name"].note


# ---- location ---------------------------------------------------------------------------------------------

def test_equivalent_zoom_values_are_compatible_and_identical_text_is_exact() -> None:
    zoom = matched(crm_kw={"meeting_type": "Virtual", "location": "Zoom"}).fields["location"]
    assert zoom.agreement == "compatible" and zoom.details["platform"] == "agree"
    exact = matched(cal_kw={"location": ROOM}).fields["location"]
    assert exact.agreement == "exact_match"


def test_location_conflicts_and_missing_information() -> None:
    in_person_vs_zoom = matched().fields["location"]
    assert (in_person_vs_zoom.agreement, in_person_vs_zoom.needs_review) == ("conflict", True)
    assert in_person_vs_zoom.details["modality"] == "differ"
    teams = matched(crm_kw={"meeting_type": "Virtual", "location": "Microsoft Teams"}).fields["location"]
    assert teams.agreement == "conflict" and teams.details["platform"] == "differ"
    complementary = matched(crm_kw={"meeting_type": "Virtual", "location": None}).fields["location"]
    assert complementary.agreement == "compatible"  # CRM: only "virtual"; Calendar: the Zoom link


# ---- time ------------------------------------------------------------------------------------------------------

def test_time_discrepancies() -> None:
    def start(meeting_time: str | None):  # type: ignore[no-untyped-def]
        return matched(crm_kw={"meeting_time": meeting_time}).fields["start"]

    assert start("14:00").agreement == "exact_match"
    assert start("13:50").agreement == "minor_discrepancy"
    hour = start("13:00")
    assert hour.agreement == "conflict" and "whole-hour difference" in hour.note
    assert hour.value == {"date": "2025-03-10", "time": "14:00", "timezone": "America/New_York",
                          "time_known": True, "dst_status": "ok",
                          "timezone_assumed": True}  # Calendar preferred; naive timestamp
    assert "configured default" in hour.note and "not supplied by the source" in hour.note
    missing = start(None)
    assert missing.agreement == "missing" and "known only from Calendar" in missing.note


# ---- status ------------------------------------------------------------------------------------------------------

def test_disputed_cancellation_shows_no_single_status() -> None:
    for crm_status, cal_status in (("Cancelled", "confirmed"), ("Confirmed", "cancelled")):
        meeting = matched(crm_kw={"status": crm_status}, cal_kw={"status": cal_status})
        status = meeting.fields["status"]
        assert (status.value, status.value_source, status.agreement) == (None, None, "conflict")
        assert meeting.flags.status_disputed and "created_at is a creation time" in status.note
        assert {k: v.raw for k, v in status.values.items()} == {"crm": crm_status, "calendar": cal_status}


def test_unknown_or_missing_status_is_not_a_cancellation_dispute() -> None:
    unknown = matched(crm_kw={"status": "On hold"}).fields["status"]
    assert (unknown.agreement, unknown.value, unknown.value_source) == ("missing", "confirmed", "calendar")
    missing = matched(crm_kw={"status": "Cancelled"}, cal_kw={"status": None})
    assert missing.fields["status"].agreement == "missing" and not missing.flags.status_disputed
    assert missing.fields["status"].value == "cancelled"


def test_compatible_lifecycle_statuses() -> None:
    assert matched(crm_kw={"status": "Completed"}).fields["status"].agreement == "compatible"
    assert matched(crm_kw={"status": "Scheduled"}).fields["status"].agreement == "compatible"
    assert matched(crm_kw={"status": "Tentative"}).fields["status"].agreement == "minor_discrepancy"


# ---- roles, notes, provenance -------------------------------------------------------------------------------------

def test_owner_and_organizer_are_distinct_roles() -> None:
    f = matched(crm_kw={"relationship_owner": "Grace Hopper"},
                cal_kw={"organizer": "alan.turing@firma.com",
                        "attendees": ["grace.hopper@firma.com", "ada.lovelace@analytical.example"]}).fields
    assert f["relationship_owner"].agreement == f["organizer"].agreement == "not_compared"
    assert f["relationship_owner"].value == "Grace Hopper" and f["organizer"].value == "alan.turing@firma.com"


def test_crm_notes_and_calendar_description_are_separate() -> None:
    f = matched(crm_kw={"notes": "CRM note"}, cal_kw={"description": "Calendar text"}).fields
    assert (f["crm_notes"].value, f["calendar_description"].value) == ("CRM note", "Calendar text")
    assert f["crm_notes"].agreement == f["calendar_description"].agreement == "not_compared"


def test_provenance_and_original_records_are_exact() -> None:
    crm_raw, cal_raw = crm_row(meeting_date="03-10/2025"), calendar_row(attendees=["x[at]client.example"])
    result = reconcile([crm_raw], [cal_raw])
    for meeting in result.meetings:
        for sr in meeting.source_records:
            assert sr.raw == (crm_raw if sr.source == "crm" else cal_raw)
        for name in ("title", "status", "location"):
            for source, value in meeting.fields[name].values.items():
                original = {"title": "subject" if source == "crm" else "title",
                            "status": "status", "location": "location"}[name]
                assert value.raw == (crm_raw if source == "crm" else cal_raw)[original]


def test_reconciliation_does_not_mutate_inputs() -> None:
    normalization = normalize_sources([crm_row()], [calendar_row(), calendar_row(event_id="K2")], settings())
    matching = match_records(normalization.crm_records, normalization.calendar_records)
    duplicates = detect_duplicates(normalization.crm_records, normalization.calendar_records)
    before = (normalization.model_dump(), matching.model_dump(), [d.model_dump() for d in duplicates])
    build_reconciliation(normalization, matching, duplicates)
    assert (normalization.model_dump(), matching.model_dump(), [d.model_dump() for d in duplicates]) == before


# ---- invariants, counts, determinism ------------------------------------------------------------------------------------

ROWS_CRM = [crm_row(crm_id="A"), crm_row(crm_id="B", client_name="Nobody Known", meeting_time="09:00"),
            crm_row(crm_id="C", status="Cancelled", meeting_date="2025-03-11"), "bad entry"]
ROWS_CAL = [calendar_row(event_id="K1"),
            calendar_row(event_id="K2", title="Ada - Q1 Update", start_time="2025-03-10T14:30:00",
                         end_time="2025-03-10T15:30:00"),
            calendar_row(event_id="K3", start_time="2025-03-11T14:00:00", end_time="2025-03-11T15:00:00")]


def test_every_processable_record_belongs_to_exactly_one_meeting() -> None:
    result = reconcile(ROWS_CRM, ROWS_CAL)
    keys = [sr.record_key for m in result.meetings for sr in m.source_records]
    assert len(keys) == len(set(keys)) == result.summary.processable_records == 6
    s = result.summary
    assert s.meetings_total == s.matched + s.crm_only + s.calendar_only
    assert 2 * s.matched + s.crm_only + s.calendar_only == s.processable_records


def test_counts_match_the_meetings_and_relationships() -> None:
    result = reconcile(ROWS_CRM, ROWS_CAL)
    s = result.summary
    assert s.possible_match_relationships == len(result.possible_matches)
    assert s.duplicate_relationships == len(result.duplicates)
    links = [link for m in result.meetings for link in m.links]
    assert len(links) == 2 * (s.possible_match_relationships + s.duplicate_relationships)  # both ends
    assert s.meetings_with_conflicts == sum(1 for m in result.meetings if m.conflict_count)
    assert s.disputed_cancellations == sum(1 for m in result.meetings if m.flags.status_disputed) == 1


def _without_positions(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_positions(v) for k, v in value.items() if k != "position"}
    if isinstance(value, list):
        return [_without_positions(v) for v in value]
    return value


def test_results_do_not_depend_on_input_order() -> None:
    baseline = _without_positions(reconcile(ROWS_CRM, ROWS_CAL).model_dump())
    for seed in range(15):
        rng = random.Random(seed)
        crm_rows, cal_rows = ROWS_CRM[:], ROWS_CAL[:]
        rng.shuffle(crm_rows)
        rng.shuffle(cal_rows)
        assert _without_positions(reconcile(crm_rows, cal_rows).model_dump()) == baseline
