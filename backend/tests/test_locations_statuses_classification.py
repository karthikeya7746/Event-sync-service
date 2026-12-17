import pytest

from app.models import Attendee
from app.normalization.classification import classify_calendar, classify_crm
from app.normalization.issues import IssueCollector
from app.normalization.locations import parse_location
from app.normalization.people import parse_attendee
from app.normalization.statuses import normalize_status


# ---- locations -----------------------------------------------------------------

def test_zoom_link_is_split_into_platform_and_url() -> None:
    location = parse_location("Zoom - https://zoom.us/j/98765432100")
    assert location.text_norm == "zoom" and location.url == "https://zoom.us/j/98765432100"
    assert (location.platform, location.modality) == ("zoom", "virtual")


def test_virtual_prefix_is_removed() -> None:
    location = parse_location("Virtual - Microsoft Teams")
    assert location.text_norm == "microsoft teams" and location.platform == "microsoft_teams"
    assert location.modality == "virtual"


def test_platform_from_url_only() -> None:
    location = parse_location("https://meet.google.com/abc-defg-hij")
    assert location.platform == "google_meet" and location.modality == "virtual"


def test_physical_location() -> None:
    location = parse_location("HQ - Conference Room B")
    assert location.text_norm == "hq conference room b"
    assert (location.platform, location.modality) == (None, "in_person")
    assert location.raw == "HQ - Conference Room B"


def test_missing_location_is_unknown_not_a_value() -> None:
    location = parse_location(None)
    assert location.modality == "unknown" and location.text_norm is None


@pytest.mark.parametrize("raw_url", ["https://[bad", "https://[::1"])
def test_malformed_location_url_does_not_raise(raw_url: str) -> None:
    """urlsplit raises ValueError for invalid IPv6-style hosts; keep the record usable."""
    issues = IssueCollector("calendar", "calendar:T")
    location = parse_location(f"Zoom - {raw_url}", issues)
    assert location.raw == f"Zoom - {raw_url}"
    assert location.text_norm == "zoom"
    assert location.platform == "zoom"
    assert location.modality == "virtual"
    assert location.url is None
    assert [i.code for i in issues.issues] == ["MALFORMED_LOCATION_URL"]
    assert issues.issues[0].kind == "data_quality_warning"
    assert issues.issues[0].raw_value == raw_url


def test_malformed_url_alone_preserves_raw_without_inventing_platform() -> None:
    issues = IssueCollector("calendar", "calendar:T")
    location = parse_location("https://[bad", issues)
    assert location.raw == "https://[bad"
    assert location.url is None
    assert location.platform is None
    assert location.modality == "unknown"
    assert [i.code for i in issues.issues] == ["MALFORMED_LOCATION_URL"]


def test_malformed_url_still_preserves_physical_place_text() -> None:
    issues = IssueCollector("crm", "crm:T")
    location = parse_location("HQ - Conference Room B https://[::1", issues)
    assert location.raw == "HQ - Conference Room B https://[::1"
    assert location.text_norm == "hq conference room b"
    assert location.platform is None
    assert location.modality == "in_person"
    assert location.url is None
    assert [i.code for i in issues.issues] == ["MALFORMED_LOCATION_URL"]


# ---- statuses ------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [("Confirmed", "confirmed"), ("confirmed", "confirmed"),
                                          ("CANCELED", "cancelled"), ("Cancelled", "cancelled"),
                                          ("Completed", "completed"), (" Tentative ", "tentative"),
                                          ("Scheduled", "scheduled")])
def test_status_mapping(raw: str, expected: str) -> None:
    issues = IssueCollector("crm", "crm:T")
    assert normalize_status(raw, "status", issues) == expected and issues.issues == []


@pytest.mark.parametrize("raw,code", [("On hold", "UNKNOWN_STATUS"), (None, "MISSING_STATUS")])
def test_unknown_or_missing_status(raw: str | None, code: str) -> None:
    issues = IssueCollector("crm", "crm:T")
    assert normalize_status(raw, "status", issues) == "unknown"
    assert [i.code for i in issues.issues] == [code]


# ---- classification --------------------------------------------------------------

def people(*raws: object) -> list[Attendee]:
    issues = IssueCollector("calendar", "calendar:T")
    return [parse_attendee(r, "attendees", ("firma.com",), issues) for r in raws]


def test_crm_classification_basis_separates_stated_from_derived() -> None:
    # Only meeting_type "Internal" states the category; client fields only imply it.
    internal = classify_crm("internal", "missing", None)
    client = classify_crm("in-person", "named", "Ada Lovelace")
    multi = classify_crm("in-person", "multi_party_placeholder", "Multiple")
    assert (internal.value, internal.basis) == ("internal", "explicit")
    assert (client.value, client.basis) == ("client", "derived")
    assert (multi.value, multi.basis) == ("multi_client", "derived")
    assert "inferred" in client.evidence[0] and "inferred" in multi.evidence[0]
    conflicting = classify_crm("internal", "named", "Ada Lovelace")
    assert (conflicting.value, conflicting.basis) == ("unknown", "conflicting")


@pytest.mark.parametrize("identity,name", [("unknown_placeholder", "TBD"), ("missing", None)])
def test_unknown_identity_or_missing_client_is_not_internal_or_multi_client(identity: str, name: str | None) -> None:
    result = classify_crm("virtual", identity, name)  # type: ignore[arg-type]
    assert (result.value, result.basis) == ("unknown", "insufficient")


def test_empty_or_missing_attendee_list_is_unknown() -> None:
    assert classify_calendar([], "empty").value == "unknown"
    assert classify_calendar([], "missing").value == "unknown"


def test_all_internal_attendees_is_internal() -> None:
    result = classify_calendar(people("a.b@firma.com", "c.d@firma.com"), "present")
    assert (result.value, result.basis) == ("internal", "heuristic")


def test_unidentified_entry_blocks_internal_conclusion() -> None:
    result = classify_calendar(people("a.b@firma.com", "external-guests"), "present")
    assert (result.value, result.basis) == ("unknown", "insufficient")
    assert "could not be identified" in result.evidence[1]


def test_one_external_domain_is_client() -> None:
    result = classify_calendar(people("a.b@firma.com", "x.y@client.com", "z.w@client.com"), "present")
    assert result.value == "client" and result.evidence == ["external attendee domain client.com"]


def test_repaired_email_counts_as_evidence() -> None:
    assert classify_calendar(people("a.b@firma.com", "x.y[at]client.com"), "present").value == "client"


def test_multiple_external_domains_is_a_stated_heuristic() -> None:
    result = classify_calendar(people("a.b@firma.com", "x@one.com", "y@two.com", "guests"), "present")
    assert (result.value, result.basis) == ("multi_client", "heuristic")
    assert "does not prove" in result.evidence[1]


def test_personal_email_domains_are_not_counted_as_organizations() -> None:
    [gmail] = people("jane.doe@gmail.com")
    assert gmail.personal_domain and gmail.is_internal is False
    # gmail + outlook is NOT "two organizations": only an external presence.
    result = classify_calendar(people("a.b@firma.com", "x.y@gmail.com", "z.w@outlook.com"), "present")
    assert (result.value, result.basis) == ("client", "heuristic")
    assert result.evidence == ["2 external attendee(s) use personal email domains (organization unknown)"]
    # One company domain plus a personal domain is still one known organization.
    mixed = classify_calendar(people("x@client.com", "y@gmail.com"), "present")
    assert mixed.value == "client" and mixed.evidence[0] == "external attendee domain client.com"
