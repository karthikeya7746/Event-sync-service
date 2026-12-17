"""API response models (the JSON contract the frontend relies on)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.matching.models import MatchingSummary
from app.models import SourceSummary
from app.reconciliation.models import ReconciliationSummary

ComponentStatus = Literal["ok", "not_implemented", "error"]


class HealthComponents(BaseModel):
    api: ComponentStatus
    ingestion: ComponentStatus
    normalization: ComponentStatus
    matching: ComponentStatus
    duplicate_detection: ComponentStatus
    reconciliation: ComponentStatus


class HealthSettings(BaseModel):
    default_timezone: str
    internal_domains: list[str]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    generated_at: datetime  # when the data was loaded and normalized (UTC)
    components: HealthComponents
    settings: HealthSettings
    sources: list[SourceSummary]
    matching: MatchingSummary  # counts of pairs/records, not unified meetings
    reconciliation: ReconciliationSummary  # unified meetings and unique relationships
