from datetime import date, timedelta

import duckdb
import pytest

from satim.api.repositories.merchants import _health_fields, health_score
from satim.api.schemas import MerchantHealth
from satim.config import load_config

TEST = "from=2026-10-25&to=2026-11-13"


def _one(settings, query, params=()):
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute(query, list(params)).fetchone()
    finally:
        con.close()


# --- overview timeseries & breakdown -------------------------------------------------------


def test_timeseries_has_baseline_band(client):
    body = client.get(f"/api/v1/overview/timeseries?metric=tx_count&{TEST}").json()
    pts = body["points"]
    assert len(pts) == 20 and body["granularity"] == "day"
    banded = [p for p in pts if p["baseline"] is not None]
    assert banded and all(p["lo"] <= p["baseline"] <= p["hi"] for p in banded)


def test_timeseries_marks_holidays_and_weekends(client):  # feature #10
    pts = {p["t"]: p for p in client.get(f"/api/v1/overview/timeseries?{TEST}").json()["points"]}
    assert pts["2026-11-01"]["is_holiday"] and pts["2026-11-01"]["holiday_name"] == "Revolution Day"
    assert pts["2026-11-06"]["is_weekend"] and not pts["2026-11-08"]["is_weekend"]  # Fri / Sun


def test_timeseries_total_matches_kpis(client):
    pts = client.get(f"/api/v1/overview/timeseries?metric=tx_count&{TEST}").json()["points"]
    kpis = client.get(f"/api/v1/overview/kpis?{TEST}").json()
    assert sum(p["value"] for p in pts) == kpis["tx_count"]
    assert sum(p["anomaly_count"] for p in pts) == sum(kpis["anomalies"].values())


def test_hourly_timeseries_splits_one_day(client):
    day = "from=2026-11-03&to=2026-11-03"
    hourly = client.get(f"/api/v1/overview/timeseries?granularity=hour&{day}").json()["points"]
    daily = client.get(f"/api/v1/overview/timeseries?{day}").json()["points"]
    assert len(hourly) == 24 and sum(p["value"] for p in hourly) == daily[0]["value"]


def test_hourly_window_is_bounded(client):
    assert client.get(f"/api/v1/overview/timeseries?granularity=hour&{TEST}").status_code == 422


@pytest.mark.parametrize(
    "query",
    ["metric=tx_count;drop table transactions", "metric=bogus", "granularity=week"],
)
def test_unknown_metric_or_granularity_422(client, query):
    assert client.get(f"/api/v1/overview/timeseries?{query}").status_code == 422


def test_breakdown_by_channel_sums_to_total(client):
    rows = client.get(f"/api/v1/overview/breakdown?by=channel&{TEST}").json()["rows"]
    total = client.get(f"/api/v1/overview/kpis?{TEST}").json()["tx_count"]
    assert sum(r["tx_count"] for r in rows) == total
    assert {"pos", "ecommerce"} <= {r["key"] for r in rows}
    assert next(r for r in rows if r["key"] == "pos")["label"] == "POS terminal"


def test_breakdown_by_merchant_counts_anomalies(client):
    rows = client.get(f"/api/v1/overview/breakdown?by=merchant&{TEST}").json()["rows"]
    kpis = client.get(f"/api/v1/overview/kpis?{TEST}").json()
    assert sum(r["anomalies"] for r in rows) == sum(kpis["anomalies"].values())


def test_breakdown_injection_rejected(client):
    r = client.get("/api/v1/overview/breakdown?by=channel%3B%20DROP%20TABLE%20transactions")
    assert r.status_code == 422


# --- merchants -------------------------------------------------------------------------------


def test_health_score_formula():
    cfg = load_config("triage")["health"]
    assert health_score(0.0, 0.0, 0, cfg) == (100.0, "healthy")
    # half the decline cap (-20), full instability (-30), one flagged day of three (-10)
    assert health_score(0.10, 1.0, 1, cfg) == (40.0, "critical")
    assert health_score(0.05, None, 0, cfg) == (90.0, "healthy")
    assert health_score(0.0, 0.5, 1, cfg) == (75.0, "watch")


def test_merchants_leaderboard_sorted_by_health(client):  # feature #12
    body = client.get(f"/api/v1/merchants?{TEST}&page_size=200").json()
    scores = [m["health_score"] for m in body["items"]]
    assert body["total"] == len(scores) > 0 and scores == sorted(scores)
    assert all(0 <= s <= 100 for s in scores)


def test_merchants_search_and_pagination(client):
    page = client.get("/api/v1/merchants?search=m00&page=1&page_size=2").json()
    assert len(page["items"]) == 2 and page["total"] >= 2 and page["page_size"] == 2
    assert all("m00" in m["merchant_id"].lower() for m in page["items"])


def test_sort_injection_rejected(client):
    assert client.get("/api/v1/merchants?sort=tx_count;drop table merchants").status_code == 422


def test_page_size_capped(client):
    assert client.get("/api/v1/merchants?page_size=1000").status_code == 422


def test_new_merchant_badge(client, api_settings):  # feature #9
    merchant_id, first = _one(
        api_settings, "SELECT merchant_id, first_seen::DATE FROM merchants WHERE is_new_in_test"
    )
    window = f"from={first}&to={first + timedelta(days=2)}"
    items = client.get(f"/api/v1/merchants?{window}&page_size=200").json()["items"]
    new = next(m for m in items if m["merchant_id"] == merchant_id)
    assert new["is_new"] and new["benchmark"] == "network"
    old = next(m for m in items if m["merchant_id"] != merchant_id)
    assert not old["is_new"] and old["benchmark"] == "own_history"


@pytest.mark.parametrize(
    "source, age_days, benchmark, is_new",
    [
        ("own", 30, "own_history", False),
        ("own", 2, "own_history", True),
        ("none", 30, "own_history", False),
        ("network", 30, "network", True),
        ("peer_category_channel", 30, "peer_category_channel", True),
        ("peer_category", 30, "peer_category", True),
    ],
)
def test_benchmark_names_the_reference_used(source, age_days, benchmark, is_new):  # feature #9
    out = _health_fields(age_days, source, 90.0, "healthy", {"new_merchant_days": 7})
    assert (out["benchmark"], out["is_new"]) == (benchmark, is_new)
    MerchantHealth.model_validate(out)  # the API contract accepts every value the engine writes


def test_merchant_profile(client):
    body = client.get(f"/api/v1/merchants/M001?{TEST}").json()
    assert body["merchant_id"] == "M001" and body["category"]
    assert body["kpis"]["tx_count"] > 0 and 0 <= body["health"]["health_score"] <= 100
    assert sum(body["channel_mix"].values()) == pytest.approx(1)


def test_merchant_profile_before_onboarding_has_no_health(client, api_settings):
    merchant_id, first = _one(
        api_settings, "SELECT merchant_id, first_seen::DATE FROM merchants WHERE is_new_in_test"
    )
    before = f"from={first - timedelta(days=3)}&to={first - timedelta(days=1)}"
    body = client.get(f"/api/v1/merchants/{merchant_id}?{before}").json()
    assert body["health"] is None and body["kpis"]["tx_count"] == 0


def test_merchant_404(client):
    r = client.get("/api/v1/merchants/NOPE")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")


def test_merchant_timeseries_keeps_zero_activity_days(client):  # Review Focus 1
    pts = client.get(f"/api/v1/merchants/M002/timeseries?{TEST}").json()["points"]
    zero_day = next(p for p in pts if p["t"] == "2026-10-27")
    assert zero_day["value"] == 0 and zero_day["anomaly_count"] == 1


def test_merchant_hourly_heatmap(client):
    body = client.get(f"/api/v1/merchants/M001/hourly?{TEST}").json()
    kpis = client.get(f"/api/v1/merchants/M001?{TEST}").json()["kpis"]
    assert len(body["cells"]) == 20 * 24
    assert sum(c["tx_count"] for c in body["cells"]) == kpis["tx_count"]
    assert {c["day"] for c in body["cells"]} >= {str(date(2026, 10, 25))}
