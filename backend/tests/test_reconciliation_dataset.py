"""Reconciliation on the supplied files in data/.

Part 1: hard invariants. Part 2: PROVISIONAL review expectations from the manual
analysis (not ground truth, not tuning targets). Record IDs appear only in tests.
"""

import pytest

from app.config import DEFAULT_DATA_DIR
from app.pipeline import PipelineResult, run_pipeline
from app.reconciliation.models import ReconciliationResult, UnifiedMeeting
from tests.factories import settings


@pytest.fixture(scope="module")
def pipeline() -> PipelineResult:
    return run_pipeline(settings(DATA_DIR=str(DEFAULT_DATA_DIR)))


@pytest.fixture(scope="module")
def result(pipeline: PipelineResult) -> ReconciliationResult:
    return pipeline.reconciliation


def meeting(result: ReconciliationResult, source_id: str) -> UnifiedMeeting:
    return next(m for m in result.meetings if source_id in [sr.source_id for sr in m.source_records])


# ---- Part 1: invariants -------------------------------------------------------------------------------

def test_every_processable_record_in_exactly_one_meeting(pipeline: PipelineResult, result: ReconciliationResult) -> None:
    keys = [sr.record_key for m in result.meetings for sr in m.source_records]
    records = [*pipeline.normalization.crm_records, *pipeline.normalization.calendar_records]
    assert sorted(keys) == sorted(r.record_key for r in records)


def test_meetings_mirror_matching_decisions(pipeline: PipelineResult, result: ReconciliationResult) -> None:
    accepted = {(a.pair.crm_key, a.pair.calendar_key) for a in pipeline.matching.accepted}
    merged = {tuple(sr.record_key for sr in m.source_records) for m in result.meetings if m.composition == "matched"}
    assert merged == accepted  # duplicate detection and reconciliation changed no matching decision
    assert result.summary.possible_match_relationships == len(pipeline.matching.possible)


def test_summary_is_consistent(result: ReconciliationResult) -> None:
    s = result.summary
    assert s.meetings_total == len(result.meetings) == s.matched + s.crm_only + s.calendar_only
    assert s.conflicts_total == sum(m.conflict_count for m in result.meetings)
    assert s.conflicts_total == sum(c.get("conflict", 0) for c in s.field_agreement_counts.values())


def test_original_records_preserved(result: ReconciliationResult) -> None:
    import json
    rows = {r.get("crm_id") or r.get("event_id"): r
            for name in ("crm_events.json", "calendar_events.json")
            for r in json.loads((DEFAULT_DATA_DIR / name).read_text(encoding="utf-8"))}
    for m in result.meetings:
        for sr in m.source_records:
            assert sr.raw == rows[sr.source_id]


# ---- Part 2: provisional review expectations -------------------------------------------------------------

def test_provisional_counts(result: ReconciliationResult) -> None:
    # LPAC and QBR remain separate meetings linked as possible matches (internal title gate).
    s = result.summary
    assert (s.meetings_total, s.matched, s.crm_only, s.calendar_only) == (27, 15, 5, 7)
    assert (s.possible_match_relationships, s.duplicate_relationships, s.disputed_cancellations) == (3, 1, 1)


def test_provisional_conflicts(result: ReconciliationResult) -> None:
    conflicts = {(sr_ids, name)
                 for m in result.meetings
                 for name, f in m.fields.items() if f.agreement == "conflict"
                 for sr_ids in ["+".join(sr.source_id or "" for sr in m.source_records)]}
    assert conflicts == {("CRM-1002+CAL-A2", "location"), ("CRM-1004+CAL-A4", "start"),
                         ("CRM-1009+CAL-A10", "status"), ("CRM-1016+CAL-A17", "start")}


def test_review_examples(result: ReconciliationResult) -> None:
    assert meeting(result, "CRM-1002").fields["location"].details["modality"] == "differ"
    assert meeting(result, "CRM-1004").fields["start"].details["gap_minutes"] == "60"
    assert meeting(result, "CRM-1016").fields["start"].details["gap_minutes"] == "120"
    m1007 = meeting(result, "CRM-1007").fields["start"]
    assert m1007.agreement == "missing" and m1007.value["time"] == "15:00"
    m1009 = meeting(result, "CRM-1009")
    assert m1009.flags.status_disputed and m1009.fields["status"].value is None
    # LPAC (CRM-1013 / CAL-A14) are no longer merged; owner vs organizer stay on separate meetings.
    m1013, m_a14 = meeting(result, "CRM-1013"), meeting(result, "CAL-A14")
    assert m1013.composition == "crm_only" and m_a14.composition == "calendar_only"
    assert m1013.fields["relationship_owner"].value == "Sarah Chen"
    assert m_a14.fields["organizer"].value == "priya.sharma@firma.com"
    assert {link.kind for link in m1013.links} == {"possible_match"}
    assert {link.other_meeting_id for link in m1013.links} == {m_a14.id}
    assert meeting(result, "CRM-1017").classification.value == "multi_client"


def test_pinnacle_duplicate_and_possible_match(result: ReconciliationResult) -> None:
    m5, m6 = meeting(result, "CAL-A5"), meeting(result, "CAL-A6")
    assert [sr.source_id for sr in m5.source_records] == ["CRM-1005", "CAL-A5"]
    assert m6.composition == "calendar_only"
    assert sorted(link.kind for link in m6.links) == ["possible_duplicate", "possible_match"]
    assert all(link.other_meeting_id == m5.id for link in m6.links)


def test_recurring_occurrences_are_separate_and_unlinked(result: ReconciliationResult) -> None:
    a3, a18 = meeting(result, "CAL-A3"), meeting(result, "CAL-A18")
    assert a3.id != a18.id and a3.links == [] and a18.links == []
