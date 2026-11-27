"""Forecast stage in the pipeline and GET /forecasts, /forecasts/backtest."""

from __future__ import annotations

from datetime import date, timedelta

import duckdb


def _sql(settings, query, params=()):
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute(query, list(params)).fetchall()
    finally:
        con.close()


def test_pipeline_stores_seven_rows_per_series(api_settings):
    ((merchants,),) = _sql(api_settings, "SELECT count(*) FROM merchants")
    rows = _sql(
        api_settings,
        "SELECT series_id, count(*), count(DISTINCT day), bool_and(0 <= lo AND lo <= yhat "
        "AND yhat <= hi) FROM forecasts GROUP BY 1",
    )
    assert len(rows) == merchants + 1  # every merchant and the network total
    assert all(n == days == 7 and ordered for _, n, days, ordered in rows)


def test_network_forecast_by_default(client, api_settings):
    ((last,),) = _sql(api_settings, "SELECT max(day)::DATE FROM merchant_daily")
    body = client.get("/api/v1/forecasts").json()
    assert body["merchant_id"] is None and body["interval_level"] == 0.9
    assert [r["day"] for r in body["forecast"]] == [str(last + timedelta(h)) for h in range(1, 8)]
    assert all(0 <= r["lo"] <= r["yhat"] <= r["hi"] for r in body["forecast"])
    assert body["history"][-1]["day"] == str(last) and len(body["history"]) == 28
    ((total,),) = _sql(
        api_settings, "SELECT sum(n_tx) FROM merchant_daily WHERE day::DATE = ?", [last]
    )
    assert body["history"][-1]["value"] == total


def test_merchant_forecast_and_history_length(client):
    body = client.get("/api/v1/forecasts?merchant_id=M001&history_days=10").json()
    assert body["merchant_id"] == "M001" and len(body["history"]) == 10
    assert body["model"] in ("holt_winters", "seasonal_naive")
    assert (body["fallback_reason"] is None) == (body["model"] == "holt_winters")


def test_short_series_is_reported_as_fallback(client, api_settings):
    ((mid, n),) = _sql(
        api_settings,
        "SELECT merchant_id, count(*) FROM merchant_daily GROUP BY 1 ORDER BY 2, 1 LIMIT 1",
    )
    body = client.get(f"/api/v1/forecasts?merchant_id={mid}").json()
    if n < 21:
        assert body["model"] == "seasonal_naive" and body["fallback_reason"] == "short_history"
    assert len(body["forecast"]) == 7


def test_unknown_merchant_and_bad_params(client):
    assert client.get("/api/v1/forecasts?merchant_id=NOPE").status_code == 404
    assert client.get("/api/v1/forecasts?history_days=500").status_code == 422


def test_backtest_reports_model_and_baseline(client, api_settings):
    body = client.get("/api/v1/forecasts/backtest").json()
    assert body["network"]["merchant_id"] is None and body["all_merchants"]["n_days"] > 0
    ids = [r["merchant_id"] for r in body["rows"]]
    assert ids == sorted(ids) and None not in ids
    for r in [body["network"], body["all_merchants"], *body["rows"]]:
        assert {"mape", "mape_excluded_days", "wape", "baseline_wape", "coverage"} <= set(r)
    assert body["all_merchants"]["n_days"] == sum(r["n_days"] for r in body["rows"])
    first = date.fromisoformat(client.get("/api/v1/forecasts").json()["forecast"][0]["day"])
    assert first > date(2026, 9, 1)


def test_database_from_an_older_run_is_503(api_settings):
    from fastapi.testclient import TestClient

    from satim.api.main import create_app

    con = duckdb.connect(str(api_settings.db_path))
    con.execute("DROP TABLE forecasts")
    con.close()
    with TestClient(create_app(api_settings)) as c:
        r = c.get("/api/v1/forecasts")
    assert r.status_code == 503 and "make pipeline" in r.json()["detail"]
