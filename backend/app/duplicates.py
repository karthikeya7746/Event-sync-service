"""Possible duplicates WITHIN one source (architecture §7). Flags only: nothing is
merged, deleted or ranked as "the latest version".

Two kinds of relationship:
- identical_content: the two entries are byte-for-byte the same JSON object.
  This is a confirmed *copy*, but both are still kept.
- candidate: different records that probably describe the same meeting. Never confirmed.

A candidate needs ALL of the following, on the same local date:
- the same relationship owner (CRM) or organizer email (Calendar);
- a time relation (UTC instants; any unknown or DST-uncertain start -> not flagged):
  * both intervals known (start AND end): the intervals must OVERLAP. Back-to-back
    meetings that do not overlap are separate meetings, however close they are;
  * an interval unknown (CRM records never have an end): starts at most 15 minutes
    apart. Without durations, a wider window could not tell back-to-back meetings
    apart from duplicates;
- the same people: a shared external attendee email (Calendar) or the same named client
  by full name (CRM).
Records with no external identity (internal meetings, CRM records without a named
client) need, instead of shared people, title similarity >= 0.80 AND location
similarity >= 0.80 in addition to the owner and time rules.

Never used: created_at (a creation time is not an update time), email domains as
company evidence, or record IDs. Weekly recurring occurrences never share a date.
"""

import hashlib
from datetime import datetime
from itertools import combinations
from typing import Literal

from pydantic import BaseModel
from rapidfuzz import fuzz

from app.matching.signals import compare_locations
from app.models import NormalizedCalendarRecord, NormalizedCrmRecord, SourceName
from app.normalization.people import name_tokens

# When an interval is unknown, starts must be this close (no duration to compare).
START_TOLERANCE_WITHOUT_INTERVALS_MINUTES = 15.0
# Title/location similarity required when no external person links the two records.
STRONG_SIMILARITY = 0.80

Record = NormalizedCrmRecord | NormalizedCalendarRecord


class DuplicateRelationship(BaseModel):
    relationship_id: str
    source: SourceName
    record_keys: tuple[str, str]  # sorted, so a pair is never repeated or reversed
    source_ids: tuple[str | None, str | None]
    certainty: Literal["identical_content", "candidate"]
    rule: Literal["identical_content", "shared_external_participant", "same_named_client",
                  "no_external_identity_same_slot"]
    evidence: list[str]
    differences: list[str]
    explanation: str


def relationship_id(prefix: str, keys: tuple[str, str]) -> str:
    return f"{prefix}_" + hashlib.sha256("|".join(keys).encode()).hexdigest()[:12]


# ---- small helpers ------------------------------------------------------------------------------

def _owner(record: Record) -> str | None:
    if isinstance(record, NormalizedCrmRecord):
        return record.owner_name_norm
    return record.organizer.email if record.organizer and record.organizer.identifiable else None


def _external_emails(record: NormalizedCalendarRecord) -> set[str]:
    return {a.email for a in record.attendees if a.identifiable and not a.is_internal and a.email}


def _has_external_identity(record: Record) -> bool:
    if isinstance(record, NormalizedCrmRecord):
        return record.client_identity == "named"
    return bool(_external_emails(record))


def _instants(record: Record) -> tuple[datetime | None, datetime | None]:
    start = record.start.instant_utc if record.start else None
    end = record.end.instant_utc if isinstance(record, NormalizedCalendarRecord) and record.end else None
    return start, end


def _time_relation(a: Record, b: Record) -> str | None:
    """Overlapping intervals when both are known; otherwise near-identical starts."""
    a_start, a_end = _instants(a)
    b_start, b_end = _instants(b)
    if a_start is None or b_start is None:
        return None
    if a_end and b_end:
        overlap = (min(a_end, b_end) - max(a_start, b_start)).total_seconds() / 60
        return f"time ranges overlap by {overlap:g} min" if overlap > 0 else None
    gap = abs((a_start - b_start).total_seconds()) / 60
    if gap <= START_TOLERANCE_WITHOUT_INTERVALS_MINUTES:
        return f"start times {gap:g} min apart (an end time is unknown, so overlap cannot be checked)"
    return None


def _title_similarity(a: Record, b: Record) -> float | None:
    if not a.title_norm or not b.title_norm:
        return None
    return fuzz.token_set_ratio(a.title_norm, b.title_norm) / 100


def _differences(a: Record, b: Record) -> list[str]:
    """What differs between the two records, so a reviewer sees both sides."""
    notes = []
    similarity = _title_similarity(a, b)
    if a.title != b.title:
        notes.append(f"titles differ: '{a.title}' vs '{b.title}'"
                     + (f" (similarity {similarity:.2f})" if similarity is not None else ""))
    a_start, _ = _instants(a)
    b_start, _ = _instants(b)
    if a_start and b_start and a_start != b_start:
        notes.append(f"start times differ by {abs((a_start - b_start).total_seconds()) / 60:g} min")
    if a.location.raw != b.location.raw:
        notes.append(f"locations differ: '{a.location.raw}' vs '{b.location.raw}'")
    if isinstance(a, NormalizedCalendarRecord) and isinstance(b, NormalizedCalendarRecord):
        only_a = sorted(_external_emails(a) - _external_emails(b))
        only_b = sorted(_external_emails(b) - _external_emails(a))
        if only_a or only_b:
            notes.append(f"external attendees differ (only in first: {only_a or 'none'}; "
                         f"only in second: {only_b or 'none'})")
    if a.raw.get("created_at") != b.raw.get("created_at"):
        notes.append("created_at values differ; creation time is not an update time, so it is not "
                      "used to decide which record is current")
    return notes


# ---- pair evaluation -------------------------------------------------------------------------------

def _evaluate(a: Record, b: Record) -> DuplicateRelationship | None:
    keys = (a.record_key, b.record_key)
    ids = (a.source_id, b.source_id)

    def make(certainty, rule, evidence: list[str]) -> DuplicateRelationship:  # type: ignore[no-untyped-def]
        label = "Identical copies" if certainty == "identical_content" else "Possible duplicate"
        return DuplicateRelationship(
            relationship_id=relationship_id("dup", keys), source=a.source, record_keys=keys,
            source_ids=ids, certainty=certainty, rule=rule, evidence=evidence,
            differences=[] if certainty == "identical_content" else _differences(a, b),
            explanation=f"{label} within {a.source}: {'; '.join(evidence)}. "
                        "Both records are kept as separate meetings; nothing is merged.")

    if a.raw == b.raw:
        return make("identical_content", "identical_content", ["the two entries have identical content"])

    same_day = a.start and b.start and a.start.local_date and a.start.local_date == b.start.local_date
    owner_a, owner_b = _owner(a), _owner(b)
    if not same_day or not owner_a or owner_a != owner_b:
        return None
    owner_text = f"same {'relationship owner' if a.source == 'crm' else 'organizer'} ({owner_a})"

    if _has_external_identity(a) and _has_external_identity(b):
        time_text = _time_relation(a, b)
        if time_text is None:
            return None
        if isinstance(a, NormalizedCalendarRecord) and isinstance(b, NormalizedCalendarRecord):
            shared = sorted(_external_emails(a) & _external_emails(b))
            if not shared:
                return None
            return make("candidate", "shared_external_participant",
                        [owner_text, f"shared external attendee(s): {', '.join(shared)}", time_text])
        assert isinstance(a, NormalizedCrmRecord) and isinstance(b, NormalizedCrmRecord)
        if len(name_tokens(a.client_name or "")) < 2 or name_tokens(a.client_name or "") != name_tokens(b.client_name or ""):
            return None
        return make("candidate", "same_named_client",
                    [owner_text, f"same named client ({a.client_name})", time_text])

    if _has_external_identity(a) or _has_external_identity(b):
        return None  # one has a client/external people, the other not: different meetings

    # No external identity on either side: much stricter evidence is required.
    time_text = _time_relation(a, b)
    title = _title_similarity(a, b)
    location, location_text = compare_locations(a.location, b.location, "first", "second")
    if time_text is None or title is None or title < STRONG_SIMILARITY \
            or location is None or location < STRONG_SIMILARITY:
        return None
    return make("candidate", "no_external_identity_same_slot",
                [owner_text, time_text, f"title similarity {title:.2f}", location_text])


def detect_duplicates(crm_records: list[NormalizedCrmRecord],
                      calendar_records: list[NormalizedCalendarRecord]) -> list[DuplicateRelationship]:
    """All duplicate relationships within each source, in a deterministic order."""
    found: list[DuplicateRelationship] = []
    for records in (crm_records, calendar_records):
        ordered = sorted(records, key=lambda r: r.record_key)  # pairs (a, b) always have a < b
        for a, b in combinations(ordered, 2):
            relationship = _evaluate(a, b)
            if relationship:
                found.append(relationship)
    return sorted(found, key=lambda d: (d.source, d.record_keys))
