"""Typed results of the matching stage.

Key distinction: a signal with value None is *unavailable* (no comparable evidence);
a signal with value 0.0 is *negative* evidence (both sides known, and they disagree).
"""

from typing import Literal

from pydantic import BaseModel, computed_field

SignalName = Literal["participant", "time", "title", "owner", "location"]
RecordType = Literal["client", "multi_party", "no_client_identity"]
DateRelation = Literal["same_date", "adjacent_date"]
ScoreBand = Literal["high", "medium", "possible", "below_threshold"]
Confidence = Literal["high", "medium"]


class Signal(BaseModel):
    name: SignalName
    weight: int
    value: float | None  # 0..1, or None when unavailable
    explanation: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def available(self) -> bool:
        return self.value is not None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def evidence(self) -> Literal["supporting", "partial", "negative", "unavailable"]:
        if self.value is None:
            return "unavailable"
        if self.value == 0:
            return "negative"
        return "supporting" if self.value >= 0.8 else "partial"


class Check(BaseModel):
    """One named rule and whether this pair passed it."""

    name: str
    passed: bool
    detail: str


class PairScore(BaseModel):
    """Everything computed for one CRM <-> Calendar candidate pair."""

    crm_key: str
    calendar_key: str
    crm_id: str | None
    calendar_id: str | None
    date_relation: DateRelation
    record_type: RecordType  # from the CRM record
    signals: list[Signal]
    score: float  # 0-100, heuristic (not a probability)
    coverage: float  # % of total weight whose evidence was available
    time_gap_minutes: float | None
    band: ScoreBand
    link_checks: list[Check]  # identity needed even to be a meaningful candidate
    eligibility_checks: list[Check]  # everything needed for an automatic match

    @computed_field  # type: ignore[prop-decorator]
    @property
    def meaningful(self) -> bool:
        """Worth showing to a human: identity rule met and score high enough
        (same date), or the exceptional-evidence rule met (adjacent date)."""
        return all(c.passed for c in self.link_checks)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def eligible(self) -> bool:
        return self.meaningful and all(c.passed for c in self.eligibility_checks)

    def signal(self, name: SignalName) -> Signal:
        return next(s for s in self.signals if s.name == name)


class Competitor(BaseModel):
    """Another meaningful candidate of the same record."""

    record_key: str
    source_id: str | None
    score: float
    eligible: bool
    margin: float  # accepted/best score minus this score


class AcceptedMatch(BaseModel):
    pair: PairScore
    confidence: Confidence
    crm_competitors: list[Competitor]  # other calendar candidates of the CRM record
    calendar_competitors: list[Competitor]  # other CRM candidates of the calendar record
    explanation: list[str]


class PossibleMatch(BaseModel):
    """A meaningful pair that was NOT merged; needs human review."""

    pair: PairScore
    reasons: list[str]  # why it was not merged automatically
    explanation: list[str]


class UnmatchedRecord(BaseModel):
    source: Literal["crm", "calendar"]
    record_key: str
    source_id: str | None
    possible_match_count: int
    reason: str


class ExcludedRecord(BaseModel):
    """A record that could not take part in matching at all."""

    source: Literal["crm", "calendar"]
    record_key: str
    source_id: str | None
    reason: str


class MatchingSummary(BaseModel):
    """Counts of source records and of candidate pairs. `possible_matches` counts
    RELATIONSHIPS (CRM-Calendar pairs), not additional records: the records involved
    are already counted in unmatched_crm / unmatched_calendar."""

    crm_considered: int
    calendar_considered: int
    excluded: int
    scored_pairs: int
    meaningful_pairs: int
    accepted: int
    accepted_high: int
    accepted_medium: int
    possible_matches: int
    unmatched_crm: int
    unmatched_calendar: int


class MatchingResult(BaseModel):
    accepted: list[AcceptedMatch]
    possible: list[PossibleMatch]
    unmatched: list[UnmatchedRecord]
    excluded: list[ExcludedRecord]
    scored_pairs: list[PairScore]  # every generated pair, for transparency
    summary: MatchingSummary
