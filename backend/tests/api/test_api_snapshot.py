"""NFR-3 / NFR-4 on every served response: no PAN-like strings, no forbidden vocabulary.

Note the PAN pattern also matches any 13-19 digit run, so this test also guarantees that the API
never emits unrounded floats such as 0.9367293964957819.
"""

import pytest

from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

TEST = "from=2026-10-25&to=2026-11-13"
API_SNAPSHOT_PATHS = [
    "/api/v1/health",
    "/api/v1/meta/filters",
    "/api/v1/overview/kpis",
    f"/api/v1/overview/kpis?{TEST}",
    f"/api/v1/overview/timeseries?{TEST}",
    f"/api/v1/overview/timeseries?metric=amount_sum&{TEST}",
    f"/api/v1/overview/timeseries?metric=reject_rate&{TEST}",
    "/api/v1/overview/timeseries?granularity=hour&from=2026-11-01&to=2026-11-02",
    f"/api/v1/overview/breakdown?by=channel&{TEST}",
    f"/api/v1/overview/breakdown?by=category&{TEST}",
    f"/api/v1/overview/breakdown?by=merchant&{TEST}",
    f"/api/v1/merchants?page_size=200&{TEST}",
    f"/api/v1/merchants/M001?{TEST}",
    f"/api/v1/merchants/M002/timeseries?{TEST}",
    f"/api/v1/merchants/M001/hourly?{TEST}",
    "/api/v1/transactions?page_size=200",
    "/api/v1/transactions?sort=amount&order=asc&page_size=200",
    "/api/v1/anomalies?page_size=200",
    "/api/v1/model/report",
    "/api/v1/data-quality",
    "/api/v1/export/predictions",
    "/api/v1/incidents?page_size=200",
    "/api/v1/pipeline/runs",
    "/api/v1/forecasts",
    "/api/v1/forecasts?merchant_id=M002",
    "/api/v1/forecasts/backtest",
    "/api/v1/meta/traceability",
]


def test_every_anomaly_detail_is_clean(client):
    items = client.get("/api/v1/anomalies?page_size=200").json()["items"]
    assert items
    for item in items:
        r = client.get(f"/api/v1/anomalies/{item['anomaly_id']}")
        assert r.status_code == 200, r.text
        assert "masked_pan" not in r.text and not contains_pan(r.text), item["anomaly_id"]
        assert find_forbidden(r.text) == [], item["anomaly_id"]


@pytest.mark.parametrize("path", API_SNAPSHOT_PATHS)
def test_api_responses_have_no_pan_or_forbidden_words(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    assert "masked_pan" not in r.text and not contains_pan(r.text), path
    assert find_forbidden(r.text) == [], path
