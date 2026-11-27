"""GET /reports/merchant-brief/{id}: structured data for the PDF (feature #7)."""

from __future__ import annotations

from datetime import date, timedelta

import duckdb
import pytest

from satim.api.repositories import reports
from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

URL = "/api/v1/reports/merchant-brief/"


def _one(settings, query, params=()):
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute(query, list(params)).fetchone()
    finally:
        con.close()


def _flagged_merchant(settings) -> str:
    return _one(
        settings,
        "SELECT merchant_id FROM anomaly_explanations "
        "GROUP BY 1 ORDER BY max(day) DESC, count(*) DESC, 1 LIMIT 1",
    )[0]


def test_brief_covers_the_last_30_data_days(client, api_settings):
    mid = _flagged_merchant(api_settings)
    (last,) = _one(api_settings, "SELECT max(day)::DATE FROM merchant_daily")
    b = client.get(URL + mid).json()
    assert b["merchant_id"] == mid and b["generated_at"]
    assert b["window"] == {"start": str(last - timedelta(29)), "end": str(last)}
    assert [s["id"] for s in b["sections"]] == [
        "overview",
        "anomalies",
        "incidents",
        "outlook",
        "notes",
    ]
    assert all(s["title"] and s["items"] for s in b["sections"])


def test_brief_numbers_come_from_the_data(client, api_settings):
    mid = _flagged_merchant(api_settings)
    b = client.get(URL + mid).json()
    window = [date.fromisoformat(b["window"][k]) for k in ("start", "end")]
    (tx,) = _one(
        api_settings,
        "SELECT count(*) FROM transactions WHERE merchant_id = ? AND day::DATE BETWEEN ? AND ?",
        [mid, *window],
    )
    (flagged,) = _one(
        api_settings,
        "SELECT count(*) FROM anomaly_explanations "
        "WHERE merchant_id = ? AND day::DATE BETWEEN ? AND ?",
        [mid, *window],
    )
    assert b["kpis"]["tx_count"] == tx
    assert len(b["evidence"]) == flagged > 0
    assert f"{tx:,}" in " ".join(b["sections"][0]["items"])
    for e in b["evidence"]:
        detail = client.get(f"/api/v1/anomalies/{e['anomaly_id']}").json()
        assert e["explanation"] == detail["explanation"]
        assert e["recommended_action"] == detail["recommended_action"]
    assert [e["day"] for e in b["evidence"]] == sorted(
        (e["day"] for e in b["evidence"]), reverse=True
    )
    assert b["outlook"] == client.get(f"/api/v1/forecasts?merchant_id={mid}").json()
    queue = client.get(f"/api/v1/incidents?merchant_id={mid}&page_size=200").json()["items"]
    in_window = [i for i in queue if i["end_day"] >= b["window"]["start"]]
    assert [i["incident_id"] for i in b["incidents"]] == [i["incident_id"] for i in in_window]


@pytest.mark.parametrize("status, warned", [("Active", True), ("Recovered", False)])
def test_open_incident_adds_a_warning_about_the_outlook(status, warned):
    outlook = {"model": "holt_winters"}
    notes = " ".join(reports._notes({"is_new": False}, [{"status": status}], outlook))
    assert "assumes normal activity" in notes
    assert ("open incident" in notes) is warned


def test_new_merchant_and_fallback_are_disclosed():
    notes = " ".join(reports._notes({"is_new": True}, [], {"model": "seasonal_naive"}))
    assert "Limited history" in notes and "repeats the last week" in notes


def test_quiet_merchant_says_so(client, api_settings):
    (mid,) = _one(
        api_settings,
        "SELECT merchant_id FROM merchants WHERE merchant_id NOT IN "
        "(SELECT merchant_id FROM anomaly_explanations) ORDER BY 1 LIMIT 1",
    )
    b = client.get(URL + mid).json()
    assert b["evidence"] == [] and b["incidents"] == []
    assert b["sections"][1]["items"] == ["No day was flagged in this period."]


def test_brief_unknown_merchant_is_404(client):
    assert client.get(URL + "NOPE").status_code == 404


def test_every_brief_is_clean(client):
    merchants = client.get("/api/v1/meta/filters").json()["merchants"]
    for m in merchants:
        r = client.get(URL + m["merchant_id"])
        assert r.status_code == 200, r.text
        assert "masked_pan" not in r.text and not contains_pan(r.text), m
        assert find_forbidden(r.text) == [], m
