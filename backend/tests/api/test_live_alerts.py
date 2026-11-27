"""Live alerts: warnings while a day is in progress, the final result when it ends."""

from __future__ import annotations

import csv
from datetime import date

from satim.live.store import LiveStore

KEY = {"X-API-Key": "live-demo-key"}
ALERTS = "/api/v1/alerts"
DROPS = {"S1_drop", "S1_sustained_drop", "S4_interruption"}


def _rows(settings, days, before_hour=24):
    with open(settings.raw_dir / "X_test_transactions.csv", encoding="utf-8") as fh:
        rows = [{k: v for k, v in r.items() if k != "source_row"} for r in csv.DictReader(fh)]
    rows.sort(key=lambda r: r["transaction_date"])
    return [
        r
        for r in rows
        if r["transaction_date"][:10] in days and int(r["transaction_date"][11:13]) < before_hour
    ]


def _send(client, rows):
    for i in range(0, len(rows), 500):
        batch = {"transactions": rows[i : i + 500]}
        assert client.post("/api/v1/live/transactions", json=batch, headers=KEY).status_code == 202


def _until_surge(client, settings):
    """Fixture: M005 has three times its usual payments on 2 Nov. Send 25 Oct-1 Nov, then 2 Nov
    until 18:00 (the day is still open)."""
    days = {f"2026-10-{d}" for d in range(25, 32)} | {"2026-11-01"}
    _send(client, _rows(settings, days))
    _send(client, _rows(settings, {"2026-11-02"}, before_hour=18))


def test_a_surge_is_confirmed_while_the_day_is_open(client, api_settings):
    _until_surge(client, api_settings)
    today = [a for a in client.get(ALERTS).json()["items"] if a["day"] == "2026-11-02"]
    surge = next(a for a in today if a["merchant_id"] == "M005")
    assert surge["level"] == "confirmed" and surge["signal_type"] == "S2_volume"
    assert surge["message"] and surge["explanation"] and surge["recommended_action"]
    # a half-finished day is never reported as a drop
    assert all(a["level"] in ("confirmed", "early_warning") for a in today)
    assert not {a["signal_type"] for a in today} & DROPS


def test_the_day_result_updates_the_same_alert_once(client, api_settings, supervisor_headers):
    _until_surge(client, api_settings)
    first = client.get(ALERTS).json()
    surge = next(
        a for a in first["items"] if (a["merchant_id"], a["day"]) == ("M005", "2026-11-02")
    )
    assert client.get(f"{ALERTS}?since_id={first['last_id']}").json()["items"] == []
    client.post("/api/v1/live/days/close", headers=supervisor_headers)
    news = client.get(f"{ALERTS}?since_id={first['last_id']}").json()
    updated = next(a for a in news["items"] if a["alert_id"] == surge["alert_id"])
    assert updated["level"] == "day_result" and updated["criticality"]
    assert client.get(f"{ALERTS}?since_id={news['last_id']}").json()["items"] == []


def test_acknowledging_an_alert(client, api_settings):
    _until_surge(client, api_settings)
    alert = client.get(ALERTS).json()["items"][0]
    r = client.post(f"{ALERTS}/{alert['alert_id']}/ack")
    assert r.status_code == 201 and r.json()["alert_id"] == alert["alert_id"]
    assert alert["alert_id"] not in {
        a["alert_id"] for a in client.get(f"{ALERTS}?status=open").json()["items"]
    }
    assert next(
        a
        for a in client.get(f"{ALERTS}?status=all").json()["items"]
        if a["alert_id"] == alert["alert_id"]
    )["acked"]
    assert client.post(f"{ALERTS}/999999/ack").status_code == 404


def test_status_and_merchants_of_the_open_day(client, api_settings):
    _until_surge(client, api_settings)
    status = client.get("/api/v1/live/status").json()
    assert status["open_alerts"] == len(client.get(f"{ALERTS}?status=open").json()["items"]) > 0
    merchants = {m["merchant_id"]: m for m in client.get("/api/v1/live/merchants").json()["items"]}
    assert merchants["M005"]["state"] == "confirmed"
    assert merchants["M005"]["payments_today"] > merchants["M005"]["expected_today"] > 0
    assert {m["state"] for m in merchants.values()} <= {"normal", "warning", "confirmed"}


def test_reset_removes_alerts(client, api_settings, supervisor_headers):
    _until_surge(client, api_settings)
    client.post("/api/v1/live/reset", headers=supervisor_headers)
    assert client.get(ALERTS).json() == {"items": [], "last_id": 0}


def _alert(level, signal="S3_decline", merchant="M1", day=date(2026, 10, 26)):
    return {
        "merchant_id": merchant,
        "category": "Food",
        "day": day,
        "level": level,
        "signal_type": signal,
        "signal_label": "Rise in declined payments",
        "criticality": "High",
        "message": "x",
        "explanation": "y",
        "recommended_action": "z",
        "owner_team": "Gateway Operations",
    }


def test_a_warning_that_ends_unflagged_is_cleared(tmp_path):
    store = LiveStore(tmp_path / "live.sqlite")
    day = date(2026, 10, 26)
    store.sync_alerts([_alert("early_warning")], judged_through=None)
    store.sync_alerts([], judged_through=day)  # the day ended without a flag
    (alert,) = store.alerts(0, "all", 50)[0]
    assert alert["level"] == "cleared"
    _, last = store.alerts(0, "all", 50)
    store.sync_alerts([], judged_through=day)  # nothing new: no change number used
    assert store.alerts(last, "all", 50)[0] == []


def test_a_stronger_alert_is_shown_again_even_if_acknowledged(tmp_path):
    store = LiveStore(tmp_path / "live.sqlite")
    store.sync_alerts([_alert("early_warning")], judged_through=None)
    (alert,), _ = store.alerts(0, "all", 50)
    assert store.ack(alert["alert_id"])
    store.sync_alerts([_alert("day_result", "S1_drop")], judged_through=date(2026, 10, 26))
    (again,), _ = store.alerts(0, "open", 50)
    assert again["alert_id"] == alert["alert_id"] and again["level"] == "day_result"
    assert not again["acked"]
