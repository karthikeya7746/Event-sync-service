"""The five matching signals.

Each function returns a Signal whose value is:
- None: unavailable (missing or unusable evidence on at least one side). Never a disagreement.
- 0.0:  negative evidence (both sides known, and they disagree).
- 0-1:  partial or supporting evidence.
"""

from rapidfuzz import fuzz

from app.matching import policy
from app.matching.models import Signal
from app.models import Attendee, LocationInfo, NormalizedCalendarRecord, NormalizedCrmRecord, TimePoint
from app.normalization.people import name_matches_email


def _signal(name: str, value: float | None, explanation: str) -> Signal:
    return Signal(name=name, weight=policy.WEIGHTS[name], value=value,  # type: ignore[arg-type]
                  explanation=explanation)


def _people(cal: NormalizedCalendarRecord) -> list[Attendee]:
    """Identifiable people on the calendar side: attendees plus the organizer."""
    people = [a for a in cal.attendees if a.identifiable]
    if cal.organizer is not None and cal.organizer.identifiable:
        people.append(cal.organizer)
    return people


def _has_unidentified_entries(cal: NormalizedCalendarRecord) -> bool:
    return any(not a.identifiable for a in cal.attendees)


# ---- participant identity ---------------------------------------------------------

def _company_tokens(company_norm: str | None) -> list[str]:
    if not company_norm:
        return []
    return [t for t in company_norm.split()
            if len(t) >= policy.COMPANY_TOKEN_MIN_LENGTH and t not in policy.GENERIC_COMPANY_WORDS]


def _company_domain_hint(company_norm: str | None, attendee: Attendee) -> str | None:
    """A company word that starts a label of a *company* email domain, e.g.
    'meridian' ~ meridiancap.com. Weak and unverified. Never used for personal
    (gmail.com, ...) or internal domains."""
    if attendee.domain is None or attendee.personal_domain or attendee.is_internal:
        return None
    labels = attendee.domain.split(".")[:-1]  # drop the top-level domain
    for token in _company_tokens(company_norm):
        if any(label.startswith(token) for label in labels):
            return token
    return None


def participant_signal(crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord) -> Signal:
    if crm.client_identity != "named" or not crm.client_name:
        return _signal("participant", None,
                       f"CRM has no named client ({crm.client_identity.replace('_', ' ')}); "
                       "participant identity cannot be compared.")
    if cal.attendee_list_status != "present":
        return _signal("participant", None, f"Calendar attendee list is {cal.attendee_list_status}.")

    external = [p for p in _people(cal) if not p.is_internal]
    for person in external:
        if person.email and name_matches_email(crm.client_name, person.email):
            personal = " (personal email domain: identifies the person, not the company)" \
                if person.personal_domain else ""
            return _signal("participant", policy.PARTICIPANT_FULL_NAME,
                           f"CRM client '{crm.client_name}' matches attendee {person.email} "
                           f"by full name{personal}.")

    for person in external:
        token = _company_domain_hint(crm.client_company_norm, person)
        if token:
            return _signal("participant", policy.PARTICIPANT_COMPANY_DOMAIN,
                           f"No attendee matches client '{crm.client_name}' by name; company word "
                           f"'{token}' starts the email domain {person.domain} (weak, unverified hint).")

    if _has_unidentified_entries(cal):
        return _signal("participant", None,
                       f"No identifiable attendee matches client '{crm.client_name}', but some attendee "
                       "entries could not be identified, so absence cannot be concluded.")
    return _signal("participant", 0.0,
                   f"None of the {len(external)} external attendee(s) matches client "
                   f"'{crm.client_name}', and every attendee entry is identifiable.")


# ---- time proximity -------------------------------------------------------------------

def time_gap_minutes(a: TimePoint | None, b: TimePoint | None) -> float | None:
    """Elapsed minutes between two instants, computed in UTC (correct across DST)."""
    if a is None or b is None or a.instant_utc is None or b.instant_utc is None:
        return None
    return abs((a.instant_utc - b.instant_utc).total_seconds()) / 60


def _why_no_instant(point: TimePoint | None, side: str) -> str | None:
    if point is None:
        return f"{side} has no usable start date/time"
    if point.wall_time is None:
        return f"{side} time is missing"
    if point.dst_status != "ok":
        return f"{side} local time is {point.dst_status} because of daylight saving time"
    return None


def _clock(point: TimePoint) -> str:
    return point.wall_time.strftime("%H:%M") if point.wall_time else "?"


def time_signal(crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord) -> Signal:
    gap = time_gap_minutes(crm.start, cal.start)
    if gap is None:
        reasons = [r for r in (_why_no_instant(crm.start, "CRM"), _why_no_instant(cal.start, "Calendar")) if r]
        return _signal("time", None, "; ".join(reasons) + "; time cannot be compared.")

    value = next((v for limit, v in policy.TIME_BUCKETS if gap <= limit), 0.0)
    assert crm.start and cal.start
    text = (f"Start times {_clock(crm.start)} (CRM) and {_clock(cal.start)} (Calendar) "
            f"in {cal.start.timezone} are {gap:g} minutes apart (measured in UTC).")
    for side, point in (("CRM", crm.start), ("Calendar", cal.start)):
        if point.source_utc_offset:
            text += f" The {side} value was given with UTC offset {point.source_utc_offset} ({point.raw})."
    if gap > 0 and gap % 60 == 0:
        text += " A whole-hour difference can indicate a timezone interpretation problem, or a real change."
    return _signal("time", value, text)


# ---- title similarity -------------------------------------------------------------------

def title_signal(crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord) -> Signal:
    if not crm.title_norm or not cal.title_norm:
        return _signal("title", None, "A title is missing on at least one side.")
    if crm.title_norm == cal.title_norm:
        return _signal("title", 1.0, "Titles are identical after normalization (supporting evidence only).")
    ratio = fuzz.token_set_ratio(crm.title_norm, cal.title_norm) / 100
    shared = sorted(set(crm.title_norm.split()) & set(cal.title_norm.split()))
    if ratio == 1.0:
        detail = "every word of one title appears in the other; the titles are not identical"
    elif shared:
        detail = f"shared words: {', '.join(shared)}"
    else:
        detail = "no shared words; character-level similarity only"
    return _signal("title", round(ratio, 4),
                   f"Title similarity {ratio:.2f} ({detail}): '{crm.title}' vs '{cal.title}'. "
                   "Supporting evidence only.")


# ---- relationship owner presence ----------------------------------------------------------

def owner_signal(crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord) -> Signal:
    if not crm.owner_name:
        return _signal("owner", None, "CRM relationship owner is missing.")
    if cal.organizer and cal.organizer.email and name_matches_email(crm.owner_name, cal.organizer.email):
        return _signal("owner", 1.0, f"Owner '{crm.owner_name}' is the organizer ({cal.organizer.email}).")
    if cal.attendee_list_status != "present":
        return _signal("owner", None,
                       f"Owner '{crm.owner_name}' is not the organizer and the attendee list is "
                       f"{cal.attendee_list_status}, so presence cannot be checked.")
    for person in _people(cal):
        if person.email and name_matches_email(crm.owner_name, person.email):
            return _signal("owner", 1.0, f"Owner '{crm.owner_name}' attends ({person.email}).")
    if _has_unidentified_entries(cal):
        return _signal("owner", None,
                       f"Owner '{crm.owner_name}' not found among identifiable attendees, but some entries "
                       "could not be identified.")
    return _signal("owner", 0.0, f"Owner '{crm.owner_name}' is neither the organizer nor an attendee.")


# ---- location ------------------------------------------------------------------------------

def compare_locations(a: LocationInfo, b: LocationInfo, a_label: str, b_label: str,
                      a_fallback: str | None = None) -> tuple[float | None, str]:
    """Compare two locations. Returns (value, explanation); value None = unavailable.

    Contradictions are checked FIRST, so similar-looking text can never hide them:
    1. both modalities known and different (in person vs virtual) -> 0.0
    2. both virtual platforms known and different (Zoom vs Teams)  -> 0.0
    3. text: exact 1.0 | one contains the other 0.8 | fuzzy >= 80 0.6
    4. same known modality: different in-person places 0.0, otherwise 0.5
    5. anything else (a modality unknown on either side) -> unavailable
    Shared by matching, duplicate detection and reconciliation.
    """
    a_text, b_text = a.text_norm, b.text_norm
    both_known = a.modality != "unknown" and b.modality != "unknown"

    if both_known and a.modality != b.modality:
        return 0.0, (f"Modality differs: {a_label} {a.modality.replace('_', ' ')} "
                     f"('{a.raw or a_fallback}') vs {b_label} {b.modality.replace('_', ' ')} "
                     f"('{b.raw}'), regardless of any similar wording.")
    if a.platform and b.platform and a.platform != b.platform:
        return 0.0, f"Both virtual, but different platforms: {a.platform} vs {b.platform}."

    if a.platform and a.platform == b.platform:  # "Zoom" vs a bare Zoom link: equivalent
        return policy.LOCATION_EXACT, f"Agreement on the same platform ({a.platform}): '{a.raw}' / '{b.raw}'."
    if a_text and b_text:
        if a_text == b_text:
            return policy.LOCATION_EXACT, f"Agreement on the same location ('{a.raw}' / '{b.raw}')."
        if f" {a_text} " in f" {b_text} " or f" {b_text} " in f" {a_text} ":
            return policy.LOCATION_CONTAINED, (f"One location contains the other ('{a.raw}' / '{b.raw}'); "
                                               "compatible but differently specific.")
        ratio = fuzz.token_set_ratio(a_text, b_text)
        if ratio >= policy.LOCATION_SIMILAR_MIN_RATIO:
            return policy.LOCATION_SIMILAR, f"Similar location text ({ratio / 100:.2f}): '{a.raw}' / '{b.raw}'."

    if not both_known:
        return None, "Location/modality unknown on at least one side, and the text does not agree."
    if a_text and b_text and a.modality == "in_person":
        return 0.0, f"Both in person, but different places: '{a.raw}' vs '{b.raw}'."
    return policy.LOCATION_MODALITY_ONLY, (f"Same modality ({a.modality.replace('_', ' ')}); the exact "
                                           "place or platform is known on one side only.")


def location_signal(crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord) -> Signal:
    value, explanation = compare_locations(crm.location, cal.location, "CRM", "Calendar",
                                           a_fallback=crm.meeting_type)
    return _signal("location", value, explanation)


def compute_signals(crm: NormalizedCrmRecord, cal: NormalizedCalendarRecord) -> list[Signal]:
    return [participant_signal(crm, cal), time_signal(crm, cal), title_signal(crm, cal),
            owner_signal(crm, cal), location_signal(crm, cal)]
