"""REST API tests on synthetic data (no dependency on the supplied dataset)."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from tests.factories import calendar_row, crm_row

CRM_ROWS: list[Any] = [
    crm_row(crm_id="A"),                                                         # matches K1
    crm_row(crm_id="B", client_name="Nobody Known", meeting_time="09:00"),       # CRM only
    crm_row(crm_id="C", status="Cancelled", meeting_date="2025-03-11"),          # matches K3: disputed
    crm_row(crm_id="D", client_name="Zed Zero", relationship_owner="Alan Turing",
            meeting_date="2025-03-12", meeting_time=None),                       # date-only, CRM only
    crm_row(crm_id="E", client_name="Eve Example", meeting_date="2025-03-12", meeting_time="10:00"),
    "bad entry",                                                                 # unprocessable
]
CAL_ROWS: list[Any] = [
    calendar_row(event_id="K1"),
    calendar_row(event_id="K2", title="Ada - Q1 Update", start_time="2025-03-10T14:30:00",
                 end_time="2025-03-10T15:30:00"),                               # duplicate of K1
    calendar_row(event_id="K3", start_time="2025-03-11T14:00:00", end_time="2025-03-11T15:00:00"),
]


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    import json

    data_dir: Path = tmp_path_factory.mktemp("data")
    (data_dir / "crm_events.json").write_text(json.dumps(CRM_ROWS), encoding="utf-8")
    (data_dir / "calendar_events.json").write_text(json.dumps(CAL_ROWS), encoding="utf-8")
    app = create_app(load_settings({"DATA_DIR": str(data_dir), "STATIC_DIR": str(data_dir / "none")}))
    with TestClient(app) as test_client:
        yield test_client


def items(client: TestClient, query: str = "") -> list[dict]:
    response = client.get(f"/api/meetings?page_size=100{'&' + query if query else ''}")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def ids(rows: list[dict]) -> list[str]:
    return [r["id"] for r in rows]


def by_source(rows: list[dict], source_id: str) -> dict:
    return next(r for r in rows if source_id in r["source_ids"].values())


# ---- list ------------------------------------------------------------------------------------------

def test_list_response_shape(client: TestClient) -> None:
    body = client.get("/api/meetings").json()
    assert set(body) == {"items", "pagination", "applied_filters", "total_meetings"}
    assert body["total_meetings"] == len(body["items"]) == body["pagination"]["total_items"] == 6  # 8 records, 2 merged pairs
    assert body["applied_filters"] == {"sort": "start"}
    for item in body["items"]:
        assert "source_records" not in item and "fields" not in item  # compact: no raw records


def test_list_item_values(client: TestClient) -> None:
    rows = items(client)
    a = by_source(rows, "A")
    assert (a["composition"], a["source_ids"], a["match_confidence"]) == ("matched", {"crm": "A", "calendar": "K1"}, "high")
    assert (a["title"], a["client_name"], a["start_time"], a["end_time"]) == (
        "Analytical Engines - Quarterly Review", "Ada Lovelace", "14:00", "15:00")
    assert a["modality"] == "virtual" and a["conflict_count"] == 1  # location conflict
    c = by_source(rows, "C")
    assert (c["status"], c["status_disputed"]) == (None, True)
    d = by_source(rows, "D")
    assert (d["composition"], d["start_time"], d["match_score"], d["match_confidence"]) == ("crm_only", None, None, None)


def test_date_only_meeting_sorts_after_timed_meeting_on_the_same_day(client: TestClient) -> None:
    rows = items(client)
    order = [r["source_ids"]["crm"] or r["source_ids"]["calendar"] for r in rows]
    assert order.index("E") < order.index("D")  # E 10:00, D no time, both 2025-03-12
    descending = [r["source_ids"]["crm"] or r["source_ids"]["calendar"] for r in items(client, "sort=-start")]
    assert descending[:2] == ["E", "D"]  # latest date first; date-only still after timed
    titles = [r["title"] for r in items(client, "sort=title")]
    assert titles == sorted(titles, key=str.casefold)


# ---- filters ------------------------------------------------------------------------------------------

FILTERS: list[tuple[str, Callable[[dict], bool]]] = [
    ("composition=matched", lambda r: r["composition"] == "matched"),
    ("composition=crm_only", lambda r: r["composition"] == "crm_only"),
    ("composition=calendar_only", lambda r: r["composition"] == "calendar_only"),
    ("status=disputed", lambda r: r["status_disputed"]),
    ("status=confirmed", lambda r: r["status"] == "confirmed"),
    ("status=cancelled", lambda r: r["status"] == "cancelled"),
    ("status=unknown", lambda r: r["status"] is None and not r["status_disputed"]),
    ("classification=client", lambda r: r["classification"] == "client"),
    ("owner=ALAN TURING", lambda r: r["relationship_owner"] == "Alan Turing"),
    ("date_from=2025-03-11", lambda r: r["date"] is not None and r["date"] >= "2025-03-11"),
    ("date_to=2025-03-10", lambda r: r["date"] is not None and r["date"] <= "2025-03-10"),
    ("confidence=high", lambda r: r["match_confidence"] == "high"),
    ("confidence=none", lambda r: r["match_confidence"] is None),
    ("has_conflicts=true", lambda r: r["conflict_count"] > 0),
    ("has_conflicts=false", lambda r: r["conflict_count"] == 0),
    ("has_possible_match=true", lambda r: r["has_possible_match"]),
    ("has_duplicate=true", lambda r: r["has_possible_duplicate"]),
    ("has_issues=true", lambda r: r["warning_count"] + r["error_count"] > 0),
]


@pytest.mark.parametrize("query,predicate", FILTERS, ids=[f[0] for f in FILTERS])
def test_each_filter_selects_exactly_the_matching_meetings(client: TestClient, query: str, predicate: Callable) -> None:
    everything = items(client)
    assert ids(items(client, query)) == [r["id"] for r in everything if predicate(r)]


def test_filters_select_something_where_expected(client: TestClient) -> None:
    assert [r["source_ids"]["crm"] for r in items(client, "status=disputed")] == ["C"]
    assert {r["source_ids"]["calendar"] for r in items(client, "has_duplicate=true")} == {"K1", "K2"}
    assert [r["source_ids"]["crm"] for r in items(client, "date_from=2025-03-12&date_to=2025-03-12")] == ["E", "D"]


def test_combined_filters_use_and_semantics(client: TestClient) -> None:
    a = set(ids(items(client, "composition=matched")))
    b = set(ids(items(client, "has_conflicts=true")))
    assert set(ids(items(client, "composition=matched&has_conflicts=true"))) == a & b
    assert items(client, "composition=crm_only&has_duplicate=true") == []


def test_search_is_case_insensitive_and_covers_several_fields(client: TestClient) -> None:
    assert ids(items(client, "q=ADA")) == ids(items(client, "q=ada")) != []
    assert [r["source_ids"]["crm"] for r in items(client, "q=zed zero")] == ["D"]  # client name
    assert ids(items(client, "q=k3")) == ids(items(client, "q=K3"))  # source id
    body = client.get("/api/meetings?q=no-such-text").json()
    assert body["items"] == [] and body["pagination"]["total_items"] == 0 and body["pagination"]["total_pages"] == 0


# ---- pagination ------------------------------------------------------------------------------------------

def test_pagination_has_no_repeats_or_gaps(client: TestClient) -> None:
    full = ids(items(client))
    seen: list[str] = []
    page = 1
    while True:
        body = client.get(f"/api/meetings?page_size=2&page={page}").json()
        if not body["items"]:
            break
        assert body["pagination"]["total_pages"] == 3 and body["pagination"]["total_items"] == 6
        seen += ids(body["items"])
        page += 1
    assert seen == full and page == 4
    assert client.get("/api/meetings?page=99").json()["items"] == []  # past the end: empty, not an error


@pytest.mark.parametrize("query,fragment", [
    ("page=0", "greater than or equal to 1"),
    ("page_size=0", "greater than or equal to 1"),
    ("page_size=101", "less than or equal to 100"),
    ("status=maybe", "Input should be"),
    ("composition=both", "Input should be"),
    ("date_from=03/10/2025", "valid date"),
    ("has_conflicts=perhaps", "valid boolean"),
    ("sort=random", "Input should be"),
    ("q=", "at least 1 character"),
    ("stauts=disputed", "Unknown query parameter(s): stauts"),
    ("status=confirmed&status=tentative", "more than once: status"),
    ("date_from=2025-03-12&date_to=2025-03-10", "date_from must be on or before date_to"),
])
def test_invalid_query_parameters_are_client_errors(client: TestClient, query: str, fragment: str) -> None:
    response = client.get(f"/api/meetings?{query}")
    assert response.status_code == 422 and fragment in response.text


# ---- detail ------------------------------------------------------------------------------------------------

def test_detail_has_provenance_evidence_and_original_records(client: TestClient) -> None:
    meeting_id = by_source(items(client), "A")["id"]
    detail = client.get(f"/api/meetings/{meeting_id}").json()
    assert detail["composition"] == "matched"
    location = detail["fields"]["location"]
    assert location["agreement"] == "conflict" and location["needs_review"] is True
    assert location["values"]["crm"]["raw"] == "HQ - Room 1"
    assert location["values"]["calendar"]["normalized"]["platform"] == "zoom"
    signals = {s["name"]: s for s in detail["match"]["pair"]["signals"]}
    assert set(signals) == {"participant", "time", "title", "owner", "location"}
    assert signals["participant"]["weight"] == 35 and signals["location"]["evidence"] == "negative"
    assert detail["match"]["pair"]["coverage"] == 100.0
    raws = {r["source"]: r["raw"] for r in detail["source_records"]}
    assert raws == {"crm": CRM_ROWS[0], "calendar": CAL_ROWS[0]}
    start = detail["fields"]["start"]["values"]["calendar"]["normalized"]
    assert start["instant_utc"] == "2025-03-10T18:00:00Z" and start["wall_time"] == "14:00:00"


def test_disputed_status_detail(client: TestClient) -> None:
    detail = client.get(f"/api/meetings/{by_source(items(client), 'C')['id']}").json()
    status = detail["fields"]["status"]
    assert (status["value"], status["disputed"], status["agreement"]) == (None, True, "conflict")
    assert "creation time" in status["dispute_reason"]
    assert {k: v["raw"] for k, v in status["values"].items()} == {"crm": "Cancelled", "calendar": "confirmed"}


def test_relationships_resolve_to_real_meetings(client: TestClient) -> None:
    for item in items(client):
        detail = client.get(f"/api/meetings/{item['id']}").json()
        link_ids = {link["relationship_id"] for link in detail["links"]}
        rel_ids = ({r["relationship_id"] for r in detail["possible_match_relationships"]}
                   | {d["relationship_id"] for d in detail["duplicate_relationships"]})
        assert link_ids == rel_ids
        for related in detail["related_meetings"]:
            assert client.get(f"/api/meetings/{related['id']}").status_code == 200
        for link in detail["links"]:
            assert link["other_meeting_id"] in {r["id"] for r in detail["related_meetings"]}


def test_unknown_meeting_is_404(client: TestClient) -> None:
    response = client.get("/api/meetings/mtg_does_not_exist")
    assert response.status_code == 404 and response.json() == {"detail": "Meeting 'mtg_does_not_exist' not found."}


# ---- summary and issues ----------------------------------------------------------------------------------------

def test_summary_matches_reconciliation_and_counts_relationships_once(client: TestClient) -> None:
    summary = client.get("/api/summary").json()
    result = client.app.state.result  # type: ignore[attr-defined]
    rec = result.reconciliation
    assert summary["records"]["total"] == 9 and summary["records"]["unprocessable"] == 1
    assert summary["meetings"]["total"] == len(rec.meetings) == len(items(client))
    assert summary["relationships"] == {"possible_matches": len(rec.possible_matches), "duplicates": len(rec.duplicates)}
    links = sum(len(m.links) for m in rec.meetings)
    assert links == 2 * (summary["relationships"]["possible_matches"] + summary["relationships"]["duplicates"])
    assert summary["meetings"]["disputed_cancellations"] == 1
    assert summary["meetings"]["with_conflicts"] == sum(1 for r in items(client) if r["conflict_count"])
    assert sum(summary["matching"]["confidence"].values()) == summary["meetings"]["matched"]


def test_issues_include_unprocessable_records_with_original_content(client: TestClient) -> None:
    body = client.get("/api/issues").json()
    [bad] = body["unprocessable_records"]
    assert bad["raw"] == "bad entry" and bad["issues"][0]["code"] == "NOT_AN_OBJECT"
    error = next(e for e in body["processing_errors"] if e["code"] == "NOT_AN_OBJECT")
    assert (error["severity"], error["meeting_id"], error["source_id"]) == ("error", None, None)
    warning = next(e for e in body["data_quality_warnings"] if e["code"] == "MISSING_TIME")
    assert warning["source_id"] == "D" and warning["field"] == "meeting_time"
    assert client.get(f"/api/meetings/{warning['meeting_id']}").status_code == 200


# ---- routing, errors, immutability -----------------------------------------------------------------------------

def test_unknown_api_routes_and_methods_return_json_errors(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404 and response.json()["detail"] == "No API endpoint at /api/does-not-exist."
    assert client.post("/api/meetings").status_code == 405
    assert client.get("/api/summary?x=1").status_code == 422


def test_requests_do_not_mutate_in_memory_results(client: TestClient) -> None:
    result = client.app.state.result  # type: ignore[attr-defined]
    before = result.model_dump()
    for path in ["/api/meetings", "/api/meetings?q=ada&sort=title", "/api/summary", "/api/issues", "/api/health"]:
        client.get(path)
    for item in items(client):
        client.get(f"/api/meetings/{item['id']}")
    assert result.model_dump() == before


def test_health_is_unchanged(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert set(body) == {"status", "service", "version", "generated_at", "components", "settings", "sources",
                         "matching", "reconciliation"}
    assert all(v == "ok" for v in body["components"].values())
