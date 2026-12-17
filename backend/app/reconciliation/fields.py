"""Field-by-field reconciliation of one CRM record and/or one Calendar record.

Source preference is a DISPLAY policy, not a claim that the preferred source is
correct. Every source value is always kept.
"""

from datetime import datetime
from typing import Any

from rapidfuzz import fuzz

from app.matching.signals import compare_locations
from app.models import Classification, NormalizedCalendarRecord, NormalizedCrmRecord, SourceName, TimePoint
from app.normalization.values import placeholder_kind
from app.reconciliation.models import Agreement, ReconciledField, SourceValue

Crm = NormalizedCrmRecord | None
Cal = NormalizedCalendarRecord | None

# Preferred source per field. CRM = business context; Calendar = scheduling/logistics.
PREFERRED: dict[str, SourceName] = {
    "title": "calendar",  # CRM subject is always shown alongside in provenance
    "start": "calendar",
    "end": "calendar",
    "location": "calendar",
    "status": "crm",
    "client_name": "crm",
    "client_company": "crm",
    "relationship_owner": "crm",
    "organizer": "calendar",
    "attendees": "calendar",
    "crm_notes": "crm",
    "calendar_description": "calendar",
    "is_recurring": "calendar",
}
LABEL = {"crm": "CRM", "calendar": "Calendar"}
POLICY_NOTE = "Source preference is a display policy, not proof of correctness."
TIME_MINOR_DISCREPANCY_MINUTES = 15.0
TITLE_COMPATIBLE_RATIO = 80.0


def _other(source: SourceName) -> SourceName:
    return "calendar" if source == "crm" else "crm"


def _select(field: str, display: dict[str, Any]) -> tuple[Any, SourceName | None, str]:
    """Preferred source if it has a usable value, otherwise fall back to the other one."""
    preferred = PREFERRED[field]
    if display.get(preferred) is not None:
        return display[preferred], preferred, f"{LABEL[preferred]} value shown (preferred source for {field})."
    other = _other(preferred)
    if display.get(other) is not None:
        reason = ("has no value" if preferred in display
                  else "record is not part of this meeting")
        return display[other], other, f"{LABEL[preferred]} {reason}; {LABEL[other]} value used."
    return None, None, "No source provides a value."


def _field(field: str, display: dict[str, Any], values: dict[str, SourceValue], agreement: Agreement,
           comparison: str, details: dict[str, str] | None = None, override_value: bool = False,
           value: Any = None) -> ReconciledField:
    selected, source, selection = _select(field, display)
    single_source = len(values) <= 1
    if single_source and source:
        selection = f"Value from {LABEL[source]}, the only source in this meeting for this field."
    if override_value:  # e.g. a disputed status: deliberately no single value
        selected, source = value, None
        selection = "No single value is shown."
    comparison = "" if comparison == "Only one source." else comparison
    note = " ".join(part for part in (selection, comparison, POLICY_NOTE if source and not single_source else "")
                    if part)
    return ReconciledField(value=selected, value_source=source, preferred_source=PREFERRED.get(field),
                           agreement=agreement, needs_review=agreement == "conflict",
                           values=values, details=details or {}, note=note)


def _single_source_field(field: str, crm: Crm, cal: Cal, crm_value: Any, cal_value: Any,
                         crm_sv: SourceValue | None, cal_sv: SourceValue | None, why: str) -> ReconciledField:
    """A field that exists in only one schema, or describes a different role, so it is not compared."""
    display: dict[str, Any] = {}
    values: dict[str, SourceValue] = {}
    if crm is not None and crm_sv is not None:
        display["crm"], values["crm"] = crm_value, crm_sv
    if cal is not None and cal_sv is not None:
        display["calendar"], values["calendar"] = cal_value, cal_sv
    return _field(field, display, values, "not_compared", why)


# ---- title -------------------------------------------------------------------------------------

def title_field(crm: Crm, cal: Cal) -> ReconciledField:
    display, values = {}, {}
    if crm:
        display["crm"], values["crm"] = crm.title, SourceValue(raw=crm.raw.get("subject"), normalized=crm.title_norm)
    if cal:
        display["calendar"], values["calendar"] = cal.title, SourceValue(raw=cal.raw.get("title"), normalized=cal.title_norm)
    if not (crm and cal):
        return _field("title", display, values, "not_compared", "Only one source.")
    if not crm.title_norm or not cal.title_norm:
        return _field("title", display, values, "missing", "A title is missing in one source.")
    if crm.title_norm == cal.title_norm:
        return _field("title", display, values, "exact_match", "Titles are identical after normalization.")
    ratio = fuzz.token_set_ratio(crm.title_norm, cal.title_norm)
    agreement: Agreement = "compatible" if ratio >= TITLE_COMPATIBLE_RATIO else "minor_discrepancy"
    how = ("Every word of one title appears in the other, but they are not identical"
           if ratio == 100 else f"Titles are worded differently (similarity {ratio / 100:.2f})")
    return _field("title", display, values, agreement,
                  f"{how}. Different wording does not mean different meetings; titles are never "
                  "treated as a conflict.")


# ---- start / end ----------------------------------------------------------------------------------

def _time_display(point: TimePoint | None) -> dict[str, Any] | None:
    if point is None:
        return None
    return {"date": point.local_date.isoformat() if point.local_date else None,
            "time": point.wall_time.strftime("%H:%M") if point.wall_time else None,
            "timezone": point.timezone, "time_known": point.wall_time is not None,
            "dst_status": point.dst_status,
            # True when the configured default timezone was applied because the source
            # value had no offset. False when the source supplied an explicit offset/Z.
            "timezone_assumed": point.timezone_assumed}


def _time_normalized(point: TimePoint | None) -> dict[str, Any] | None:
    if point is None:
        return None
    return {"local_date": point.local_date, "wall_time": point.wall_time,
            "instant_utc": point.instant_utc, "timezone_assumed": point.timezone_assumed,
            "source_utc_offset": point.source_utc_offset, "dst_status": point.dst_status}


def _gap_minutes(a: TimePoint, b: TimePoint) -> tuple[float | None, str]:
    if a.instant_utc and b.instant_utc:
        return abs((a.instant_utc - b.instant_utc).total_seconds()) / 60, "measured on UTC instants"
    if a.local_date and b.local_date and a.wall_time and b.wall_time:
        naive_a = datetime.combine(a.local_date, a.wall_time)
        naive_b = datetime.combine(b.local_date, b.wall_time)
        return abs((naive_a - naive_b).total_seconds()) / 60, "compared on wall-clock time (exact instant uncertain)"
    return None, ""


def start_field(crm: Crm, cal: Cal) -> ReconciledField:
    crm_point = crm.start if crm else None
    cal_point = cal.start if cal else None
    display, values = {}, {}
    if crm:
        display["crm"] = _time_display(crm_point)
        values["crm"] = SourceValue(raw={"meeting_date": crm.raw.get("meeting_date"),
                                         "meeting_time": crm.raw.get("meeting_time")},
                                    normalized=_time_normalized(crm_point))
    if cal:
        display["calendar"] = _time_display(cal_point)
        values["calendar"] = SourceValue(raw=cal.raw.get("start_time"), normalized=_time_normalized(cal_point))

    # Prefer a value that includes a time: Calendar if it has one, else CRM if it has one.
    if cal_point and cal_point.wall_time is None and crm_point and crm_point.wall_time is not None:
        display = {"crm": display["crm"], "calendar": None}

    if not (crm and cal):
        return _field("start", display, values, "not_compared", "Only one source.")
    if crm_point is None or cal_point is None:
        return _field("start", display, values, "missing", "A usable date is missing in one source.")
    if crm_point.local_date != cal_point.local_date:
        return _field("start", display, values, "conflict",
                      f"Dates differ: {crm_point.local_date} (CRM) vs {cal_point.local_date} (Calendar).")

    gap, how = _gap_minutes(crm_point, cal_point)
    if gap is None:
        known = "Calendar" if cal_point.wall_time else "CRM" if crm_point.wall_time else None
        detail = f"the time is known only from {known}" if known else "neither source gives a time"
        return _field("start", display, values, "missing", f"Dates agree; {detail}.")
    clock = (f"{crm_point.wall_time:%H:%M} (CRM) vs {cal_point.wall_time:%H:%M} (Calendar)"
             if crm_point.wall_time and cal_point.wall_time else "")
    if gap == 0:
        return _field("start", display, values, "exact_match", f"Same start time ({how}).")
    agreement: Agreement = "minor_discrepancy" if gap <= TIME_MINOR_DISCREPANCY_MINUTES else "conflict"
    text = f"Start times differ by {gap:g} minutes: {clock} ({how})."
    if gap % 60 == 0:
        text += " A whole-hour difference can indicate a timezone interpretation problem, or a real change."
    for side, point in (("CRM", crm_point), ("Calendar", cal_point)):
        if point.source_utc_offset:
            text += f" The {side} value was given with UTC offset {point.source_utc_offset} ({point.raw})."
        elif point.timezone_assumed:
            text += (f" The {side} timestamp had no timezone; it was interpreted as "
                     f"{point.timezone} (configured default, not supplied by the source).")
    return _field("start", display, values, agreement, text, details={"gap_minutes": f"{gap:g}"})


def end_field(crm: Crm, cal: Cal, start_source: SourceName | None) -> ReconciledField:
    point = cal.end if cal else None
    sv = SourceValue(raw=cal.raw.get("end_time"), normalized=_time_normalized(point)) if cal else None
    if point is not None and start_source == "crm":
        # Never pair a CRM start with a Calendar end: that interval appears in neither source.
        return _single_source_field(
            "end", crm, cal, None, None, None, sv,
            "The Calendar end time is kept in provenance but not displayed: the displayed start "
            "comes from CRM, and combining a CRM start with a Calendar end would create an interval "
            "that neither source states.")
    return _single_source_field("end", crm, cal, None, _time_display(point), None, sv,
                                "Only Calendar records have an end time; no CRM duration is invented.")


# ---- location -----------------------------------------------------------------------------------------

def _location_sv(record: Crm | Cal) -> SourceValue:
    loc = record.location  # type: ignore[union-attr]
    return SourceValue(raw=record.raw.get("location"),  # type: ignore[union-attr]
                       normalized={"text_norm": loc.text_norm, "url": loc.url, "platform": loc.platform,
                                   "modality": loc.modality, "modality_basis": loc.modality_basis})


def location_field(crm: Crm, cal: Cal) -> ReconciledField:
    display, values = {}, {}
    if crm:
        display["crm"], values["crm"] = crm.location.raw, _location_sv(crm)
    if cal:
        display["calendar"], values["calendar"] = cal.location.raw, _location_sv(cal)
    if not (crm and cal):
        return _field("location", display, values, "not_compared", "Only one source.")

    a, b = crm.location, cal.location
    details = {
        "modality": ("unknown" if "unknown" in (a.modality, b.modality)
                     else "agree" if a.modality == b.modality else "differ"),
        "platform": ("n/a" if not (a.platform or b.platform)
                     else "known on one side only" if not (a.platform and b.platform)
                     else "agree" if a.platform == b.platform else "differ"),
    }
    value, explanation = compare_locations(a, b, "CRM", "Calendar", a_fallback=crm.meeting_type)
    agreement: Agreement
    if value is None:
        agreement = "missing"
    elif value == 0.0:
        agreement = "conflict"
    elif value == 1.0 and (a.raw or "").strip().casefold() == (b.raw or "").strip().casefold():
        agreement = "exact_match"
    elif value >= 0.8 or value == 0.5:
        agreement = "compatible"  # equivalent (Zoom vs Zoom link), more specific, or modality-only
    else:
        agreement = "minor_discrepancy"
    return _field("location", display, values, agreement, explanation, details=details)


# ---- status -------------------------------------------------------------------------------------------

_COMPATIBLE_STATUSES = [{"scheduled", "confirmed"}, {"completed", "confirmed"}, {"completed", "scheduled"}]


def _status_agreement(crm_status: str, cal_status: str) -> tuple[Agreement, str]:
    if "unknown" in (crm_status, cal_status):
        return "missing", "One status is missing or unrecognized: insufficient evidence, not a contradiction."
    if crm_status == cal_status:
        return "exact_match", "Both sources report the same status."
    if "cancelled" in (crm_status, cal_status):
        return "conflict", ""
    pair = {crm_status, cal_status}
    if pair in _COMPATIBLE_STATUSES:
        return "compatible", (f"'{crm_status}' and '{cal_status}' are compatible lifecycle states "
                              "(the calendar does not track completion).")
    return "minor_discrepancy", f"'{crm_status}' vs '{cal_status}': a difference in certainty, not a contradiction."


def status_field(crm: Crm, cal: Cal) -> ReconciledField:
    display, values = {}, {}
    if crm:
        display["crm"] = None if crm.status == "unknown" else crm.status
        values["crm"] = SourceValue(raw=crm.raw.get("status"), normalized=crm.status)
    if cal:
        display["calendar"] = None if cal.status == "unknown" else cal.status
        values["calendar"] = SourceValue(raw=cal.raw.get("status"), normalized=cal.status)
    if not (crm and cal):
        return _field("status", display, values, "not_compared", "Only one source.")

    agreement, text = _status_agreement(crm.status, cal.status)
    if agreement == "conflict":
        reason = (f"CRM says '{crm.status_raw}', Calendar says '{cal.status_raw}'. Neither source has an "
                  "update timestamp (created_at is a creation time), so the current status cannot be "
                  "established.")
        disputed = _field("status", display, values, "conflict",
                          f"Status disputed: {reason} Neither is shown as definitive.",
                          override_value=True, value=None)
        return disputed.model_copy(update={"disputed": True, "dispute_reason": reason})
    return _field("status", display, values, agreement, text)


# ---- classification ------------------------------------------------------------------------------------

_BASIS_STRENGTH = {"explicit": 3, "derived": 2, "heuristic": 1, "insufficient": 0, "conflicting": 0}


def classification(crm: Crm, cal: Cal) -> tuple[Classification, ReconciledField]:
    """Compare source classifications without treating shared ignorance as agreement.

    Distinguishes: known agreement, known disagreement, one unknown, both unknown,
    and internally conflicting evidence on a source (basis == "conflicting").
    Source-level contradictions keep basis "conflicting" and are not erased when the
    other source is merely unknown.
    """
    values = {}
    if crm:
        values["crm"] = SourceValue(raw={"meeting_type": crm.raw.get("meeting_type"),
                                         "client_name": crm.raw.get("client_name")},
                                    normalized=crm.classification.model_dump())
    if cal:
        values["calendar"] = SourceValue(raw=cal.raw.get("attendees"), normalized=cal.classification.model_dump())

    def field(result: Classification, agreement: Agreement, note: str,
              crm_side: Classification | None = None,
              cal_side: Classification | None = None) -> ReconciledField:
        details = {"basis": result.basis}
        if crm_side is not None:
            details["crm_basis"] = crm_side.basis
            details["crm_value"] = crm_side.value
        if cal_side is not None:
            details["calendar_basis"] = cal_side.basis
            details["calendar_value"] = cal_side.value
        return ReconciledField(value=result.value, value_source=None, preferred_source=None, agreement=agreement,
                               needs_review=agreement == "conflict", values=values,
                               details=details, note=note)

    if not (crm and cal):
        single = (crm or cal).classification  # type: ignore[union-attr]
        return single, field(single, "not_compared", "Only one source.")

    a, b = crm.classification, cal.classification
    evidence = [f"CRM: {e}" for e in a.evidence] + [f"Calendar: {e}" for e in b.evidence]
    a_internal = a.basis == "conflicting"
    b_internal = b.basis == "conflicting"

    # Both classifications unknown (insufficient and/or internally conflicting).
    if a.value == "unknown" and b.value == "unknown":
        if a_internal or b_internal:
            result = Classification(value="unknown", basis="conflicting", evidence=evidence)
            sides = [name for name, flag in (("CRM", a_internal), ("Calendar", b_internal)) if flag]
            note = (f"{' and '.join(sides)} classification evidence is internally conflicting "
                    "(source-level inconsistency). Neither source supplies a usable known "
                    "classification; shown as unknown. This is not agreement that the sources "
                    "identify the same kind of meeting.")
            # "missing": insufficient cross-source comparison, not a known-vs-known dispute.
            return result, field(result, "missing", note, a, b)
        result = Classification(value="unknown", basis="insufficient", evidence=evidence)
        return result, field(result, "missing",
                             "Neither source provides enough evidence to classify this meeting; "
                             "shown as unknown. Shared lack of evidence is not agreement.", a, b)

    # One side unknown: do not let ignorance erase internally conflicting evidence.
    if a.value == "unknown" or b.value == "unknown":
        unknown, known = (a, b) if a.value == "unknown" else (b, a)
        unknown_label = "CRM" if a.value == "unknown" else "Calendar"
        known_label = "Calendar" if unknown_label == "CRM" else "CRM"
        if unknown.basis == "conflicting":
            result = Classification(value="unknown", basis="conflicting", evidence=evidence)
            note = (f"{unknown_label} classification evidence is internally conflicting "
                    f"(source-level inconsistency). {known_label} indicates '{known.value}'. "
                    "Shown as unknown so the contradictory evidence is not discarded. "
                    "Confirm the meeting kind before relying on either source alone.")
            # Cross-source review flag: known claim vs unresolved internal contradiction.
            return result, field(result, "conflict", note, a, b)
        result = Classification(value=known.value, basis=known.basis, evidence=evidence)
        return result, field(result, "missing",
                             f"{unknown_label} gives insufficient classification evidence; "
                             f"{known_label}'s classification ('{known.value}') is used.", a, b)

    # Both known.
    if a.value == b.value:
        basis = max((a.basis, b.basis), key=lambda x: _BASIS_STRENGTH[x])
        result = Classification(value=a.value, basis=basis, evidence=evidence)
        return result, field(result, "exact_match",
                             "Both sources indicate the same kind of meeting.", a, b)
    result = Classification(value="unknown", basis="conflicting", evidence=evidence)
    return result, field(result, "conflict",
                         f"CRM indicates '{a.value}' but Calendar indicates '{b.value}'; "
                         "shown as unknown.", a, b)


# ---- single-schema and role fields --------------------------------------------------------------------

def _identity_display(text: str | None) -> str | None:
    """Unknown-identity placeholders ("TBD", "Unknown") are never shown as names.
    A multi-party marker ("Multiple") is shown as given; the note explains it."""
    return None if text is not None and placeholder_kind(text) == "unknown" else text


def _placeholder_note(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    kind = placeholder_kind(text)
    if kind == "unknown":
        return f"The CRM value '{text}' is a placeholder for an unknown identity, so no value is shown. "
    if kind == "multi_party":
        return f"The CRM value '{text}' stands for several unnamed parties, not a single identity. "
    return ""


def other_fields(crm: Crm, cal: Cal) -> dict[str, ReconciledField]:
    roles = "Relationship owner (CRM) and organizer (Calendar) are different roles and are not compared."
    no_crm_field = "Calendar records have no such field; it is not inferred from attendees."
    return {
        "client_name": _single_source_field(
            "client_name", crm, cal, _identity_display(crm.client_name) if crm else None, None,
            SourceValue(raw=crm.raw.get("client_name"),
                        normalized={"identity": crm.client_identity, "name_norm": crm.client_name_norm})
            if crm else None, None, _placeholder_note(crm.client_name if crm else None) + no_crm_field),
        "client_company": _single_source_field(
            "client_company", crm, cal, _identity_display(crm.client_company) if crm else None, None,
            SourceValue(raw=crm.raw.get("client_company"), normalized=crm.client_company_norm) if crm else None,
            None, _placeholder_note(crm.client_company if crm else None) + no_crm_field),
        "relationship_owner": _single_source_field(
            "relationship_owner", crm, cal, crm.owner_name if crm else None, None,
            SourceValue(raw=crm.raw.get("relationship_owner"), normalized=crm.owner_name_norm) if crm else None,
            None, _placeholder_note(crm.raw.get("relationship_owner") if crm else None) + roles),
        "organizer": _single_source_field(
            "organizer", crm, cal, None,
            (cal.organizer.email or cal.organizer.raw) if cal and cal.organizer else None, None,
            SourceValue(raw=cal.raw.get("organizer"), normalized=cal.organizer.model_dump() if cal.organizer else None)
            if cal else None, roles),
        "attendees": _single_source_field(
            "attendees", crm, cal, None, [a.email or a.raw for a in cal.attendees] if cal else None, None,
            SourceValue(raw=cal.raw.get("attendees"), normalized=[a.model_dump() for a in cal.attendees])
            if cal else None, "Only Calendar records list attendees."),
        "crm_notes": _single_source_field(
            "crm_notes", crm, cal, crm.notes if crm else None, None,
            SourceValue(raw=crm.raw.get("notes"), normalized=crm.notes) if crm else None, None,
            "CRM notes and Calendar descriptions are different fields; both are kept, not compared."),
        "calendar_description": _single_source_field(
            "calendar_description", crm, cal, None, cal.notes if cal else None, None,
            SourceValue(raw=cal.raw.get("description"), normalized=cal.notes) if cal else None,
            "CRM notes and Calendar descriptions are different fields; both are kept, not compared."),
        "is_recurring": _single_source_field(
            "is_recurring", crm, cal, None, cal.is_recurring if cal else None, None,
            SourceValue(raw=cal.raw.get("is_recurring"), normalized=cal.is_recurring) if cal else None,
            "Only Calendar records carry recurrence; no recurrence rule is available or invented."),
    }


def reconcile_fields(crm: Crm, cal: Cal) -> tuple[Classification, dict[str, ReconciledField]]:
    meeting_class, class_field = classification(crm, cal)
    start = start_field(crm, cal)
    fields = {
        "title": title_field(crm, cal),
        "start": start,
        "end": end_field(crm, cal, start.value_source),
        "location": location_field(crm, cal),
        "status": status_field(crm, cal),
        "classification": class_field,
        **other_fields(crm, cal),
    }
    return meeting_class, fields
