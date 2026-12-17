"""API: health endpoint, startup behaviour, settings, and static frontend serving."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import ConfigError, load_settings
from app.ingestion import IngestionError
from app.main import create_app
from tests.factories import calendar_row, crm_row


def make_client(data_dir: Path, static_dir: Path | None = None, **env: str) -> TestClient:
    settings = load_settings({
        "DATA_DIR": str(data_dir),
        "STATIC_DIR": str(static_dir or data_dir / "no-build"),
        **env,
    })
    return TestClient(create_app(settings))


def test_health_reports_implemented_and_unimplemented_components(write_data) -> None:
    data_dir = write_data(crm=[crm_row(), "bad entry"], calendar=[calendar_row(attendees=[])])
    with make_client(data_dir) as client:  # `with` runs the startup (lifespan) code
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["components"] == {
        "api": "ok", "ingestion": "ok", "normalization": "ok", "matching": "ok",
        "duplicate_detection": "ok", "reconciliation": "ok",
    }
    # The calendar row has an empty attendee list, so the client's identity cannot be
    # confirmed (participant evidence unavailable) and no automatic match is made.
    matching = body["matching"]
    assert (matching["crm_considered"], matching["calendar_considered"]) == (1, 1)
    assert (matching["accepted"], matching["unmatched_crm"], matching["unmatched_calendar"]) == (0, 1, 1)
    reconciliation = body["reconciliation"]
    # 3 file entries: 2 processable (each its own single-source meeting) + 1 unprocessable.
    assert (reconciliation["source_records_total"], reconciliation["processable_records"],
            reconciliation["unprocessable_records"]) == (3, 2, 1)
    assert (reconciliation["meetings_total"], reconciliation["crm_only"], reconciliation["calendar_only"]) == (2, 1, 1)
    assert (reconciliation["processing_errors"], reconciliation["data_quality_warnings"]) == (1, 1)
    assert body["settings"] == {"default_timezone": "America/New_York", "internal_domains": ["firma.com"]}
    crm, calendar = body["sources"]
    assert (crm["source"], crm["records_loaded"], crm["normalized"], crm["unprocessable"]) == ("crm", 2, 1, 1)
    assert crm["with_errors"] == 1  # the non-object entry
    assert (calendar["records_loaded"], calendar["with_warnings"]) == (1, 1)  # empty attendee list
    assert body["generated_at"]


def test_health_reflects_configured_settings(write_data) -> None:
    with make_client(write_data(), DEFAULT_TIMEZONE="Europe/London",
                     INTERNAL_DOMAINS=" B.com, a.com ,b.com") as client:
        settings = client.get("/api/health").json()["settings"]
    assert settings == {"default_timezone": "Europe/London", "internal_domains": ["a.com", "b.com"]}


def test_startup_fails_fast_when_a_data_file_is_missing(tmp_path: Path) -> None:
    with pytest.raises(IngestionError, match="not found"):
        with make_client(tmp_path):
            pass


def test_health_returns_503_if_startup_did_not_run(write_data) -> None:
    client = make_client(write_data())  # no `with`: lifespan never runs
    assert client.get("/api/health").status_code == 503


def test_invalid_timezone_fails_fast() -> None:
    with pytest.raises(ConfigError, match="not a valid IANA timezone"):
        load_settings({"DEFAULT_TIMEZONE": "Mars/Olympus_Mons"})


def test_empty_internal_domains_fails_fast() -> None:
    with pytest.raises(ConfigError, match="at least one domain"):
        load_settings({"INTERNAL_DOMAINS": " , "})


def test_compiled_frontend_is_served_and_api_takes_priority(write_data, tmp_path: Path) -> None:
    static_dir = tmp_path / "dist"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<h1>Event Sync Service</h1>", encoding="utf-8")
    with make_client(write_data(), static_dir=static_dir) as client:
        page = client.get("/")
        assert page.status_code == 200 and "Event Sync Service" in page.text
        assert client.get("/api/health").json()["status"] == "ok"


def test_unknown_api_route_returns_404(write_data) -> None:
    with make_client(write_data()) as client:
        assert client.get("/api/does-not-exist").status_code == 404
