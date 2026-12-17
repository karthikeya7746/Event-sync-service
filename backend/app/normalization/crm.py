"""Normalize one CRM record."""

import re
from zoneinfo import ZoneInfo

from app.config import Settings
from app.models import ClientIdentity, LocationInfo, Modality, NormalizedCrmRecord, RawRecord
from app.normalization.classification import classify_crm
from app.normalization.datetimes import local_timepoint, parse_clock_time, parse_date
from app.normalization.issues import IssueCollector
from app.normalization.locations import parse_location
from app.normalization.statuses import normalize_status
from app.normalization.values import normalize_text, placeholder_kind, read_text

_MEETING_TYPE_MODALITY: dict[str, Modality | None] = {
    "in-person": "in_person",
    "virtual": "virtual",
    "internal": None,  # describes the audience, not in-person vs virtual
}


def _identity(text: str | None, field: str, issues: IssueCollector) -> tuple[ClientIdentity, str | None]:
    """Classify a client/company value and return its comparison form (None for placeholders)."""
    if text is None:
        return "missing", None
    kind = placeholder_kind(text)
    if kind == "multi_party":
        issues.warning("MULTI_PARTY_PLACEHOLDER", field, text,
                       f"'{text}' stands for several parties, not a single identity.")
        return "multi_party_placeholder", None
    if kind == "unknown":
        issues.warning("UNKNOWN_IDENTITY_PLACEHOLDER", field, text,
                       f"'{text}' is a placeholder for an unknown identity.")
        return "unknown_placeholder", None
    return "named", normalize_text(text)


def _meeting_type_key(text: str | None, issues: IssueCollector) -> str | None:
    if text is None:
        return None
    key = re.sub(r"[\s_]+", "-", text.strip().casefold())
    if key not in _MEETING_TYPE_MODALITY:
        issues.warning("UNKNOWN_MEETING_TYPE", "meeting_type", text,
                       f"meeting_type '{text}' is not recognized; modality is not derived from it.")
        return None
    return key


def _combine_modality(location: LocationInfo, type_key: str | None,
                      issues: IssueCollector) -> LocationInfo:
    """Combine what the location text says with what meeting_type says."""
    from_type = _MEETING_TYPE_MODALITY.get(type_key) if type_key else None
    from_text = location.modality if location.modality != "unknown" else None

    if from_type and from_text and from_type != from_text:
        issues.warning("MODALITY_INCONSISTENT", "meeting_type", type_key,
                       f"meeting_type suggests {from_type} but location '{location.raw}' looks "
                       f"{from_text}; modality left unknown.")
        return location.model_copy(update={"modality": "unknown", "modality_basis": "none"})
    if from_type and from_text:
        return location.model_copy(update={"modality_basis": "location_text_and_meeting_type"})
    if from_type:
        return location.model_copy(update={"modality": from_type, "modality_basis": "meeting_type"})
    return location


def normalize_crm_record(raw: RawRecord, settings: Settings) -> NormalizedCrmRecord:
    data: dict = raw.data
    issues = IssueCollector("crm", raw.record_key)
    tz = ZoneInfo(settings.default_timezone)

    title = read_text(data, "subject", issues)
    if title is None:
        issues.warning("MISSING_TITLE", "subject", data.get("subject"), "No subject given.")

    date_text = read_text(data, "meeting_date", issues)
    local_date = parse_date(date_text, "meeting_date", issues) if date_text else None
    if date_text is None:
        issues.error("MISSING_DATE", "meeting_date", data.get("meeting_date"),
                     "No meeting date; this record cannot be matched automatically.")

    time_text = read_text(data, "meeting_time", issues)
    wall_time = parse_clock_time(time_text, "meeting_time", issues) if time_text else None
    if time_text is None:
        issues.warning("MISSING_TIME", "meeting_time", data.get("meeting_time"),
                       "No meeting time; the time is left unknown (never defaulted).")

    start = None
    if local_date is not None:
        start = local_timepoint({"meeting_date": data.get("meeting_date"),
                                 "meeting_time": data.get("meeting_time")},
                                local_date, wall_time, tz, "meeting_time", issues)

    owner = read_text(data, "relationship_owner", issues)
    if owner is not None and placeholder_kind(owner):
        issues.warning("UNKNOWN_IDENTITY_PLACEHOLDER", "relationship_owner", owner,
                       f"'{owner}' is a placeholder, not a person; the owner is treated as unknown.")
        owner = None
    elif owner is None:
        issues.warning("MISSING_OWNER", "relationship_owner", data.get("relationship_owner"),
                       "No relationship owner given.")

    client_name = read_text(data, "client_name", issues)
    client_identity, client_name_norm = _identity(client_name, "client_name", issues)
    company = read_text(data, "client_company", issues)
    _, company_norm = _identity(company, "client_company", issues)

    meeting_type = read_text(data, "meeting_type", issues)
    type_key = _meeting_type_key(meeting_type, issues)
    location = _combine_modality(
        parse_location(read_text(data, "location", issues), issues), type_key, issues,
    )

    status_raw = read_text(data, "status", issues)

    return NormalizedCrmRecord(
        record_key=raw.record_key,
        source_id=raw.source_id,
        position=raw.position,
        raw=data,
        title=title,
        title_norm=normalize_text(title) if title else None,
        start=start,
        location=location,
        status_raw=status_raw,
        status=normalize_status(status_raw, "status", issues),
        notes=read_text(data, "notes", issues),
        classification=classify_crm(type_key, client_identity, client_name),
        matchable=local_date is not None,
        owner_name=owner,
        owner_name_norm=normalize_text(owner) if owner else None,
        client_name=client_name,
        client_name_norm=client_name_norm,
        client_identity=client_identity,
        client_company=company,
        client_company_norm=company_norm,
        meeting_type=meeting_type,
        issues=[*raw.issues, *issues.issues],
    )
