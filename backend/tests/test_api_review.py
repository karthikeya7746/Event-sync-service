"""API contract and edge-case tests beyond the core route suite."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import app.main as main_module
from app.config import load_settings
from app.main import create_app
from tests.factories import calendar_row, crm_row
from tests.test_api import client, items  # noqa: F401  (shared synthetic fixture)


def make_client(tmp: Path, crm_rows: list[Any], cal_rows: list[Any], static: Path | None = None) -> TestClient:
    data = tmp / "data"
    data.mkdir(exist_ok=True)
    (data / "crm_events.json").write_text(json.dumps(crm_rows), encoding="utf-8")
    (data / "calendar_events.json").write_text(json.dumps(cal_rows), encoding="utf-8")
    return TestClient(create_app(load_settings({"DATA_DIR": str(data), "STATIC_DIR": str(static or tmp / "none")})))


# ---- filters -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("query", ["q=%20%20%20", "owner=%20%20"])
def test_whitespace_only_text_filters_are_rejected(client: TestClient, query: str) -> None:  # noqa: F811
    response = client.get(f"/api/meetings?{query}")
    assert response.status_code == 422 and "non-space character" in response.text


def test_false_valued_flags_are_applied_not_ignored(client: TestClient) -> None:  # noqa: F811
    everything = items(client)
    for flag, field in (("has_possible_match", "has_possible_match"), ("has_duplicate", "has_possible_duplicate")):
        false_ids = [r["id"] for r in items(client, f"{flag}=false")]
        assert false_ids == [r["id"] for r in everything if not r[field]]
        assert 0 < len(false_ids) < len(everything)
    no_issues = [r["id"] for r in items(client, "has_issues=false")]
    assert no_issues == [r["id"] for r in everything if r["warning_count"] + r["error_count"] == 0]


def test_owner_is_exact_and_search_trims_spaces(client: TestClient) -> None:  # noqa: F811
    assert items(client, "owner=alan") == []  # partial names do not match
    assert len(items(client, "owner=%20ALAN%20TURING%20")) == 1
    assert [r["id"] for r in items(client, "q=%20ada%20")] == [r["id"] for r in items(client, "q=ada")]


def test_date_boundaries_are_inclusive_and_missing_dates_never_match(client: TestClient) -> None:  # noqa: F811
    one_day = items(client, "date_from=2025-03-11&date_to=2025-03-11")
    assert [r["source_ids"]["crm"] for r in one_day] == ["C"]


def test_unknown_status_excludes_disputed(client: TestClient) -> None:  # noqa: F811
    assert all(not r["status_disputed"] for r in items(client, "status=unknown"))
    assert [r["source_ids"]["crm"] for r in items(client, "status=disputed")] == ["C"]


# ---- sorting and pagination ---------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def tie_client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    rows = [crm_row(crm_id=f"T{i}", client_name=f"Client Number{i}", subject="Same Title") for i in (3, 1, 2)]
    rows += [crm_row(crm_id="DATEONLY", client_name="Date Only", meeting_time=None, subject="Same Title"),
             crm_row(crm_id="NODATE", client_name="No Date", meeting_date="??", subject="Same Title"),
             crm_row(crm_id="LATER", client_name="Later Day", meeting_date="2025-03-11", subject="Another")]
    with make_client(tmp_path_factory.mktemp("ties"), rows, []) as c:
        yield c


def crm_order(c: TestClient, query: str) -> list[str]:
    return [r["source_ids"]["crm"] for r in items(c, query)]


def test_sorting_ties_missing_dates_and_date_only(tie_client: TestClient) -> None:
    def id_of(crm_id: str) -> str:
        return next(r["id"] for r in items(tie_client) if r["source_ids"]["crm"] == crm_id)

    same_slot = sorted(["T1", "T2", "T3"], key=id_of)  # identical date and time: meeting id decides
    assert crm_order(tie_client, "sort=start") == [*same_slot, "DATEONLY", "LATER", "NODATE"]
    assert crm_order(tie_client, "sort=-start") == ["LATER", *same_slot, "DATEONLY", "NODATE"]
    by_title = crm_order(tie_client, "sort=title")
    assert by_title[0] == "LATER" and sorted(by_title[1:], key=id_of) == by_title[1:]  # equal titles: by id
    no_date = next(r for r in items(tie_client) if r["source_ids"]["crm"] == "NODATE")
    assert (no_date["date"], no_date["start_time"]) == (None, None)  # nothing invented


def test_exact_page_boundaries_and_filtered_metadata(tie_client: TestClient) -> None:
    exact = tie_client.get("/api/meetings?page_size=6").json()["pagination"]
    assert (exact["total_items"], exact["total_pages"]) == (6, 1)
    split = tie_client.get("/api/meetings?page_size=3&page=2").json()
    assert split["pagination"]["total_pages"] == 2 and len(split["items"]) == 3
    assert tie_client.get("/api/meetings?page_size=3&page=3").json()["items"] == []
    filtered = tie_client.get("/api/meetings?q=same%20title&page_size=2&page=2").json()
    assert filtered["pagination"] == {"page": 2, "page_size": 2, "total_items": 5, "total_pages": 3}
    assert filtered["total_meetings"] == 6
    empty = tie_client.get("/api/meetings?q=nothing-here").json()["pagination"]
    assert (empty["total_items"], empty["total_pages"]) == (0, 0)


# ---- serialization and semantics -----------------------------------------------------------------------------

def test_malformed_entries_and_values_serialize(tmp_path: Path) -> None:
    crm_rows = [crm_row(client_name="TBD", client_company="Unknown", relationship_owner="Unknown"), 42, None, ["x"]]
    with make_client(tmp_path, crm_rows, [calendar_row(start_time="2025-03-10T18:00:00Z", end_time=None)]) as c:
        issues = c.get("/api/issues").json()
        assert sorted(json.dumps(u["raw"]) for u in issues["unprocessable_records"]) == ['42', '["x"]', 'null']
        assert {e["code"] for e in issues["processing_errors"]} == {"NOT_AN_OBJECT"}
        crm_item = next(r for r in items(c) if r["source_ids"]["crm"])
        assert (crm_item["client_name"], crm_item["client_company"], crm_item["relationship_owner"]) == (None, None, None)
        cal_item = next(r for r in items(c) if r["source_ids"]["calendar"])
        detail = c.get(f"/api/meetings/{cal_item['id']}").json()
        start = detail["fields"]["start"]["values"]["calendar"]
        assert start["raw"] == "2025-03-10T18:00:00Z" and start["normalized"]["instant_utc"] == "2025-03-10T18:00:00Z"
        assert start["normalized"]["source_utc_offset"] == "+00:00" and detail["fields"]["end"]["value"] is None


def test_list_modality_comes_from_the_displayed_location(client: TestClient) -> None:  # noqa: F811
    for item in items(client):
        location = client.get(f"/api/meetings/{item['id']}").json()["fields"]["location"]
        if location["value_source"]:
            assert item["modality"] == location["values"][location["value_source"]]["normalized"]["modality"]
            assert item["location"] == location["value"]


def test_issue_references_resolve(client: TestClient) -> None:  # noqa: F811
    body = client.get("/api/issues").json()
    for entry in body["data_quality_warnings"] + body["processing_errors"]:
        if entry["meeting_id"] is None:
            assert entry["record_key"] in {u["record_key"] for u in body["unprocessable_records"]}
        else:
            detail = client.get(f"/api/meetings/{entry['meeting_id']}").json()
            assert entry["record_key"] in {r["record_key"] for r in detail["source_records"]}


def test_summary_filter_options(client: TestClient) -> None:  # noqa: F811
    options = client.get("/api/summary").json()["filter_options"]
    assert options["owners"] == ["Alan Turing", "Grace Hopper"]
    assert (options["earliest_date"], options["latest_date"]) == ("2025-03-10", "2025-03-12")


# ---- read-only behaviour -----------------------------------------------------------------------------------------

def test_responses_share_no_objects_with_stored_results(client: TestClient) -> None:  # noqa: F811
    index = client.app.state.api_index  # type: ignore[attr-defined]
    before = (index.result.model_dump(), [i.model_dump() for i in index.items],
              index.summary.model_dump(), index.issues.model_dump())

    detail = index.detail(index.items[0].id)
    detail.fields["title"].values.clear()
    detail.source_records[0].raw["changed"] = True
    if detail.related_meetings:
        detail.related_meetings.clear()
    with pytest.raises(ValidationError):
        index.items[0].title = "changed"  # list items are frozen
    from app.api.routes import get_issues, get_summary

    class FakeRequest:
        app = client.app  # type: ignore[attr-defined]
        query_params: dict = {}

    summary = get_summary(FakeRequest())  # type: ignore[arg-type]
    summary.filter_options.owners.append("Someone Else")
    get_issues(FakeRequest()).data_quality_warnings.clear()  # type: ignore[arg-type]

    after = (index.result.model_dump(), [i.model_dump() for i in index.items],
             index.summary.model_dump(), index.issues.model_dump())
    assert after == before


def test_pipeline_runs_once_not_per_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    original = main_module.run_pipeline
    monkeypatch.setattr(main_module, "run_pipeline", lambda settings: calls.append(1) or original(settings))
    with make_client(tmp_path, [crm_row()], [calendar_row()]) as c:
        first = c.get("/api/meetings").json()
        for _ in range(5):
            assert c.get("/api/meetings").json() == first  # repeated requests: identical results
        c.get("/api/summary")
    assert calls == [1]


# ---- HTTP behaviour with a frontend mounted --------------------------------------------------------------------------

def test_http_behaviour_with_frontend_mounted(tmp_path: Path) -> None:
    static = tmp_path / "dist"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (static / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    with make_client(tmp_path, [crm_row()], [calendar_row()], static=static) as c:
        assert c.get("/").text == "<html>app</html>"
        assert c.get("/assets/app.js").status_code == 200
        missing_asset = c.get("/assets/missing.js")
        assert missing_asset.status_code == 404 and "<html" not in missing_asset.text
        for path in ("/api/nope", "/api/", "/api/meetings/x/y"):
            response = c.get(path)
            assert response.status_code == 404 and response.headers["content-type"] == "application/json"
        head = c.head("/api/meetings")
        assert head.status_code == 405 and head.headers["allow"] == "GET"
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            response = c.request(method, "/api/meetings")
            assert response.status_code == 405 and response.json() == {"detail": "Method Not Allowed"}
        assert c.get("/docs").status_code == 200
        paths = c.get("/openapi.json").json()["paths"]
        assert sorted(paths) == ["/api/health", "/api/issues", "/api/meetings", "/api/meetings/{meeting_id}",
                                 "/api/summary"]
        assert all(set(ops) == {"get"} for ops in paths.values())
