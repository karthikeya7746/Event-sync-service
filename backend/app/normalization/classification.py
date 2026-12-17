"""Record-level meeting classification: internal, client, multi_client or unknown.

Every result carries its basis (see models.ClassificationBasis) and plain-English
evidence. Only CRM meeting_type "Internal" is an *explicit* statement of the
category; a named client is *derived* from client fields; calendar results are
*heuristic*. Missing data never implies "internal".
"""

from app.models import Attendee, AttendeeListStatus, Classification, ClientIdentity


def classify_crm(meeting_type_key: str | None, client_identity: ClientIdentity,
                 client_name: str | None) -> Classification:
    is_internal_type = meeting_type_key == "internal"

    if is_internal_type and client_identity == "named":
        return Classification(value="unknown", basis="conflicting", evidence=[
            "CRM meeting_type is 'Internal'",
            f"but a client is named ('{client_name}')",
        ])
    if is_internal_type:
        return Classification(value="internal", basis="explicit",
                              evidence=["CRM meeting_type states 'Internal'"])
    if client_identity == "named":
        return Classification(value="client", basis="derived", evidence=[
            f"CRM client_name names a client ('{client_name}'); a client meeting is inferred from it",
        ])
    if client_identity == "multi_party_placeholder":
        return Classification(value="multi_client", basis="derived", evidence=[
            f"CRM client_name is the multi-party placeholder '{client_name}'; "
            "a multi-client meeting is inferred from it",
        ])
    reason = (f"CRM client_name is the unknown-identity placeholder '{client_name}'"
              if client_identity == "unknown_placeholder" else "CRM client_name is missing")
    return Classification(value="unknown", basis="insufficient",
                          evidence=[reason, "meeting_type is not 'Internal'"])


def classify_calendar(attendees: list[Attendee], list_status: AttendeeListStatus) -> Classification:
    """Infer the audience from attendee email domains (the organizer is not counted:
    an internal organizer alone says nothing about who else attends).

    Personal email domains (gmail.com, ...) show that an external person attends,
    but not which organization they belong to, so they are never counted as a
    separate organization."""
    if list_status != "present":
        return Classification(value="unknown", basis="insufficient",
                              evidence=[f"attendee list is {list_status}"])

    identifiable = [a for a in attendees if a.identifiable]
    unidentified = len(attendees) - len(identifiable)
    external = [a for a in identifiable if not a.is_internal]
    org_domains = sorted({a.domain for a in external if a.domain and not a.personal_domain})
    personal = [a for a in external if a.personal_domain]
    personal_note = (f"{len(personal)} external attendee(s) use personal email domains "
                     "(organization unknown)")

    if len(org_domains) >= 2:
        evidence = [f"{len(org_domains)} external organizations by email domain "
                    f"({', '.join(org_domains)})",
                    "this suggests, but does not prove, multiple clients"]
        return Classification(value="multi_client", basis="heuristic",
                              evidence=evidence + ([personal_note] if personal else []))
    if external:
        evidence = [f"external attendee domain {org_domains[0]}"] if org_domains else []
        return Classification(value="client", basis="heuristic",
                              evidence=evidence + ([personal_note] if personal else []))
    if identifiable and unidentified == 0:
        return Classification(value="internal", basis="heuristic",
                              evidence=[f"all {len(identifiable)} attendees use internal email domains"])
    return Classification(value="unknown", basis="insufficient", evidence=[
        f"{len(identifiable)} identifiable attendee(s), all internal",
        f"{unidentified} attendee entr{'y' if unidentified == 1 else 'ies'} could not be identified, "
        "so an all-internal conclusion is not possible",
    ])
