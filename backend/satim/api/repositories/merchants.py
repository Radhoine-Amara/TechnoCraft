"""Merchant list (health leaderboard, feature #12), profile, and hourly heatmap."""

from __future__ import annotations

from datetime import date

import duckdb

from satim.api.filters import FilterParams
from satim.api.repositories import overview
from satim.api.repositories.overview import DAYS_CTE

# Per-merchant aggregates over the merchant-day grid, so zero-activity days count.
_SUMMARY_SQL = """
SELECT d.merchant_id,
       any_value(d.category),
       coalesce(sum(d.n_tx), 0),
       coalesce(sum(d.n_declined), 0),
       avg(abs(d.n_tx - d.lambda_expected) / d.lambda_expected)
           FILTER (WHERE d.lambda_expected > 0),
       count(*) FILTER (WHERE d.is_anomaly),
       arg_max(d.age_days, d.day),
       arg_max(d.baseline_source, d.day)
FROM merchant_daily d
WHERE {where}
GROUP BY 1
"""

_HOURLY_SQL = f"""
WITH {DAYS_CTE},
hours AS (SELECT day, CAST(h AS INTEGER) AS hour FROM days CROSS JOIN range(24) AS r(h)),
tx AS (
    SELECT CAST(t.day AS DATE) AS day, CAST(t.hour AS INTEGER) AS hour, count(*) AS n,
           count(*) FILTER (WHERE t.status = 'declined') AS declined
    FROM transactions t WHERE {{where}} GROUP BY 1, 2
)
SELECT day, hour, coalesce(tx.n, 0), coalesce(tx.declined, 0)
FROM hours LEFT JOIN tx USING (day, hour)
ORDER BY day, hour
"""

_TX_STATS_SQL = """
SELECT t.merchant_id, count(*), count(*) FILTER (WHERE t.status = 'declined')
FROM transactions t WHERE {where} GROUP BY 1
"""

MAX_HEATMAP_DAYS = 31
# baseline_source values the detector writes for a merchant judged against others (spec #9)
_FALLBACKS = ("peer_category_channel", "peer_category", "network")
SORT_KEYS = ("health", "tx_count", "delta_tx", "decline_rate", "anomalies", "merchant_id")


def health_score(
    decline_rate: float, deviation: float | None, flagged_days: int, cfg: dict
) -> tuple[float, str]:
    """Composite 0-100 grade (config/triage.yaml ``health``). Higher is healthier.

    ``deviation`` is the mean relative gap between observed and expected daily counts; ``None``
    (no expectation yet, e.g. the first network days) adds no stability penalty.
    """
    weights = cfg["weights"]
    if sum(weights.values()) != 100:
        raise ValueError("health.weights must sum to 100")
    penalties = {
        "decline": min(1.0, decline_rate / cfg["decline_rate_cap"]),
        "stability": 0.0 if deviation is None else min(1.0, deviation / cfg["stability_cap"]),
        "anomalies": min(1.0, flagged_days / cfg["anomaly_days_cap"]),
    }
    score = 100.0 - sum(weights[k] * p for k, p in penalties.items())
    score = round(min(100.0, max(0.0, score)), 1)
    bands = cfg["bands"]
    band = (
        "critical"
        if score < bands["critical"]
        else "watch"
        if score < bands["watch"]
        else "healthy"
    )
    return score, band


def _health_fields(age_days: int, source: str | None, score: float, band: str, cfg: dict) -> dict:
    fallback = source in _FALLBACKS  # not enough own history: another reference was used
    return {
        "health_score": score,
        "health_band": band,
        "is_new": fallback or age_days < cfg["new_merchant_days"],
        "benchmark": source if fallback else "own_history",
    }


def summaries(con: duckdb.DuckDBPyConnection, f: FilterParams, cfg: dict) -> list[dict]:
    """One summary per merchant with grid rows in the window.

    Health score, flagged days and badges describe the whole merchant. With a channel or status
    filter, ``tx_count``, ``delta_tx_pct`` and ``decline_rate`` count only the matching payments,
    and merchants without any are left out.
    """
    start, end = overview.resolve_window(con, f)
    ref_start, ref_end = overview.reference_window(start, end)
    where, params = f.with_window(start, end).where("d", has_channel=False)
    ref_where, ref_params = f.with_window(ref_start, ref_end).where("d", has_channel=False)
    last_where, last_params = FilterParams(
        date_to=end, merchant_id=f.merchant_id, category=f.category
    ).where("d", has_channel=False)

    previous = dict(
        con.execute(
            f"SELECT d.merchant_id, sum(d.n_tx) FROM merchant_daily d WHERE {ref_where} GROUP BY 1",
            ref_params,
        ).fetchall()
    )
    last_flag = dict(
        con.execute(
            "SELECT d.merchant_id, max(d.day)::DATE FROM merchant_daily d "
            f"WHERE d.is_anomaly AND {last_where} GROUP BY 1",
            last_params,
        ).fetchall()
    )
    selected = previous_selected = None
    if f.channel is not None or f.status is not None:
        selected = _tx_stats(con, f.with_window(start, end))
        previous_selected = _tx_stats(con, f.with_window(ref_start, ref_end))
    out = []
    for mid, category, n, declined, deviation, flagged, age, source in con.execute(
        _SUMMARY_SQL.format(where=where), params
    ).fetchall():
        decline_rate = declined / n if n else 0.0
        score, band = health_score(decline_rate, deviation, int(flagged), cfg)
        prev = previous.get(mid)
        if selected is not None:
            if mid not in selected:
                continue
            n, declined = selected[mid]
            decline_rate = declined / n
            prev = previous_selected.get(mid, (0, 0))[0]
        out.append(
            {
                "merchant_id": mid,
                "category": category,
                "tx_count": int(n),
                "delta_tx_pct": 100.0 * (n - prev) / prev if prev else None,
                "decline_rate": decline_rate,
                "anomalies": int(flagged),
                "last_anomaly_day": last_flag.get(mid),
                **_health_fields(int(age), source, score, band, cfg),
            }
        )
    return out


def _tx_stats(con: duckdb.DuckDBPyConnection, f: FilterParams) -> dict[str, tuple[int, int]]:
    """``merchant_id -> (payments, declined)`` for the payments matching every filter."""
    where, params = f.where("t", has_channel=True)
    rows = con.execute(_TX_STATS_SQL.format(where=where), params).fetchall()
    return {mid: (int(n), int(declined)) for mid, n, declined in rows}


def sort_and_page(
    items: list[dict], search: str | None, sort: str, order: str, page: int, page_size: int
) -> dict:
    if search:
        needle = search.casefold()
        items = [
            m
            for m in items
            if needle in m["merchant_id"].casefold() or needle in (m["category"] or "").casefold()
        ]
    key = {
        "health": "health_score",
        "delta_tx": "delta_tx_pct",
        "tx_count": "tx_count",
        "decline_rate": "decline_rate",
        "anomalies": "anomalies",
        "merchant_id": "merchant_id",
    }[sort]
    present = [m for m in items if m[key] is not None]
    missing = [m for m in items if m[key] is None]  # always last, whatever the order
    present.sort(key=lambda m: m["merchant_id"])  # deterministic tie-break
    present.sort(key=lambda m: m[key], reverse=(order == "desc"))
    ordered = present + sorted(missing, key=lambda m: m["merchant_id"])
    first = (page - 1) * page_size
    return {
        "items": ordered[first : first + page_size],
        "total": len(ordered),
        "page": page,
        "page_size": page_size,
    }


def profile_row(con: duckdb.DuckDBPyConnection, merchant_id: str) -> dict | None:
    row = con.execute(
        "SELECT merchant_id, category, first_seen::DATE, last_seen::DATE, is_new_in_test "
        "FROM merchants WHERE merchant_id = ?",
        [merchant_id],
    ).fetchone()
    if row is None:
        return None
    keys = ("merchant_id", "category", "first_seen", "last_seen", "is_new_in_test")
    return dict(zip(keys, row, strict=True))


def channel_mix(con: duckdb.DuckDBPyConnection, f: FilterParams) -> dict[str, float]:
    start, end = overview.resolve_window(con, f)
    where, params = f.with_window(start, end).where("t", has_channel=True)
    counts = con.execute(
        f"SELECT t.channel, count(*) FROM transactions t WHERE {where} GROUP BY 1 ORDER BY 1",
        params,
    ).fetchall()
    total = sum(n for _, n in counts)
    return {channel: n / total for channel, n in counts} if total else {}


def hourly(con: duckdb.DuckDBPyConnection, f: FilterParams, start: date, end: date) -> list[dict]:
    where, params = f.with_window(start, end).where("t", has_channel=True)
    return [
        {"day": day, "hour": hour, "tx_count": int(n), "declined": int(dec)}
        for day, hour, n, dec in con.execute(
            _HOURLY_SQL.format(where=where), [start, end, *params]
        ).fetchall()
    ]
