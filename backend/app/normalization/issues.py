"""Collects issues for one record while it is being normalized."""

from typing import Any

from app.models import Issue, SourceName


class IssueCollector:
    def __init__(self, source: SourceName, record_key: str) -> None:
        self.source = source
        self.record_key = record_key
        self.issues: list[Issue] = []

    def warning(self, code: str, field: str | None, raw_value: Any, message: str) -> None:
        """The value was usable, but something about it was off."""
        self._add("data_quality_warning", code, field, raw_value, message)

    def error(self, code: str, field: str | None, raw_value: Any, message: str) -> None:
        """The value was present but could not be used."""
        self._add("processing_error", code, field, raw_value, message)

    def _add(self, kind: Any, code: str, field: str | None, raw_value: Any, message: str) -> None:
        self.issues.append(
            Issue(kind=kind, code=code, source=self.source, record_key=self.record_key,
                  field=field, raw_value=raw_value, message=message)
        )
