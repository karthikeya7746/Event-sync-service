"""Map each source's status vocabulary onto one canonical set."""

from app.models import CanonicalStatus
from app.normalization.issues import IssueCollector

_STATUS_MAP: dict[str, CanonicalStatus] = {
    "scheduled": "scheduled",
    "confirmed": "confirmed",
    "tentative": "tentative",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "completed": "completed",
}


def normalize_status(text: str | None, field: str, issues: IssueCollector) -> CanonicalStatus:
    """Case-insensitive mapping. Missing or unrecognized values become "unknown",
    which later phases treat as insufficient evidence, never as a contradiction."""
    if text is None:
        issues.warning("MISSING_STATUS", field, None, "No status given; treated as unknown.")
        return "unknown"
    status = _STATUS_MAP.get(text.strip().casefold())
    if status is None:
        issues.warning("UNKNOWN_STATUS", field, text, f"Status '{text}' is not recognized; treated as unknown.")
        return "unknown"
    return status
