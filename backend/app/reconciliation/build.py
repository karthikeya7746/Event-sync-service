"""Assemble unified meetings from the matching result.

- Each accepted CRM-Calendar pair -> one meeting.
- Each other processable record (unmatched, or excluded from matching) -> its own meeting.
- Possible matches and duplicates stay RELATIONSHIPS between meetings: stored once at
  the result level, and referenced from both meetings by id.
- Unprocessable entries (not JSON objects) are kept as diagnostics, not meetings.
"""

import hashlib
from collections import Counter, defaultdict

from app.duplicates import DuplicateRelationship, relationship_id
from app.matching.models import MatchingResult
from app.models import NormalizationResult, NormalizedCalendarRecord, NormalizedCrmRecord
from app.reconciliation.fields import reconcile_fields
from app.reconciliation.models import (
    MeetingFlags,
    PossibleMatchRelationship,
    ReconciliationResult,
    ReconciliationSummary,
    RelationshipLink,
    SourceRecord,
    UnifiedMeeting,
)

Record = NormalizedCrmRecord | NormalizedCalendarRecord


def meeting_id(record_keys: list[str]) -> str:
    """Stable id: depends only on WHICH source records the meeting holds."""
    return "mtg_" + hashlib.sha256("|".join(sorted(record_keys)).encode()).hexdigest()[:12]


def _source_record(record: Record) -> SourceRecord:
    return SourceRecord(source=record.source, record_key=record.record_key, source_id=record.source_id,
                        position=record.position, raw=record.raw)


def _build_meeting(crm: NormalizedCrmRecord | None, cal: NormalizedCalendarRecord | None,
                   match, matching_note: str | None) -> UnifiedMeeting:  # type: ignore[no-untyped-def]
    records: list[Record] = [r for r in (crm, cal) if r is not None]
    classification, fields = reconcile_fields(crm, cal)
    issues = [issue for r in records for issue in r.issues]
    conflicts = sum(1 for f in fields.values() if f.agreement == "conflict")
    return UnifiedMeeting(
        id=meeting_id([r.record_key for r in records]),
        composition="matched" if crm and cal else "crm_only" if crm else "calendar_only",
        source_records=[_source_record(r) for r in records],
        match=match,
        matching_note=matching_note,
        classification=classification,
        fields=fields,
        links=[],
        issues=issues,
        flags=MeetingFlags(
            has_conflicts=conflicts > 0,
            status_disputed=fields["status"].agreement == "conflict",
            has_possible_match=False, has_possible_duplicate=False,  # set after links are built
            has_warnings=any(i.kind == "data_quality_warning" for i in issues),
            has_errors=any(i.kind == "processing_error" for i in issues),
        ),
        conflict_count=conflicts,
        minor_discrepancy_count=sum(1 for f in fields.values() if f.agreement == "minor_discrepancy"),
    )


def _sort_key(meeting: UnifiedMeeting) -> tuple:
    """Presentation order: date; timed meetings before date-only ones; time; id."""
    start = meeting.fields["start"].value or {}
    date, time = start.get("date"), start.get("time")
    return (date is None, date or "", time is None, time or "", meeting.id)


def build_reconciliation(normalization: NormalizationResult, matching: MatchingResult,
                         duplicates: list[DuplicateRelationship]) -> ReconciliationResult:
    crm_by_key = {r.record_key: r for r in normalization.crm_records}
    cal_by_key = {r.record_key: r for r in normalization.calendar_records}

    meetings: list[UnifiedMeeting] = []
    for accepted in matching.accepted:
        meetings.append(_build_meeting(crm_by_key[accepted.pair.crm_key], cal_by_key[accepted.pair.calendar_key],
                                       accepted, None))
    notes = {u.record_key: u.reason for u in matching.unmatched}
    notes.update({e.record_key: e.reason for e in matching.excluded})
    for key, note in notes.items():
        crm, cal = crm_by_key.get(key), cal_by_key.get(key)
        meetings.append(_build_meeting(crm, cal, None, note))

    # Every processable record belongs to exactly one meeting (fail loudly if not).
    assigned = Counter(sr.record_key for m in meetings for sr in m.source_records)
    expected = set(crm_by_key) | set(cal_by_key)
    if set(assigned) != expected or any(count != 1 for count in assigned.values()):
        raise RuntimeError("Internal error: each processable record must belong to exactly one meeting")

    if len({m.id for m in meetings}) != len(meetings):
        raise RuntimeError("Internal error: unified meeting id collision")

    meeting_of = {sr.record_key: m.id for m in meetings for sr in m.source_records}
    by_id = {m.id: m for m in meetings}
    links: dict[str, list[RelationshipLink]] = defaultdict(list)

    possible = []
    for p in matching.possible:
        keys = (p.pair.crm_key, p.pair.calendar_key)
        rel = PossibleMatchRelationship(
            relationship_id=relationship_id("pm", keys), record_keys=keys,
            source_ids=(p.pair.crm_id, p.pair.calendar_id),
            meeting_ids=(meeting_of[keys[0]], meeting_of[keys[1]]), pair=p.pair, reasons=p.reasons)
        possible.append(rel)
        for own, other in ((0, 1), (1, 0)):
            links[rel.meeting_ids[own]].append(RelationshipLink(
                relationship_id=rel.relationship_id, kind="possible_match",
                other_meeting_id=rel.meeting_ids[other],
                other_source_ids=[sr.source_id for sr in by_id[rel.meeting_ids[other]].source_records],
                summary=f"Possible match {rel.source_ids[0]} <-> {rel.source_ids[1]} (score {p.pair.score:g}, "
                        f"heuristic): not merged because {'; '.join(p.reasons)}."))

    for d in duplicates:
        ids = (meeting_of[d.record_keys[0]], meeting_of[d.record_keys[1]])
        for own, other in ((0, 1), (1, 0)):
            links[ids[own]].append(RelationshipLink(
                relationship_id=d.relationship_id, kind="possible_duplicate", other_meeting_id=ids[other],
                other_source_ids=[sr.source_id for sr in by_id[ids[other]].source_records],
                summary=d.explanation))

    for m in meetings:
        m.links = sorted(links.get(m.id, []), key=lambda link: (link.kind, link.relationship_id))
        m.flags.has_possible_match = any(link.kind == "possible_match" for link in m.links)
        m.flags.has_possible_duplicate = any(link.kind == "possible_duplicate" for link in m.links)
    meetings.sort(key=_sort_key)

    return ReconciliationResult(
        meetings=meetings,
        possible_matches=sorted(possible, key=lambda r: r.relationship_id),
        duplicates=duplicates,
        unprocessable_records=normalization.unprocessable_records,
        summary=_summary(normalization, meetings, possible, duplicates),
    )


def _summary(normalization: NormalizationResult, meetings: list[UnifiedMeeting],
             possible: list[PossibleMatchRelationship],
             duplicates: list[DuplicateRelationship]) -> ReconciliationSummary:
    agreement_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for m in meetings:
        for name, f in m.fields.items():
            if f.agreement != "not_compared":
                agreement_counts[name][f.agreement] += 1
    all_issues = normalization.all_issues()
    return ReconciliationSummary(
        source_records_total=sum(s.records_loaded for s in normalization.summaries),
        processable_records=len(normalization.crm_records) + len(normalization.calendar_records),
        unprocessable_records=len(normalization.unprocessable_records),
        meetings_total=len(meetings),
        matched=sum(1 for m in meetings if m.composition == "matched"),
        crm_only=sum(1 for m in meetings if m.composition == "crm_only"),
        calendar_only=sum(1 for m in meetings if m.composition == "calendar_only"),
        possible_match_relationships=len(possible),
        duplicate_relationships=len(duplicates),
        meetings_with_conflicts=sum(1 for m in meetings if m.flags.has_conflicts),
        conflicts_total=sum(m.conflict_count for m in meetings),
        minor_discrepancies_total=sum(m.minor_discrepancy_count for m in meetings),
        disputed_cancellations=sum(1 for m in meetings if m.flags.status_disputed),
        field_agreement_counts={k: dict(sorted(v.items())) for k, v in sorted(agreement_counts.items())},
        data_quality_warnings=sum(1 for i in all_issues if i.kind == "data_quality_warning"),
        processing_errors=sum(1 for i in all_issues if i.kind == "processing_error"),
    )
