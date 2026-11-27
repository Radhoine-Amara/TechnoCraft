"""Calendar entries explain matching anomalies: one criticality level lower, never hidden.

Fixture: M005 (Food & Dining) has a payment surge on 2-4 Nov (S2_volume); M002 (Retail & Apparel)
is silent on 27 Oct (S4_interruption); M006 (Retail & Apparel) has large amounts on 6-8 Nov.
"""

from __future__ import annotations

import csv
import hashlib

import pytest

from satim.api.calendar import LOWER

CAL = "/api/v1/calendar"
TEST = "from=2026-10-25&to=2026-11-13"


def _add(client, headers, **kw):
    body = {
        "name": "Food festival",
        "kind": "event",
        "start_day": "2026-11-02",
        "end_day": "2026-11-04",
        "scope": "category",
        "scope_value": "Food & Dining",
        "expected_effect": "higher",
    } | kw
    r = client.post(CAL, json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["event_id"]


def _anomalies(client, merchant, **params):
    query = "&".join(f"{k}={v}" for k, v in {"merchant_id": merchant, **params}.items())
    return client.get(f"/api/v1/anomalies?{TEST}&page_size=200&{query}").json()["items"]


def test_a_matching_event_explains_and_softens_the_surge(client, supervisor_headers):
    before = {a["anomaly_id"]: a for a in _anomalies(client, "M005")}
    event = _add(client, supervisor_headers)
    after = _anomalies(client, "M005")
    surges = [a for a in after if a["signal_type"] == "S2_volume"]
    assert surges and len(after) == len(before)  # nothing is hidden
    for a in surges:
        assert a["explained_by"] == [{"event_id": event, "name": "Food festival"}]
        assert a["original_criticality"] == before[a["anomaly_id"]]["criticality"]
        assert a["criticality"] == LOWER[a["original_criticality"]]
        assert a["anomaly_score"] == before[a["anomaly_id"]]["anomaly_score"]
    detail = client.get(f"/api/v1/anomalies/{surges[0]['anomaly_id']}").json()
    assert detail["explained_by"][0]["name"] == "Food festival"


def test_without_an_entry_nothing_changes(client):
    for a in _anomalies(client, "M005"):
        assert a["explained_by"] == [] and a["original_criticality"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"expected_effect": "lower"},  # a drop event does not explain a surge
        {"expected_effect": "none"},
        {"scope": "merchant", "scope_value": "M001"},  # another merchant
        {"start_day": "2026-11-05", "end_day": "2026-11-06"},  # other days
    ],
)
def test_entries_that_do_not_match_change_nothing(client, supervisor_headers, change):
    _add(client, supervisor_headers, **change)
    assert all(a["explained_by"] == [] for a in _anomalies(client, "M005"))


def test_a_silent_terminal_and_large_amounts_are_never_softened(client, supervisor_headers):
    _add(
        client,
        supervisor_headers,
        scope="network",
        scope_value=None,
        expected_effect="lower",
        start_day="2026-10-27",
        end_day="2026-10-27",
        name="Strike day",
    )
    _add(
        client,
        supervisor_headers,
        scope="network",
        scope_value=None,
        start_day="2026-11-06",
        end_day="2026-11-08",
        name="Sales week",
    )
    silent = [a for a in _anomalies(client, "M002") if a["day"] == "2026-10-27"]
    amounts = [a for a in _anomalies(client, "M006") if a["signal_type"] == "S2_amount"]
    assert silent and amounts
    assert all(a["explained_by"] == [] for a in silent + amounts)


def test_the_criticality_filter_uses_the_level_shown(client, supervisor_headers):
    _add(client, supervisor_headers)
    for a in _anomalies(client, "M005"):
        listed = _anomalies(client, "M005", criticality=a["criticality"])
        assert a["anomaly_id"] in {x["anomaly_id"] for x in listed}


def test_incidents_show_the_explanation_and_rank_lower(client, supervisor_headers):
    def food_incident():
        items = client.get("/api/v1/incidents?page_size=200").json()["items"]
        return next(i for i in items if "M005" in i["merchants"] and i["start_day"] >= "2026-11-02")

    before = food_incident()
    _add(client, supervisor_headers)
    after = food_incident()
    assert after["explained_by"] and after["original_criticality"] == before["criticality"]
    assert after["priority_components"]["severity"] <= before["priority_components"]["severity"]


def test_the_official_results_are_untouched(client, api_settings, supervisor_headers):
    db = hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest()
    _add(client, supervisor_headers)
    _anomalies(client, "M005")
    client.get("/api/v1/incidents")
    assert hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest() == db


def test_live_alerts_follow_the_calendar(client, api_settings, supervisor_headers):
    _add(client, supervisor_headers)
    with open(api_settings.raw_dir / "X_test_transactions.csv", encoding="utf-8") as fh:
        rows = [{k: v for k, v in r.items() if k != "source_row"} for r in csv.DictReader(fh)]
    rows = sorted(
        (r for r in rows if r["transaction_date"][:10] <= "2026-11-03"),
        key=lambda r: r["transaction_date"],
    )
    for i in range(0, len(rows), 1000):
        client.post(
            "/api/v1/live/transactions",
            json={"transactions": rows[i : i + 1000]},
            headers={"X-API-Key": "live-demo-key"},
        )
    surge = next(
        a
        for a in client.get("/api/v1/alerts?page_size=200").json()["items"]
        if (a["merchant_id"], a["day"]) == ("M005", "2026-11-02")
    )
    assert surge["explained_by"][0]["name"] == "Food festival"
    assert surge["criticality"] == LOWER[surge["original_criticality"]]
