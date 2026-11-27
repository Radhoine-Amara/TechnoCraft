"""Report page: network, category or merchant, any period, summary or detailed, and a CSV."""

from __future__ import annotations

import csv
import io

import pytest

from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

REPORT = "/api/v1/reports/summary"
WINDOW = "from=2026-10-25&to=2026-11-13"


def _get(client, query):
    r = client.get(f"{REPORT}?{query}")
    assert r.status_code == 200, r.text
    return r.json()


def test_network_report_matches_the_dashboard_figures(client):
    body = _get(client, f"scope=network&{WINDOW}")
    kpis = client.get(f"/api/v1/overview/kpis?{WINDOW}").json()
    assert body["kpis"]["tx_count"] == kpis["tx_count"]
    assert body["window"] == {"start": "2026-10-25", "end": "2026-11-13"}
    ids = [s["id"] for s in body["sections"]]
    assert ids == ["overview", "merchants", "anomalies", "incidents", "outlook", "notes"]
    assert f"{kpis['tx_count']:,}" in " ".join(body["sections"][0]["items"])


def test_the_default_period_is_the_last_30_days_of_data(client):
    body = _get(client, "scope=network")
    assert body["window"] == {"start": "2026-10-15", "end": "2026-11-13"}


def test_a_category_report_covers_only_that_category(client):
    body = _get(client, f"scope=category&value=Food%20%26%20Dining&{WINDOW}&detail=detailed")
    assert body["anomalies"] and {a["category"] for a in body["anomalies"]} == {"Food & Dining"}
    merchants = " ".join(next(s for s in body["sections"] if s["id"] == "merchants")["items"])
    assert "M001" in merchants and "M002" not in merchants  # M002 is Retail & Apparel
    outlook = next(s for s in body["sections"] if s["id"] == "outlook")["items"]
    assert outlook == ["No outlook is computed for a single category."]


def test_a_merchant_report_has_its_own_outlook(client):
    body = _get(client, f"scope=merchant&value=M005&{WINDOW}")
    outlook = next(s for s in body["sections"] if s["id"] == "outlook")["items"]
    assert outlook[0].startswith("About ") and len(outlook) == 8


def test_summary_and_detailed_differ_only_in_the_list(client):
    short = _get(client, f"scope=network&{WINDOW}")
    full = _get(client, f"scope=network&{WINDOW}&detail=detailed")
    assert short["anomalies"] == [] and len(full["anomalies"]) > 0
    flagged = client.get(f"/api/v1/anomalies?{WINDOW}&page_size=200").json()["total"]
    assert len(full["anomalies"]) == flagged
    anomalies_section = next(s for s in full["sections"] if s["id"] == "anomalies")["items"]
    assert len(anomalies_section) > len(
        next(s for s in short["sections"] if s["id"] == "anomalies")["items"]
    )


@pytest.mark.parametrize(
    "query, status",
    [
        ("scope=category&value=Nowhere", 422),
        ("scope=network&value=M001", 422),
        ("scope=merchant", 422),
        ("scope=merchant&value=M999", 404),
        ("scope=network&from=2026-11-10&to=2026-11-01", 422),
        ("scope=network&from=2025-01-01&to=2026-11-13", 422),  # longer than a year
        ("scope=everything", 422),
    ],
)
def test_invalid_requests_are_refused(client, query, status):
    assert client.get(f"{REPORT}?{query}").status_code == status


def test_reports_are_clean(client):
    for query in ("scope=network", "scope=merchant&value=M005&detail=detailed"):
        text = client.get(f"{REPORT}?{query}").text
        assert not find_forbidden(text) and not contains_pan(text)


def test_the_csv_lists_every_flagged_day(client):
    r = client.get(f"{REPORT}.csv?scope=category&value=Food%20%26%20Dining&{WINDOW}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    assert (
        "report-category-food-dining-2026-10-25-2026-11-13.csv" in r.headers["content-disposition"]
    )
    rows = list(csv.DictReader(io.StringIO(r.text)))
    detailed = _get(client, f"scope=category&value=Food%20%26%20Dining&{WINDOW}&detail=detailed")
    assert [x["anomaly_id"] for x in rows] == [a["anomaly_id"] for a in detailed["anomalies"]]
    assert {"day", "merchant_id", "criticality", "explained_by", "recommended_action"} <= set(
        rows[0]
    )
    assert not contains_pan(r.text) and not find_forbidden(r.text)


def test_calendar_entries_show_in_the_report(client, supervisor_headers):
    client.post(
        "/api/v1/calendar",
        json={
            "name": "Food festival",
            "kind": "event",
            "start_day": "2026-11-02",
            "end_day": "2026-11-04",
            "scope": "category",
            "scope_value": "Food & Dining",
            "expected_effect": "higher",
        },
        headers=supervisor_headers,
    )
    body = _get(client, f"scope=merchant&value=M005&{WINDOW}&detail=detailed")
    explained = [a for a in body["anomalies"] if a["explained_by"]]
    assert explained and all(a["original_criticality"] for a in explained)
    text = " ".join(next(s for s in body["sections"] if s["id"] == "anomalies")["items"])
    assert "Food festival" in text
