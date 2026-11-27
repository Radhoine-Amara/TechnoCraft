from __future__ import annotations

import math
from datetime import date, timedelta

import duckdb

from satim.api.filters import FilterParams
from satim.api.repositories import meta
from satim.api.schemas import CRITICALITY_LEVELS

DEFAULT_WINDOW_DAYS = 7
NORMAL_BAND_Z = 1.96  # 95% band around the expected daily count (Poisson approximation)

# Every calendar day of the window, so days without any transaction still get a point.
DAYS_CTE = """days AS (
    SELECT CAST(g AS DATE) AS day
    FROM generate_series(CAST(? AS TIMESTAMP), CAST(? AS TIMESTAMP), INTERVAL 1 DAY) AS s(g)
)"""
# Calendar flags are a property of the day, independent of any filter (feature #10 overlay).
CAL_CTE = """cal AS (
    SELECT CAST(day AS DATE) AS day, bool_or(is_holiday) AS is_holiday,
           max(holiday_name) AS holiday_name, bool_or(is_weekend) AS is_weekend
    FROM merchant_daily GROUP BY 1
)"""
_TX_MEASURES = """count(*) AS n,
    coalesce(sum(t.amount) FILTER (WHERE t.status = 'accepted' AND t.amount_valid), 0) AS amount,
    count(*) FILTER (WHERE t.status = 'declined') AS declined,
    count(*) FILTER (WHERE t.status IN ('cancelled', 'refunded')) AS reversed"""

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
    """Missing bounds default to the last ``DEFAULT_WINDOW_DAYS`` days of data (or up to
    ``as_of`` when replaying)."""
    _, last = meta.date_range(con)
    end = f.date_to or last
    if f.as_of is not None:  # replay: the window cannot reach past the replayed day
        end = min(end, f.as_of)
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


def reference_window(start: date, end: date) -> tuple[date, date]:
    """The equal-length period immediately before ``[start, end]``."""
    ref_end = start - timedelta(days=1)
    return ref_end - timedelta(days=(end - start).days), ref_end


def kpis(con: duckdb.DuckDBPyConnection, f: FilterParams) -> dict:
    start, end = resolve_window(con, f)
    ref_start, ref_end = reference_window(start, end)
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


# --- trend series --------------------------------------------------------------------------

_DAY_SERIES_SQL = f"""
WITH {DAYS_CTE}, {CAL_CTE},
tx AS (
    SELECT CAST(t.day AS DATE) AS day, {_TX_MEASURES}
    FROM transactions t WHERE {{tx_where}} GROUP BY 1
),
md AS (
    SELECT CAST(d.day AS DATE) AS day,
           sum(d.lambda_expected) AS expected,
           count(d.lambda_expected) = count(*) AS complete,
           count(*) FILTER (WHERE d.is_anomaly) AS anomalies
    FROM merchant_daily d WHERE {{md_where}} GROUP BY 1
)
SELECT day, coalesce(tx.n, 0), coalesce(tx.amount, 0), coalesce(tx.declined, 0),
       coalesce(tx.reversed, 0), md.expected, md.complete, coalesce(md.anomalies, 0),
       coalesce(cal.is_holiday, FALSE), cal.holiday_name,
       coalesce(cal.is_weekend, dayofweek(day) IN (5, 6))
FROM days LEFT JOIN tx USING (day) LEFT JOIN md USING (day) LEFT JOIN cal USING (day)
ORDER BY day
"""

_HOUR_SERIES_SQL = f"""
WITH {DAYS_CTE}, {CAL_CTE},
hours AS (SELECT day, CAST(h AS INTEGER) AS hour FROM days CROSS JOIN range(24) AS r(h)),
tx AS (
    SELECT CAST(t.day AS DATE) AS day, CAST(t.hour AS INTEGER) AS hour, {_TX_MEASURES}
    FROM transactions t WHERE {{tx_where}} GROUP BY 1, 2
)
SELECT day, hour, coalesce(tx.n, 0), coalesce(tx.amount, 0), coalesce(tx.declined, 0),
       coalesce(tx.reversed, 0), coalesce(cal.is_holiday, FALSE), cal.holiday_name,
       coalesce(cal.is_weekend, dayofweek(day) IN (5, 6))
FROM hours LEFT JOIN tx USING (day, hour) LEFT JOIN cal USING (day)
ORDER BY day, hour
"""

MAX_HOURLY_DAYS = 14


def _metric_value(metric: str, n: int, amount: float, declined: int, reversed_: int):
    if metric == "tx_count":
        return float(n)
    if metric == "amount_sum":
        return float(amount)
    if not n:
        return None
    return (declined if metric == "reject_rate" else reversed_) / n


def timeseries(
    con: duckdb.DuckDBPyConnection, f: FilterParams, metric: str, granularity: str
) -> dict:
    start, end = resolve_window(con, f)
    window = f.with_window(start, end)
    tx_where, tx_params = window.where("t", has_channel=True)
    points: list[dict] = []
    if granularity == "hour":
        sql = _HOUR_SERIES_SQL.format(tx_where=tx_where)
        for day, hour, n, amount, dec, rev, hol, hname, wk in con.execute(
            sql, [start, end, *tx_params]
        ).fetchall():
            points.append(
                {
                    "t": f"{day.isoformat()}T{hour:02d}:00",
                    "value": _metric_value(metric, n, amount, dec, rev),
                    "baseline": None,
                    "lo": None,
                    "hi": None,
                    "anomaly_count": None,
                    "is_holiday": hol,
                    "holiday_name": hname,
                    "is_weekend": wk,
                }
            )
    else:
        md_where, md_params = window.where("d", has_channel=False)
        sql = _DAY_SERIES_SQL.format(tx_where=tx_where, md_where=md_where)
        # The detector's expectation is for whole-merchant volume, so it is only a valid
        # reference for tx_count when no channel/status filter narrows the transactions.
        banded = metric == "tx_count" and f.channel is None and f.status is None
        rows = con.execute(sql, [start, end, *tx_params, *md_params]).fetchall()
        for day, n, amount, dec, rev, expected, complete, anomalies, hol, hname, wk in rows:
            base = float(expected) if banded and complete and expected is not None else None
            spread = NORMAL_BAND_Z * math.sqrt(base) if base is not None else None
            points.append(
                {
                    "t": day.isoformat(),
                    "value": _metric_value(metric, n, amount, dec, rev),
                    "baseline": base,
                    "lo": max(0.0, base - spread) if base is not None else None,
                    "hi": base + spread if base is not None else None,
                    "anomaly_count": int(anomalies),
                    "is_holiday": hol,
                    "holiday_name": hname,
                    "is_weekend": wk,
                }
            )
    return {
        "metric": metric,
        "granularity": granularity,
        "window": {"start": start, "end": end},
        "points": points,
    }


# --- breakdowns ----------------------------------------------------------------------------

# Whitelisted grouping columns: `by` is validated by a Literal in the router, and only these
# constant strings ever reach the SQL text.
_BREAKDOWN_COLUMNS = {
    "channel": ("t.channel", None),
    "category": ("t.category", "d.category"),
    "merchant": ("t.merchant_id", "d.merchant_id"),
}


def breakdown(
    con: duckdb.DuckDBPyConnection, f: FilterParams, by: str, labels: dict[str, str]
) -> dict:
    tx_col, md_col = _BREAKDOWN_COLUMNS[by]
    start, end = resolve_window(con, f)
    window = f.with_window(start, end)
    tx_where, tx_params = window.where("t", has_channel=True)
    stats = {
        key: (n, amount, dec)
        for key, n, amount, dec, _ in con.execute(
            f"SELECT coalesce({tx_col}, 'unknown') AS key, {_TX_MEASURES} "
            f"FROM transactions t WHERE {tx_where} GROUP BY 1",
            tx_params,
        ).fetchall()
    }
    anomalies: dict[str, int] = {}
    if md_col is not None:
        md_where, md_params = window.where("d", has_channel=False)
        anomalies = dict(
            con.execute(
                f"SELECT coalesce({md_col}, 'unknown'), count(*) FROM merchant_daily d "
                f"WHERE d.is_anomaly AND {md_where} GROUP BY 1",
                md_params,
            ).fetchall()
        )
    rows = []
    for key in set(stats) | set(anomalies):  # a merchant can be flagged with zero transactions
        n, amount, dec = stats.get(key, (0, 0.0, 0))
        rows.append(
            {
                "key": key,
                "label": labels.get(key, key),
                "tx_count": int(n),
                "amount_sum": float(amount),
                "reject_rate": dec / n if n else 0.0,
                "anomalies": int(anomalies.get(key, 0)) if md_col is not None else None,
            }
        )
    rows.sort(key=lambda r: (-r["tx_count"], r["key"]))
    return {"by": by, "window": {"start": start, "end": end}, "rows": rows}
