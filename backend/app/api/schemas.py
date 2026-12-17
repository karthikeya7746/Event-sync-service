"""API response models. Existing pipeline models are reused wherever they already
are the right shape (UnifiedMeeting, relationships, Issue, SourceSummary, ...);
new models exist only for the compact list item, pagination and grouped counts."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.duplicates import DuplicateRelationship
from app.matching.models import MatchingSummary
from app.models import ClassificationBasis, ClassificationValue, Issue, SourceName, SourceSummary
from app.reconciliation.models import MatchStatus, PossibleMatchRelationship, UnifiedMeeting

Modality = Literal["in_person", "virtual", "unknown"]


class SourceIds(BaseModel):
    model_config = ConfigDict(frozen=True)

    crm: str | None = None
    calendar: str | None = None


class MeetingListItem(BaseModel):
    """Compact view of a unified meeting for lists. No raw records. Frozen: list
    responses can reuse the stored items without any risk of them being changed."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str | None
    client_name: str | None
    client_company: str | None
    relationship_owner: str | None
    date: date | None
    start_time: str | None  # "HH:MM" local time; None when unknown (never invented)
    end_time: str | None
    timezone: str | None
    location: str | None
    modality: Modality
    status: str | None  # canonical status; None when disputed or unknown
    status_disputed: bool  # True -> show "Disputed - review required"
    classification: ClassificationValue
    classification_basis: ClassificationBasis
    composition: MatchStatus  # matched | crm_only | calendar_only
    source_ids: SourceIds
    match_score: float | None  # heuristic 0-100 score, not a probability
    match_confidence: Literal["high", "medium"] | None
    conflict_count: int
    # Field names with agreement "conflict" (e.g. start, location, status). Empty when none.
    # Listed so the UI can name logistics conflicts without loading full meeting detail.
    conflict_fields: list[str]
    minor_discrepancy_count: int  # informational, not actionable
    warning_count: int
    error_count: int
    has_possible_match: bool
    has_possible_duplicate: bool


class PageInfo(BaseModel):
    page: int
    page_size: int
    total_items: int  # after filtering
    total_pages: int


class MeetingListResponse(BaseModel):
    items: list[MeetingListItem]
    pagination: PageInfo
    applied_filters: dict[str, Any]  # echo of the filters that were applied
    total_meetings: int  # before filtering


class MeetingDetail(UnifiedMeeting):
    """The full unified meeting, plus the relationships it takes part in, resolved."""

    possible_match_relationships: list[PossibleMatchRelationship]
    duplicate_relationships: list[DuplicateRelationship]
    related_meetings: list[MeetingListItem]


# ---- summary ------------------------------------------------------------------------------------------

class RecordCounts(BaseModel):
    """Counts of SOURCE RECORDS (file entries)."""

    total: int
    processable: int
    unprocessable: int
    by_source: list[SourceSummary]


class MeetingCounts(BaseModel):
    """Counts of UNIFIED MEETINGS."""

    total: int
    matched: int
    crm_only: int
    calendar_only: int
    with_conflicts: int
    with_possible_match: int
    with_possible_duplicate: int
    disputed_cancellations: int
    by_classification: dict[str, int]


class FieldFindingCounts(BaseModel):
    """Counts of FIELD comparisons inside matched meetings."""

    conflicts: int  # actionable (needs review)
    minor_discrepancies: int  # informational
    by_field: dict[str, dict[str, int]]


class RelationshipCounts(BaseModel):
    """Counts of UNIQUE RELATIONSHIPS (each counted once, not once per linked meeting)."""

    possible_matches: int
    duplicates: int


class IssueCounts(BaseModel):
    """Counts of DATA-QUALITY ISSUES (individual findings, not records)."""

    data_quality_warnings: int
    processing_errors: int


class FilterOptions(BaseModel):
    """Values a UI needs to offer filters (enum values are in the OpenAPI schema)."""

    owners: list[str]  # distinct displayed relationship owners
    earliest_date: date | None
    latest_date: date | None


class MatchingCounts(BaseModel):
    confidence: dict[str, int]  # accepted matches by confidence band
    details: MatchingSummary


class SummaryResponse(BaseModel):
    generated_at: datetime
    records: RecordCounts
    meetings: MeetingCounts
    field_findings: FieldFindingCounts
    relationships: RelationshipCounts
    issues: IssueCounts
    matching: MatchingCounts
    filter_options: FilterOptions


# ---- issues (diagnostics) -------------------------------------------------------------------------------

class IssueEntry(Issue):
    """A data-quality warning or processing error, located in the source data."""

    severity: Literal["warning", "error"]
    source_id: str | None
    meeting_id: str | None  # None for unprocessable entries


class UnprocessableEntry(BaseModel):
    source: SourceName
    record_key: str
    position: int
    raw: Any  # the original entry, unchanged
    issues: list[Issue]


class IssuesResponse(BaseModel):
    """Data-quality diagnostics only. Field conflicts and duplicate/possible-match
    relationships are NOT issues; they are part of the meetings."""

    data_quality_warnings: list[IssueEntry]
    processing_errors: list[IssueEntry]
    unprocessable_records: list[UnprocessableEntry]
