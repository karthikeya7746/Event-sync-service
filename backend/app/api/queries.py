"""Filtering, sorting and pagination for the meeting list. Pure functions: easy to test.

Semantics:
- All given filters are combined with AND; omitted filters are ignored.
- `q` is a case-insensitive substring search.
- A meeting without a value (no date, no owner, ...) never satisfies a filter on that
  value; it is not treated as matching "anything".
- Sorting always ends with the meeting id, so the order (and therefore pagination) is
  stable. Date-only meetings are never given an invented time: within a date they come
  after the timed meetings, and meetings with no date come last, in either direction.
"""

import math
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Literal

from app.api.schemas import MeetingListItem, PageInfo

SortOrder = Literal["start", "-start", "title"]
StatusFilter = Literal["scheduled", "confirmed", "tentative", "cancelled", "completed", "unknown", "disputed"]
ConfidenceFilter = Literal["high", "medium", "none"]


@dataclass(frozen=True)
class MeetingQuery:
    q: str | None = None
    composition: str | None = None
    status: str | None = None
    classification: str | None = None
    owner: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    confidence: str | None = None
    has_conflicts: bool | None = None
    has_possible_match: bool | None = None
    has_duplicate: bool | None = None
    has_issues: bool | None = None

    def applied(self) -> dict[str, Any]:
        return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in asdict(self).items() if v is not None}


def _status_matches(item: MeetingListItem, wanted: str) -> bool:
    if wanted == "disputed":
        return item.status_disputed
    if wanted == "unknown":  # no status at all, and NOT a dispute
        return item.status is None and not item.status_disputed
    return item.status == wanted


def _flag(value: bool, wanted: bool | None) -> bool:
    return wanted is None or value == wanted


def matches(item: MeetingListItem, search_text: str, query: MeetingQuery) -> bool:
    if query.q and query.q.strip().casefold() not in search_text:
        return False
    if query.composition and item.composition != query.composition:
        return False
    if query.status and not _status_matches(item, query.status):
        return False
    if query.classification and item.classification != query.classification:
        return False
    if query.owner and (item.relationship_owner or "").strip().casefold() != query.owner.strip().casefold():
        return False
    if query.date_from and (item.date is None or item.date < query.date_from):
        return False
    if query.date_to and (item.date is None or item.date > query.date_to):
        return False
    if query.confidence and (item.match_confidence or "none") != query.confidence:
        return False
    return (_flag(item.conflict_count > 0, query.has_conflicts)
            and _flag(item.has_possible_match, query.has_possible_match)
            and _flag(item.has_possible_duplicate, query.has_duplicate)
            and _flag(item.warning_count + item.error_count > 0, query.has_issues))


def _minutes(hhmm: str | None) -> int:
    if not hhmm:
        return 0
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def sort_items(items: list[MeetingListItem], order: SortOrder) -> list[MeetingListItem]:
    if order == "title":
        return sorted(items, key=lambda i: (i.title is None, (i.title or "").casefold(), i.id))
    direction = -1 if order == "-start" else 1
    return sorted(items, key=lambda i: (
        i.date is None,                                   # no date: always last
        direction * (i.date.toordinal() if i.date else 0),
        i.start_time is None,                             # date-only: after timed, same date
        direction * _minutes(i.start_time),
        i.id,                                             # stable tie-break
    ))


def paginate(items: list[MeetingListItem], page: int, page_size: int) -> tuple[list[MeetingListItem], PageInfo]:
    """A page past the end returns an empty list (not an error)."""
    start = (page - 1) * page_size
    info = PageInfo(page=page, page_size=page_size, total_items=len(items),
                    total_pages=math.ceil(len(items) / page_size))
    return items[start:start + page_size], info
