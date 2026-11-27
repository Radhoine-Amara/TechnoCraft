"""Stored seven-day outlooks and their backtest (written by the pipeline's forecast stage)."""

from __future__ import annotations

import duckdb

from satim.api.deps import DbMissing
from satim.pipeline.forecast import ALL_MERCHANTS, NETWORK

_BACKTEST_COLUMNS = (
    "series_id, model, n_days, mape, mape_excluded_days, wape, coverage, "
    "baseline_mape, baseline_wape"
)


def _rows(cur: duckdb.DuckDBPyConnection) -> list[dict]:
    cols = [d[0] for d in cur.description]
    # DuckDB returns NaN for missing floats written from pandas
    return [
        {k: None if v != v else v for k, v in zip(cols, r, strict=True)} for r in cur.fetchall()
    ]


def require_tables(con: duckdb.DuckDBPyConnection) -> None:
    """A database built before the forecast stage has no outlook tables."""
    (n,) = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_name IN ('forecasts', 'forecast_backtest')"
    ).fetchone()
    if n != 2:
        raise DbMissing("forecast tables are missing")


def outlook(
    con: duckdb.DuckDBPyConnection, merchant_id: str | None, history_days: int
) -> dict | None:
    series_id = merchant_id or NETWORK
    rows = _rows(
        con.execute(
            "SELECT CAST(day AS DATE) AS day, yhat, lo, hi, is_holiday, holiday_name, model, "
            "fallback_reason, interval_level FROM forecasts WHERE series_id = ? ORDER BY day",
            [series_id],
        )
    )
    if not rows:
        return None
    where, params = ("merchant_id = ?", [merchant_id]) if merchant_id else ("TRUE", [])
    history = _rows(
        con.execute(
            f"""SELECT CAST(day AS DATE) AS day, sum(n_tx) AS value,
                       {"bool_or(is_anomaly)" if merchant_id else "FALSE"} AS is_anomaly,
                       bool_or(is_holiday) AS is_holiday
                FROM merchant_daily WHERE {where}
                GROUP BY 1 ORDER BY 1 DESC LIMIT ?""",
            [*params, history_days],
        )
    )
    return {
        "merchant_id": merchant_id,
        "model": rows[0]["model"],
        "fallback_reason": rows[0]["fallback_reason"],
        "interval_level": rows[0]["interval_level"],
        "history": history[::-1],
        "forecast": rows,
    }


def backtest(con: duckdb.DuckDBPyConnection) -> dict:
    rows = _rows(
        con.execute(f"SELECT {_BACKTEST_COLUMNS} FROM forecast_backtest ORDER BY series_id")
    )
    special = {}
    merchants = []
    for r in rows:
        series_id = r.pop("series_id")
        if series_id in (NETWORK, ALL_MERCHANTS):
            special[series_id] = {**r, "merchant_id": None}
        else:
            merchants.append({**r, "merchant_id": series_id})
    return {**special, "rows": merchants}
