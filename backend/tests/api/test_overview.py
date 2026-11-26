from datetime import date, timedelta

import duckdb
import pytest


def _sql(settings, query, params=()):
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute(query, list(params)).fetchone()
    finally:
        con.close()


def test_kpis_respect_channel_filter(client, api_settings):
    lo, hi = _sql(api_settings, "SELECT min(day)::DATE, max(day)::DATE FROM transactions")
    (expected,) = _sql(
        api_settings, "SELECT count(*) FROM transactions WHERE channel = 'ecommerce'"
    )
    body = client.get(f"/api/v1/overview/kpis?channel=ecommerce&from={lo}&to={hi}").json()
    assert body["tx_count"] == expected > 0


def test_kpis_default_window_is_last_7_data_days(client, api_settings):
    (last,) = _sql(api_settings, "SELECT max(day)::DATE FROM merchant_daily")
    body = client.get("/api/v1/overview/kpis").json()
    assert body["window"] == {
        "start": str(last - timedelta(days=6)),
        "end": str(last),
    }
    assert body["reference"]["end"] == str(last - timedelta(days=7))


def test_kpi_deltas_compare_with_previous_window(client, api_settings):
    body = client.get("/api/v1/overview/kpis?from=2026-11-01&to=2026-11-07").json()
    (prev,) = _sql(
        api_settings,
        "SELECT count(*) FROM transactions WHERE day::DATE BETWEEN ? AND ?",
        [date(2026, 10, 25), date(2026, 10, 31)],
    )
    expected = 100 * (body["tx_count"] - prev) / prev  # deltas are served rounded to 2 decimals
    assert body["deltas"]["tx_count"] == pytest.approx(expected, abs=0.005)
    assert body["reference_label"] == "vs 2026-10-25 to 2026-10-31"


def test_kpi_rates_are_consistent(client):
    body = client.get("/api/v1/overview/kpis?from=2026-09-01&to=2026-11-13").json()
    assert 0 < body["reject_rate"] < 1 and 0 < body["approval_rate"] <= 1
    assert body["approval_rate"] + body["reject_rate"] + body["cancel_rate"] == pytest.approx(1)


def test_empty_filter_returns_zeros(client):  # Review Focus 4
    r = client.get("/api/v1/overview/kpis?channel=ecommerce&category=NoSuchCategory")
    assert r.status_code == 200
    body = r.json()
    assert body["tx_count"] == 0 and body["amount_sum"] == 0 and body["active_merchants"] == 0
    assert body["reject_rate"] == 0 and body["anomalies"] == {
        "Critical": 0,
        "High": 0,
        "Medium": 0,
        "Low": 0,
    }


def test_kpis_count_flagged_merchant_days_by_criticality(client, api_settings):
    (flagged,) = _sql(api_settings, "SELECT count(*) FROM anomaly_explanations")
    body = client.get("/api/v1/overview/kpis?from=2026-09-01&to=2026-11-13").json()
    assert sum(body["anomalies"].values()) == flagged > 0


def test_inverted_window_is_422(client):
    r = client.get("/api/v1/overview/kpis?from=2026-11-07&to=2026-11-01")
    assert r.status_code == 422 and r.json()["status"] == 422
