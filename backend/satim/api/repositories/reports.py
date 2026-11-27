"""Merchant brief (feature #7): computed figures arranged into report sections.

The browser renders it to PDF; the same JSON can fill a Markdown template. Every number comes from
the stored run, through the same functions as the other endpoints.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import duckdb

from satim.api.calendar import Explainer
from satim.api.filters import FilterParams
from satim.api.repositories import forecasts, merchants, overview, records

BRIEF_DAYS = 30
MAX_EVIDENCE = 200


def window(con: duckdb.DuckDBPyConnection) -> FilterParams:
    """The last ``BRIEF_DAYS`` data days."""
    _, end = overview.resolve_window(con, FilterParams())
    return FilterParams(date_from=end - timedelta(days=BRIEF_DAYS - 1), date_to=end)


def _evidence(
    con: duckdb.DuckDBPyConnection, f: FilterParams, explainer: Explainer | None
) -> list[dict]:
    flagged = records.anomalies(
        con, f, None, None, None, "day", "desc", 1, MAX_EVIDENCE, explainer
    )["items"]
    out = []
    for item in flagged:
        detail = records.anomaly(con, item["anomaly_id"], explainer)
        out.append({**detail, "transactions_query": detail["drilldown"]["transactions_query"]})
    return out


def _overview_items(kpis: dict, health: dict | None) -> list[str]:
    delta = kpis["deltas"].get("tx_count")
    change = "" if delta is None else f" ({delta:+.1f}% vs the previous {BRIEF_DAYS} days)"
    items = [
        f"Payments: {kpis['tx_count']:,}{change}.",
        f"Accepted value: {kpis['amount_sum']:,.0f} DZD.",
        f"Approved {kpis['approval_rate']:.1%}, declined {kpis['reject_rate']:.1%}, "
        f"cancelled or refunded {kpis['cancel_rate']:.1%}.",
    ]
    if health:
        items.append(f"Health score: {health['health_score']:.0f}/100 ({health['health_band']}).")
    return items


def _outlook_items(outlook: dict) -> list[str]:
    rows = outlook["forecast"]
    level = f"{outlook['interval_level']:.0%}"
    total = sum(r["yhat"] for r in rows)
    items = [f"About {total:,.0f} payments expected over the next {len(rows)} days."]
    for r in rows:
        holiday = f" ({r['holiday_name']})" if r["is_holiday"] else ""
        items.append(
            f"{r['day']}{holiday}: about {r['yhat']:.0f} "
            f"({level} range {r['lo']:.0f} to {r['hi']:.0f})."
        )
    return items


def _notes(health: dict | None, incidents: list[dict], outlook: dict) -> list[str]:
    notes = [
        "The outlook assumes normal activity: flagged days are left out when it is computed.",
        "Flags mark unusual activity for a person to review.",
    ]
    if any(i["status"] == "Active" for i in incidents):
        notes.append(
            "This merchant has an open incident, so actual activity may differ from the outlook."
        )
    if health and health["is_new"]:
        notes.append("Limited history: comparisons rely on a benchmark and are less certain.")
    if outlook["model"] == "seasonal_naive":
        notes.append("The outlook repeats the last week because the history is too short or flat.")
    return notes


def build(
    con: duckdb.DuckDBPyConnection,
    merchant: dict,
    incidents: list[dict],
    health_cfg: dict,
    explainer: Explainer | None = None,
) -> dict:
    """``merchant`` is the profile row; ``incidents`` the merchant's queue items in the window."""
    mid = merchant["merchant_id"]
    f = replace(window(con), merchant_id=[mid])
    kpis = overview.kpis(con, f)
    summary = merchants.summaries(con, f, health_cfg)
    health = summary[0] if summary else None
    evidence = _evidence(con, f, explainer)
    outlook = forecasts.outlook(con, mid, 28)
    sections = [
        ("overview", "Last 30 days", _overview_items(kpis, health)),
        (
            "anomalies",
            "Flagged days and likely causes",
            [
                f"{e['day']}: {e['signal_label']} ({e['criticality']}). {e['recommended_action']}"
                for e in evidence
            ]
            or ["No day was flagged in this period."],
        ),
        (
            "incidents",
            "Incidents",
            [f"#{i['rank']} {i['title']}: {i['status']}." for i in incidents]
            or ["No incident in this period."],
        ),
        ("outlook", "Next 7 days", _outlook_items(outlook)),
        ("notes", "How to read this", _notes(health, incidents, outlook)),
    ]
    return {
        "merchant_id": mid,
        "category": merchant["category"],
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "window": {"start": f.date_from, "end": f.date_to},
        "sections": [{"id": i, "title": t, "items": items} for i, t, items in sections],
        "kpis": kpis,
        "incidents": incidents,
        "evidence": evidence,
        "outlook": outlook,
    }
