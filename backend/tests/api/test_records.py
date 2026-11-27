"""Records: GET /transactions, GET /anomalies, GET /anomalies/{id}."""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from satim.pipeline.privacy import contains_pan

TX_FIELDS = {
    "tx_id",
    "ts",
    "merchant_id",
    "card_ref",
    "amount",
    "amount_valid",
    "channel",
    "status",
    "category",
}


def _one(settings, query, params=()):
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute(query, list(params)).fetchone()
    finally:
        con.close()


def _all_pages(client, path):
    page, items = 1, []
    while True:
        body = client.get(f"{path}&page={page}&page_size=200").json()
        items += body["items"]
        if page * 200 >= body["total"]:
            return items, body["total"]
        page += 1


# --- transactions -------------------------------------------------------------------------------


def test_transactions_never_expose_pan(client, api_settings):  # Review Focus: privacy
    raw = pd.concat(
        pd.read_csv(api_settings.raw_dir / f, dtype=str)
        for f in ("X_train_transactions.csv", "X_test_transactions.csv")
    )
    pans = set(raw["masked_pan"].dropna())
    assert pans, "fixture must contain card numbers for this test to mean anything"

    items, total = _all_pages(client, "/api/v1/transactions?from=2000-01-01&to=2100-01-01")
    assert len(items) == total == _one(api_settings, "SELECT count(*) FROM transactions")[0]
    assert all(set(i) == TX_FIELDS for i in items)
    text = str(items)
    assert "masked_pan" not in text and not contains_pan(text)
    assert not any(p in text for p in pans)


def test_transactions_filters_match_sql(client, api_settings):
    mid, day = _one(
        api_settings,
        "SELECT merchant_id, day::DATE FROM transactions "
        "GROUP BY ALL ORDER BY count(*) DESC, 1, 2 LIMIT 1",
    )
    (expected,) = _one(
        api_settings,
        "SELECT count(*) FROM transactions WHERE merchant_id = ? AND day::DATE = ? "
        "AND status = 'accepted'",
        [mid, day],
    )
    body = client.get(
        f"/api/v1/transactions?merchant_id={mid}&from={day}&to={day}&status=accepted"
    ).json()
    assert body["total"] == expected > 0
    assert {i["merchant_id"] for i in body["items"]} == {mid}
    assert {i["status"] for i in body["items"]} == {"accepted"}


def test_transactions_default_sort_is_newest_first(client):
    items = client.get("/api/v1/transactions?page_size=200").json()["items"]
    keys = [(i["ts"], i["tx_id"]) for i in items]
    assert keys == sorted(keys, reverse=True)


def test_transactions_sort_by_amount(client):
    items = client.get("/api/v1/transactions?sort=amount&order=asc&page_size=200").json()["items"]
    amounts = [i["amount"] for i in items if i["amount"] is not None]
    assert amounts == sorted(amounts)


def test_transactions_hour_filter(client):
    items = client.get("/api/v1/transactions?hour=10&page_size=200").json()["items"]
    assert items and {i["ts"][11:13] for i in items} == {"10"}


@pytest.mark.parametrize(
    "query",
    [
        "sort=card_ref",
        "sort=ts;DROP TABLE transactions",
        "order=sideways",
        "page_size=201",
        "page=0",
        "hour=24",
    ],
)
def test_transactions_reject_bad_params(client, query):
    r = client.get(f"/api/v1/transactions?{query}")
    assert r.status_code == 422 and r.headers["content-type"].startswith("application/problem")


# --- anomalies ----------------------------------------------------------------------------------


def test_anomalies_list_covers_every_flagged_day(client, api_settings):
    (n,) = _one(api_settings, "SELECT count(*) FROM anomaly_explanations")
    items, total = _all_pages(client, "/api/v1/anomalies?from=2000-01-01&to=2100-01-01")
    assert total == len(items) == n > 0
    scores = [i["anomaly_score"] for i in items]
    assert scores == sorted(scores, reverse=True)


def test_anomalies_filters(client, api_settings):
    crit, sig = _one(
        api_settings,
        "SELECT criticality, signal_type FROM anomaly_explanations GROUP BY ALL "
        "ORDER BY count(*) DESC, criticality, signal_type LIMIT 1",
    )
    (n,) = _one(
        api_settings,
        "SELECT count(*) FROM anomaly_explanations WHERE criticality = ? AND signal_type = ?",
        [crit, sig],
    )
    body = client.get(f"/api/v1/anomalies?criticality={crit}&signal={sig}&page_size=200").json()
    assert body["total"] == n
    assert {(i["criticality"], i["signal_type"]) for i in body["items"]} == {(crit, sig)}
    high = client.get("/api/v1/anomalies?min_score=0.9&page_size=200").json()["items"]
    assert all(i["anomaly_score"] >= 0.9 for i in high)


def test_anomaly_detail_is_grounded_in_transactions(client):
    first = client.get("/api/v1/anomalies?page_size=1").json()["items"][0]
    r = client.get(f"/api/v1/anomalies/{first['anomaly_id']}")
    assert r.status_code == 200
    d = r.json()
    assert d["anomaly_id"] == first["anomaly_id"] and d["explanation"] and d["owner_team"]
    assert isinstance(d["evidence"], dict) and d["evidence"]["merchant_id"] == d["merchant_id"]
    drill = client.get(d["drilldown"]["transactions_query"])
    assert drill.status_code == 200
    # the count quoted in the explanation comes from exactly these records
    assert drill.json()["total"] == int(d["evidence"]["observed_tx"].replace(",", ""))


def test_anomaly_not_found_and_bad_id(client):
    assert client.get("/api/v1/anomalies/MER-0000-2026-01-01").status_code == 404
    assert client.get("/api/v1/anomalies/" + "x" * 80).status_code == 422


def test_anomalies_reject_bad_params(client):
    for q in ("criticality=Severe", "min_score=2", "sort=explanation"):
        assert client.get(f"/api/v1/anomalies?{q}").status_code == 422, q
