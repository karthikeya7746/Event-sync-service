"""People: email format checks, attendee entries, and name <-> email comparison.

Email handling is *format* normalization only. A valid-looking address is not
proof that the mailbox exists, and the UI must not present it as verified.
"""

import re
from dataclasses import dataclass
from typing import Any, Literal

from app.config import PERSONAL_EMAIL_DOMAINS
from app.models import Attendee
from app.normalization.issues import IssueCollector
from app.normalization.values import normalize_text, placeholder_kind

# Deliberately simple: one "@", no spaces, a dotted domain with non-empty labels.
_EMAIL = re.compile(r"^[^@\s]+@(?:[^@\s.]+\.)+[^@\s.]+$")
# "[at]" or "(at)", any case, optionally surrounded by spaces.
_AT_TOKEN = re.compile(r"\s*[\[(]\s*at\s*[\])]\s*", re.IGNORECASE)
_LOCAL_SEPARATORS = re.compile(r"[._\-]+")

EmailStatus = Literal["valid", "repaired", "invalid", "not_an_email"]


@dataclass(frozen=True)
class EmailParse:
    email: str | None
    status: EmailStatus


def parse_email(text: str) -> EmailParse:
    """Check (and, conservatively, repair) the format of an email address.

    Only one repair exists: exactly one "[at]"/"(at)" token and no "@" becomes
    "@", and the result must then pass the format check. Nothing else is guessed.
    """
    candidate = text.strip().lower()
    if "@" in candidate:
        return EmailParse(candidate, "valid") if _EMAIL.match(candidate) else EmailParse(None, "invalid")

    at_tokens = _AT_TOKEN.findall(candidate)
    if not at_tokens:
        return EmailParse(None, "not_an_email")
    if len(at_tokens) == 1:
        repaired = _AT_TOKEN.sub("@", candidate)
        if _EMAIL.match(repaired):
            return EmailParse(repaired, "repaired")
    return EmailParse(None, "invalid")


def is_internal_domain(domain: str, internal_domains: tuple[str, ...]) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in internal_domains)


def parse_attendee(
    raw: Any, field: str, internal_domains: tuple[str, ...], issues: IssueCollector
) -> Attendee:
    """Classify one attendee/organizer entry. The raw value is always kept."""
    if not isinstance(raw, str) or not raw.strip():
        issues.warning("INVALID_ATTENDEE_ENTRY", field, raw,
                       "Attendee entry is empty or not text; it cannot identify a person.")
        return Attendee(raw=raw, kind="invalid_entry")

    placeholder = placeholder_kind(raw)
    if placeholder == "unknown":
        issues.warning("UNKNOWN_IDENTITY_PLACEHOLDER", field, raw,
                       f"'{raw}' is a placeholder for an unknown person, not an identity.")
        return Attendee(raw=raw, kind="unknown_placeholder")
    if placeholder == "multi_party":
        issues.warning("MULTI_PARTY_PLACEHOLDER", field, raw,
                       f"'{raw}' stands for several unnamed people, not an identity.")
        return Attendee(raw=raw, kind="multi_party_placeholder")

    parsed = parse_email(raw)
    if parsed.status == "not_an_email":
        issues.warning("NON_EMAIL_ATTENDEE", field, raw,
                       f"'{raw}' is not an email address; it is kept but not treated as a person.")
        return Attendee(raw=raw, kind="non_email")
    if parsed.status == "invalid" or parsed.email is None:
        issues.error("INVALID_EMAIL", field, raw,
                     f"'{raw}' is not a valid email address and could not be safely repaired.")
        return Attendee(raw=raw, kind="invalid_email")

    if parsed.status == "repaired":
        issues.warning("EMAIL_AT_NORMALIZED", field, raw,
                       f"'{raw}' was normalized to '{parsed.email}' for matching. "
                       "This fixes the format only; the address has not been verified.")
    domain = parsed.email.rsplit("@", 1)[1]
    return Attendee(raw=raw, kind="email", email=parsed.email, domain=domain,
                    at_normalized=parsed.status == "repaired",
                    is_internal=is_internal_domain(domain, internal_domains),
                    personal_domain=domain in PERSONAL_EMAIL_DOMAINS)


def name_tokens(name: str) -> tuple[str, ...]:
    return tuple(normalize_text(name).split())


def email_local_tokens(email: str) -> tuple[str, ...]:
    """Tokens of the part before "@", ignoring "+tag" sub-addressing."""
    local = email.split("@", 1)[0].split("+", 1)[0].casefold()
    return tuple(t for t in _LOCAL_SEPARATORS.split(local) if t)


def name_matches_email(name: str, email: str) -> bool:
    """Full-name match between a person's name and an email local part.

    Requires at least two name tokens (never a first name alone). Matches when the
    token sequences are equal ("david park" ~ david.park) or their concatenations are
    equal ("kevin obrien" ~ kevinobrien, "o'brien" ~ obrien). Nicknames and initials
    are not matched (documented limitation).
    """
    tokens = name_tokens(name)
    local = email_local_tokens(email)
    if len(tokens) < 2 or not local:
        return False
    return tokens == local or "".join(tokens) == "".join(local)
