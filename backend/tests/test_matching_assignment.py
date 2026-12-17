"""Classification-specific rules, adjacent dates, ambiguity and one-to-one assignment."""

import random

from tests.matching_helpers import accepted_ids, cal, crm, possible_ids, run, same_day

ROOM = "HQ - Room 1"
INTERNAL_ONLY = ["grace.hopper@firma.com", "alan.turing@firma.com"]


# ---- classification-specific rules ------------------------------------------------------

def test_internal_meeting_matches_with_time_owner_and_place() -> None:
    internal = crm(crm_id="C", meeting_type="Internal", client_name=None, client_company=None,
                   subject="Team Planning")
    result = run([internal], [cal(event_id="K", title="Planning", attendees=INTERNAL_ONLY, location=ROOM)])
    assert accepted_ids(result) == {("C", "K")}
    [match] = result.accepted
    assert match.pair.record_type == "no_client_identity" and match.pair.coverage == 65.0


def test_internal_meeting_needs_close_times() -> None:
    internal = crm(crm_id="C", meeting_type="Internal", client_name=None, client_company=None)
    k = cal(event_id="K", attendees=INTERNAL_ONLY, location=ROOM, start_time="2025-03-10T14:30:00",
            end_time=None)
    result = run([internal], [k])
    assert accepted_ids(result) == set() and possible_ids(result) == {("C", "K")}
    assert any("strict_time_match failed" in r for r in result.possible[0].reasons)


def test_missing_client_does_not_match_a_meeting_with_external_attendees() -> None:
    unknown = crm(crm_id="C", client_name=None, client_company=None, location=ROOM)
    result = run([unknown], [cal(event_id="K", location=ROOM)])  # Ada (external) attends
    assert accepted_ids(result) == set()
    assert any("no_external_attendees failed" in r for r in result.possible[0].reasons)


def test_unknown_identity_placeholder_uses_the_strict_rule() -> None:
    unknown = crm(crm_id="C", client_name="TBD", location=ROOM)
    result = run([unknown], [cal(event_id="K", attendees=INTERNAL_ONLY, location=ROOM)])
    assert accepted_ids(result) == {("C", "K")}
    assert result.accepted[0].pair.record_type == "no_client_identity"


def test_multi_client_meeting_needs_no_single_named_client() -> None:
    multi = crm(crm_id="C", client_name="Multiple", client_company="Fund Investors", subject="Closing Dinner")
    k = cal(event_id="K", title="Fund Closing Dinner",
            attendees=["grace.hopper@firma.com", "a.b@one.example", "c.d@two.example"])
    result = run([multi], [k])
    assert accepted_ids(result) == {("C", "K")} and result.accepted[0].pair.record_type == "multi_party"


def test_multi_client_meeting_needs_an_external_attendee() -> None:
    multi = crm(crm_id="C", client_name="Multiple", subject="Closing Dinner")
    result = run([multi], [cal(event_id="K", title="Closing Dinner", attendees=INTERNAL_ONLY)])
    assert accepted_ids(result) == set() and possible_ids(result) == set()


# ---- dates and recurring meetings ------------------------------------------------------------

def test_adjacent_date_strong_candidate_is_only_a_possible_match() -> None:
    k = cal(event_id="K", title="Quarterly Review", start_time="2025-03-11T14:00:00", end_time=None)
    result = run([crm(crm_id="C")], [k])
    assert accepted_ids(result) == set() and possible_ids(result) == {("C", "K")}
    assert result.possible[0].reasons == ["adjacent-date candidates are never merged automatically"]


def test_adjacent_date_weak_candidate_is_not_linked() -> None:
    k = cal(event_id="K", title="Something Else", start_time="2025-03-11T14:00:00", end_time=None)
    assert possible_ids(run([crm(crm_id="C")], [k])) == set()


def test_weekly_occurrences_are_never_merged_across_weeks() -> None:
    occurrences = [cal(event_id=f"K{d}", is_recurring=True, start_time=f"2025-03-{d}T14:00:00", end_time=None)
                   for d in (10, 17, 24)]
    result = run([crm(crm_id="C")], occurrences)
    assert accepted_ids(result) == {("C", "K10")} and possible_ids(result) == set()
    assert {u.source_id for u in result.unmatched} == {"K17", "K24"}


def test_unusable_date_is_excluded_and_explained() -> None:
    result = run([crm(crm_id="C", meeting_date="03/04/2025")], [cal(event_id="K")])
    assert [e.source_id for e in result.excluded] == ["C"] and "No usable meeting date" in result.excluded[0].reason
    assert [u.source_id for u in result.unmatched] == ["K"]


# ---- several meetings, same people, same day -------------------------------------------------------

def test_two_meetings_with_the_same_client_on_the_same_day_pair_by_time() -> None:
    morning, afternoon = crm(crm_id="AM", meeting_time="10:00"), crm(crm_id="PM", meeting_time="16:00")
    k_am = cal(event_id="K-AM", start_time="2025-03-10T10:00:00", end_time=None)
    k_pm = cal(event_id="K-PM", start_time="2025-03-10T16:00:00", end_time=None)
    result = run([morning, afternoon], [k_am, k_pm])
    assert accepted_ids(result) == {("AM", "K-AM"), ("PM", "K-PM")}
    assert ("AM", "K-PM") in possible_ids(result)  # 6 h apart: kept visible, never merged


def test_exact_tie_is_not_broken_by_record_ids() -> None:
    result = run([crm(crm_id="C")], [cal(event_id="K1"), cal(event_id="K2")])
    assert accepted_ids(result) == set()
    assert possible_ids(result) == {("C", "K1"), ("C", "K2")}
    assert all(any("exact tie" in r for r in p.reasons) for p in result.possible)


def test_nearly_equal_candidates_stay_unmerged() -> None:
    k1 = cal(event_id="K1")
    k2 = cal(event_id="K2", start_time="2025-03-10T14:06:00", end_time=None)  # 3 points lower
    result = run([crm(crm_id="C")], [k1, k2])
    assert accepted_ids(result) == set()
    assert any("margin 3 < 10" in r for r in next(p for p in result.possible if p.pair.calendar_id == "K1").reasons)


def test_clear_winner_is_accepted_and_competitor_preserved() -> None:
    k_far = cal(event_id="FAR", start_time="2025-03-10T15:00:00", end_time=None)  # 60 min: 15 points lower
    result = run([crm(crm_id="C")], [cal(event_id="NEAR"), k_far])
    assert accepted_ids(result) == {("C", "NEAR")} and possible_ids(result) == {("C", "FAR")}
    [match] = result.accepted
    assert [(c.source_id, c.margin) for c in match.crm_competitors] == [("FAR", 15.0)]


def test_mutual_best_and_one_to_one() -> None:
    # Both CRM records are about Ada on the same day; the calendar has one meeting at 14:00.
    on_time, late = crm(crm_id="ON-TIME"), crm(crm_id="LATE", meeting_time="16:00")
    result = run([on_time, late], [cal(event_id="K")])
    assert accepted_ids(result) == {("ON-TIME", "K")}  # K's best is ON-TIME, by 22.5 points
    assert possible_ids(result) == {("LATE", "K")}
    assert [u.source_id for u in result.unmatched] == ["LATE"]


def test_ambiguous_record_is_not_promoted_when_its_rival_matches_elsewhere() -> None:
    # A is equally close to K1 (13:00) and K2 (15:00). B clearly owns K2.
    a = crm(crm_id="A", meeting_time="14:00")
    b = crm(crm_id="B", client_name="Bob Byron", meeting_time="15:00")
    k1 = cal(event_id="K1", start_time="2025-03-10T13:00:00", end_time=None)
    k2 = cal(event_id="K2", start_time="2025-03-10T15:00:00", end_time=None,
             attendees=["grace.hopper@firma.com", "ada.lovelace@analytical.example", "bob.byron@analytical.example"])  # one client organization
    result = run([a, b], [k1, k2])

    assert accepted_ids(result) == {("B", "K2")}
    # A stays unmatched even though K2 is taken: no second pass promotes A <-> K1.
    assert {("A", "K1"), ("A", "K2")} <= possible_ids(result)
    a_k1 = next(p for p in result.possible if p.pair.calendar_id == "K1")
    assert any("exact tie" in r for r in a_k1.reasons)
    assert "A" in [u.source_id for u in result.unmatched]


# ---- determinism and preservation --------------------------------------------------------------------

def test_results_do_not_depend_on_input_order() -> None:
    crms = [crm(crm_id="AM", meeting_time="10:00"), crm(crm_id="PM", meeting_time="16:00"),
            crm(crm_id="X", client_name="Michael Reeves"), crm(crm_id="BAD", meeting_date="??")]
    cals = [cal(event_id="K-AM", start_time="2025-03-10T10:00:00", end_time=None),
            cal(event_id="K-PM", start_time="2025-03-10T16:00:00", end_time=None),
            cal(event_id="K-TIE"), cal(event_id="K-OTHER", attendees=INTERNAL_ONLY)]
    baseline = run(crms, cals).model_dump()
    for seed in range(20):
        rng = random.Random(seed)
        c, k = crms[:], cals[:]
        rng.shuffle(c)
        rng.shuffle(k)
        assert run(c, k).model_dump() == baseline


def test_every_record_is_accounted_for_exactly_once() -> None:
    crms = [crm(crm_id="A"), crm(crm_id="B", client_name="Nobody Known"), crm(crm_id="BAD", meeting_date="??")]
    cals = [cal(event_id="K"), cal(event_id="L", start_time="2025-04-01T09:00:00", end_time=None)]
    result = run(crms, cals)
    matched = [k for a in result.accepted for k in (a.pair.crm_key, a.pair.calendar_key)]
    others = [u.record_key for u in result.unmatched] + [e.record_key for e in result.excluded]
    every_key = sorted(r.record_key for r in [*crms, *cals])
    assert sorted(matched + others) == every_key
