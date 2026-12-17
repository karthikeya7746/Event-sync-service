"""Boundary and classification tests for reconciliation behaviour."""

from app.normalization.locations import parse_location
from app.matching.signals import compare_locations
from tests.factories import calendar_row, crm_row
from tests.matching_helpers import cal, crm, same_day
from tests.test_reconciliation import matched, reconcile

ROOM = "HQ - Room 1"
INTERNAL_ONLY = ["grace.hopper@firma.com", "alan.turing@firma.com"]


# ---- equivalent platforms (shared location rule) ----------------------------------------------------

def test_platform_name_and_bare_link_are_equivalent() -> None:
    for name, link in (("Zoom", "https://zoom.us/j/123"), ("Microsoft Teams", "https://teams.microsoft.com/l/x")):
        value, text = compare_locations(parse_location(name), parse_location(link), "A", "B")
        assert value == 1.0 and "same platform" in text
    field = matched(crm_kw={"meeting_type": "Virtual", "location": "Zoom"},
                    cal_kw={"location": "https://zoom.us/j/9"}).fields["location"]
    assert field.agreement == "compatible" and not field.needs_review


# ---- placeholders: never shown as names, never negative evidence ----------------------------------------

def test_unknown_owner_placeholder_is_unavailable_not_negative() -> None:
    record = crm(relationship_owner="TBD")
    assert record.owner_name is None and "UNKNOWN_IDENTITY_PLACEHOLDER" in [i.code for i in record.issues]
    assert same_day(record, cal()).signal("owner").value is None


def test_placeholder_client_company_and_owner_are_not_displayed_as_names() -> None:
    internal_cal = {"attendees": INTERNAL_ONLY, "location": ROOM}
    f = matched(crm_kw={"client_name": "TBD", "client_company": "Unknown", "relationship_owner": "Grace Hopper",
                        "location": ROOM}, cal_kw=internal_cal).fields
    assert f["client_name"].value is None and f["client_name"].values["crm"].raw == "TBD"
    assert "placeholder for an unknown identity" in f["client_name"].note
    assert f["client_company"].value is None and f["client_company"].values["crm"].raw == "Unknown"
    owner = reconcile([crm_row(relationship_owner="Unknown")], []).meetings[0].fields["relationship_owner"]
    assert owner.value is None and owner.values["crm"].raw == "Unknown"
    assert "placeholder for an unknown identity" in owner.note


def test_multi_party_marker_is_shown_with_an_explanation() -> None:
    f = reconcile([crm_row(client_name="Multiple")], []).meetings[0].fields["client_name"]
    assert f.value == "Multiple" and "several unnamed parties" in f.note


# ---- single-source meetings and missing preferred values --------------------------------------------------

def test_crm_only_meeting_has_no_calendar_values() -> None:
    f = reconcile([crm_row(client_name="Nobody Known", client_company=None)], []).meetings[0].fields
    assert (f["start"].value["time"], f["start"].value_source) == ("14:00", "crm")
    assert f["end"].value is None and f["end"].values == {}
    assert f["organizer"].value is None and f["attendees"].value is None
    assert f["title"].note.startswith("Value from CRM, the only source")
    assert "display policy" not in f["title"].note  # no preference applies with one source


def test_calendar_only_meeting_has_no_crm_values() -> None:
    f = reconcile([], [calendar_row()]).meetings[0].fields
    assert (f["client_name"].value, f["client_company"].value, f["relationship_owner"].value) == (None, None, None)
    assert f["end"].value["time"] == "15:00"


def test_no_location_in_either_source_shows_no_value() -> None:
    f = matched(crm_kw={"meeting_type": "Virtual", "location": None}, cal_kw={"location": None}).fields["location"]
    assert f.value is None and f.agreement == "missing" and not f.needs_review


# ---- times: no misleading intervals, DST, date-only ---------------------------------------------------------

def test_crm_start_is_never_combined_with_a_calendar_end() -> None:
    # Calendar has only a date (+ an end), CRM has a time: the start shown comes from CRM.
    result = reconcile([crm_row()], [calendar_row(start_time="2025-03-10", end_time="2025-03-10T15:30:00")])
    [meeting] = [m for m in result.meetings if m.composition == "matched"]
    start, end = meeting.fields["start"], meeting.fields["end"]
    assert (start.value_source, start.value["time"]) == ("crm", "14:00")
    assert end.value is None and end.values["calendar"].raw == "2025-03-10T15:30:00"
    assert "neither source states" in end.note


def test_calendar_start_and_end_are_shown_together() -> None:
    f = matched().fields
    assert (f["start"].value_source, f["end"].value_source) == ("calendar", "calendar")
    assert (f["start"].value["time"], f["end"].value["time"]) == ("14:00", "15:00")


def test_both_sources_date_only_shows_no_time() -> None:
    result = reconcile([crm_row(meeting_time=None)], [calendar_row(start_time="2025-03-10", end_time=None)])
    [meeting] = [m for m in result.meetings if m.composition == "matched"]
    start = meeting.fields["start"]
    assert start.value == {"date": "2025-03-10", "time": None, "timezone": "America/New_York",
                           "time_known": False, "dst_status": "ok", "timezone_assumed": False}
    assert start.agreement == "missing" and "neither source gives a time" in start.note


def test_ambiguous_dst_times_compare_on_wall_clock() -> None:
    result = reconcile([crm_row(meeting_date="2025-11-02", meeting_time="01:30")],
                       [calendar_row(start_time="2025-11-02T01:30:00", end_time="2025-11-02T02:30:00")])
    [meeting] = [m for m in result.meetings if m.composition == "matched"]
    start = meeting.fields["start"]
    assert start.agreement == "exact_match" and "wall-clock" in start.note
    assert start.value["dst_status"] == "ambiguous"
    assert start.values["crm"].normalized["instant_utc"] is None  # no invented instant


# ---- provenance accuracy -------------------------------------------------------------------------------------

def test_selected_value_matches_its_declared_source() -> None:
    result = reconcile([crm_row(crm_id="A"), crm_row(crm_id="B", status="Tentative", meeting_date="2025-03-11")],
                       [calendar_row(event_id="K1", location=None),
                        calendar_row(event_id="K2", start_time="2025-03-11T14:00:00", end_time=None)])
    for meeting in result.meetings:
        for name in ("title", "location"):
            f = meeting.fields[name]
            if f.value_source:
                assert f.value == f.values[f.value_source].raw
        status = meeting.fields["status"]
        if status.value_source:
            assert status.value == status.values[status.value_source].normalized


def test_original_and_normalized_start_values_are_kept() -> None:
    start = matched(crm_kw={"meeting_time": "13:00"}).fields["start"]
    assert start.values["crm"].raw == {"meeting_date": "2025-03-10", "meeting_time": "13:00"}
    assert start.values["calendar"].raw == "2025-03-10T14:00:00"
    assert start.values["crm"].normalized["timezone_assumed"] is True


# ---- review flags and counts ----------------------------------------------------------------------------------

def test_only_conflicts_need_review() -> None:
    meeting = matched(crm_kw={"subject": "Something Else", "meeting_time": "13:50"})
    f = meeting.fields
    assert f["title"].agreement == "minor_discrepancy" and f["start"].agreement == "minor_discrepancy"
    assert not f["title"].needs_review and not f["start"].needs_review
    assert f["location"].needs_review  # in person vs Zoom: a real contradiction
    assert meeting.conflict_count == 1 and meeting.minor_discrepancy_count == 2


# ---- disputed cancellation is explicit ---------------------------------------------------------------------------

def test_status_states_are_distinguishable() -> None:
    def status(crm_status, cal_status):  # type: ignore[no-untyped-def]
        return matched(crm_kw={"status": crm_status}, cal_kw={"status": cal_status}).fields["status"]

    disputed = status("Cancelled", "confirmed")
    assert (disputed.disputed, disputed.value, disputed.agreement) == (True, None, "conflict")
    assert "created_at is a creation time" in disputed.dispute_reason

    one_unknown = status("Cancelled", None)
    assert (one_unknown.disputed, one_unknown.value, one_unknown.agreement) == (False, "cancelled", "missing")

    both_cancelled = status("Cancelled", "cancelled")
    assert (both_cancelled.disputed, both_cancelled.value, both_cancelled.agreement) == (False, "cancelled", "exact_match")

    both_missing = status(None, None)
    assert (both_missing.disputed, both_missing.value, both_missing.agreement) == (False, None, "missing")
    assert both_missing.dispute_reason is None


# ---- classification comparison ------------------------------------------------------------------------------------

def _classify_pair(crm_kw: dict, cal_kw: dict):  # type: ignore[no-untyped-def]
    """Compare classifications without requiring an automatic match."""
    from app.pipeline import normalize_sources
    from app.reconciliation.fields import classification as compare_classification
    from tests.factories import settings

    norm = normalize_sources([crm_row(**crm_kw)], [calendar_row(**cal_kw)], settings())
    return compare_classification(norm.crm_records[0], norm.calendar_records[0])


def test_both_unknown_classifications_are_not_exact_agreement() -> None:
    """Shared lack of evidence is not 'the same kind of meeting'."""
    result, field = _classify_pair(
        {"meeting_type": "Virtual", "client_name": None, "client_company": None},
        {"attendees": []},
    )
    assert result.value == "unknown" and result.basis == "insufficient"
    assert field.agreement == "missing"
    assert field.agreement != "exact_match"
    assert "not agreement" in field.note.lower() or "lack of evidence" in field.note.lower()


def test_known_classifications_that_agree_remain_exact_match() -> None:
    field = matched().fields["classification"]
    assert field.agreement == "exact_match"
    assert "same kind of meeting" in field.note


def test_known_classifications_that_disagree_are_conflicts() -> None:
    result, field = _classify_pair(
        {},
        {"attendees": [
            "grace.hopper@firma.com",
            "ada.lovelace@analytical.example",
            "x@other-org.example",
        ]},
    )
    assert result.value == "unknown" and result.basis == "conflicting"
    assert field.agreement == "conflict"
    assert "client" in field.note and "multi_client" in field.note


def test_internal_conflict_plus_unknown_preserves_conflicting_basis() -> None:
    """Calendar unknown must not erase CRM Internal+named contradiction.

    Both sides have value 'unknown', so agreement is 'missing' (not a known-vs-known
    cross-source conflict). The reconciled basis stays 'conflicting' with evidence.
    """
    result, field = _classify_pair(
        {"meeting_type": "Internal", "client_name": "Ada Lovelace",
         "client_company": "Analytical Engines"},
        {"attendees": []},
    )
    assert result.value == "unknown" and result.basis == "conflicting"
    assert field.agreement == "missing"  # not exact_match; not a known-vs-known dispute
    assert "internally conflicting" in field.note
    assert "not agreement" in field.note.lower()
    assert field.details["crm_basis"] == "conflicting"
    assert any("Internal" in e for e in result.evidence)
    assert any("client is named" in e for e in result.evidence)


def test_internal_conflict_versus_known_calendar_stays_conflicting() -> None:
    """A known Calendar class must not overwrite CRM internal contradiction."""
    result, field = _classify_pair(
        {"meeting_type": "Internal", "client_name": "Ada Lovelace",
         "client_company": "Analytical Engines"},
        {"attendees": ["grace.hopper@firma.com", "ada.lovelace@analytical.example"]},
    )
    assert result.value == "unknown" and result.basis == "conflicting"
    assert field.agreement == "conflict"
    assert "internally conflicting" in field.note
    assert "client" in field.note  # Calendar's known claim remains visible in the note


def test_one_unknown_uses_known_without_claiming_agreement() -> None:
    result, field = _classify_pair({}, {"attendees": []})
    assert result.value == "client"
    assert field.agreement == "missing"
    assert "insufficient" in field.note.lower()


# ---- identifiers and relationships ---------------------------------------------------------------------------------

def test_identical_copies_keep_multiplicity_as_separate_meetings() -> None:
    row = calendar_row()
    result = reconcile([], [row, dict(row)])
    assert len(result.meetings) == 2 and len({m.id for m in result.meetings}) == 2
    [dup] = result.duplicates
    assert dup.certainty == "identical_content"


def test_relationships_point_to_valid_meetings_and_records() -> None:
    later = calendar_row(event_id="K2", title="Ada - Q1 Update", start_time="2025-03-10T14:30:00",
                         end_time="2025-03-10T15:30:00")
    result = reconcile([crm_row(), crm_row(crm_id="C2", meeting_date="2025-03-11")],
                       [calendar_row(event_id="K1"), later])
    by_id = {m.id: m for m in result.meetings}
    keys_of = {m.id: {sr.record_key for sr in m.source_records} for m in result.meetings}
    for rel in result.possible_matches:
        assert rel.relationship_id.startswith("pm_")
        for key, mid in zip(rel.record_keys, rel.meeting_ids):
            assert key in keys_of[mid]
    for dup in result.duplicates:
        assert dup.relationship_id.startswith("dup_")
        assert all(any(k in keys for keys in keys_of.values()) for k in dup.record_keys)
    for m in result.meetings:
        for link in m.links:
            assert link.other_meeting_id in by_id and link.other_meeting_id != m.id
    ids = [r.relationship_id for r in result.possible_matches] + [d.relationship_id for d in result.duplicates]
    assert len(ids) == len(set(ids))
