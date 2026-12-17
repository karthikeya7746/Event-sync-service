"""Unified meeting models. Existing models are reused where they already fit:
Classification and Issue (normalization), AcceptedMatch (matching),
DuplicateRelationship (duplicates)."""

from typing import Any, Literal

from pydantic import BaseModel

from app.duplicates import DuplicateRelationship
from app.matching.models import AcceptedMatch, PairScore
from app.models import Classification, Issue, SourceName, UnprocessableRecord

# How the two sources relate for one field:
#   exact_match        same value
#   compatible         equivalent in a different form (Zoom vs a Zoom link) or complementary
#                      (one side more specific, or one gives only the modality)
#   minor_discrepancy  a real but small difference (e.g. start times 1-15 min apart)
#   conflict           a direct contradiction (in person vs virtual, cancelled vs confirmed)
#   missing            not enough information on at least one side to compare
#   not_compared       the field exists in one source only, or the roles differ by design
Agreement = Literal["exact_match", "compatible", "minor_discrepancy", "conflict", "missing", "not_compared"]
MatchStatus = Literal["matched", "crm_only", "calendar_only"]


class SourceValue(BaseModel):
    raw: Any  # exactly as in the source file
    normalized: Any = None


class ReconciledField(BaseModel):
    value: Any  # the selected display value; None when absent or disputed
    value_source: SourceName | None
    preferred_source: SourceName | None
    agreement: Agreement
    needs_review: bool  # True for conflicts
    values: dict[str, SourceValue]  # every source's value for this field
    details: dict[str, str] = {}
    note: str  # why this value was selected, and how the sources compare
    # Explicit dispute marker, so a UI can show "Disputed - review required" instead of
    # an empty value. A missing/unknown value has disputed=False and agreement "missing".
    disputed: bool = False
    dispute_reason: str | None = None


class SourceRecord(BaseModel):
    source: SourceName
    record_key: str
    source_id: str | None
    position: int
    raw: dict[str, Any]


class PossibleMatchRelationship(BaseModel):
    """A CRM-Calendar pair that was NOT merged (from the matching stage)."""

    relationship_id: str
    record_keys: tuple[str, str]  # (crm_key, calendar_key)
    source_ids: tuple[str | None, str | None]
    meeting_ids: tuple[str, str]  # the unified meetings that hold each record
    pair: PairScore  # full evidence: signals, score, coverage, checks
    reasons: list[str]  # why it was not merged


class RelationshipLink(BaseModel):
    """Pointer from a meeting to a relationship stored once at the result level."""

    relationship_id: str
    kind: Literal["possible_match", "possible_duplicate"]
    other_meeting_id: str
    other_source_ids: list[str | None]
    summary: str


class MeetingFlags(BaseModel):
    has_conflicts: bool
    status_disputed: bool
    has_possible_match: bool
    has_possible_duplicate: bool
    has_warnings: bool
    has_errors: bool


class UnifiedMeeting(BaseModel):
    id: str
    composition: MatchStatus  # matched | crm_only | calendar_only (NOT the meeting status)
    source_records: list[SourceRecord]  # the original records, unchanged
    match: AcceptedMatch | None  # matching evidence, for matched meetings
    matching_note: str | None  # why a single-source record was not matched
    classification: Classification
    fields: dict[str, ReconciledField]
    links: list[RelationshipLink]
    issues: list[Issue]  # data-quality warnings / processing errors of the source records
    flags: MeetingFlags
    conflict_count: int
    minor_discrepancy_count: int


class ReconciliationSummary(BaseModel):
    source_records_total: int  # every array element in both files
    processable_records: int
    unprocessable_records: int
    meetings_total: int
    matched: int
    crm_only: int
    calendar_only: int
    possible_match_relationships: int  # unique pairs, counted once
    duplicate_relationships: int  # unique pairs, counted once
    meetings_with_conflicts: int
    conflicts_total: int
    minor_discrepancies_total: int
    disputed_cancellations: int
    field_agreement_counts: dict[str, dict[str, int]]  # field -> agreement -> count (compared fields)
    data_quality_warnings: int
    processing_errors: int


class ReconciliationResult(BaseModel):
    meetings: list[UnifiedMeeting]
    possible_matches: list[PossibleMatchRelationship]
    duplicates: list[DuplicateRelationship]
    unprocessable_records: list[UnprocessableRecord]  # diagnostics, not meetings
    summary: ReconciliationSummary
