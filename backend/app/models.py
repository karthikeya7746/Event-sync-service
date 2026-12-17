"""Internal data models for ingestion and normalization.

Every normalized value sits next to the original raw value, so nothing is lost
and every transformation can be inspected.
"""

from datetime import date, datetime, time
from typing import Any, Literal

from pydantic import BaseModel, computed_field

SourceName = Literal["crm", "calendar"]
IssueKind = Literal["data_quality_warning", "processing_error"]
DstStatus = Literal["ok", "ambiguous", "nonexistent"]
Modality = Literal["in_person", "virtual", "unknown"]
CanonicalStatus = Literal["scheduled", "confirmed", "tentative", "cancelled", "completed", "unknown"]
ClientIdentity = Literal["named", "multi_party_placeholder", "unknown_placeholder", "missing"]
ClassificationValue = Literal["internal", "client", "multi_client", "unknown"]
# explicit:     a field states the category itself (CRM meeting_type "Internal").
# derived:      deduced from structured CRM client fields (a named client, "Multiple").
# heuristic:    inferred from calendar attendee email domains (weaker).
# insufficient: not enough evidence -> "unknown".
# conflicting:  the record contradicts itself -> "unknown".
ClassificationBasis = Literal["explicit", "derived", "heuristic", "insufficient", "conflicting"]
AttendeeKind = Literal[
    "email",  # a format-valid email (possibly after [at] normalization)
    "invalid_email",  # looks like an email attempt but is not valid
    "non_email",  # free text such as "external-guests"
    "unknown_placeholder",  # e.g. "TBD", "Unknown"
    "multi_party_placeholder",  # e.g. "Multiple"
    "invalid_entry",  # not text at all (number, object, empty)
]
AttendeeListStatus = Literal["present", "empty", "missing", "invalid"]


class Issue(BaseModel):
    """A data-quality warning (value usable but suspicious) or a processing
    error (a value, or the whole record, could not be used)."""

    kind: IssueKind
    code: str
    source: SourceName
    record_key: str
    field: str | None = None
    raw_value: Any = None
    message: str


class RawRecord(BaseModel):
    """One element of a source JSON array, exactly as it appeared in the file."""

    source: SourceName
    position: int  # index in the file: diagnostics only, never identity
    record_key: str  # stable identity (see ingestion.build_raw_records)
    source_id: str | None  # crm_id / event_id when present and textual
    data: Any  # the original JSON value, unchanged
    is_object: bool
    issues: list[Issue] = []  # identity problems found during ingestion


class TimePoint(BaseModel):
    """A point in time with everything we know (and do not know) about it."""

    raw: Any
    local_date: date | None
    wall_time: time | None  # clock time in `timezone`; None = unknown, never invented
    instant_utc: datetime | None  # None when no time, or DST makes the instant uncertain
    timezone: str
    timezone_assumed: bool  # True when the input had no timezone and the default was applied
    source_utc_offset: str | None  # e.g. "+00:00" when the input carried an explicit offset
    dst_status: DstStatus = "ok"


class Attendee(BaseModel):
    raw: Any
    kind: AttendeeKind
    email: str | None = None  # normalized email, only when kind == "email"
    domain: str | None = None
    at_normalized: bool = False  # "[at]" was replaced by "@" (format only, not verified)
    is_internal: bool | None = None  # None when the entry is not an identifiable email
    # gmail.com, outlook.com, ...: the domain identifies a mail provider, not an organization.
    personal_domain: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def identifiable(self) -> bool:
        return self.kind == "email"


class LocationInfo(BaseModel):
    raw: str | None
    text_norm: str | None  # lowercase, punctuation and URLs removed
    url: str | None
    platform: str | None  # zoom, microsoft_teams, google_meet, webex, phone
    modality: Modality
    modality_basis: Literal["location_text", "meeting_type", "location_text_and_meeting_type", "none"]


class Classification(BaseModel):
    value: ClassificationValue
    basis: ClassificationBasis
    evidence: list[str]


class NormalizedRecordBase(BaseModel):
    """Fields shared by both sources (used by matching in later phases)."""

    source: SourceName
    record_key: str
    source_id: str | None
    position: int
    raw: dict[str, Any]  # the original record
    title: str | None
    title_norm: str | None
    start: TimePoint | None
    location: LocationInfo
    status_raw: str | None
    status: CanonicalStatus
    notes: str | None  # CRM notes / Calendar description
    classification: Classification
    matchable: bool  # True only when the meeting date is known
    issues: list[Issue]


class NormalizedCrmRecord(NormalizedRecordBase):
    source: Literal["crm"] = "crm"
    owner_name: str | None
    owner_name_norm: str | None
    client_name: str | None
    client_name_norm: str | None  # None for placeholders
    client_identity: ClientIdentity
    client_company: str | None
    client_company_norm: str | None  # None for placeholders
    meeting_type: str | None


class NormalizedCalendarRecord(NormalizedRecordBase):
    source: Literal["calendar"] = "calendar"
    end: TimePoint | None
    organizer: Attendee | None
    attendees: list[Attendee]
    attendee_list_status: AttendeeListStatus
    is_recurring: bool | None


class UnprocessableRecord(BaseModel):
    """A file entry that could not be normalized (e.g. not a JSON object)."""

    source: SourceName
    record_key: str
    position: int
    raw: Any
    issues: list[Issue]


class SourceSummary(BaseModel):
    """Per-source counts. `with_warnings` and `with_errors` can overlap: a record
    with both kinds is counted in both. `clean` = records with no issues at all."""

    source: SourceName
    file: str
    records_loaded: int
    normalized: int
    unprocessable: int
    clean: int
    with_warnings: int
    with_errors: int
    warning_count: int
    error_count: int


class NormalizationResult(BaseModel):
    generated_at: datetime
    crm_records: list[NormalizedCrmRecord]
    calendar_records: list[NormalizedCalendarRecord]
    unprocessable_records: list[UnprocessableRecord]
    summaries: list[SourceSummary]

    def all_issues(self) -> list[Issue]:
        issues: list[Issue] = []
        for record in [*self.crm_records, *self.calendar_records, *self.unprocessable_records]:
            issues.extend(record.issues)
        return issues
