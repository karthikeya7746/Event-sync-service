"""Missing values, free-text normalization and placeholder detection."""

import re
import unicodedata
from typing import Any, Literal

from app.config import MULTI_PARTY_PLACEHOLDERS, UNKNOWN_IDENTITY_PLACEHOLDERS
from app.normalization.issues import IssueCollector

PlaceholderKind = Literal["multi_party", "unknown"]

_APOSTROPHES = ("'", "’", "‘", "`")
_NON_WORD = re.compile(r"[\W_]+")  # Unicode-aware: keeps letters/digits of any script


def read_text(data: dict[str, Any], field: str, issues: IssueCollector) -> str | None:
    """Return a field as stripped text, or None if it is missing.

    null / absent -> None (no issue: absence is normal for many fields).
    "" or whitespace -> None, with a warning (an empty string is treated as missing).
    Non-text value -> None, with an error (the value cannot be used).
    """
    value = data.get(field)
    if value is None:
        return None
    if not isinstance(value, str):
        issues.error("INVALID_FIELD_TYPE", field, value,
                     f"Expected text but found {type(value).__name__}; the value was not used.")
        return None
    text = value.strip()
    if not text:
        issues.warning("EMPTY_STRING_AS_MISSING", field, value,
                       "Empty text was treated as a missing value.")
        return None
    return text


def normalize_text(text: str) -> str:
    """Comparison form of free text: accents removed, lowercase, apostrophes
    dropped ("O'Brien" -> "obrien"), other punctuation turned into spaces."""
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = without_accents.casefold()
    for apostrophe in _APOSTROPHES:
        lowered = lowered.replace(apostrophe, "")
    return " ".join(_NON_WORD.sub(" ", lowered).split())


def placeholder_kind(text: str) -> PlaceholderKind | None:
    """Is this text a placeholder rather than a real identity?"""
    key = text.strip().casefold()
    if key in MULTI_PARTY_PLACEHOLDERS:
        return "multi_party"
    if key in UNKNOWN_IDENTITY_PLACEHOLDERS:
        return "unknown"
    return None
