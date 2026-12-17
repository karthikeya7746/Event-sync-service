"""Small builders for matching tests (synthetic records only)."""

from typing import Any

from app.matching.assignment import match_records
from app.matching.models import MatchingResult, PairScore
from app.matching.scoring import score_pair
from app.models import NormalizedCalendarRecord, NormalizedCrmRecord
from app.normalization.calendar import normalize_calendar_record
from app.normalization.crm import normalize_crm_record
from tests.factories import calendar_row, crm_row, raw_calendar, raw_crm, settings

SETTINGS = settings()


def crm(**overrides: Any) -> NormalizedCrmRecord:
    return normalize_crm_record(raw_crm(crm_row(**overrides)), SETTINGS)


def cal(**overrides: Any) -> NormalizedCalendarRecord:
    return normalize_calendar_record(raw_calendar(calendar_row(**overrides)), SETTINGS)


def same_day(c: NormalizedCrmRecord, k: NormalizedCalendarRecord) -> PairScore:
    return score_pair(c, k, "same_date")


def values(pair: PairScore) -> dict[str, float | None]:
    return {s.name: s.value for s in pair.signals}


def accepted_ids(result: MatchingResult) -> set[tuple[str | None, str | None]]:
    return {(a.pair.crm_id, a.pair.calendar_id) for a in result.accepted}


def possible_ids(result: MatchingResult) -> set[tuple[str | None, str | None]]:
    return {(p.pair.crm_id, p.pair.calendar_id) for p in result.possible}


def run(crms: list[NormalizedCrmRecord], cals: list[NormalizedCalendarRecord]) -> MatchingResult:
    return match_records(crms, cals)
