"""Validation metrics and data-quality summary, read from what the pipeline stored."""

from __future__ import annotations

import duckdb

_METRIC_COLUMNS = (
    "model_name",
    "split_name",
    "precision",
    "recall",
    "f1",
    "fpr",
    "pr_auc",
    "episode_precision_overlap",
    "episode_precision_strict",
    "episode_recall",
    "n_pred_episodes",
    "n_true_episodes",
    "tp",
    "fp",
    "fn",
    "tn",
)


def model_report(con: duckdb.DuckDBPyConnection, run_id: str | None) -> dict:
    run = con.execute("SELECT threshold FROM pipeline_runs WHERE run_id = ?", [run_id]).fetchone()
    cur = con.execute(
        f"SELECT {', '.join(_METRIC_COLUMNS)}, flag_rate_train, flag_rate_test "
        "FROM model_metrics WHERE run_id = ? ORDER BY model_name, split_name",
        [run_id],
    )
    rows = cur.fetchall()
    models = [dict(zip(_METRIC_COLUMNS, r[: len(_METRIC_COLUMNS)], strict=True)) for r in rows]
    # flag rates describe the submitted model's output; they are identical on every row of a run
    flag_train, flag_test = rows[0][-2:] if rows else (None, None)
    return {
        "run_id": run_id,
        "threshold": run[0] if run else None,
        "models": models,
        "flag_rate_train": flag_train,
        "flag_rate_test": flag_test,
    }


def data_quality(con: duckdb.DuckDBPyConnection) -> dict:
    (rows_out,) = con.execute("SELECT count(*) FROM transactions").fetchone()
    issues = [
        {"issue_type": t, "action": a, "count": n}
        for t, a, n in con.execute(
            "SELECT issue_type, action, count(*) AS n FROM data_quality_issues "
            "GROUP BY ALL ORDER BY n DESC, issue_type, action"
        ).fetchall()
    ]
    dropped = sum(i["count"] for i in issues if i["action"] == "dropped")
    # the cleaner guarantees rows_in == rows_kept + rows_dropped (clean.py invariant)
    return {
        "rows_in": rows_out + dropped,
        "rows_out": rows_out,
        "rows_dropped": dropped,
        "issues": issues,
    }
