"""Orchestrates the processing stages: ingest -> normalize -> match -> duplicates -> reconcile.

`normalize_sources` is a pure function of its inputs (no files, no HTTP), which
makes it easy to test. `load_and_normalize` adds file reading.

Run `python3 -m app.pipeline` from backend/ to print a normalization and matching
report for the real data.
"""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel

from app.config import Settings, load_settings
from app.duplicates import detect_duplicates
from app.ingestion import SOURCES, SourceSpec, build_raw_records, read_json_array
from app.models import (
    NormalizationResult,
    NormalizedCalendarRecord,
    NormalizedCrmRecord,
    RawRecord,
    SourceSummary,
    UnprocessableRecord,
)
from app.matching.assignment import match_records
from app.matching.models import MatchingResult
from app.normalization.calendar import flag_mixed_timezone_styles, normalize_calendar_record
from app.normalization.crm import normalize_crm_record
from app.reconciliation.build import build_reconciliation
from app.reconciliation.models import ReconciliationResult

_SPECS = {spec.name: spec for spec in SOURCES}


def _unprocessable(raw: RawRecord) -> UnprocessableRecord:
    return UnprocessableRecord(source=raw.source, record_key=raw.record_key,
                               position=raw.position, raw=raw.data, issues=raw.issues)


def _summary(spec: SourceSpec, loaded: int, records: list[Any],
             unprocessable: list[UnprocessableRecord]) -> SourceSummary:
    everything = [*records, *unprocessable]
    has_warning = [any(i.kind == "data_quality_warning" for i in r.issues) for r in everything]
    has_error = [any(i.kind == "processing_error" for i in r.issues) for r in everything]
    return SourceSummary(
        source=spec.name,
        file=spec.filename,
        records_loaded=loaded,
        normalized=len(records),
        unprocessable=len(unprocessable),
        clean=sum(1 for r in everything if not r.issues),
        with_warnings=sum(has_warning),
        with_errors=sum(has_error),
        warning_count=sum(1 for r in everything for i in r.issues if i.kind == "data_quality_warning"),
        error_count=sum(1 for r in everything for i in r.issues if i.kind == "processing_error"),
    )


def normalize_sources(crm_rows: list[Any], calendar_rows: list[Any], settings: Settings) -> NormalizationResult:
    crm_raw = build_raw_records(_SPECS["crm"], crm_rows)
    cal_raw = build_raw_records(_SPECS["calendar"], calendar_rows)

    crm_records = [normalize_crm_record(r, settings) for r in crm_raw if r.is_object]
    cal_records = [normalize_calendar_record(r, settings) for r in cal_raw if r.is_object]
    flag_mixed_timezone_styles(cal_records)
    crm_bad = [_unprocessable(r) for r in crm_raw if not r.is_object]
    cal_bad = [_unprocessable(r) for r in cal_raw if not r.is_object]

    # Sort by record key so the output does not depend on the order of the input files.
    def by_key(record: Any) -> str:
        return record.record_key

    return NormalizationResult(
        generated_at=datetime.now(timezone.utc),
        crm_records=sorted(crm_records, key=by_key),
        calendar_records=sorted(cal_records, key=by_key),
        unprocessable_records=sorted([*crm_bad, *cal_bad], key=by_key),
        summaries=[
            _summary(_SPECS["crm"], len(crm_rows), crm_records, crm_bad),
            _summary(_SPECS["calendar"], len(calendar_rows), cal_records, cal_bad),
        ],
    )


def load_and_normalize(settings: Settings) -> NormalizationResult:
    """Read both files (raises IngestionError on file-level problems), then normalize."""
    crm_rows = read_json_array(settings.data_dir / _SPECS["crm"].filename, "crm")
    calendar_rows = read_json_array(settings.data_dir / _SPECS["calendar"].filename, "calendar")
    return normalize_sources(crm_rows, calendar_rows, settings)


class PipelineResult(BaseModel):
    normalization: NormalizationResult
    matching: MatchingResult
    reconciliation: ReconciliationResult  # unified meetings + relationships (duplicates inside)


def run_pipeline(settings: Settings) -> PipelineResult:
    """Everything the service computes at startup (file problems raise IngestionError)."""
    normalization = load_and_normalize(settings)
    matching = match_records(normalization.crm_records, normalization.calendar_records)
    # Duplicate detection runs AFTER matching and never changes matching decisions.
    duplicates = detect_duplicates(normalization.crm_records, normalization.calendar_records)
    reconciliation = build_reconciliation(normalization, matching, duplicates)
    return PipelineResult(normalization=normalization, matching=matching, reconciliation=reconciliation)


def _print_matching(matching: MatchingResult) -> None:
    print("\n" + str(matching.summary))
    for a in matching.accepted:
        print("\n".join(["", f"ACCEPTED ({a.confidence})", *a.explanation]))
    for p in matching.possible:
        print("\n".join(["", "POSSIBLE", *p.explanation]))
    print()
    for u in matching.unmatched:
        print(f"UNMATCHED {u.source:8} {u.source_id or u.record_key:10} {u.reason}")
    for e in matching.excluded:
        print(f"EXCLUDED  {e.source:8} {e.source_id or e.record_key:10} {e.reason}")


def _print_reconciliation(result: ReconciliationResult) -> None:
    print("\n" + result.summary.model_dump_json(indent=2))
    for d in result.duplicates:
        print(f"\nDUPLICATE ({d.certainty}) {d.source_ids}: {d.explanation}")
        for difference in d.differences:
            print(f"  - {difference}")
    print("\nMEETINGS")
    for m in result.meetings:
        ids = "+".join(sr.source_id or sr.record_key for sr in m.source_records)
        start = m.fields["start"].value or {}
        conf = m.match.confidence if m.match else "-"
        flags = "".join(c for c, on in (("C", m.flags.has_conflicts), ("D", m.flags.status_disputed),
                                        ("P", m.flags.has_possible_match), ("U", m.flags.has_possible_duplicate)) if on)
        print(f"{m.id} {ids:20} {start.get('date')} {start.get('time') or '--:--'} "
              f"status={m.fields['status'].value} conf={conf} conflicts={m.conflict_count} [{flags}] "
              f"{m.fields['title'].value}")


def _print_report(result: NormalizationResult) -> None:
    for s in result.summaries:
        print(f"{s.source:9} loaded={s.records_loaded} normalized={s.normalized} "
              f"unprocessable={s.unprocessable} clean={s.clean} with_warnings={s.with_warnings} "
              f"with_errors={s.with_errors} warnings={s.warning_count} errors={s.error_count}")
    print()
    for issue in sorted(result.all_issues(), key=lambda i: (i.record_key, i.code)):
        kind = "ERROR  " if issue.kind == "processing_error" else "warning"
        print(f"{kind} {issue.record_key:22} {issue.code:28} {issue.field or '-':18} {issue.message}")


if __name__ == "__main__":
    pipeline_result = run_pipeline(load_settings())
    _print_report(pipeline_result.normalization)
    _print_matching(pipeline_result.matching)
    _print_reconciliation(pipeline_result.reconciliation)
