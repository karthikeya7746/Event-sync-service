"""Adversarial and boundary tests for matching signals, eligibility and assignment."""

import pytest

from app.matching.scoring import weighted_score
from tests.matching_helpers import accepted_ids, cal, crm, possible_ids, run, same_day, values

ROOM = "HQ - Room 1"
INTERNAL_ONLY = ["grace.hopper@firma.com", "alan.turing@firma.com"]


def internal_crm(**kw):  # type: ignore[no-untyped-def]
    return crm(**{"meeting_type": "Internal", "client_name": None, "client_company": None,
                  "location": ROOM, **kw})


# ---- 1. location: a known contradiction can never be hidden by similar text -----------------

@pytest.mark.parametrize("crm_location,cal_location,why", [
    ("Virtual - HQ Room 4", "HQ Room 4", "Modality differs"),          # identical text after prefix removal
    ("Teams - Boston Office", "Boston Office", "Modality differs"),     # containment
    ("Zoom: Boston team", "Teams: Boston team", "different platforms"),  # fuzzy text >= 80
])
def test_similar_text_cannot_override_a_known_contradiction(crm_location: str, cal_location: str, why: str) -> None:
    location = same_day(crm(meeting_type="Virtual", location=crm_location), cal(location=cal_location)).signal("location")
    assert location.value == 0.0 and why in location.explanation


def test_unknown_modality_is_not_a_contradiction() -> None:
    # CRM "Internal" says nothing about in person vs virtual, and there is no location text.
    unknown = same_day(internal_crm(location=None), cal(location="Zoom")).signal("location")
    contradictory = same_day(crm(meeting_type="Virtual", location=None), cal(location=ROOM)).signal("location")
    assert unknown.value is None and unknown.evidence == "unavailable"
    assert contradictory.value == 0.0 and contradictory.evidence == "negative"


# ---- 2. missing evidence: excluding a signal is not neutral; coverage is the safeguard -------------

def test_dropping_a_conflicting_signal_raises_the_average() -> None:
    known_far_apart = same_day(crm(meeting_time="08:00"), cal(location=ROOM))  # 6 h apart -> time 0.0
    time_unknown = same_day(crm(meeting_time=None), cal(location=ROOM))
    assert values(known_far_apart)["time"] == 0.0 and values(time_unknown)["time"] is None
    assert known_far_apart.score == 70.0 and time_unknown.score == 100.0  # the average went UP
    assert time_unknown.coverage == 70.0  # ...but coverage records what is missing
    assert not known_far_apart.eligible  # a known 6 h gap blocks automatic matching


def test_dropping_a_supporting_signal_lowers_the_average() -> None:
    from app.matching import policy
    from app.matching.models import Signal

    def sig(name: str, value: float | None) -> Signal:
        return Signal(name=name, weight=policy.WEIGHTS[name], value=value, explanation="")  # type: ignore[arg-type]

    with_title = [sig("participant", 0.5), sig("time", 0.5), sig("title", 1.0), sig("owner", 0.0), sig("location", 0.0)]
    without_title = [sig("participant", 0.5), sig("time", 0.5), sig("title", None), sig("owner", 0.0), sig("location", 0.0)]
    assert weighted_score(with_title)[0] > weighted_score(without_title)[0]


def test_high_scores_on_too_little_evidence_never_match_automatically() -> None:
    # participant + owner + location = 55% coverage, every available signal perfect.
    thin = same_day(crm(meeting_time=None, subject=None, location=ROOM), cal(location=ROOM, title=None))
    assert (thin.score, thin.coverage) == (100.0, 55.0) and not thin.eligible
    # participant + title + owner = exactly 60%: the approved minimum, so it passes (boundary).
    boundary = same_day(crm(meeting_time=None, location=None, meeting_type=None), cal(location=None))
    assert (boundary.score, boundary.coverage, boundary.eligible) == (100.0, 60.0, True)


# ---- 3. identity and classification-specific rules ----------------------------------------------

def test_internal_meetings_in_different_rooms_with_different_topics_are_not_linked() -> None:
    other = cal(title="Hiring Sync", attendees=INTERNAL_ONLY, location="HQ - Room 9")
    assert not same_day(internal_crm(subject="Budget Review"), other).meaningful


def test_weak_title_internal_pair_is_possible_not_automatic() -> None:
    """Same owner + time + room is not enough for an automatic internal merge when
    titles are weakly related (e.g. Budget Review vs Hiring Sync). The pair can
    remain a meaningful possible match for review."""
    other = cal(title="Hiring Sync", attendees=INTERNAL_ONLY, location=ROOM)
    pair = same_day(internal_crm(subject="Budget Review"), other)
    assert values(pair)["title"] is not None and values(pair)["title"] < 0.5
    assert pair.meaningful and not pair.eligible
    assert any(c.name == "internal_minimum_title" and not c.passed for c in pair.eligibility_checks)
    result = run([internal_crm(crm_id="C", subject="Budget Review")],
                 [cal(event_id="K", title="Hiring Sync", attendees=INTERNAL_ONLY, location=ROOM)])
    assert accepted_ids(result) == set() and possible_ids(result) == {("C", "K")}
    assert any("internal_minimum_title failed" in r for r in result.possible[0].reasons)


def test_abbreviated_internal_title_stays_possible_match() -> None:
    """QBR-style abbreviations often score below 0.50; they stay as possible matches for review."""
    pair = same_day(internal_crm(subject="Quarterly Business Review"),
                    cal(title="QBR - Q1 Wrap", attendees=INTERNAL_ONLY, location=ROOM))
    assert values(pair)["title"] is not None and values(pair)["title"] < 0.5
    assert pair.meaningful and not pair.eligible
    result = run([internal_crm(crm_id="C", subject="Quarterly Business Review")],
                 [cal(event_id="K", title="QBR - Q1 Wrap", attendees=INTERNAL_ONLY, location=ROOM)])
    assert accepted_ids(result) == set() and possible_ids(result) == {("C", "K")}


@pytest.mark.parametrize("crm_title,cal_title,expect_auto", [
    ("Board Prep Session", "Board Prep - Q1 Materials Review", True),   # clearly related
    ("Pipeline Review", "Internal Pipeline Review", True),              # well above 0.50
    ("Team Sync", "Weekly Team Sync Notes", True),                      # token subset ≥ 0.50
])
def test_clearly_matching_internal_titles_remain_eligible(
    crm_title: str, cal_title: str, expect_auto: bool,
) -> None:
    pair = same_day(internal_crm(subject=crm_title),
                    cal(title=cal_title, attendees=INTERNAL_ONLY, location=ROOM))
    assert pair.eligible is expect_auto
    assert values(pair)["title"] is not None and values(pair)["title"] >= 0.5


@pytest.mark.parametrize("crm_title,cal_title,expect_auto", [
    ("Alpha Planning", "Zeta Briefing", False),          # well below 0.50
    ("Board Prep", "Board Prep Session", True),          # equal/above boundary via overlap
])
def test_internal_title_threshold_boundary_cases(
    crm_title: str, cal_title: str, expect_auto: bool,
) -> None:
    from app.matching import policy
    pair = same_day(internal_crm(subject=crm_title),
                    cal(title=cal_title, attendees=INTERNAL_ONLY, location=ROOM))
    title = values(pair)["title"]
    assert title is not None
    if expect_auto:
        assert title >= policy.INTERNAL_AUTO_MATCH_MIN_TITLE and pair.eligible
    else:
        assert title < policy.INTERNAL_AUTO_MATCH_MIN_TITLE
        assert pair.meaningful and not pair.eligible


def test_unavailable_internal_title_blocks_automatic_match() -> None:
    pair = same_day(internal_crm(subject=None),
                    cal(title="Planning", attendees=INTERNAL_ONLY, location=ROOM))
    assert values(pair)["title"] is None
    # Missing title also fails the link rule (strong title or location); with location present
    # the pair can still be meaningful via strong location, but auto-match must fail the gate.
    assert not pair.eligible
    assert any(c.name == "internal_minimum_title" and not c.passed for c in pair.eligibility_checks)


def test_identical_generic_internal_titles_still_auto_match_with_documented_risk() -> None:
    """Limitation retained: identical generic titles (e.g. 'Meeting') with the same
    owner/time/room still auto-match. The internal title gate only blocks weak
    similarity, not ambiguous identical wording."""
    pair = same_day(internal_crm(subject="Meeting"),
                    cal(title="Meeting", attendees=INTERNAL_ONLY, location=ROOM))
    assert values(pair)["title"] == 1.0 and pair.eligible


def test_client_meetings_ignore_internal_title_gate() -> None:
    """Client identity rules are unchanged: weak titles do not add internal_minimum_title."""
    pair = same_day(crm(subject="Totally Unrelated Words"),
                    cal(title="Analytical Engines - Quarterly Review", location=ROOM))
    assert values(pair)["title"] is not None and values(pair)["title"] < 0.5
    assert pair.eligible
    assert all(c.name != "internal_minimum_title" for c in pair.eligibility_checks)


def test_multi_party_meetings_ignore_internal_title_gate() -> None:
    pair = same_day(
        crm(client_name="Multiple", client_company="Fund Investors", subject="Closing Dinner",
            meeting_type="In-Person"),
        cal(title="Fund Closing Dinner",
            attendees=["grace.hopper@firma.com", "a.b@one.example", "c.d@two.example"]),
    )
    assert pair.record_type == "multi_party"
    assert all(c.name != "internal_minimum_title" for c in pair.eligibility_checks)


def test_unknown_crm_classification_ignores_internal_title_gate() -> None:
    """CRM unknown classification (e.g. TBD client) is not gated by the internal title rule."""
    pair = same_day(
        crm(client_name="TBD", client_company=None, subject="Budget Review", location=ROOM),
        cal(title="Hiring Sync", attendees=INTERNAL_ONLY, location=ROOM),
    )
    assert pair.record_type == "no_client_identity"
    assert pair.eligible  # owner+time+room still sufficient when CRM class is unknown
    assert all(c.name != "internal_minimum_title" for c in pair.eligibility_checks)


def test_weak_internal_competitor_does_not_promote_after_rival_stays_possible() -> None:
    """No promotion: a weaker internal candidate is not accepted merely because a
    stronger weak-title rival was demoted to possible."""
    strong_room = cal(event_id="K1", title="Hiring Sync", attendees=INTERNAL_ONLY, location=ROOM)
    weak_room = cal(event_id="K2", title="Budget Notes", attendees=INTERNAL_ONLY,
                    location="HQ - Other Room", start_time="2025-03-10T14:05:00", end_time=None)
    result = run([internal_crm(crm_id="C", subject="Budget Review")], [strong_room, weak_room])
    assert accepted_ids(result) == set()
    assert ("C", "K1") in possible_ids(result)


def test_client_meeting_and_unrelated_internal_meeting() -> None:
    client_vs_internal = same_day(crm(client_company=None), cal(attendees=INTERNAL_ONLY, location=ROOM))
    assert not client_vs_internal.meaningful  # client absent from an all-internal meeting
    internal_vs_client = run([internal_crm(crm_id="C")], [cal(event_id="K", location=ROOM)])
    assert accepted_ids(internal_vs_client) == set()  # external attendee present: review only


def test_single_client_record_never_auto_matches_a_multi_client_meeting() -> None:
    dinner = cal(event_id="K", title="Closing Dinner",
                 attendees=["grace.hopper@firma.com", "ada.lovelace@analytical.example", "x@one.example"])
    result = run([crm(crm_id="C", subject="Closing Dinner")], [dinner])
    assert accepted_ids(result) == set() and possible_ids(result) == {("C", "K")}
    assert any("classification_compatible failed" in r for r in result.possible[0].reasons)


def test_multi_party_record_never_auto_matches_a_single_client_meeting() -> None:
    result = run([crm(crm_id="C", client_name="Multiple", subject="Quarterly Review")], [cal(event_id="K")])
    assert accepted_ids(result) == set()
    assert any("classification_compatible failed" in r for r in result.possible[0].reasons)


def test_personal_email_attendees_are_not_multiple_organizations() -> None:
    gmail_pair = ["grace.hopper@firma.com", "ada.lovelace@gmail.com", "bob.byron@gmail.com"]
    multi = run([crm(crm_id="C", client_name="Multiple")], [cal(event_id="K", attendees=gmail_pair)])
    assert accepted_ids(multi) == set()  # two gmail users are not "two organizations"
    client = run([crm(crm_id="C")], [cal(event_id="K", attendees=gmail_pair)])
    assert accepted_ids(client) == {("C", "K")}  # but Ada is identified by full name


@pytest.mark.parametrize("name", ["David Parker", "Dave Park", "D. Park"])
def test_similar_names_do_not_match(name: str) -> None:
    pair = same_day(crm(client_name=name, client_company=None),
                    cal(attendees=["grace.hopper@firma.com", "david.park@client.example"]))
    assert values(pair)["participant"] == 0.0 and not pair.meaningful


@pytest.mark.parametrize("attendees", [["grace.hopper@firma.com", "external-guests"], None, []])
def test_missing_or_unidentified_attendees_give_no_identity(attendees: list[str] | None) -> None:
    pair = same_day(crm(client_company=None), cal(attendees=attendees))
    assert values(pair)["participant"] is None and not pair.meaningful


# ---- 4. assignment and ambiguity -------------------------------------------------------------------

def test_ineligible_competitor_still_blocks_a_merge() -> None:
    eligible = cal(event_id="K1")  # score 90 (location conflict)
    thin = cal(event_id="K2", start_time="2025-03-10", end_time=None, title=None, location=None)  # 100, coverage 45
    result = run([crm(crm_id="C")], [eligible, thin])
    k2 = same_day(crm(), thin)
    assert k2.meaningful and not k2.eligible
    assert accepted_ids(result) == set()
    assert any("K2 scores higher" in r for r in next(p for p in result.possible if p.pair.calendar_id == "K1").reasons)


def test_margin_of_exactly_ten_is_accepted() -> None:
    result = run([crm(crm_id="C")], [cal(event_id="BEST", location=ROOM), cal(event_id="NEXT")])  # 100 vs 90
    assert accepted_ids(result) == {("C", "BEST")}
    assert result.accepted[0].crm_competitors[0].margin == 10.0


def test_calendar_side_tie_blocks_both_crm_records() -> None:
    result = run([crm(crm_id="C1"), crm(crm_id="C2")], [cal(event_id="K")])
    assert accepted_ids(result) == set() and possible_ids(result) == {("C1", "K"), ("C2", "K")}


@pytest.mark.parametrize("ids", [("K-A", "K-Z"), ("K-Z", "K-A")])
def test_record_ids_never_decide_a_tie(ids: tuple[str, str]) -> None:
    result = run([crm(crm_id="C")], [cal(event_id=ids[0]), cal(event_id=ids[1])])
    assert accepted_ids(result) == set()


# ---- 5. adjacent dates -------------------------------------------------------------------------------

def test_adjacent_date_is_never_automatic_even_with_perfect_other_evidence() -> None:
    k = cal(event_id="K", title="Quarterly Review", location=ROOM, start_time="2025-03-11T14:00:00", end_time=None)
    result = run([crm(crm_id="C", meeting_time=None)], [k])  # no time, so no time penalty: score 100
    assert result.possible[0].pair.score == 100.0
    assert accepted_ids(result) == set() and possible_ids(result) == {("C", "K")}


def test_adjacent_date_requires_a_named_client() -> None:
    k = cal(event_id="K", title="Team Planning", attendees=INTERNAL_ONLY, location=ROOM,
            start_time="2025-03-11T14:00:00", end_time=None)
    assert possible_ids(run([internal_crm(crm_id="C", subject="Team Planning")], [k])) == set()


# ---- 6. explanations and preservation -----------------------------------------------------------------

def test_matching_does_not_mutate_records() -> None:
    crms, cals = [crm(crm_id="C"), internal_crm(crm_id="I")], [cal(event_id="K"), cal(event_id="L")]
    before = [r.model_dump() for r in [*crms, *cals]]
    run(crms, cals)
    assert [r.model_dump() for r in [*crms, *cals]] == before


def test_possible_match_explanations_list_every_check() -> None:
    result = run([crm(crm_id="C1"), crm(crm_id="C2")], [cal(event_id="K")])
    for possible in result.possible:
        text = "\n".join(possible.explanation)
        assert "heuristic, not a probability" in text and "Checks:" in text and "Not merged because" in text
