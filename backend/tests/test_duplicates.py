"""Intra-source duplicate detection (synthetic records)."""

import random

from app.duplicates import detect_duplicates
from app.pipeline import normalize_sources
from tests.factories import calendar_row, crm_row, settings
from tests.matching_helpers import cal, crm

INTERNAL_ONLY = ["grace.hopper@firma.com", "alan.turing@firma.com"]


def cal_dups(*records):  # type: ignore[no-untyped-def]
    return detect_duplicates([], list(records))


def crm_dups(*records):  # type: ignore[no-untyped-def]
    return detect_duplicates(list(records), [])


def overlapping(**kw):  # type: ignore[no-untyped-def]
    """A second calendar entry: same organizer and client, starts 30 min later, other title."""
    return cal(**{"event_id": "K2", "title": "Ada - Q1 Update", "start_time": "2025-03-10T14:30:00",
                  "end_time": "2025-03-10T15:30:00", **kw})


def test_overlapping_times_with_shared_participant_is_a_candidate() -> None:
    [dup] = cal_dups(cal(event_id="K1"), overlapping())
    assert (dup.certainty, dup.rule, dup.source_ids) == ("candidate", "shared_external_participant", ("K1", "K2"))
    assert any("overlap by 30 min" in e for e in dup.evidence)
    assert any("titles differ" in d for d in dup.differences)
    assert not any("created_at" in d for d in dup.differences)  # same created_at in both rows
    assert "nothing is merged" in dup.explanation


def test_overlapping_but_unrelated_meetings_are_not_duplicates() -> None:
    other_client = overlapping(attendees=["grace.hopper@firma.com", "bob.byron@byron.example"])
    other_organizer = overlapping(organizer="alan.turing@firma.com")
    assert cal_dups(cal(event_id="K1"), other_client) == []
    assert cal_dups(cal(event_id="K1"), other_organizer) == []


def test_same_company_domain_is_not_the_same_person() -> None:
    colleague = overlapping(attendees=["grace.hopper@firma.com", "charles.babbage@analytical.example"])
    assert cal_dups(cal(event_id="K1"), colleague) == []


def test_personal_email_domains() -> None:
    a = cal(event_id="K1", attendees=["grace.hopper@firma.com", "ada.lovelace@gmail.com"])
    same_person = overlapping(attendees=["grace.hopper@firma.com", "ada.lovelace@gmail.com"])
    other_person = overlapping(attendees=["grace.hopper@firma.com", "bob.byron@gmail.com"])
    assert [d.rule for d in cal_dups(a, same_person)] == ["shared_external_participant"]  # the address is a person
    assert cal_dups(a, other_person) == []  # gmail.com is not a shared organization


def test_exact_duplicate_records_are_identical_content() -> None:
    row = calendar_row()
    result = normalize_sources([], [row, dict(row)], settings())
    [dup] = detect_duplicates([], result.calendar_records)
    assert (dup.certainty, dup.rule) == ("identical_content", "identical_content")
    assert len(result.calendar_records) == 2  # both copies are kept


def test_recurring_occurrences_are_not_duplicates() -> None:
    weekly = [cal(event_id=f"K{d}", is_recurring=True, start_time=f"2025-03-{d}T14:00:00",
                  end_time=f"2025-03-{d}T15:00:00") for d in (10, 17, 24)]
    assert cal_dups(*weekly) == []


def test_missing_start_or_end_times() -> None:
    no_start = overlapping(start_time=None, end_time=None)
    assert cal_dups(cal(event_id="K1"), no_start) == []
    # An end is unknown, so overlap cannot be checked: only near-identical starts qualify.
    within_15 = overlapping(start_time="2025-03-10T14:10:00", end_time=None)
    assert [d.evidence[-1] for d in cal_dups(cal(event_id="K1"), within_15)] == [
        "start times 10 min apart (an end time is unknown, so overlap cannot be checked)"]
    thirty_apart = overlapping(end_time=None)  # 30 min apart, no end for K2
    assert cal_dups(cal(event_id="K1"), thirty_apart) == []


def test_dst_uncertain_start_is_never_flagged() -> None:
    a = cal(event_id="K1", start_time="2025-11-02T01:30:00", end_time="2025-11-02T02:30:00")
    b = overlapping(start_time="2025-11-02T01:30:00", end_time="2025-11-02T02:30:00")
    assert cal_dups(a, b) == []  # ambiguous local time: no reliable instant


def test_back_to_back_meetings_with_known_intervals_are_not_duplicates() -> None:
    first = cal(event_id="K1", end_time="2025-03-10T14:45:00")
    second = overlapping(start_time="2025-03-10T15:00:00", end_time="2025-03-10T15:30:00")
    assert cal_dups(first, second) == []  # same organizer and client, but no overlap


def test_crm_same_client_and_owner_is_a_candidate_different_owner_is_not() -> None:
    a = crm(crm_id="C1")
    b = crm(crm_id="C2", subject="Fee follow-up", meeting_time="14:10")
    [dup] = crm_dups(a, b)
    assert dup.rule == "same_named_client"
    # CRM records have no end time: 45 minutes apart could be back-to-back meetings.
    assert crm_dups(a, crm(crm_id="C5", subject="Contract signing", meeting_time="14:45")) == []
    assert crm_dups(a, crm(crm_id="C3", relationship_owner="Alan Turing")) == []
    assert crm_dups(a, crm(crm_id="C4", client_name="Bob Byron")) == []


def test_meetings_without_external_identity_need_title_and_room() -> None:
    def internal(**kw):  # type: ignore[no-untyped-def]
        return cal(**{"attendees": INTERNAL_ONLY, "location": "HQ - Room 1", **kw})

    same_slot = internal(event_id="K2", title="Weekly Planning Sync")
    assert [d.rule for d in cal_dups(internal(event_id="K1", title="Weekly Planning"), same_slot)] == [
        "no_external_identity_same_slot"]
    assert cal_dups(internal(event_id="K1", title="Budget Review"), internal(event_id="K2", title="Hiring Sync")) == []
    assert cal_dups(internal(event_id="K1"), internal(event_id="K2", location="HQ - Room 9")) == []


def test_client_meeting_and_internal_meeting_are_not_duplicates() -> None:
    assert cal_dups(cal(event_id="K1"), overlapping(attendees=INTERNAL_ONLY)) == []


def test_relationships_are_deterministic_and_never_repeated_or_reversed() -> None:
    records = [cal(event_id="K1"), overlapping(), overlapping(event_id="K3", start_time="2025-03-10T14:15:00")]
    baseline = [d.model_dump() for d in cal_dups(*records)]
    assert len(baseline) == 3  # K1-K2, K1-K3, K2-K3: each unordered pair once
    assert all(d["record_keys"][0] < d["record_keys"][1] for d in baseline)
    for seed in range(10):
        shuffled = records[:]
        random.Random(seed).shuffle(shuffled)
        assert [d.model_dump() for d in cal_dups(*shuffled)] == baseline


def test_duplicate_detection_does_not_mutate_records() -> None:
    records = [cal(event_id="K1"), overlapping()]
    before = [r.model_dump() for r in records]
    cal_dups(*records)
    assert [r.model_dump() for r in records] == before


def test_created_at_difference_is_reported_but_not_used() -> None:
    later = overlapping(created_at="2025-03-09T10:00:00Z")
    [dup] = cal_dups(cal(event_id="K1"), later)
    assert any("creation time is not an update time" in d for d in dup.differences)
    assert dup.certainty == "candidate"  # never "confirmed" or "latest wins"
