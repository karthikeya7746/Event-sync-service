"""File loading (fail fast) and record identity (stable keys)."""

import random
from pathlib import Path

import pytest

from app.ingestion import IngestionError, build_raw_records, fingerprint, read_json_array
from app.pipeline import load_and_normalize, normalize_sources
from tests.factories import CRM_SPEC, calendar_row, crm_row, settings


# ---- file-level problems stop the service ---------------------------------

def test_valid_files_load(write_data) -> None:
    data_dir = write_data(crm=[crm_row()], calendar=[calendar_row()])
    result = load_and_normalize(settings(DATA_DIR=str(data_dir)))
    assert [r.record_key for r in result.crm_records] == ["crm:CRM-T1"]
    assert [r.record_key for r in result.calendar_records] == ["calendar:CAL-T1"]


def test_missing_file_fails_with_clear_message(tmp_path: Path) -> None:
    with pytest.raises(IngestionError, match="crm data file not found"):
        load_and_normalize(settings(DATA_DIR=str(tmp_path)))


def test_invalid_json_fails_with_location(write_data) -> None:
    data_dir = write_data(crm="[{]", calendar=[])
    with pytest.raises(IngestionError, match=r"not valid JSON.*line 1, column 3"):
        load_and_normalize(settings(DATA_DIR=str(data_dir)))


def test_top_level_object_fails(write_data) -> None:
    data_dir = write_data(crm=[], calendar='{"events": []}')
    with pytest.raises(IngestionError, match="must contain a JSON array.*found dict"):
        load_and_normalize(settings(DATA_DIR=str(data_dir)))


def test_unreadable_file_fails(tmp_path: Path) -> None:
    (tmp_path / "crm_events.json").mkdir()  # a directory where a file is expected
    with pytest.raises(IngestionError, match="could not be read"):
        read_json_array(tmp_path / "crm_events.json", "crm")


def test_non_utf8_file_fails(tmp_path: Path) -> None:
    path = tmp_path / "crm_events.json"
    path.write_bytes(b'["caf\xe9"]')
    with pytest.raises(IngestionError, match="not valid UTF-8"):
        read_json_array(path, "crm")


def test_empty_array_is_allowed(write_data) -> None:
    result = load_and_normalize(settings(DATA_DIR=str(write_data(crm=[], calendar=[]))))
    assert result.crm_records == [] and result.calendar_records == []


# ---- record-level problems never stop processing --------------------------

def test_non_object_entries_are_kept_as_unprocessable() -> None:
    rows = [crm_row(), "just a string", 42, None, ["a", "list"]]
    result = normalize_sources(rows, [], settings())
    assert len(result.crm_records) == 1
    assert sorted(repr(u.raw) for u in result.unprocessable_records) == sorted(
        repr(v) for v in ["just a string", 42, None, ["a", "list"]])
    assert all(u.issues[0].code == "NOT_AN_OBJECT" for u in result.unprocessable_records)
    summary = result.summaries[0]
    assert (summary.records_loaded, summary.normalized, summary.unprocessable) == (5, 1, 4)


def test_missing_id_uses_content_fingerprint() -> None:
    row = crm_row(crm_id=None)
    [record] = build_raw_records(CRM_SPEC, [row])
    assert record.record_key == f"crm~{fingerprint(row)}"
    assert record.source_id is None
    assert [i.code for i in record.issues] == ["MISSING_SOURCE_ID"]


def test_blank_and_non_text_ids() -> None:
    blank, numeric = build_raw_records(CRM_SPEC, [crm_row(crm_id="  "), crm_row(crm_id=1001)])
    assert blank.issues[0].code == "MISSING_SOURCE_ID"
    assert numeric.issues[0].code == "INVALID_SOURCE_ID"
    assert blank.record_key != numeric.record_key


def test_duplicate_ids_with_different_content_keep_both() -> None:
    first, second = build_raw_records(CRM_SPEC, [crm_row(subject="A"), crm_row(subject="B")])
    assert first.record_key != second.record_key
    assert first.source_id == second.source_id == "CRM-T1"
    assert [i.code for i in first.issues] == ["DUPLICATE_SOURCE_ID"]
    assert [i.code for i in second.issues] == ["DUPLICATE_SOURCE_ID"]


def test_identical_records_keep_their_multiplicity() -> None:
    row = crm_row(crm_id=None)
    records = build_raw_records(CRM_SPEC, [row, dict(row), dict(row)])
    assert [r.record_key for r in records] == [
        f"crm~{fingerprint(row)}#1", f"crm~{fingerprint(row)}#2", f"crm~{fingerprint(row)}#3"]
    assert all("IDENTICAL_RECORD_REPEATED" in [i.code for i in r.issues] for r in records)


def test_record_keys_do_not_depend_on_input_order() -> None:
    rows = [crm_row(crm_id=f"CRM-{i}", subject=f"S{i}") for i in range(10)]
    rows += [crm_row(crm_id=None, subject="no id"), crm_row(crm_id="DUP", subject="x"),
             crm_row(crm_id="DUP", subject="y"), "not an object"]
    baseline = normalize_sources(rows, [], settings())

    for seed in range(20):
        shuffled = rows[:]
        random.Random(seed).shuffle(shuffled)
        result = normalize_sources(shuffled, [], settings())
        # Identical content and keys; only the diagnostic `position` may differ.
        strip = {"position"}
        assert ([r.model_dump(exclude=strip) for r in result.crm_records]
                == [r.model_dump(exclude=strip) for r in baseline.crm_records])
        assert ([u.model_dump(exclude=strip) for u in result.unprocessable_records]
                == [u.model_dump(exclude=strip) for u in baseline.unprocessable_records])


def test_raw_records_are_preserved_and_not_mutated() -> None:
    import copy

    crm_rows = [crm_row(meeting_date="03-15/2025", notes="", client_name="Multiple")]
    calendar_rows = [calendar_row(attendees=["x[at]example.com", "external-guests"])]
    originals = copy.deepcopy((crm_rows, calendar_rows))
    result = normalize_sources(crm_rows, calendar_rows, settings())

    assert (crm_rows, calendar_rows) == originals  # inputs untouched
    assert result.crm_records[0].raw == originals[0][0]
    assert result.calendar_records[0].raw == originals[1][0]

    # The output shares no objects with the input: editing it cannot reach the original.
    result.calendar_records[0].raw["attendees"].append("changed@example.com")
    assert calendar_rows == originals[1]


def test_health_counts_partition_and_overlap() -> None:
    """normalized + unprocessable == loaded (a partition). with_warnings and with_errors
    may overlap each other; clean + records-with-any-issue == loaded."""
    rows = [
        crm_row(crm_id="C1"),                                     # clean
        crm_row(crm_id="C2", notes=""),                            # warning only
        crm_row(crm_id="C3", meeting_date="not a date"),           # error only
        crm_row(crm_id="C4", meeting_date="03/04/2025", notes=""),  # warning + error
        "not an object",                                           # unprocessable (error)
    ]
    s = normalize_sources(rows, [], settings()).summaries[0]
    assert (s.records_loaded, s.normalized, s.unprocessable) == (5, 4, 1)
    assert (s.clean, s.with_warnings, s.with_errors) == (1, 2, 3)
    assert (s.warning_count, s.error_count) == (2, 3)
