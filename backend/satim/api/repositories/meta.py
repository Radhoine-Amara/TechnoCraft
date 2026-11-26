from __future__ import annotations

from datetime import date

import duckdb


def latest_run_id(con: duckdb.DuckDBPyConnection) -> str | None:
    row = con.execute(
        "SELECT run_id FROM pipeline_runs ORDER BY finished_at DESC, run_id DESC LIMIT 1"
    ).fetchone()
    return row[0] if row else None


def merchants(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute(
        "SELECT merchant_id, category FROM merchants ORDER BY merchant_id"
    ).fetchall()
    return [{"merchant_id": m, "category": c} for m, c in rows]


def distinct_values(con: duckdb.DuckDBPyConnection, column: str) -> list[str]:
    """Distinct non-null values of a whitelisted ``transactions`` column."""
    if column not in {"category", "channel", "status"}:
        raise ValueError(f"column {column!r} is not filterable")
    rows = con.execute(
        f"SELECT DISTINCT {column} FROM transactions WHERE {column} IS NOT NULL ORDER BY 1"
    ).fetchall()
    return [r[0] for r in rows]


def date_range(con: duckdb.DuckDBPyConnection) -> tuple[date, date]:
    """First and last day of the merchant-day grid (includes zero-activity days)."""
    lo, hi = con.execute("SELECT min(day)::DATE, max(day)::DATE FROM merchant_daily").fetchone()
    return lo, hi


def test_start(con: duckdb.DuckDBPyConnection) -> date | None:
    (d,) = con.execute("SELECT min(day)::DATE FROM merchant_daily WHERE split = 'test'").fetchone()
    return d
