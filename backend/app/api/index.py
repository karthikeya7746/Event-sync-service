"""Read-only lookup tables built ONCE at startup from the pipeline result.

Handlers only read from this index; nothing is recalculated per request and nothing
in the pipeline result is modified (all projections are new objects)."""

from collections import Counter
from dataclasses import dataclass

from app.api.schemas import (
    FieldFindingCounts,
    FilterOptions,
    IssueCounts,
    IssueEntry,
    IssuesResponse,
    MatchingCounts,
    MeetingCounts,
    MeetingDetail,
    MeetingListItem,
    RecordCounts,
    RelationshipCounts,
    SourceIds,
    SummaryResponse,
    UnprocessableEntry,
)
from app.pipeline import PipelineResult
from app.reconciliation.models import ReconciledField, UnifiedMeeting


@dataclass(frozen=True)
class ApiIndex:
    items: tuple[MeetingListItem, ...]  # default order (date, timed before date-only, time, id)
    search_text: dict[str, str]  # meeting id -> lowercase searchable text
    meetings_by_id: dict[str, UnifiedMeeting]
    items_by_id: dict[str, MeetingListItem]
    summary: SummaryResponse
    issues: IssuesResponse
    result: PipelineResult

    def detail(self, meeting_id: str) -> MeetingDetail | None:
        meeting = self.meetings_by_id.get(meeting_id)
        if meeting is None:
            return None
        link_ids = {link.relationship_id for link in meeting.links}
        related = sorted({link.other_meeting_id for link in meeting.links})
        reconciliation = self.result.reconciliation
        detail = MeetingDetail(
            **meeting.model_dump(),
            possible_match_relationships=[r for r in reconciliation.possible_matches if r.relationship_id in link_ids],
            duplicate_relationships=[d for d in reconciliation.duplicates if d.relationship_id in link_ids],
            related_meetings=[self.items_by_id[mid] for mid in related],
        )
        # Deep copy: the response shares no object (nested lists included) with the stored results.
        return detail.model_copy(deep=True)


def _modality(location: ReconciledField) -> str:
    """Modality of the displayed location; otherwise the one both sources agree on."""
    def of(source: str) -> str:
        normalized = location.values[source].normalized or {}
        return normalized.get("modality", "unknown")

    if location.value_source:
        return of(location.value_source)
    known = {of(s) for s in location.values} - {"unknown"}
    return known.pop() if len(known) == 1 else "unknown"


def list_item(meeting: UnifiedMeeting) -> MeetingListItem:
    f = meeting.fields
    start, end = f["start"].value or {}, f["end"].value or {}
    match = meeting.match
    return MeetingListItem(
        id=meeting.id,
        title=f["title"].value,
        client_name=f["client_name"].value,
        client_company=f["client_company"].value,
        relationship_owner=f["relationship_owner"].value,
        date=start.get("date"),
        start_time=start.get("time"),
        end_time=end.get("time"),
        timezone=start.get("timezone"),
        location=f["location"].value,
        modality=_modality(f["location"]),  # type: ignore[arg-type]
        status=f["status"].value,
        status_disputed=f["status"].disputed,
        classification=meeting.classification.value,
        classification_basis=meeting.classification.basis,
        composition=meeting.composition,
        source_ids=SourceIds(**{sr.source: sr.source_id for sr in meeting.source_records}),
        match_score=match.pair.score if match else None,
        match_confidence=match.confidence if match else None,
        conflict_count=meeting.conflict_count,
        conflict_fields=sorted(
            name for name, field in meeting.fields.items() if field.agreement == "conflict"
        ),
        minor_discrepancy_count=meeting.minor_discrepancy_count,
        warning_count=sum(1 for i in meeting.issues if i.kind == "data_quality_warning"),
        error_count=sum(1 for i in meeting.issues if i.kind == "processing_error"),
        has_possible_match=meeting.flags.has_possible_match,
        has_possible_duplicate=meeting.flags.has_possible_duplicate,
    )


def _search_text(meeting: UnifiedMeeting) -> str:
    """Text searched by `q`: titles from both sources, client, company, owner,
    organizer, attendees, locations, source ids and the meeting id."""
    f = meeting.fields
    parts = [meeting.id, *(sr.source_id or "" for sr in meeting.source_records)]
    for name in ("title", "client_name", "client_company", "relationship_owner", "organizer", "location"):
        parts.append(str(f[name].value or ""))
        parts.extend(str(v.raw) for v in f[name].values.values() if isinstance(v.raw, str))
    parts.extend(str(a) for a in (f["attendees"].value or []))
    return " | ".join(p for p in parts if p).casefold()


def build_index(result: PipelineResult) -> ApiIndex:
    reconciliation = result.reconciliation
    meetings = reconciliation.meetings  # already in default presentation order
    items = tuple(list_item(m) for m in meetings)
    return ApiIndex(
        items=items,
        search_text={m.id: _search_text(m) for m in meetings},
        meetings_by_id={m.id: m for m in meetings},
        items_by_id={i.id: i for i in items},
        summary=_summary(result),
        issues=_issues(result),
        result=result,
    )


def _summary(result: PipelineResult) -> SummaryResponse:
    rec, matching = result.reconciliation, result.matching
    s, meetings = rec.summary, rec.meetings
    return SummaryResponse(
        generated_at=result.normalization.generated_at,
        records=RecordCounts(total=s.source_records_total, processable=s.processable_records,
                             unprocessable=s.unprocessable_records, by_source=result.normalization.summaries),
        meetings=MeetingCounts(
            total=s.meetings_total, matched=s.matched, crm_only=s.crm_only, calendar_only=s.calendar_only,
            with_conflicts=s.meetings_with_conflicts,
            with_possible_match=sum(1 for m in meetings if m.flags.has_possible_match),
            with_possible_duplicate=sum(1 for m in meetings if m.flags.has_possible_duplicate),
            disputed_cancellations=s.disputed_cancellations,
            by_classification=dict(sorted(Counter(m.classification.value for m in meetings).items())),
        ),
        field_findings=FieldFindingCounts(conflicts=s.conflicts_total,
                                          minor_discrepancies=s.minor_discrepancies_total,
                                          by_field=s.field_agreement_counts),
        relationships=RelationshipCounts(possible_matches=s.possible_match_relationships,
                                         duplicates=s.duplicate_relationships),
        issues=IssueCounts(data_quality_warnings=s.data_quality_warnings, processing_errors=s.processing_errors),
        filter_options=FilterOptions(
            owners=sorted({o for m in meetings if (o := m.fields["relationship_owner"].value)}, key=str.casefold),
            earliest_date=min((d for m in meetings if (d := (m.fields["start"].value or {}).get("date"))), default=None),
            latest_date=max((d for m in meetings if (d := (m.fields["start"].value or {}).get("date"))), default=None),
        ),
        matching=MatchingCounts(confidence={"high": matching.summary.accepted_high,
                                            "medium": matching.summary.accepted_medium},
                                details=matching.summary),
    )


def _issues(result: PipelineResult) -> IssuesResponse:
    meeting_of = {sr.record_key: m.id for m in result.reconciliation.meetings for sr in m.source_records}
    def entry(issue, source_id, meeting_id) -> IssueEntry:  # type: ignore[no-untyped-def]
        return IssueEntry(**issue.model_dump(), source_id=source_id, meeting_id=meeting_id,
                          severity="error" if issue.kind == "processing_error" else "warning")

    entries: list[IssueEntry] = []
    for record in [*result.normalization.crm_records, *result.normalization.calendar_records]:
        entries += [entry(i, record.source_id, meeting_of.get(record.record_key)) for i in record.issues]
    for bad in result.reconciliation.unprocessable_records:
        entries += [entry(i, None, None) for i in bad.issues]  # not a meeting: diagnostics only
    entries.sort(key=lambda e: (e.source, e.record_key, e.code, e.field or ""))
    return IssuesResponse(
        data_quality_warnings=[e for e in entries if e.severity == "warning"],
        processing_errors=[e for e in entries if e.severity == "error"],
        unprocessable_records=[UnprocessableEntry(**bad.model_dump())
                               for bad in result.reconciliation.unprocessable_records],
    )
