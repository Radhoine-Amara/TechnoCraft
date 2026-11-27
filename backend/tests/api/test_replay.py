"""Historical replay (feature #3): `as_of` shows the dashboard as it was on a past day."""

from __future__ import annotations

from datetime import date, timedelta

import duckdb
import pytest
from fastapi.testclient import TestClient

from satim.api.main import create_app

# every table with a `day` column, i.e. everything that grows as days pass
DAILY_TABLES = (
    "transactions",
    "merchant_daily",
    "anomaly_scores",
    "anomaly_explanations",
    "labels",
)
REPLAYED = (
    "/api/v1/overview/kpis",
    "/api/v1/overview/kpis?from=2026-09-01",
    "/api/v1/overview/timeseries",
    "/api/v1/overview/timeseries?metric=reject_rate&from=2026-09-01",
    "/api/v1/overview/breakdown?by=channel",
    "/api/v1/overview/breakdown?by=merchant",
    "/api/v1/merchants?page_size=200",
    "/api/v1/merchants/M002/timeseries",
    "/api/v1/transactions?page_size=200",
    "/api/v1/anomalies?page_size=200",
    "/api/v1/anomalies?page_size=200&from=2026-09-01",
    "/api/v1/incidents?page_size=200",
    "/api/v1/incidents?page_size=200&status=Active",
)


def _sql(settings, query, params=(), write=False):
    con = duckdb.connect(str(settings.db_path), read_only=not write)
    try:
        return con.execute(query, list(params)).fetchall()
    finally:
        con.close()


@pytest.fixture
def recovered(client):
    """An incident that recovered later: as of its last flagged day it was still open."""
    items = client.get("/api/v1/incidents?page_size=200&status=Recovered").json()["items"]
    assert items, "fixture must contain a recovered incident"
    return items[0]


def _with(path: str, as_of: date) -> str:
    return f"{path}{'&' if '?' in path else '?'}as_of={as_of}"


def test_deleting_data_after_as_of_changes_nothing(client, api_settings, recovered):
    as_of = date.fromisoformat(recovered["end_day"])
    full = {p: client.get(_with(p, as_of)).json() for p in REPLAYED}
    incident = recovered["incident_id"]
    full_detail = client.get(f"/api/v1/incidents/{incident}?as_of={as_of}").json()

    for table in DAILY_TABLES:
        _sql(api_settings, f"DELETE FROM {table} WHERE CAST(day AS DATE) > ?", [as_of], True)
    with TestClient(create_app(api_settings)) as truncated:
        for path in REPLAYED:
            assert truncated.get(_with(path, as_of)).json() == full[path], path
            assert truncated.get(path).json() == full[path], f"{path} without as_of"
        assert truncated.get(f"/api/v1/incidents/{incident}").json() == full_detail


def test_recovered_incident_was_active_at_its_last_day(client, recovered):
    as_of = recovered["end_day"]
    then = client.get(f"/api/v1/incidents/{recovered['incident_id']}?as_of={as_of}").json()
    assert then["status"] == "Active" and then["phase"] == "ongoing"
    assert then["priority_components"]["urgency"] == 1.0


def test_default_window_ends_on_as_of(client):
    body = client.get("/api/v1/overview/kpis?as_of=2026-10-20").json()
    assert body["window"] == {"start": "2026-10-14", "end": "2026-10-20"}


def test_window_is_cut_at_as_of(client):
    body = client.get("/api/v1/overview/timeseries?from=2026-10-15&to=2026-11-13&as_of=2026-10-20")
    assert [p["t"] for p in body.json()["points"]][-1] == "2026-10-20"


def test_later_records_are_hidden(client, api_settings):
    (first_day,) = _sql(api_settings, "SELECT min(day)::DATE FROM anomaly_explanations")[0]
    as_of = first_day - timedelta(days=1)
    assert client.get(f"/api/v1/anomalies?as_of={as_of}").json()["total"] == 0
    assert client.get(f"/api/v1/incidents?as_of={as_of}").json()["total"] == 0
    later = client.get("/api/v1/anomalies?page_size=1").json()["items"][0]
    r = client.get(f"/api/v1/anomalies/{later['anomaly_id']}?as_of={as_of}")
    assert r.status_code == 404


def test_from_after_as_of_is_422(client):
    r = client.get("/api/v1/overview/kpis?from=2026-11-01&as_of=2026-10-20")
    assert r.status_code == 422 and r.headers["content-type"] == "application/problem+json"
