"""Emails, attendee entries and name <-> email matching."""

import pytest

from app.normalization.issues import IssueCollector
from app.normalization.people import (
    email_local_tokens,
    name_matches_email,
    parse_attendee,
    parse_email,
)
from app.normalization.values import normalize_text

INTERNAL = ("firma.com",)


def attendee(raw):  # type: ignore[no-untyped-def]
    issues = IssueCollector("calendar", "calendar:TEST")
    return parse_attendee(raw, "attendees[0]", INTERNAL, issues), [i.code for i in issues.issues]


# ---- email format -----------------------------------------------------------

def test_valid_email_is_lowercased() -> None:
    assert parse_email("  David.Park@MeridianCap.com ") == parse_email("david.park@meridiancap.com")
    assert parse_email("david.park@meridiancap.com").status == "valid"


@pytest.mark.parametrize("raw", ["raj.patel[at]atlasvc.com", "raj.patel [AT] atlasvc.com",
                                 "raj.patel(at)atlasvc.com"])
def test_recognizable_at_formatting_is_repaired(raw: str) -> None:
    parsed = parse_email(raw)
    assert parsed.status == "repaired" and parsed.email == "raj.patel@atlasvc.com"


@pytest.mark.parametrize("raw", ["a[at]b[at]c.com",  # two tokens: not guessed
                                 "bob[at]nodomain",  # repaired result still invalid
                                 "user@@example.com", "user@example", "user name@example.com"])
def test_unrepairable_emails_are_invalid(raw: str) -> None:
    assert parse_email(raw).status == "invalid"


def test_text_without_any_at_is_not_an_email() -> None:
    assert parse_email("external-guests").status == "not_an_email"


# ---- attendee entries ---------------------------------------------------------

def test_internal_and_external_attendees() -> None:
    internal, _ = attendee("sarah.chen@firma.com")
    external, _ = attendee("lisa.tran@atlasvc.com")
    subdomain, _ = attendee("ops@eu.firma.com")
    assert internal.is_internal is True and internal.identifiable
    assert external.is_internal is False and external.domain == "atlasvc.com"
    assert subdomain.is_internal is True


def test_repaired_attendee_keeps_raw_value_and_warns() -> None:
    entry, codes = attendee("raj.patel[at]atlasvc.com")
    assert entry.email == "raj.patel@atlasvc.com" and entry.at_normalized
    assert entry.raw == "raj.patel[at]atlasvc.com"
    assert codes == ["EMAIL_AT_NORMALIZED"]


def test_unrepairable_attendee_is_an_error_and_not_identifiable() -> None:
    entry, codes = attendee("a[at]b[at]c.com")
    assert entry.kind == "invalid_email" and not entry.identifiable and entry.email is None
    assert codes == ["INVALID_EMAIL"]


@pytest.mark.parametrize("raw,kind,code", [
    ("TBD", "unknown_placeholder", "UNKNOWN_IDENTITY_PLACEHOLDER"),
    ("Unknown", "unknown_placeholder", "UNKNOWN_IDENTITY_PLACEHOLDER"),
    ("N/A", "unknown_placeholder", "UNKNOWN_IDENTITY_PLACEHOLDER"),
    ("Multiple", "multi_party_placeholder", "MULTI_PARTY_PLACEHOLDER"),
    ("external-guests", "non_email", "NON_EMAIL_ATTENDEE"),
    (42, "invalid_entry", "INVALID_ATTENDEE_ENTRY"),
    ("   ", "invalid_entry", "INVALID_ATTENDEE_ENTRY"),
])
def test_attendee_placeholders_and_non_emails(raw: object, kind: str, code: str) -> None:
    entry, codes = attendee(raw)
    assert entry.kind == kind and not entry.identifiable and entry.is_internal is None
    assert codes == [code]


# ---- names ---------------------------------------------------------------------

def test_normalize_text() -> None:
    assert normalize_text("Kevin O'Brien") == "kevin obrien"
    assert normalize_text("  José   Núñez-García ") == "jose nunez garcia"
    assert normalize_text("Q1 Portfolio Review - Meridian Capital") == "q1 portfolio review meridian capital"


def test_email_local_tokens_ignore_plus_tags() -> None:
    assert email_local_tokens("Kevin.OBrien+crm@pinnaclegp.com") == ("kevin", "obrien")


@pytest.mark.parametrize("name,email", [
    ("David Park", "david.park@meridiancap.com"),
    ("Kevin O'Brien", "kevin.obrien@pinnaclegp.com"),
    ("Kevin O Brien", "kevinobrien@pinnaclegp.com"),
    ("José Núñez", "jose_nunez@example.com"),
])
def test_full_name_matches_email(name: str, email: str) -> None:
    assert name_matches_email(name, email)


@pytest.mark.parametrize("name,email", [
    ("Michael Reeves", "michael.ross@firma.com"),  # similar names, different people
    ("Michael", "michael.reeves@evergreencap.com"),  # first name alone never matches
    ("David Park", "park.david@meridiancap.com"),  # different token order
    ("David Park", "dpark@meridiancap.com"),  # initials: documented limitation
])
def test_names_that_must_not_match(name: str, email: str) -> None:
    assert not name_matches_email(name, email)
