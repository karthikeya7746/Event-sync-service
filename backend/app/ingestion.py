"""Read the source files and wrap every array element as a RawRecord.

File-level problems (missing, unreadable, invalid JSON, not an array) raise
IngestionError: the service must not start with a broken source.
Record-level problems never raise; they become Issues on the record.
"""

import copy
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.models import Issue, RawRecord, SourceName


class IngestionError(RuntimeError):
    """A required source file is missing, unreadable or structurally invalid."""


@dataclass(frozen=True)
class SourceSpec:
    name: SourceName
    filename: str
    id_field: str


SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec("crm", "crm_events.json", "crm_id"),
    SourceSpec("calendar", "calendar_events.json", "event_id"),
)


def read_json_array(path: Path, source: SourceName) -> list[Any]:
    """Load a JSON file whose top level must be an array."""
    try:
        # utf-8-sig also accepts a UTF-8 byte-order mark.
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise IngestionError(f"{source} data file not found: {path}") from None
    except UnicodeDecodeError as exc:
        raise IngestionError(f"{source} data file is not valid UTF-8: {path} ({exc})") from None
    except OSError as exc:  # permission denied, path is a directory, ...
        raise IngestionError(f"{source} data file could not be read: {path} ({exc})") from None

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise IngestionError(
            f"{source} data file is not valid JSON: {path} "
            f"(line {exc.lineno}, column {exc.colno}: {exc.msg})"
        ) from None

    if not isinstance(data, list):
        raise IngestionError(
            f"{source} data file must contain a JSON array at the top level, "
            f"found {type(data).__name__}: {path}"
        )
    return data


def fingerprint(value: Any) -> str:
    """Deterministic content hash: the same JSON value always gives the same result."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _usable_id(row: Any, id_field: str) -> str | None:
    if isinstance(row, dict):
        value = row.get(id_field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def build_raw_records(spec: SourceSpec, rows: list[Any]) -> list[RawRecord]:
    """Assign every row a stable record key and report identity problems.

    - Unique, non-empty textual ID -> key "crm:CRM-1001".
    - Missing, invalid or duplicate ID, or a non-object row -> key "crm~<content hash>",
      so the key does not depend on the row's position in the file.
    - Byte-identical rows share a hash, so they get "#1", "#2", ... suffixes. Being
      identical, it does not matter which copy gets which number; the count is kept.
    """
    ids = [_usable_id(row, spec.id_field) for row in rows]
    id_counts = Counter(i for i in ids if i is not None)

    hashes = [
        None if (row_id is not None and id_counts[row_id] == 1) else fingerprint(row)
        for row, row_id in zip(rows, ids)
    ]
    hash_counts = Counter(h for h in hashes if h is not None)
    ordinals: dict[str, int] = defaultdict(int)

    records: list[RawRecord] = []
    for position, (row, row_id, row_hash) in enumerate(zip(rows, ids, hashes)):
        if row_hash is None:
            key = f"{spec.name}:{row_id}"
        else:
            key = f"{spec.name}~{row_hash}"
            if hash_counts[row_hash] > 1:
                ordinals[row_hash] += 1
                key = f"{key}#{ordinals[row_hash]}"

        issues = _identity_issues(spec, row, row_id, key, id_counts, hash_counts[row_hash] if row_hash else 0)
        records.append(
            RawRecord(
                source=spec.name,
                position=position,
                record_key=key,
                source_id=row_id,
                # Deep copy: later stages can never change the caller's original data,
                # even by accident (Pydantic copies dicts only shallowly).
                data=copy.deepcopy(row),
                is_object=isinstance(row, dict),
                issues=issues,
            )
        )
    return records


def _identity_issues(
    spec: SourceSpec,
    row: Any,
    row_id: str | None,
    key: str,
    id_counts: Counter[str],
    identical_copies: int,
) -> list[Issue]:
    def error(code: str, field: str | None, raw: Any, message: str) -> Issue:
        return Issue(kind="processing_error", code=code, source=spec.name, record_key=key,
                     field=field, raw_value=raw, message=message)

    issues: list[Issue] = []
    if not isinstance(row, dict):
        issues.append(error("NOT_AN_OBJECT", None, row,
                            f"Entry is a JSON {type(row).__name__}, not an object; it cannot be normalized."))
    elif row_id is None:
        raw_id = row.get(spec.id_field)
        if raw_id is None or (isinstance(raw_id, str) and not raw_id.strip()):
            issues.append(error("MISSING_SOURCE_ID", spec.id_field, raw_id,
                                f"Record has no {spec.id_field}; a content fingerprint is used as its key."))
        else:
            issues.append(error("INVALID_SOURCE_ID", spec.id_field, raw_id,
                                f"{spec.id_field} is not text; a content fingerprint is used as its key."))
    elif id_counts[row_id] > 1:
        issues.append(error("DUPLICATE_SOURCE_ID", spec.id_field, row_id,
                            f"{spec.id_field} '{row_id}' appears {id_counts[row_id]} times in this file; "
                            "a content fingerprint is used as its key."))

    if identical_copies > 1:
        issues.append(Issue(kind="data_quality_warning", code="IDENTICAL_RECORD_REPEATED",
                            source=spec.name, record_key=key, field=None, raw_value=None,
                            message=f"This exact entry appears {identical_copies} times in the file; "
                                    "all copies are kept."))
    return issues
