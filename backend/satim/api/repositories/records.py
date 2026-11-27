"""Record-level reads: transactions and flagged merchant-days (anomalies).

Every value is a bound parameter. The only text spliced into SQL comes from the whitelists below,
selected by keys that the router has already validated as ``Literal`` values.
"""

from __future__ import annotations

import json
from datetime import timedelta
from urllib.parse import urlencode

import duckdb

from satim.api import API_PREFIX
from satim.api.filters import FilterParams

# Card data never leaves the store: only the keyed token ``card_ref`` is selected.
_TX_COLUMNS = "tx_id, ts, merchant_id, card_ref, amount, amount_valid, channel, status, category"
TX_SORT = {"ts": "t.ts", "amount": "t.amount", "merchant_id": "t.merchant_id"}

_ANOMALIES = """
    SELECT e.anomaly_id, e.merchant_id, CAST(e.day AS DATE) AS day, m.category,
           e.signal_type, e.signal_label, e.criticality, e.anomaly_score,
           s.baseline_source, e.explanation, e.recommended_action, e.owner_team, e.evidence
    FROM anomaly_explanations e
    LEFT JOIN merchants m USING (merchant_id)
    LEFT JOIN anomaly_scores s ON s.merchant_id = e.merchant_id AND s.day = e.day
"""
ANOMALY_SORT = {"anomaly_score": "a.anomaly_score", "day": "a.day", "merchant_id": "a.merchant_id"}
_SUMMARY_KEYS = (
    "anomaly_id",
    "merchant_id",
    "day",
    "category",
    "signal_type",
    "signal_label",
    "criticality",
    "anomaly_score",
    "baseline_source",
)


def _rows(cur: duckdb.DuckDBPyConnection) -> list[dict]:
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _direction(order: str) -> str:
    return {"asc": "ASC", "desc": "DESC"}[order]


def transactions(
    con: duckdb.DuckDBPyConnection,
    f: FilterParams,
    hour: int | None,
    sort: str,
    order: str,
    page: int,
    page_size: int,
) -> dict:
    where, params = f.where("t", has_channel=True)
    if hour is not None:
        where += " AND t.hour = ?"
        params.append(hour)
    (total,) = con.execute(f"SELECT count(*) FROM transactions t WHERE {where}", params).fetchone()
    d = _direction(order)
    cur = con.execute(
        f"SELECT {_TX_COLUMNS} FROM transactions t WHERE {where} "
        f"ORDER BY {TX_SORT[sort]} {d} NULLS LAST, t.tx_id {d} LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    )
    return {"items": _rows(cur), "total": total, "page": page, "page_size": page_size}


def _anomaly_where(
    f: FilterParams, criticality: str | None, signal: str | None, min_score: float | None
) -> tuple[str, list[object]]:
    where, params = f.where("a", has_channel=False)
    for clause, value in (
        ("a.criticality = ?", criticality),
        ("a.signal_type = ?", signal),
        ("a.anomaly_score >= ?", min_score),
    ):
        if value is not None:
            where += f" AND {clause}"
            params.append(value)
    return where, params


def anomalies(
    con: duckdb.DuckDBPyConnection,
    f: FilterParams,
    criticality: str | None,
    signal: str | None,
    min_score: float | None,
    sort: str,
    order: str,
    page: int,
    page_size: int,
) -> dict:
    where, params = _anomaly_where(f, criticality, signal, min_score)
    base = f"WITH a AS ({_ANOMALIES}) SELECT {{cols}} FROM a WHERE {where}"
    (total,) = con.execute(base.format(cols="count(*)"), params).fetchone()
    d = _direction(order)
    cur = con.execute(
        base.format(cols=", ".join(_SUMMARY_KEYS))
        + f" ORDER BY {ANOMALY_SORT[sort]} {d}, a.day DESC, a.anomaly_id LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    )
    return {"items": _rows(cur), "total": total, "page": page, "page_size": page_size}


def anomaly(con: duckdb.DuckDBPyConnection, anomaly_id: str) -> dict | None:
    rows = _rows(con.execute(f"{_ANOMALIES} WHERE e.anomaly_id = ?", [anomaly_id]))
    if not rows:
        return None
    row = rows[0]
    row["evidence"] = json.loads(row["evidence"]) if row["evidence"] else {}
    row["drilldown"] = _drilldown(row)
    return row


def _drilldown(row: dict) -> dict:
    """The records behind the quoted count: the flagged day, or for a multi-day signal the whole
    window the explanation talks about (``evidence.window_days``, consecutive days)."""
    days = int(row["evidence"].get("window_days") or 1)
    start, end = row["day"] - timedelta(days=days - 1), row["day"]
    query = urlencode(
        {"merchant_id": row["merchant_id"], "from": start.isoformat(), "to": end.isoformat()}
    )
    return {
        "transactions_query": f"{API_PREFIX}/transactions?{query}",
        "date_from": start,
        "date_to": end,
    }
