"""Regressions found by running the dashboard against the API."""

from __future__ import annotations

from datetime import date, timedelta

import duckdb


def _sql(settings, query, params=()):
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute(query, list(params)).fetchall()
    finally:
        con.close()


def _count(text: str) -> int:
    return int(text.replace(",", ""))


def test_drilldown_covers_the_days_the_explanation_quotes(client):
    items = client.get("/api/v1/anomalies?page_size=200").json()["items"]
    sustained = 0
    for item in items:
        d = client.get(f"/api/v1/anomalies/{item['anomaly_id']}").json()
        ev, drill = d["evidence"], d["drilldown"]
        windowed = d["signal_type"] == "S1_sustained_drop"
        sustained += windowed
        quoted = ev["window_observed"] if windowed else ev["observed_tx"]
        total = client.get(drill["transactions_query"]).json()["total"]
        assert total == _count(quoted), item["anomaly_id"]
        days = int(ev["window_days"]) if windowed else 1
        assert drill["date_to"] == d["day"]
        assert drill["date_from"] == str(date.fromisoformat(d["day"]) - timedelta(days - 1))
    assert sustained, "fixture must contain a sustained drop for this test to mean anything"


def test_merchant_list_applies_channel_and_status_filters(client, api_settings):
    window = "from=2026-10-25&to=2026-11-13&page_size=200"
    plain = {m["merchant_id"]: m for m in client.get(f"/api/v1/merchants?{window}").json()["items"]}
    body = client.get(f"/api/v1/merchants?{window}&channel=ecommerce&status=declined").json()
    expected = dict(
        _sql(
            api_settings,
            "SELECT merchant_id, count(*) FROM transactions WHERE channel = 'ecommerce' "
            "AND status = 'declined' AND day::DATE BETWEEN '2026-10-25' AND '2026-11-13' "
            "GROUP BY 1",
        )
    )
    got = {m["merchant_id"]: m["tx_count"] for m in body["items"]}
    assert got == expected and 0 < len(got) <= len(plain)
    for m in body["items"]:
        assert m["decline_rate"] == 1.0  # only declined payments are selected
        # health and flagged days describe the whole merchant, whatever the filter
        assert m["health_score"] == plain[m["merchant_id"]]["health_score"]
        assert m["anomalies"] == plain[m["merchant_id"]]["anomalies"]


def test_merchant_list_is_empty_when_no_payment_matches(client):
    body = client.get("/api/v1/merchants?channel=no_such_channel").json()
    assert body["items"] == [] and body["total"] == 0


def test_profile_keeps_health_when_filters_match_nothing(client):
    r = client.get("/api/v1/merchants/M001?channel=no_such_channel")
    assert r.status_code == 200
    body = r.json()
    assert body["health"] is not None and body["kpis"]["tx_count"] == 0


def test_incidents_show_readable_group_names(client):
    items = client.get("/api/v1/incidents?page_size=200").json()["items"]
    labels = {o["value"]: o["label"] for o in client.get("/api/v1/meta/filters").json()["channels"]}
    for i in items:
        want = labels[i["group_value"]] if i["group_by"] == "payment_channel" else i["group_value"]
        assert i["group_label"] == want
        assert want in i["title"]
