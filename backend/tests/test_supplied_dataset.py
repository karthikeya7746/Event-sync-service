"""Checks against the supplied files in data/.

Record IDs appear here only as test expectations, never in application logic.
The anomalies asserted below were identified by manual review of the supplied files
and are directly visible in the data; they are not tuning targets.
"""

import hashlib
import json
from datetime import time
from pathlib import Path

import pytest

from app.config import DEFAULT_DATA_DIR
from app.models import NormalizationResult
from app.pipeline import load_and_normalize
from tests.factories import settings

FILES = ("crm_events.json", "calendar_events.json")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def checksums_before() -> dict[str, str]:
    return {name: sha256(DEFAULT_DATA_DIR / name) for name in FILES}


@pytest.fixture(scope="module")
def result(checksums_before: dict[str, str]) -> NormalizationResult:
    return load_and_normalize(settings(DATA_DIR=str(DEFAULT_DATA_DIR)))


def by_id(result: NormalizationResult, source_id: str):  # type: ignore[no-untyped-def]
    records = [*result.crm_records, *result.calendar_records]
    return next(r for r in records if r.source_id == source_id)


# ---- invariants (must always hold) ----------------------------------------------

def test_every_file_entry_is_represented_exactly_once(result: NormalizationResult) -> None:
    for name, summary in zip(FILES, result.summaries):
        rows = json.loads((DEFAULT_DATA_DIR / name).read_text(encoding="utf-8"))
        assert summary.records_loaded == len(rows)
        assert summary.normalized + summary.unprocessable == len(rows)
    keys = [r.record_key for r in [*result.crm_records, *result.calendar_records,
                                   *result.unprocessable_records]]
    assert len(keys) == len(set(keys))


def test_raw_records_equal_file_content(result: NormalizationResult) -> None:
    crm_rows = json.loads((DEFAULT_DATA_DIR / FILES[0]).read_text(encoding="utf-8"))
    cal_rows = json.loads((DEFAULT_DATA_DIR / FILES[1]).read_text(encoding="utf-8"))
    assert sorted(json.dumps(r.raw, sort_keys=True) for r in result.crm_records) == sorted(
        json.dumps(r, sort_keys=True) for r in crm_rows)
    assert sorted(json.dumps(r.raw, sort_keys=True) for r in result.calendar_records) == sorted(
        json.dumps(r, sort_keys=True) for r in cal_rows)


def test_original_files_are_unchanged(result: NormalizationResult, checksums_before: dict[str, str]) -> None:
    assert {name: sha256(DEFAULT_DATA_DIR / name) for name in FILES} == checksums_before


# ---- known anomalies are reported ----------------------------------------------------

@pytest.mark.parametrize("source_id,code", [
    ("CRM-1007", "MISSING_TIME"),
    ("CRM-1008", "NONSTANDARD_DATE_FORMAT"),
    ("CRM-1010", "EMPTY_STRING_AS_MISSING"),
    ("CRM-1017", "MULTI_PARTY_PLACEHOLDER"),
    ("CAL-A4", "MIXED_TIMEZONE_FORMAT"),
    ("CAL-A11", "EMPTY_ATTENDEE_LIST"),
    ("CAL-A16", "EMAIL_AT_NORMALIZED"),
    ("CAL-A20", "NON_EMAIL_ATTENDEE"),
])
def test_known_anomaly_is_reported(result: NormalizationResult, source_id: str, code: str) -> None:
    assert code in [i.code for i in by_id(result, source_id).issues]


def test_utc_calendar_entry_converted_with_dst(result: NormalizationResult) -> None:
    a4 = by_id(result, "CAL-A4")
    assert a4.start.wall_time == time(15, 0)  # 19:00Z on 2025-03-13 is 15:00 EDT, not 14:00


def test_malformed_crm_date_recovered(result: NormalizationResult) -> None:
    record = by_id(result, "CRM-1008")
    assert record.start.local_date.isoformat() == "2025-03-15" and record.matchable


def test_placeholder_vs_multi_domain_classification(result: NormalizationResult) -> None:
    crm_1017 = by_id(result, "CRM-1017").classification
    assert (crm_1017.value, crm_1017.basis) == ("multi_client", "derived")  # from "Multiple"
    assert by_id(result, "CRM-1006").classification.basis == "explicit"  # meeting_type "Internal"
    a20 = by_id(result, "CAL-A20").classification
    assert (a20.value, a20.basis) == ("multi_client", "heuristic")
    assert by_id(result, "CAL-A11").classification.value == "unknown"  # empty attendee list
