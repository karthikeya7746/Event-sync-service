"""One-to-one assignment: single pass, mutual best, minimum margin, no promotion.

A pair (CRM C, Calendar K) is accepted automatically only if ALL hold:
1. the pair is eligible (see scoring.eligibility_checks);
2. K is C's best meaningful candidate AND C is K's best meaningful candidate;
3. on BOTH sides, the pair beats the runner-up meaningful candidate by >= MIN_MARGIN.

Competitors are computed once, from the full candidate set, and include every
meaningful candidate (eligible or not). Nothing is re-run after a pair is accepted,
so an originally ambiguous record is never "promoted" because its rival matched
elsewhere. Exact ties fail rule 3; record IDs never break ties.

Rule 3 makes the result one-to-one: an accepted pair is strictly the best for both
of its records, so no other pair involving either record can also be accepted.
"""

from collections import defaultdict

from app.matching import policy
from app.matching.models import (
    AcceptedMatch,
    Competitor,
    ExcludedRecord,
    MatchingResult,
    MatchingSummary,
    PairScore,
    PossibleMatch,
    UnmatchedRecord,
)
from app.matching.scoring import generate_candidates, score_pair
from app.models import NormalizedCalendarRecord, NormalizedCrmRecord


def _competitors(pair: PairScore, others: list[PairScore], side: str) -> list[Competitor]:
    """Other meaningful candidates of one record (side = which record they compete for)."""
    result = []
    for other in others:
        if other is pair:
            continue
        key, sid = ((other.calendar_key, other.calendar_id) if side == "crm"
                    else (other.crm_key, other.crm_id))
        result.append(Competitor(record_key=key, source_id=sid, score=other.score,
                                 eligible=other.eligible, margin=round(pair.score - other.score, 2)))
    return sorted(result, key=lambda c: (-c.score, c.record_key))


def _margin_reasons(pair: PairScore, competitors: list[Competitor], record_label: str) -> list[str]:
    if not competitors:
        return []
    closest = competitors[0]
    if closest.margin < 0:
        return [f"{closest.source_id or closest.record_key} scores higher for {record_label} "
                f"({closest.score:g} vs {pair.score:g})"]
    if closest.margin < policy.MIN_MARGIN:
        return [f"too close to {closest.source_id or closest.record_key} for {record_label}: "
                f"margin {closest.margin:g} < {policy.MIN_MARGIN:g}"
                + (" (exact tie)" if closest.margin == 0 else "")]
    return []


def _signal_lines(pair: PairScore) -> list[str]:
    lines = []
    for s in pair.signals:
        value = "unavailable" if s.value is None else f"{s.value:.2f}"
        lines.append(f"{s.name} (weight {s.weight}): {value} [{s.evidence}] - {s.explanation}")
    return lines


def _ids(pair: PairScore) -> str:
    return f"{pair.crm_id or pair.crm_key} <-> {pair.calendar_id or pair.calendar_key}"


def _accepted_explanation(pair: PairScore, crm_comp: list[Competitor],
                          cal_comp: list[Competitor], confidence: str) -> list[str]:
    def competition(comps: list[Competitor], label: str) -> str:
        if not comps:
            return f"No other meaningful candidate for {label}."
        c = comps[0]
        return (f"Closest competitor for {label}: {c.source_id or c.record_key} scored {c.score:g} "
                f"(margin {c.margin:g} >= {policy.MIN_MARGIN:g}).")

    return [
        f"Accepted {_ids(pair)} ({pair.date_relation.replace('_', ' ')}, rule: {pair.record_type}).",
        *_signal_lines(pair),
        f"Score {pair.score:g}/100 (heuristic, not a probability); evidence coverage {pair.coverage:g}%; "
        f"confidence {confidence}.",
        "Eligibility: " + "; ".join(f"{c.name} passed" for c in [*pair.link_checks, *pair.eligibility_checks]) + ".",
        competition(crm_comp, "the CRM record"),
        competition(cal_comp, "the Calendar record"),
    ]


def _possible_explanation(pair: PairScore, reasons: list[str]) -> list[str]:
    return [
        f"Possible match {_ids(pair)} ({pair.date_relation.replace('_', ' ')}, rule: {pair.record_type}); "
        "not merged.",
        *_signal_lines(pair),
        f"Score {pair.score:g}/100 (heuristic, not a probability); evidence coverage {pair.coverage:g}%.",
        "Checks: " + "; ".join(f"{c.name} {'passed' if c.passed else 'FAILED'}"
                               for c in [*pair.link_checks, *pair.eligibility_checks]) + ".",
        "Not merged because: " + "; ".join(reasons) + ".",
    ]


def match_records(crm_records: list[NormalizedCrmRecord],
                  calendar_records: list[NormalizedCalendarRecord]) -> MatchingResult:
    excluded = [
        ExcludedRecord(source=r.source, record_key=r.record_key, source_id=r.source_id,
                       reason="No usable meeting date, so it cannot be matched automatically; "
                              "it is kept as a single-source record.")
        for r in [*crm_records, *calendar_records] if not r.matchable
    ]

    pairs = [score_pair(crm, cal, relation)
             for crm, cal, relation in generate_candidates(crm_records, calendar_records)]
    pairs.sort(key=lambda p: (p.crm_key, p.calendar_key))  # presentation order only
    meaningful = [p for p in pairs if p.meaningful]

    by_crm: dict[str, list[PairScore]] = defaultdict(list)
    by_cal: dict[str, list[PairScore]] = defaultdict(list)
    for p in meaningful:
        by_crm[p.crm_key].append(p)
        by_cal[p.calendar_key].append(p)

    accepted: list[AcceptedMatch] = []
    possible: list[PossibleMatch] = []
    for pair in meaningful:
        crm_comp = _competitors(pair, by_crm[pair.crm_key], "crm")
        cal_comp = _competitors(pair, by_cal[pair.calendar_key], "calendar")
        reasons = [f"{c.name} failed ({c.detail})" for c in pair.eligibility_checks if not c.passed]
        if pair.date_relation == "adjacent_date":
            reasons = ["adjacent-date candidates are never merged automatically"]
        reasons += _margin_reasons(pair, crm_comp, "the CRM record")
        reasons += _margin_reasons(pair, cal_comp, "the Calendar record")

        if not reasons:
            confidence = "high" if pair.score >= policy.HIGH_SCORE else "medium"
            accepted.append(AcceptedMatch(
                pair=pair, confidence=confidence, crm_competitors=crm_comp, calendar_competitors=cal_comp,
                explanation=_accepted_explanation(pair, crm_comp, cal_comp, confidence)))
        else:
            possible.append(PossibleMatch(pair=pair, reasons=reasons,
                                          explanation=_possible_explanation(pair, reasons)))

    matched = {p.pair.crm_key for p in accepted} | {p.pair.calendar_key for p in accepted}
    excluded_keys = {e.record_key for e in excluded}
    unmatched = [
        _unmatched(r, pairs, possible)
        for r in [*crm_records, *calendar_records]
        if r.record_key not in matched and r.record_key not in excluded_keys
    ]
    # Sorted by key so the output never depends on the order of the input lists.
    unmatched.sort(key=lambda u: (u.source, u.record_key))
    excluded.sort(key=lambda e: (e.source, e.record_key))

    return MatchingResult(
        accepted=accepted, possible=possible, unmatched=unmatched, excluded=excluded, scored_pairs=pairs,
        summary=MatchingSummary(
            crm_considered=sum(1 for r in crm_records if r.matchable),
            calendar_considered=sum(1 for r in calendar_records if r.matchable),
            excluded=len(excluded),
            scored_pairs=len(pairs),
            meaningful_pairs=len(meaningful),
            accepted=len(accepted),
            accepted_high=sum(1 for a in accepted if a.confidence == "high"),
            accepted_medium=sum(1 for a in accepted if a.confidence == "medium"),
            possible_matches=len(possible),
            unmatched_crm=sum(1 for u in unmatched if u.source == "crm"),
            unmatched_calendar=sum(1 for u in unmatched if u.source == "calendar"),
        ),
    )


def _unmatched(record: NormalizedCrmRecord | NormalizedCalendarRecord, pairs: list[PairScore],
               possible: list[PossibleMatch]) -> UnmatchedRecord:
    key = record.record_key
    links = [p for p in possible if key in (p.pair.crm_key, p.pair.calendar_key)]
    has_same_date_pairs = any(key in (p.crm_key, p.calendar_key) and p.date_relation == "same_date"
                              for p in pairs)
    if links:
        reason = f"{len(links)} possible match(es) need review; none could be accepted automatically."
    elif has_same_date_pairs:
        reason = ("Records exist on the same date in the other source, but none provides the "
                  "required identity evidence.")
    else:
        reason = "No record in the other source on the same date."
    return UnmatchedRecord(source=record.source, record_key=key, source_id=record.source_id,
                           possible_match_count=len(links), reason=reason)
