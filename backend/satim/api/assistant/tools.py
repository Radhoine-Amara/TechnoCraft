"""The only things the model can do: fixed, read-only questions over the same code as the dashboard.

The model never writes SQL. Arguments are validated here; a bad argument becomes an ``error`` the
model can read. Rates are given as percentages and money in whole DZD, so the model can quote them
without doing arithmetic. Each result may carry ``_evidence`` items (label, value, link) that the
API shows next to the answer; they are removed before the result is sent to the model.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from urllib.parse import urlencode

import duckdb

from satim.api import API_PREFIX
from satim.api.filters import FilterParams
from satim.api.repositories import forecasts, incidents, merchants, overview, records
from satim.config import Settings, load_config

_ID = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
CRITICALITY = ("Critical", "High", "Medium", "Low")


class ToolError(ValueError):
    """A bad argument; reported to the model, never raised to the client."""


@dataclass(frozen=True)
class Context:
    con: duckdb.DuckDBPyConnection
    settings: Settings
    max_rows: int


def _n(value: float) -> str:
    """Counts and DZD as text with separators ("3,082"): the model copies these more faithfully
    than bare integers (it once wrote 30,820 for 3082)."""
    return f"{round(value):,}"


def _declined(kpis: dict) -> str:
    """Declined payments as a count (rate x count is exact: the rate is declined / count)."""
    return _n(kpis["tx_count"] * kpis["reject_rate"])


def _pct(ratio: float | None) -> float | None:
    return None if ratio is None else round(100 * ratio, 1)


def _day(value: Any, name: str) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ToolError(f"{name} must be a date like 2026-11-13") from exc


def _id(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise ToolError(f"{name} must be an id such as MER-1000")
    return value


def _limit(value: Any, ctx: Context, default: int = 5) -> int:
    try:
        n = int(value if value not in (None, "") else default)
    except (TypeError, ValueError) as exc:
        raise ToolError("limit must be a whole number") from exc
    return max(1, min(n, ctx.max_rows))


def _window(args: dict) -> FilterParams:
    f = FilterParams(
        date_from=_day(args.get("date_from"), "date_from"),
        date_to=_day(args.get("date_to"), "date_to"),
    )
    if f.date_from and f.date_to and f.date_from > f.date_to:
        raise ToolError("date_from must be on or before date_to")
    return f


def _link(path: str, **query: Any) -> str:
    q = urlencode({k: v for k, v in query.items() if v is not None})
    return f"{API_PREFIX}{path}" + (f"?{q}" if q else "")


# --- tools --------------------------------------------------------------------------------------


def network_kpis(ctx: Context, args: dict) -> dict:
    f = _window(args)
    k = overview.kpis(ctx.con, f)
    w = k["window"]
    link = _link("/overview/kpis", **{"from": w["start"], "to": w["end"]})
    return {
        "period": f"{w['start']} to {w['end']}",
        "compared_with": k["reference_label"],
        "payments": _n(k["tx_count"]),
        "declined_payments": _declined(k),
        "accepted_value_dzd": _n(k["amount_sum"]),
        "approved_pct": _pct(k["approval_rate"]),
        "declined_pct": _pct(k["reject_rate"]),
        "cancelled_or_refunded_pct": _pct(k["cancel_rate"]),
        "active_merchants": k["active_merchants"],
        "change_vs_previous_period": {
            "payments_pct": k["deltas"].get("tx_count"),
            "declined_pct_points": k["deltas"].get("reject_rate"),
        },
        "flagged_merchant_days_by_level": k["anomalies"],
        "_evidence": [
            {"label": "Payments", "value": f"{k['tx_count']:,}", "link": link},
            {"label": "Declined", "value": f"{_pct(k['reject_rate'])}%", "link": link},
        ],
    }


def breakdown(ctx: Context, args: dict) -> dict:
    by = args.get("by") or "channel"
    if by not in ("channel", "category"):
        raise ToolError("by must be channel or category")
    labels = load_config("cleaning", ctx.settings).get("channel_labels", {})
    b = overview.breakdown(ctx.con, _window(args), by, labels if by == "channel" else {})
    rows = sorted(b["rows"], key=lambda r: -r["tx_count"])[: ctx.max_rows]
    return {
        "period": f"{b['window']['start']} to {b['window']['end']}",
        "by": by,
        "rows": [
            {
                "name": r["label"],
                "payments": _n(r["tx_count"]),
                "declined_pct": _pct(r["reject_rate"]),
                "flagged_merchant_days": r["anomalies"],
            }
            for r in rows
        ],
    }


def top_incidents(ctx: Context, args: dict) -> dict:
    status = args.get("status") or "Active"
    if status not in ("Active", "Recovered", "all"):
        raise ToolError("status must be Active, Recovered or all")
    triage = load_config("triage", ctx.settings)
    labels = load_config("cleaning", ctx.settings).get("channel_labels", {})
    queue = incidents.queue(ctx.con, triage["incidents"], triage["actions"], None, labels)
    chosen = [i for i in queue if status == "all" or i["status"] == status]
    chosen = chosen[: _limit(args.get("limit"), ctx)]
    return {
        "status_filter": status,
        "total_matching": len([i for i in queue if status == "all" or i["status"] == status]),
        "incidents": [
            {
                "rank": i["rank"],
                "title": i["title"],
                "status": i["status"],
                "criticality": i["criticality"],
                "from": str(i["start_day"]),
                "to": str(i["end_day"]),
                "merchants": i["merchants"],
                "value_at_risk_dzd": _n(i["priority_components"]["impact_dzd_at_risk"]),
                "owner_team": i["owner_team"],
                "first_action": i["first_action"],
            }
            for i in chosen
        ],
        "_evidence": [
            {
                "label": f"Incident #{i['rank']}",
                "value": i["title"],
                "link": _link(f"/incidents/{i['incident_id']}"),
            }
            for i in chosen
        ],
    }


def _health_cfg(ctx: Context) -> dict:
    return load_config("triage", ctx.settings)["health"]


def lowest_health_merchants(ctx: Context, args: dict) -> dict:
    items = merchants.summaries(ctx.con, FilterParams(), _health_cfg(ctx))
    items = sorted(items, key=lambda m: (m["health_score"], m["merchant_id"]))
    items = items[: _limit(args.get("limit"), ctx)]
    return {
        "period": "last 7 days of data",
        "merchants": [
            {
                "merchant_id": m["merchant_id"],
                "category": m["category"],
                "health_score": m["health_score"],
                "health_band": m["health_band"],
                "payments": _n(m["tx_count"]),
                "declined_pct": _pct(m["decline_rate"]),
                "flagged_days": m["anomalies"],
                "new_merchant": m["is_new"],
            }
            for m in items
        ],
        "_evidence": [
            {
                "label": m["merchant_id"],
                "value": f"health {m['health_score']:g}",
                "link": _link(f"/merchants/{m['merchant_id']}"),
            }
            for m in items
        ],
    }


def merchant_summary(ctx: Context, args: dict) -> dict:
    mid = _id(args.get("merchant_id"), "merchant_id")
    row = merchants.profile_row(ctx.con, mid)
    if row is None:
        raise ToolError(f"no merchant {mid}")
    f = replace(_window(args), merchant_id=[mid])
    k = overview.kpis(ctx.con, f)
    summary = merchants.summaries(ctx.con, f, _health_cfg(ctx))
    health = summary[0] if summary else None
    recent = records.anomalies(
        ctx.con, replace(f, date_from=None, date_to=None), None, None, None, "day", "desc", 1, 3
    )["items"]
    # the comparison is stated here, so the model never has to decide which number is larger
    net = overview.kpis(ctx.con, replace(f, merchant_id=[]))
    own_pct, net_pct = _pct(k["reject_rate"]), _pct(net["reject_rate"])
    vs = "lower than" if own_pct < net_pct else "higher than" if own_pct > net_pct else "same as"
    return {
        "merchant_id": mid,
        "category": row["category"],
        "active_from": str(row["first_seen"]),
        "period": f"{k['window']['start']} to {k['window']['end']}",
        "payments": _n(k["tx_count"]),
        "declined_payments": _declined(k),
        "change_vs_previous_period_pct": k["deltas"].get("tx_count"),
        "accepted_value_dzd": _n(k["amount_sum"]),
        "declined_pct": own_pct,
        "network_declined_pct": net_pct,
        "declined_vs_network": f"{vs} the network",
        "health_score": health and health["health_score"],
        "health_band": health and health["health_band"],
        "new_merchant": health and health["is_new"],
        "latest_flagged_days": [
            {"day": str(a["day"]), "signal": a["signal_label"], "level": a["criticality"]}
            for a in recent
        ],
        "_evidence": [
            {
                "label": mid,
                "value": f"{k['tx_count']:,} payments",
                "link": _link(f"/merchants/{mid}"),
            }
        ],
    }


def list_anomalies(ctx: Context, args: dict) -> dict:
    f = _window(args)
    if args.get("merchant_id"):
        f = replace(f, merchant_id=[_id(args["merchant_id"], "merchant_id")])
    else:  # network-wide: same default period as the other tools (last 7 days of data)
        f = f.with_window(*overview.resolve_window(ctx.con, f))
    level = args.get("criticality") or None
    if level is not None and level not in CRITICALITY:
        raise ToolError("criticality must be Critical, High, Medium or Low")
    page = records.anomalies(
        ctx.con, f, level, None, None, "day", "desc", 1, _limit(args.get("limit"), ctx)
    )
    # every level, so "none at High" is never read as "nothing unusual"
    levels = {
        lv: records.anomalies(ctx.con, f, lv, None, None, "day", "desc", 1, 1)["total"]
        for lv in CRITICALITY
    }
    has_dates = f.date_from or f.date_to
    return {
        "period": f"{f.date_from} to {f.date_to}" if has_dates else "all available days",
        "level_filter": level or "all",
        "all_levels_in_period": levels,
        "total_matching": page["total"],
        "flagged_days": [
            {
                "anomaly_id": a["anomaly_id"],
                "merchant_id": a["merchant_id"],
                "day": str(a["day"]),
                "signal": a["signal_label"],
                "level": a["criticality"],
            }
            for a in page["items"]
        ],
    }


def explain_anomaly(ctx: Context, args: dict) -> dict:
    aid = _id(args.get("anomaly_id"), "anomaly_id")
    a = records.anomaly(ctx.con, aid)
    if a is None:
        raise ToolError(f"no flagged day {aid}")
    return {
        "anomaly_id": aid,
        "merchant_id": a["merchant_id"],
        "day": str(a["day"]),
        "signal": a["signal_label"],
        "level": a["criticality"],
        "explanation": a["explanation"],
        "recommended_action": a["recommended_action"],
        "owner_team": a["owner_team"],
        "_evidence": [
            {
                "label": f"{a['merchant_id']} {a['day']}",
                "value": a["signal_label"],
                "link": a["drilldown"]["transactions_query"],
            }
        ],
    }


def merchant_forecast(ctx: Context, args: dict) -> dict:
    mid = _id(args["merchant_id"], "merchant_id") if args.get("merchant_id") else None
    forecasts.require_tables(ctx.con)
    out = forecasts.outlook(ctx.con, mid, 7)
    if out is None:
        raise ToolError(f"no outlook for {mid}")
    return {
        "series": mid or "whole network",
        "method": out["model"],
        "range_level_pct": round(100 * out["interval_level"]),
        "next_7_days": [
            {
                "day": str(r["day"]),
                "expected_payments": round(r["yhat"]),
                "low": round(r["lo"]),
                "high": round(r["hi"]),
                "holiday": r["holiday_name"] if r["is_holiday"] else None,
            }
            for r in out["forecast"]
        ],
        "_evidence": [
            {
                "label": f"Outlook {mid or 'network'}",
                "value": f"{round(sum(r['yhat'] for r in out['forecast'])):,} payments in 7 days",
                "link": _link("/forecasts", merchant_id=mid),
            }
        ],
    }


def _spec(name: str, description: str, props: dict, required: tuple[str, ...] = ()) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": list(required)},
        },
    }


_DATES = {
    "date_from": {"type": "string", "description": "First day, YYYY-MM-DD (optional)."},
    "date_to": {"type": "string", "description": "Last day, YYYY-MM-DD (optional)."},
}
_LIMIT = {"limit": {"type": "integer", "description": "How many rows, 1 to 10."}}

TOOLS: dict[str, tuple[dict, Callable[[Context, dict], dict]]] = {
    "network_kpis": (
        _spec(
            "network_kpis",
            "Network totals for a period (default: last 7 days of data): payments, "
            "accepted value, approved/declined/cancelled shares, active merchants, change vs the "
            "previous period, flagged merchant-days.",
            _DATES,
        ),
        network_kpis,
    ),
    "breakdown": (
        _spec(
            "breakdown",
            "Payments and decline share per payment channel or merchant category.",
            {"by": {"type": "string", "enum": ["channel", "category"]}, **_DATES},
        ),
        breakdown,
    ),
    "top_incidents": (
        _spec(
            "top_incidents",
            "The ranked incident queue (what to handle first) with owner and first action.",
            {"status": {"type": "string", "enum": ["Active", "Recovered", "all"]}, **_LIMIT},
        ),
        top_incidents,
    ),
    "lowest_health_merchants": (
        _spec(
            "lowest_health_merchants",
            "Merchants with the lowest health score (0-100) over the last 7 days of data.",
            _LIMIT,
        ),
        lowest_health_merchants,
    ),
    "merchant_summary": (
        _spec(
            "merchant_summary",
            "One merchant: payments, change, decline share, health score and its "
            "latest flagged days.",
            {"merchant_id": {"type": "string"}, **_DATES},
            ("merchant_id",),
        ),
        merchant_summary,
    ),
    "list_anomalies": (
        _spec(
            "list_anomalies",
            "Flagged merchant-days (unusual activity), newest first. Default period: the last "
            "7 days of data for the network, all days for one merchant. Only set criticality "
            "if the user asks for a specific level.",
            {
                "merchant_id": {"type": "string"},
                "criticality": {"type": "string", "enum": list(CRITICALITY)},
                **_DATES,
                **_LIMIT,
            },
        ),
        list_anomalies,
    ),
    "explain_anomaly": (
        _spec(
            "explain_anomaly",
            "The stored plain-language explanation and recommended action for one "
            "flagged day (anomaly_id like MER-1000-2026-11-13).",
            {"anomaly_id": {"type": "string"}},
            ("anomaly_id",),
        ),
        explain_anomaly,
    ),
    "merchant_forecast": (
        _spec(
            "merchant_forecast",
            "Expected payments for the next 7 days with a range, for one "
            "merchant or (without merchant_id) the whole network.",
            {"merchant_id": {"type": "string"}},
        ),
        merchant_forecast,
    ),
}


def run_tool(ctx: Context, name: str, args: Any) -> dict:
    """Run a whitelisted tool. Never raises for bad input: returns ``{"error": ...}``."""
    if name not in TOOLS:
        return {"error": f"unknown tool {name!r}; use one of {sorted(TOOLS)}"}
    if not isinstance(args, dict):
        return {"error": "arguments must be an object"}
    try:
        return TOOLS[name][1](ctx, args)
    except ToolError as exc:
        return {"error": str(exc)}
