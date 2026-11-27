"""Live detection: a day is judged once it has ended, with the same engine as the official run."""

from __future__ import annotations

import csv

import duckdb
import pytest

KEY = {"X-API-Key": "live-demo-key"}
ANOMALIES = "/api/v1/live/anomalies"
CLOSE = "/api/v1/live/days/close"


def _test_rows(settings, days=None):
    with open(settings.raw_dir / "X_test_transactions.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    rows = [{k: v for k, v in r.items() if k != "source_row"} for r in rows]
    rows.sort(key=lambda r: r["transaction_date"])
    return [r for r in rows if days is None or r["transaction_date"][:10] in days]


def _stream(client, rows):
    for i in range(0, len(rows), 500):
        r = client.post(
            "/api/v1/live/transactions", json={"transactions": rows[i : i + 500]}, headers=KEY
        )
        assert r.status_code == 202, r.text


def _keys(items):
    return {(a["merchant_id"], a["day"], a["signal_type"], a["criticality"]) for a in items}


def test_streamed_test_days_match_the_official_results(client, api_settings, supervisor_headers):
    _stream(client, _test_rows(api_settings))
    assert client.post(CLOSE, headers=supervisor_headers).status_code == 200
    live = client.get(ANOMALIES).json()
    con = duckdb.connect(str(api_settings.db_path), read_only=True)
    official = con.execute(
        "SELECT merchant_id, CAST(day AS DATE)::VARCHAR, signal_type, criticality "
        "FROM anomaly_explanations WHERE day >= DATE '2026-10-25'"
    ).fetchall()
    con.close()
    assert official and _keys(live["items"]) == set(official)
    assert live["closed_through"] == "2026-11-13"
    first = live["items"][0]
    assert first["explanation"] and first["recommended_action"] and first["owner_team"]


def test_an_open_day_is_not_judged_until_it_ends(client, api_settings, supervisor_headers):
    # fixture: M002 has no payment on 27 Oct
    _stream(client, _test_rows(api_settings, {"2026-10-25", "2026-10-26", "2026-10-27"}))
    silent = ("M002", "2026-10-27")
    body = client.get(ANOMALIES).json()
    assert body["closed_through"] == "2026-10-26"
    assert silent not in {(a["merchant_id"], a["day"]) for a in body["items"]}
    assert client.post(CLOSE, headers=supervisor_headers).json() == {"closed_through": "2026-10-27"}
    body = client.get(ANOMALIES).json()
    assert silent in {(a["merchant_id"], a["day"]) for a in body["items"]}
    assert client.get("/api/v1/live/status").json()["closed_through"] == "2026-10-27"


def test_a_later_day_closes_the_previous_one(client, api_settings):
    _stream(client, _test_rows(api_settings, {"2026-10-25", "2026-10-26", "2026-10-27"}))
    _stream(client, _test_rows(api_settings, {"2026-10-28"})[:1])
    days = {a["day"] for a in client.get(ANOMALIES).json()["items"]}
    assert "2026-10-27" in days and "2026-10-28" not in days


def test_closing_needs_the_supervisor_and_an_open_day(client, api_settings, supervisor_headers):
    assert client.post(CLOSE).status_code == 401
    assert client.post(CLOSE, headers=supervisor_headers).status_code == 409  # nothing received
    _stream(client, _test_rows(api_settings, {"2026-10-25"}))
    assert client.post(CLOSE, headers=supervisor_headers).status_code == 200
    assert client.post(CLOSE, headers=supervisor_headers).status_code == 409  # already closed


@pytest.mark.parametrize("path", [ANOMALIES, "/api/v1/live/status"])
def test_nothing_received_means_nothing_flagged(client, path):
    body = client.get(path).json()
    assert body["closed_through"] is None
    assert body.get("items", []) == []
