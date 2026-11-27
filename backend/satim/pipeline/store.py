"""DuckDB analytical store with atomic swap (ADR-003). The API opens it read-only."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd

TABLES: tuple[str, ...] = (
    "pipeline_runs",
    "merchants",
    "transactions",
    "data_quality_issues",
    "merchant_daily",
    "labels",
    "anomaly_scores",
    "anomaly_explanations",
    "model_metrics",
    "forecasts",
    "forecast_backtest",
)
FORBIDDEN_COLUMNS = ("masked_pan",)


def write_tables(tables: dict[str, pd.DataFrame], db_path: Path) -> None:
    """Write every table to ``<db>.tmp`` then atomically replace ``db_path``.
    On any failure the previous database is left untouched and the temp file removed."""
    for name, df in tables.items():
        if name not in TABLES:
            raise ValueError(f"unknown table {name!r}")
        bad = [c for c in df.columns if c in FORBIDDEN_COLUMNS]
        if bad:
            raise ValueError(f"table {name} contains forbidden column(s) {bad} (masked_pan)")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".duckdb.tmp")
    tmp.unlink(missing_ok=True)
    try:
        con = duckdb.connect(str(tmp))
        try:
            for name, df in tables.items():
                con.register("_frame", df)
                con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM _frame')
                con.unregister("_frame")
            con.execute("CHECKPOINT")
        finally:
            con.close()
        os.replace(tmp, db_path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
