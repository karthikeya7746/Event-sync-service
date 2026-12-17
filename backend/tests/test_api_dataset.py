"""API on the supplied data/ files.

Part 1: invariants (API == pipeline results). Part 2: provisional review expectations.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_DATA_DIR, load_settings
from app.main import create_app


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    app = create_app(load_settings({"DATA_DIR": str(DEFAULT_DATA_DIR), "STATIC_DIR": "/nonexistent"}))
    with TestClient(app) as test_client:
        yield test_client


def source_ids(rows: list[dict]) -> set[str]:
    return {sid for r in rows for sid in r["source_ids"].values() if sid}


# ---- Part 1: invariants ---------------------------------------------------------------------------------

def test_api_counts_equal_pipeline_counts(client: TestClient) -> None:
    rec = client.app.state.result.reconciliation  # type: ignore[attr-defined]
    summary = client.get("/api/summary").json()
    listed = client.get("/api/meetings?page_size=100").json()
    assert listed["total_meetings"] == summary["meetings"]["total"] == rec.summary.meetings_total
    assert summary["field_findings"]["conflicts"] == rec.summary.conflicts_total
    assert summary["relationships"]["possible_matches"] == rec.summary.possible_match_relationships
    warnings = client.get("/api/issues").json()["data_quality_warnings"]
    assert len(warnings) == summary["issues"]["data_quality_warnings"]


def test_every_source_record_reachable_through_the_api(client: TestClient) -> None:
    rows = client.get("/api/meetings?page_size=100").json()["items"]
    result = client.app.state.result  # type: ignore[attr-defined]
    expected = {r.source_id for r in [*result.normalization.crm_records, *result.normalization.calendar_records]}
    assert source_ids(rows) == expected


# ---- Part 2: provisional review expectations -----------------------------------------------------------------

def test_provisional_list_views(client: TestClient) -> None:
    def get(query: str) -> list[dict]:
        return client.get(f"/api/meetings?page_size=100&{query}").json()["items"]

    assert len(get("")) == 27
    assert len(get("composition=matched")) == 15
    assert source_ids(get("composition=crm_only")) == {
        "CRM-1003", "CRM-1010", "CRM-1013", "CRM-1019", "CRM-1020"}
    assert source_ids(get("composition=calendar_only")) == {
        "CAL-A3", "CAL-A6", "CAL-A11", "CAL-A14", "CAL-A18", "CAL-A19", "CAL-A22"}
    assert source_ids(get("has_conflicts=true")) == {"CRM-1002", "CAL-A2", "CRM-1004", "CAL-A4",
                                                     "CRM-1009", "CAL-A10", "CRM-1016", "CAL-A17"}
    assert source_ids(get("status=disputed")) == {"CRM-1009", "CAL-A10"}
    assert source_ids(get("has_duplicate=true")) == {"CRM-1005", "CAL-A5", "CAL-A6"}
    # Possible matches: Pinnacle rival + LPAC + QBR (internal title gate).
    assert source_ids(get("has_possible_match=true")) == {
        "CRM-1005", "CAL-A5", "CAL-A6", "CRM-1013", "CAL-A14", "CRM-1019", "CAL-A22"}
    # "pinnacle" appears in the Pinnacle titles and in attendee kevin.obrien@pinnaclegp.com (dinner).
    assert source_ids(get("q=pinnacle")) == {"CRM-1005", "CAL-A5", "CAL-A6", "CRM-1017", "CAL-A20"}

    by_crm = {i["source_ids"].get("crm"): i for i in get("has_conflicts=true")}
    assert by_crm["CRM-1002"]["conflict_fields"] == ["location"]
    assert by_crm["CRM-1004"]["conflict_fields"] == ["start"]
    assert by_crm["CRM-1009"]["conflict_fields"] == ["status"]
    assert by_crm["CRM-1016"]["conflict_fields"] == ["start"]


# ---- routing with a compiled frontend mounted -----------------------------------------------------------------------

def test_unknown_api_route_is_json_even_with_frontend_mounted(tmp_path: Path) -> None:
    static = tmp_path / "dist"
    static.mkdir()
    (static / "index.html").write_text("<html>frontend</html>", encoding="utf-8")
    app = create_app(load_settings({"DATA_DIR": str(DEFAULT_DATA_DIR), "STATIC_DIR": str(static)}))
    with TestClient(app) as c:
        missing = c.get("/api/not-a-route")
        assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")
        assert c.get("/").text == "<html>frontend</html>"
        assert c.get("/openapi.json").json()["info"]["title"] == "Event Sync Service"
