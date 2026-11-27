"""Report page (network, category or merchant, any period): sentences ready to print and the list
of flagged days. Every figure comes from the same functions as the dashboard endpoints."""

from __future__ import annotations

import csv
import io
from collections import Counter
from datetime import UTC, date, datetime

import duckdb

from satim.api.calendar import SEVERITY_ORDER, Explainer
from satim.api.filters import FilterParams
from satim.api.repositories import forecasts, merchants, overview, records
from satim.api.repositories import reports as brief

MAX_ROWS = 10_000  # flagged days per report (far above the data)
SHORT_LIST = 5  # flagged days and merchants listed in a summary report
CSV_COLUMNS = (
    "anomaly_id",
    "day",
    "merchant_id",
    "category",
    "signal_label",
    "criticality",
    "original_criticality",
    "explained_by",
    "anomaly_score",
    "owner_team",
    "recommended_action",
)


def filters(scope: str, value: str | None, start: date, end: date) -> FilterParams:
    f = FilterParams(date_from=start, date_to=end)
    if scope == "category":
        return FilterParams(date_from=start, date_to=end, category=value)
    if scope == "merchant":
        return FilterParams(date_from=start, date_to=end, merchant_id=[value])
    return f


def flagged(con: duckdb.DuckDBPyConnection, f: FilterParams, explainer: Explainer) -> list[dict]:
    """Flagged days of the report, newest first, with calendar explanations."""
    return records.anomalies(con, f, None, None, None, "day", "desc", 1, MAX_ROWS, explainer)[
        "items"
    ]


def _anomaly_line(a: dict) -> str:
    note = ""
    if a["explained_by"]:
        names = ", ".join(e["name"] for e in a["explained_by"])
        note = f" Explained by event: {names} (was {a['original_criticality']})."
    return f"{a['day']} {a['merchant_id']}: {a['signal_label']} ({a['criticality']}).{note}"


def _anomaly_items(items: list[dict], detailed: bool) -> list[str]:
    if not items:
        return ["No day was flagged in this period."]
    levels = Counter(a["criticality"] for a in items)
    counts = ", ".join(f"{levels[lv]} {lv}" for lv in SEVERITY_ORDER if levels[lv])
    head = [f"{len(items)} flagged merchant-days: {counts}."]
    shown = items if detailed else [a for a in items if a["criticality"] in ("Critical", "High")]
    return head + [_anomaly_line(a) for a in shown[: None if detailed else SHORT_LIST]]


def _merchant_items(rows: list[dict], scope: str, detailed: bool) -> list[str]:
    if not rows:
        return ["No merchant was active in this period."]
    if scope == "merchant":
        h = rows[0]
        return [f"Health score: {h['health_score']:.0f}/100 ({h['health_band']})."]
    rows = sorted(rows, key=lambda m: (m["health_score"], m["merchant_id"]))
    bands = Counter(m["health_band"] for m in rows)
    head = [
        f"{len(rows)} merchants: {bands['healthy']} healthy, {bands['watch']} to watch, "
        f"{bands['critical']} critical."
    ]
    listed = rows if detailed else rows[:SHORT_LIST]
    return head + [
        f"{m['merchant_id']} ({m['category']}): health {m['health_score']:.0f}/100, "
        f"{m['anomalies']} flagged days."
        for m in listed
    ]


def _overview_items(kpis: dict) -> list[str]:
    delta = kpis["deltas"].get("tx_count")
    days = (kpis["window"]["end"] - kpis["window"]["start"]).days + 1
    change = "" if delta is None else f" ({delta:+.1f}% vs the previous {days} days)"
    return [
        f"Payments: {kpis['tx_count']:,}{change}.",
        f"Accepted value: {kpis['amount_sum']:,.0f} DZD.",
        f"Approved {kpis['approval_rate']:.1%}, declined {kpis['reject_rate']:.1%}, "
        f"cancelled or refunded {kpis['cancel_rate']:.1%}.",
    ]


def build(
    con: duckdb.DuckDBPyConnection,
    scope: str,
    value: str | None,
    start: date,
    end: date,
    detailed: bool,
    incidents: list[dict],
    health_cfg: dict,
    explainer: Explainer,
) -> dict:
    """``incidents`` are the queue items already selected for this scope and period."""
    f = filters(scope, value, start, end)
    kpis = overview.kpis(con, f)
    items = flagged(con, f, explainer)
    summary = merchants.summaries(con, f, health_cfg)
    outlook = None
    if scope != "category":
        outlook = forecasts.outlook(con, value if scope == "merchant" else None, 28)
    incident_items = [f"#{i['rank']} {i['title']}: {i['status']}." for i in incidents]
    sections = [
        ("overview", f"Activity from {start} to {end}", _overview_items(kpis)),
        ("merchants", "Merchant health", _merchant_items(summary, scope, detailed)),
        ("anomalies", "Flagged days", _anomaly_items(items, detailed)),
        ("incidents", "Incidents", incident_items or ["No incident in this period."]),
        (
            "outlook",
            "Next 7 days",
            brief._outlook_items(outlook)
            if outlook
            else ["No outlook is computed for a single category."],
        ),
        (
            "notes",
            "How to read this",
            [
                "Flags mark unusual activity for a person to review.",
                "Holidays and events from the calendar lower the level of the days they explain; "
                "nothing is hidden.",
            ],
        ),
    ]
    return {
        "scope": scope,
        "value": value,
        "window": {"start": start, "end": end},
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "detail": "detailed" if detailed else "summary",
        "kpis": kpis,
        "sections": [{"id": i, "title": t, "items": lines} for i, t, lines in sections],
        "incidents": incidents,
        "anomalies": items if detailed else [],
    }


def to_csv(items: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(CSV_COLUMNS), lineterminator="\n")
    writer.writeheader()
    for a in items:
        row = {k: a.get(k) for k in CSV_COLUMNS}
        row["explained_by"] = "; ".join(e["name"] for e in a["explained_by"])
        row["anomaly_score"] = f"{a['anomaly_score']:.4f}"
        writer.writerow(row)
    return out.getvalue()
