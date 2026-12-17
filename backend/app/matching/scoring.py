"""Candidate generation, weighted scoring, and the rules that decide whether a pair
is a meaningful candidate (worth showing) and whether it may match automatically."""

from collections import defaultdict
from datetime import date, timedelta

from app.matching import policy
from app.matching.models import Check, DateRelation, PairScore, RecordType, ScoreBand, Signal
from app.matching.signals import compute_signals, time_gap_minutes
from app.models import NormalizedCalendarRecord, NormalizedCrmRecord


def record_type(crm: NormalizedCrmRecord) -> RecordType:
    """Which identity rule applies, decided by the CRM record."""
    if crm.client_identity == "named":
        return "client"
    if crm.client_identity == "multi_party_placeholder":
        return "multi_party"
    return "no_client_identity"  # CRM "Internal", missing client, or unknown placeholder


def generate_candidates(
    crm_records: list[NormalizedCrmRecord], calendar_records: list[NormalizedCalendarRecord]
) -> list[tuple[NormalizedCrmRecord, NormalizedCalendarRecord, DateRelation]]:
    """Pair records on the same local date, plus adjacent dates (+/- 1 day).
    Adjacent-date pairs are scored but can never be merged automatically."""
    by_date: dict[date, list[NormalizedCalendarRecord]] = defaultdict(list)
    for cal in calendar_records:
        if cal.matchable and cal.start and cal.start.local_date:
            by_date[cal.start.local_date].append(cal)

    pairs: list[tuple[NormalizedCrmRecord, NormalizedCalendarRecord, DateRelation]] = []
    for crm in crm_records:
        if not (crm.matchable and crm.start and crm.start.local_date):
            continue
        day = crm.start.local_date
        for offset, relation in ((0, "same_date"), (-1, "adjacent_date"), (1, "adjacent_date")):
            for cal in by_date.get(day + timedelta(days=offset), []):
                pairs.append((crm, cal, relation))  # type: ignore[arg-type]
    return pairs


def weighted_score(signals: list[Signal]) -> tuple[float, float]:
    """score = sum(weight * value) / sum(weight) over AVAILABLE signals, on 0-100.
    coverage = % of the total weight whose evidence was available.

    Leaving a signal out is NOT neutral: dropping a low-scoring (conflicting) signal
    raises the average, dropping a high-scoring one lowers it. That is why coverage
    and the eligibility checks are separate, mandatory safeguards: a high average
    built on too little evidence can never produce an automatic match.
    Rounded so threshold comparisons are exact."""
    available = [s for s in signals if s.value is not None]
    available_weight = sum(s.weight for s in available)
    coverage = round(100 * available_weight / policy.TOTAL_WEIGHT, 2)
    if available_weight == 0:
        return 0.0, coverage
    score = 100 * sum(s.weight * s.value for s in available) / available_weight  # type: ignore[operator]
    return round(score, 2), coverage


def score_band(score: float) -> ScoreBand:
    if score >= policy.HIGH_SCORE:
        return "high"
    if score >= policy.MEDIUM_SCORE:
        return "medium"
    if score >= policy.POSSIBLE_SCORE:
        return "possible"
    return "below_threshold"


def _value(signals: list[Signal], name: str) -> float | None:
    return next(s.value for s in signals if s.name == name)


def _at_least(value: float | None, minimum: float) -> bool:
    return value is not None and value >= minimum


def _gap_within(gap: float | None, limit: float) -> bool:
    return gap is not None and gap <= limit


def _has_external_attendee(cal: NormalizedCalendarRecord) -> bool:
    return any(a.identifiable and not a.is_internal for a in cal.attendees)


def link_checks(rtype: RecordType, relation: DateRelation, signals: list[Signal], score: float,
                gap: float | None, cal: NormalizedCalendarRecord) -> list[Check]:
    """Minimum identity evidence for a pair to be a *meaningful candidate* at all.
    Prevents noisy possible-match links between unrelated meetings on the same day."""
    participant, title = _value(signals, "participant"), _value(signals, "title")
    owner, location = _value(signals, "owner"), _value(signals, "location")
    strong_place_or_topic = (_at_least(location, policy.STRONG_LOCATION)
                             or _at_least(title, policy.STRONG_TITLE))

    if relation == "adjacent_date":
        return [
            Check(name="adjacent_date_client_record", passed=rtype == "client",
                  detail="Adjacent-date candidates are considered only for CRM records with a named client."),
            Check(name="adjacent_date_full_name_match", passed=participant == 1.0,
                  detail="Requires a full-name participant match."),
            Check(name="adjacent_date_strong_title", passed=_at_least(title, policy.STRONG_TITLE),
                  detail=f"Requires title similarity >= {policy.STRONG_TITLE}."),
        ]

    checks = [Check(name="candidate_minimum_score", passed=score >= policy.POSSIBLE_SCORE,
                    detail=f"Score {score:g} must be >= {policy.POSSIBLE_SCORE:g}.")]
    if rtype == "client":
        checks.append(Check(name="client_identity_evidence", passed=_at_least(participant, 0.5),
                            detail="Client must match an attendee by name, or at least by company domain."))
    elif rtype == "multi_party":
        checks += [
            Check(name="owner_present", passed=owner == 1.0,
                  detail="Relationship owner must be the organizer or an attendee."),
            Check(name="external_attendee_present", passed=_has_external_attendee(cal),
                  detail="Calendar must list at least one identifiable external attendee."),
            Check(name="strong_title_or_location", passed=strong_place_or_topic,
                  detail=f"Title >= {policy.STRONG_TITLE} or location >= {policy.STRONG_LOCATION}."),
        ]
    else:
        checks += [
            Check(name="owner_present", passed=owner == 1.0,
                  detail="Relationship owner must be the organizer or an attendee."),
            Check(name="time_within_link_gap", passed=_gap_within(gap, policy.LINK_GAP_MINUTES_NO_CLIENT),
                  detail=f"Start times must be known and <= {policy.LINK_GAP_MINUTES_NO_CLIENT:g} min apart."),
            Check(name="strong_title_or_location", passed=strong_place_or_topic,
                  detail=f"Title >= {policy.STRONG_TITLE} or location >= {policy.STRONG_LOCATION}."),
        ]
    return checks


def eligibility_checks(rtype: RecordType, relation: DateRelation, signals: list[Signal],
                       score: float, coverage: float, gap: float | None,
                       crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord) -> list[Check]:
    """Everything (beyond being meaningful) required for an AUTOMATIC match."""
    checks = [
        Check(name="same_date", passed=relation == "same_date",
              detail="Only same-date pairs may match automatically."),
        Check(name="minimum_score", passed=score >= policy.MEDIUM_SCORE,
              detail=f"Score {score:g} must be >= {policy.MEDIUM_SCORE:g}."),
        Check(name="minimum_coverage", passed=coverage >= policy.MIN_COVERAGE,
              detail=f"Evidence coverage {coverage:g}% must be >= {policy.MIN_COVERAGE:g}%."),
        Check(name="time_gap_limit", passed=gap is None or gap <= policy.MAX_AUTO_MATCH_GAP_MINUTES,
              detail=f"Start times must be <= {policy.MAX_AUTO_MATCH_GAP_MINUTES:g} min apart (or unknown)."),
    ]
    if rtype == "client":
        checks.append(Check(name="client_full_name_match", passed=_value(signals, "participant") == 1.0,
                            detail="The CRM client must match an attendee by full name."))
    else:
        checks.append(Check(name="strict_time_match", passed=_gap_within(gap, policy.STRICT_GAP_MINUTES),
                            detail=f"Without a single named client, start times must be known and "
                                   f"<= {policy.STRICT_GAP_MINUTES:g} min apart."))
    # Classification compatibility: if the two systems disagree about what KIND of
    # meeting this is, the pair is shown for review instead of being merged.
    if rtype == "client":
        checks.append(Check(name="classification_compatible",
                            passed=cal.classification.value != "multi_client",
                            detail="The CRM names a single client, so the calendar entry must not show "
                                   "several external organizations."))
    elif rtype == "multi_party":
        checks.append(Check(name="classification_compatible",
                            passed=cal.classification.value == "multi_client",
                            detail="The CRM records multiple parties, so the calendar entry must show at "
                                   "least two external organizations (personal email domains do not count)."))
    if rtype == "no_client_identity":
        checks.append(Check(name="no_external_attendees", passed=not _has_external_attendee(cal),
                            detail="A CRM record without a client identity cannot automatically match a "
                                   "calendar entry with identifiable external attendees."))
    # Internal-title gate: only when the CRM record is classified as internal.
    # Client, multi-party and unknown CRM classifications are not gated here.
    if crm.classification.value == "internal":
        title = _value(signals, "title")
        threshold = policy.INTERNAL_AUTO_MATCH_MIN_TITLE
        title_text = "unavailable" if title is None else f"{title:g}"
        checks.append(Check(
            name="internal_minimum_title",
            passed=_at_least(title, threshold),
            detail=(f"CRM-classified internal meetings require title similarity >= {threshold:g} "
                    f"for automatic matching (got {title_text}). This is a heuristic gate: "
                    f"weaker titles stay possible matches for review instead of asserting a merge. "
                    f"It does not apply to client, multi-party, or unknown CRM classifications."),
        ))
    return checks


def score_pair(crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord, relation: DateRelation) -> PairScore:
    signals = compute_signals(crm, cal)
    score, coverage = weighted_score(signals)
    gap = time_gap_minutes(crm.start, cal.start)
    rtype = record_type(crm)
    return PairScore(
        crm_key=crm.record_key, calendar_key=cal.record_key,
        crm_id=crm.source_id, calendar_id=cal.source_id,
        date_relation=relation, record_type=rtype, signals=signals,
        score=score, coverage=coverage,
        time_gap_minutes=None if gap is None else round(gap, 2),
        band=score_band(score),
        link_checks=link_checks(rtype, relation, signals, score, gap, cal),
        eligibility_checks=eligibility_checks(rtype, relation, signals, score, coverage, gap, crm, cal),
    )
