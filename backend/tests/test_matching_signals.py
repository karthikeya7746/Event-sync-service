"""Matching signals, weighted score, coverage, bands and eligibility rules."""

import pytest

from app.matching import policy
from app.matching.models import Signal
from app.matching.scoring import eligibility_checks, score_band, weighted_score
from tests.matching_helpers import cal, crm, same_day, values

EXACT_LOCATION = "HQ - Room 1"  # the CRM factory's location


# ---- whole-pair behaviour -------------------------------------------------------------

def test_exact_match_scores_100() -> None:
    pair = same_day(crm(), cal(location=EXACT_LOCATION))
    assert values(pair) == {"participant": 1.0, "time": 1.0, "title": 1.0, "owner": 1.0, "location": 1.0}
    assert (pair.score, pair.coverage, pair.band, pair.eligible) == (100.0, 100.0, "high", True)


def test_same_meeting_with_different_titles_is_still_eligible() -> None:
    pair = same_day(crm(), cal(location=EXACT_LOCATION, title="Totally Unrelated Words"))
    title = pair.signal("title")
    # RapidFuzz still finds some character-level similarity; the explanation must not
    # pretend the titles share words.
    assert title.value is not None and title.value < 0.5
    assert "no shared words" in title.explanation
    assert pair.score >= 85.0 and pair.eligible  # title is only supporting evidence


def test_conflicting_location_is_negative_evidence_but_not_a_veto() -> None:
    pair = same_day(crm(), cal())  # CRM in person at "HQ - Room 1"; Calendar on Zoom
    location = pair.signal("location")
    assert location.value == 0.0 and location.evidence == "negative"
    assert "Modality differs" in location.explanation
    assert pair.score == 90.0 and pair.eligible


def test_similar_titles_alone_cannot_establish_identity() -> None:
    # Same title, time, place and owner, but the client is not among the attendees.
    pair = same_day(crm(client_company=None),
                    cal(location=EXACT_LOCATION, attendees=["grace.hopper@firma.com", "someone.else@other.com"]))
    assert values(pair)["participant"] == 0.0 and values(pair)["title"] == 1.0
    assert not pair.meaningful and not pair.eligible


# ---- time ---------------------------------------------------------------------------------

@pytest.mark.parametrize("minutes,expected", [
    (0, 1.0), (5, 1.0), (6, 0.9), (15, 0.9), (16, 0.75), (30, 0.75), (31, 0.5),
    (60, 0.5), (61, 0.25), (180, 0.25), (181, 0.0),
])
def test_time_signal_boundaries(minutes: int, expected: float) -> None:
    hour, minute = divmod(14 * 60 + minutes, 60)
    pair = same_day(crm(), cal(start_time=f"2025-03-10T{hour:02d}:{minute:02d}:00", end_time=None))
    assert values(pair)["time"] == expected
    gap_check = next(c for c in pair.eligibility_checks if c.name == "time_gap_limit")
    assert gap_check.passed is (minutes <= policy.MAX_AUTO_MATCH_GAP_MINUTES)


def test_missing_time_is_unavailable_not_negative() -> None:
    pair = same_day(crm(meeting_time=None), cal(location=EXACT_LOCATION))
    time = pair.signal("time")
    assert time.value is None and time.evidence == "unavailable" and "CRM time is missing" in time.explanation
    assert pair.coverage == 70.0 and pair.score == 100.0 and pair.eligible


def test_timezone_conversion_before_comparison() -> None:
    # 18:00Z on 2025-03-10 is 14:00 in New York (EDT, UTC-4): same instant as the CRM 14:00.
    pair = same_day(crm(), cal(start_time="2025-03-10T18:00:00Z", end_time="2025-03-10T19:00:00Z"))
    assert pair.time_gap_minutes == 0.0 and values(pair)["time"] == 1.0


@pytest.mark.parametrize("local", ["2025-11-02T01:30:00", "2025-03-09T02:30:00"])  # ambiguous, nonexistent
def test_dst_uncertain_times_are_unavailable(local: str) -> None:
    day, clock = local.split("T")
    pair = same_day(crm(meeting_date=day, meeting_time=clock[:5]), cal(start_time=local, end_time=None))
    assert values(pair)["time"] is None and pair.time_gap_minutes is None
    assert "daylight saving" in pair.signal("time").explanation


# ---- participants ---------------------------------------------------------------------------

def test_similar_names_are_different_people() -> None:
    pair = same_day(crm(client_name="Michael Reeves", client_company=None),
                    cal(attendees=["grace.hopper@firma.com", "michael.ross@client.com"]))
    assert values(pair)["participant"] == 0.0 and not pair.meaningful


def test_first_name_only_never_gives_full_identity() -> None:
    pair = same_day(crm(client_name="Ada", client_company=None), cal())
    assert values(pair)["participant"] == 0.0 and not pair.eligible


def test_company_domain_hint_is_weak_and_never_eligible() -> None:
    pair = same_day(crm(client_name="Ada"), cal())  # company "Analytical Engines" ~ analytical.example
    participant = pair.signal("participant")
    assert participant.value == 0.5 and "weak, unverified" in participant.explanation
    assert pair.meaningful and not pair.eligible


def test_personal_email_can_identify_the_person() -> None:
    pair = same_day(crm(), cal(attendees=["grace.hopper@firma.com", "ada.lovelace@gmail.com"]))
    participant = pair.signal("participant")
    assert participant.value == 1.0 and "personal email domain" in participant.explanation


def test_personal_email_domain_is_never_company_evidence() -> None:
    pair = same_day(crm(client_name="Jane Roe", client_company="Outlook Analytics"),
                    cal(attendees=["grace.hopper@firma.com", "someone@outlook.com"]))
    assert values(pair)["participant"] == 0.0  # 'outlook' would otherwise prefix outlook.com


def test_internal_attendee_cannot_be_the_client() -> None:
    pair = same_day(crm(client_name="Grace Hopper", client_company=None), cal())
    assert values(pair)["participant"] == 0.0  # grace.hopper@firma.com is internal


def test_unidentified_attendee_makes_absence_unknown() -> None:
    pair = same_day(crm(client_name="Raj Patel", client_company=None),
                    cal(attendees=["grace.hopper@firma.com", "external-guests"]))
    assert values(pair)["participant"] is None


def test_missing_client_identity_is_unavailable() -> None:
    pair = same_day(crm(client_name="TBD"), cal())
    assert values(pair)["participant"] is None and pair.record_type == "no_client_identity"


# ---- owner and location -----------------------------------------------------------------------

def test_owner_absent_is_negative_and_empty_list_is_unavailable() -> None:
    absent = same_day(crm(relationship_owner="Alan Turing"), cal())
    unknown = same_day(crm(relationship_owner="Alan Turing"), cal(attendees=[]))
    assert values(absent)["owner"] == 0.0 and values(unknown)["owner"] is None


@pytest.mark.parametrize("crm_kwargs,cal_location,expected,phrase", [
    ({"location": "HQ - Conference Room B"}, "Conference Room B", 0.8, "contains"),
    ({"location": "The Palm - DC"}, "The Palm Restaurant", 0.6, "Similar"),
    ({"meeting_type": "Virtual", "location": "Zoom"}, "Zoom - https://zoom.us/j/1", 1.0, "same platform"),
    ({"meeting_type": "Virtual", "location": "Zoom"}, "Microsoft Teams", 0.0, "different platforms"),
    ({"meeting_type": "Virtual", "location": None}, "Zoom", 0.5, "Same modality"),
    ({"location": "NYC Office"}, "Boston Office", 0.0, "different places"),
    ({"meeting_type": "Internal", "location": None}, None, None, "unknown"),
])
def test_location_signal(crm_kwargs: dict, cal_location: str | None, expected: float | None, phrase: str) -> None:
    location = same_day(crm(**crm_kwargs), cal(location=cal_location)).signal("location")
    assert location.value == expected and phrase in location.explanation


# ---- score, coverage, bands ---------------------------------------------------------------------

def test_weighted_score_ignores_unavailable_but_counts_negative() -> None:
    def sig(name: str, value: float | None) -> Signal:
        return Signal(name=name, weight=policy.WEIGHTS[name], value=value, explanation="")  # type: ignore[arg-type]

    unavailable = [sig("participant", 1.0), sig("time", None), sig("title", None),
                   sig("owner", 1.0), sig("location", None)]
    negative = [sig("participant", 1.0), sig("time", 0.0), sig("title", None),
                sig("owner", 1.0), sig("location", None)]
    assert weighted_score(unavailable) == (100.0, 45.0)
    assert weighted_score(negative) == (60.0, 75.0)


def test_low_coverage_blocks_automatic_matching() -> None:
    pair = same_day(crm(meeting_time=None, location=None, meeting_type=None, subject=None),
                    cal(location=None))
    assert pair.coverage == 45.0 and pair.score == 100.0
    assert pair.meaningful and not pair.eligible
    assert [c.name for c in pair.eligibility_checks if not c.passed] == ["minimum_coverage"]


@pytest.mark.parametrize("score,band", [(100, "high"), (85, "high"), (84.99, "medium"), (70, "medium"),
                                        (69.99, "possible"), (45, "possible"), (44.99, "below_threshold")])
def test_score_bands_are_half_open(score: float, band: str) -> None:
    assert score_band(score) == band


@pytest.mark.parametrize("score,passes", [(70.0, True), (69.99, False)])
def test_minimum_score_boundary_for_automatic_match(score: float, passes: bool) -> None:
    pair = same_day(crm(), cal())
    record = crm()
    checks = eligibility_checks("client", "same_date", pair.signals, score, 100.0, 0.0, record, cal())
    assert next(c for c in checks if c.name == "minimum_score").passed is passes
