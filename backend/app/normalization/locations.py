"""Locations: separate the place/platform text from URLs and detect modality.

Modality answers "in person or virtual?". Platform answers "which video tool?".
They are kept apart so that, later, "both virtual" can agree on modality while
"Zoom vs Teams" still disagrees on platform.
"""

import re
from urllib.parse import urlsplit

from app.models import LocationInfo, Modality
from app.normalization.issues import IssueCollector
from app.normalization.values import normalize_text

_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_PLATFORM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("zoom", re.compile(r"\bzoom\b")),
    ("microsoft_teams", re.compile(r"\b(?:microsoft teams|ms teams|teams)\b")),
    ("google_meet", re.compile(r"\bgoogle meet\b")),
    ("webex", re.compile(r"\bwebex\b")),
    ("phone", re.compile(r"\b(?:phone|dial in|conference call)\b")),
)
_PLATFORM_HOSTS = {
    "zoom.us": "zoom",
    "teams.microsoft.com": "microsoft_teams",
    "meet.google.com": "google_meet",
    "webex.com": "webex",
}
_VIRTUAL_WORDS = re.compile(r"\b(?:virtual|online|remote|video call)\b")


def _platform_from_url(url: str) -> str | None:
    host = (urlsplit(url).hostname or "").casefold()
    for known_host, platform in _PLATFORM_HOSTS.items():
        if host == known_host or host.endswith("." + known_host):
            return platform
    return None


def parse_location(
    text: str | None,
    issues: IssueCollector | None = None,
    field: str = "location",
) -> LocationInfo:
    """Derive comparison text, URL, platform and modality from location text alone."""
    if text is None:
        return LocationInfo(raw=None, text_norm=None, url=None, platform=None,
                            modality="unknown", modality_basis="none")

    urls = _URL.findall(text)
    url = urls[0] if urls else None
    text_norm = normalize_text(_URL.sub(" ", text)) or None

    platform = None
    if text_norm:
        platform = next((name for name, pattern in _PLATFORM_PATTERNS if pattern.search(text_norm)), None)
    if url:
        # Always validate URL syntax. urlsplit raises ValueError for malformed
        # hosts such as https://[bad; that must not crash normalization.
        try:
            url_platform = _platform_from_url(url)
        except ValueError:
            if issues is not None:
                issues.warning(
                    "MALFORMED_LOCATION_URL",
                    field,
                    url,
                    f"Location contains a URL-like value that is not valid URL syntax "
                    f"('{url}'); the link was not used for platform detection.",
                )
            # Keep original location text / place words; do not keep an unusable link.
            url = None
        else:
            if platform is None:
                platform = url_platform

    if text_norm and text_norm.startswith("virtual "):
        text_norm = text_norm.removeprefix("virtual ")  # "Virtual - Microsoft Teams" -> "microsoft teams"

    modality: Modality
    if platform or url or (text_norm and _VIRTUAL_WORDS.search(normalize_text(text))):
        modality = "virtual"
    elif text_norm:
        modality = "in_person"
    else:
        modality = "unknown"

    return LocationInfo(raw=text, text_norm=text_norm, url=url, platform=platform,
                        modality=modality,
                        modality_basis="location_text" if modality != "unknown" else "none")
