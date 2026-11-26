from __future__ import annotations

from datetime import date, timedelta

import duckdb

from satim.api.filters import FilterParams
from satim.api.repositories import meta
from satim.api.schemas import CRITICALITY_LEVELS

DEFAULT_WINDOW_DAYS = 7

# Canonical status codes produced by the cleaning stage (config/cleaning.yaml: status_map).
_TOTALS_SQL = """
SELECT
    count(*)                                                               AS tx_count,
    coalesce(sum(amount) FILTER (WHERE status = 'accepted' AND amount_valid), 0) AS amount_sum,
    count(*) FILTER (WHERE status = 'accepted')                            AS n_accepted,
    count(*) FILTER (WHERE status = 'declined')                            AS n_declined,
    count(*) FILTER (WHERE status IN ('cancelled', 'refunded'))            AS n_reversed,
    count(DISTINCT merchant_id)                                            AS active_merchants
FROM transactions t
WHERE {where}
"""

_ANOMALIES_SQL = """
SELECT e.criticality, count(*)
FROM anomaly_explanations e
JOIN merchant_daily d ON d.merchant_id = e.merchant_id AND d.day = e.day
WHERE d.is_anomaly AND {where}
GROUP BY 1
"""


def resolve_window(con: duckdb.DuckDBPyConnection, f: FilterParams) -> tuple[date, date]:
    """Missing bounds default to the last ``DEFAULT_WINDOW_DAYS`` days of data."""
    _, last = meta.date_range(con)
    end = f.date_to or last
    start = f.date_from or end - timedelta(days=DEFAULT_WINDOW_DAYS - 1)
    return start, end


def totals(con: duckdb.DuckDBPyConnection, f: FilterParams) -> dict[str, float]:
    where, params = f.where("t", has_channel=True)
    row = con.execute(_TOTALS_SQL.format(where=where), params).fetchone()
    tx, amount, acc, dec, rev, active = row
    rate = (lambda k: k / tx) if tx else (lambda k: 0.0)
    return {
        "tx_count": int(tx),
        "amount_sum": float(amount),
        "approval_rate": rate(acc),
        "reject_rate": rate(dec),
        "cancel_rate": rate(rev),
        "active_merchants": int(active),
    }


def anomalies_by_criticality(con: duckdb.DuckDBPyConnection, f: FilterParams) -> dict[str, int]:
    where, params = f.where("d", has_channel=False)
    counts = dict(con.execute(_ANOMALIES_SQL.format(where=where), params).fetchall())
    return {level: int(counts.get(level, 0)) for level in CRITICALITY_LEVELS}


_RELATIVE = ("tx_count", "amount_sum", "active_merchants")
_POINTS = ("approval_rate", "reject_rate", "cancel_rate")


def deltas(current: dict[str, float], reference: dict[str, float]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for k in _RELATIVE:
        ref = reference[k]
        out[k] = 100.0 * (current[k] - ref) / ref if ref else None
    for k in _POINTS:
        out[k] = 100.0 * (current[k] - reference[k]) if reference["tx_count"] else None
    return out


def kpis(con: duckdb.DuckDBPyConnection, f: FilterParams) -> dict:
    start, end = resolve_window(con, f)
    length = (end - start).days + 1
    ref_end = start - timedelta(days=1)
    ref_start = ref_end - timedelta(days=length - 1)
    current = totals(con, f.with_window(start, end))
    reference = totals(con, f.with_window(ref_start, ref_end))
    return {
        "window": {"start": start, "end": end},
        "reference": {"start": ref_start, "end": ref_end},
        "reference_label": f"vs {ref_start.isoformat()} to {ref_end.isoformat()}",
        **current,
        "deltas": deltas(current, reference),
        "anomalies": anomalies_by_criticality(con, f.with_window(start, end)),
    }
