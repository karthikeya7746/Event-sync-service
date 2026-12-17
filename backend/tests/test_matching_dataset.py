"""Matching on the supplied files in data/.

Part 1: hard invariants (must always hold).
Part 2: provisional observed expectations on this dataset under the current policy.
They are not ground truth and not tuning targets. If one fails after a change,
investigate the evidence; do not adjust weights just to make it pass.
Record IDs appear only here, never in application logic.
"""

import pytest

from app.config import DEFAULT_DATA_DIR
from app.matching.models import MatchingResult
from app.pipeline import PipelineResult, run_pipeline
from tests.factories import settings


@pytest.fixture(scope="module")
def pipeline() -> PipelineResult:
    return run_pipeline(settings(DATA_DIR=str(DEFAULT_DATA_DIR)))


@pytest.fixture(scope="module")
def result(pipeline: PipelineResult) -> MatchingResult:
    return pipeline.matching


# ---- Part 1: invariants ------------------------------------------------------------------------

def test_one_to_one_and_every_record_accounted_for(pipeline: PipelineResult, result: MatchingResult) -> None:
    matched = [k for a in result.accepted for k in (a.pair.crm_key, a.pair.calendar_key)]
    assert len(matched) == len(set(matched))  # no record in two accepted matches
    rest = [u.record_key for u in result.unmatched] + [e.record_key for e in result.excluded]
    records = [*pipeline.normalization.crm_records, *pipeline.normalization.calendar_records]
    assert sorted(matched + rest) == sorted(r.record_key for r in records)


def test_every_accepted_match_is_explained(result: MatchingResult) -> None:
    for match in result.accepted:
        assert match.pair.eligible and match.pair.date_relation == "same_date"
        text = "\n".join(match.explanation)
        for needle in ("Score", "coverage", "confidence", "Eligibility", "weight 35", "weight 10"):
            assert needle in text
        assert match.pair.crm_id in text and match.pair.calendar_id in text


def test_possible_matches_state_why_they_were_not_merged(result: MatchingResult) -> None:
    assert all(p.reasons for p in result.possible)


# ---- Part 2: provisional expectations ----------------------------------------------------------------
# Earlier analysis expected 17 accepted pairs including CRM-1013/CAL-A14 and
# CRM-1019/CAL-A22. The internal title gate demotes those weak-title internals to
# possible matches. Counts are observed outcomes, not tuning targets or ground truth.

ACCEPTED_PAIRS = {
    ("CRM-1001", "CAL-A1"), ("CRM-1002", "CAL-A2"), ("CRM-1004", "CAL-A4"), ("CRM-1005", "CAL-A5"),
    ("CRM-1006", "CAL-A7"), ("CRM-1007", "CAL-A8"), ("CRM-1008", "CAL-A9"), ("CRM-1009", "CAL-A10"),
    ("CRM-1011", "CAL-A12"), ("CRM-1012", "CAL-A13"), ("CRM-1014", "CAL-A15"),
    ("CRM-1015", "CAL-A16"), ("CRM-1016", "CAL-A17"), ("CRM-1017", "CAL-A20"), ("CRM-1018", "CAL-A21"),
}

POSSIBLE_PAIRS = {
    ("CRM-1005", "CAL-A6"),   # competing Pinnacle candidate (unchanged)
    ("CRM-1013", "CAL-A14"),  # LPAC: title 0.4314 < 0.50 internal gate
    ("CRM-1019", "CAL-A22"),  # QBR: title 0.2778 < 0.50 internal gate
}


def accepted(result: MatchingResult, crm_id: str):  # type: ignore[no-untyped-def]
    return next(a for a in result.accepted if a.pair.crm_id == crm_id)


def test_provisional_accepted_pairs(result: MatchingResult) -> None:
    assert {(a.pair.crm_id, a.pair.calendar_id) for a in result.accepted} == ACCEPTED_PAIRS


def test_provisional_unmatched_records(result: MatchingResult) -> None:
    assert {u.source_id for u in result.unmatched} == {
        "CRM-1003", "CRM-1010", "CRM-1013", "CRM-1019", "CRM-1020",
        "CAL-A3", "CAL-A6", "CAL-A11", "CAL-A14", "CAL-A18", "CAL-A19", "CAL-A22",
    }


def test_competing_and_option_d_possible_matches_are_preserved(result: MatchingResult) -> None:
    match = accepted(result, "CRM-1005")
    assert [c.source_id for c in match.crm_competitors] == ["CAL-A6"]
    assert {(p.pair.crm_id, p.pair.calendar_id) for p in result.possible} == POSSIBLE_PAIRS
    for crm_id, cal_id in (("CRM-1013", "CAL-A14"), ("CRM-1019", "CAL-A22")):
        possible = next(p for p in result.possible if p.pair.crm_id == crm_id)
        assert possible.pair.calendar_id == cal_id
        assert any("internal_minimum_title failed" in r for r in possible.reasons)


def test_difficult_cases_carry_the_expected_evidence(result: MatchingResult) -> None:
    assert accepted(result, "CRM-1002").pair.signal("location").value == 0.0  # in person vs Zoom
    assert accepted(result, "CRM-1004").pair.time_gap_minutes == 60.0  # 19:00Z = 15:00 EDT
    assert accepted(result, "CRM-1007").pair.signal("time").value is None  # CRM time missing
    assert accepted(result, "CRM-1016").pair.time_gap_minutes == 120.0
    assert accepted(result, "CRM-1017").pair.record_type == "multi_party"
    # Board Prep remains auto-matched (title 0.7143 >= 0.50).
    assert accepted(result, "CRM-1009").pair.signal("title").value >= 0.5


def test_recurring_occurrences_stay_separate(result: MatchingResult) -> None:
    keys = {a.pair.calendar_id for a in result.accepted} | {p.pair.calendar_id for p in result.possible}
    assert "CAL-A3" not in keys and "CAL-A18" not in keys
