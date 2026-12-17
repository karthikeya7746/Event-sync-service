"""Builders for synthetic records. Tests never depend on the supplied dataset
unless they say so explicitly (test_supplied_dataset.py)."""

from typing import Any

from app.config import Settings, load_settings
from app.ingestion import SOURCES, build_raw_records
from app.models import RawRecord

CRM_SPEC, CALENDAR_SPEC = SOURCES


def settings(**env: str) -> Settings:
    return load_settings({"STATIC_DIR": "/nonexistent", **env})


def crm_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "crm_id": "CRM-T1",
        "subject": "Quarterly Review",
        "client_name": "Ada Lovelace",
        "client_company": "Analytical Engines",
        "relationship_owner": "Grace Hopper",
        "meeting_date": "2025-03-10",
        "meeting_time": "14:00",
        "meeting_type": "In-Person",
        "location": "HQ - Room 1",
        "notes": "Discuss allocations.",
        "status": "Confirmed",
        "created_at": "2025-02-28T09:15:00Z",
    }
    row.update(overrides)
    return row


def calendar_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "event_id": "CAL-T1",
        "title": "Analytical Engines - Quarterly Review",
        "organizer": "grace.hopper@firma.com",
        "attendees": ["grace.hopper@firma.com", "ada.lovelace@analytical.example"],
        "start_time": "2025-03-10T14:00:00",
        "end_time": "2025-03-10T15:00:00",
        "location": "Zoom - https://zoom.us/j/123",
        "description": "Review.",
        "is_recurring": False,
        "status": "confirmed",
        "created_at": "2025-02-27T10:00:00Z",
    }
    row.update(overrides)
    return row


def raw_crm(row: Any) -> RawRecord:
    return build_raw_records(CRM_SPEC, [row])[0]


def raw_calendar(row: Any) -> RawRecord:
    return build_raw_records(CALENDAR_SPEC, [row])[0]


def codes(record: Any) -> list[str]:
    return [issue.code for issue in record.issues]
