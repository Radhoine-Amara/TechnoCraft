"""Pipeline orchestrator (modeling plan §P12):
load -> clean -> tokenise -> grid -> aggregate -> reference + signals -> threshold (frozen,
from config/detection.yaml) -> explanations -> evaluation -> submission CSV -> DuckDB store.
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from satim.config import Settings, load_config
from satim.pipeline import clean, explain, export, features, forecast, ingest, privacy, store
from satim.pipeline.detector import run_detector
from satim.pipeline.evaluate import evaluate
from satim.pipeline.experiments import run_challengers
from satim.pipeline.impact import add_criticality
from satim.pipeline.scoring import add_confidence, score_from_config

log = logging.getLogger("satim.pipeline")


@dataclass
class Prepared:
    """Everything up to (and including) the daily feature table."""

    raw: ingest.RawData
    transactions: pd.DataFrame
    issues: pd.DataFrame
    merchants: pd.DataFrame
    template: pd.DataFrame
    labels: pd.DataFrame
    daily: pd.DataFrame
    channels: list[str]
    configs: dict[str, dict[str, Any]]


@dataclass
class RunSummary:
    run_id: str
    status: str
    submission_path: Path
    submission_sha256: str
    threshold: float
    n_anomalies_test: int
    metrics: dict[str, Any]
    stage_seconds: dict[str, float] = field(default_factory=dict)
    # rejected alternatives, same protocol as B1: {"model_name", "split_name", "metrics"}
    challengers: list[dict[str, Any]] = field(default_factory=list)


# One fixed column set for every model_metrics row (API: repositories/evaluation.py).
METRIC_COLUMNS: tuple[str, ...] = (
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


def _metric_row(
    run_id: str, model_name: str, split_name: str, m: dict[str, Any], s: RunSummary
) -> dict[str, Any]:
    """A model_metrics row; values that are undefined (missing or NaN) become NULL.

    ``flag_rate_train/test`` always describe the submitted model (B1), on every row: the API
    reads them from the first row of the run.
    """
    row: dict[str, Any] = {"run_id": run_id, "model_name": model_name, "split_name": split_name}
    for col in METRIC_COLUMNS:
        v = m.get(col)
        row[col] = None if v is None or (isinstance(v, float) and math.isnan(v)) else v
    row["flag_rate_train"] = s.metrics["flag_rate_train"]
    row["flag_rate_test"] = s.metrics["flag_rate_test"]
    return row


class _Timer:
    def __init__(self) -> None:
        self.seconds: dict[str, float] = {}

    def __call__(self, stage: str):
        timer = self

        class _Ctx:
            def __enter__(self):
                self.t0 = time.perf_counter()

            def __exit__(self, *exc):
                timer.seconds[stage] = round(time.perf_counter() - self.t0, 3)
                log.info(
                    json.dumps(
                        {"stage": stage, "seconds": timer.seconds[stage], "ok": exc[0] is None}
                    )
                )

        return _Ctx()


def prepare(settings: Settings, timer: _Timer | None = None) -> Prepared:
    timer = timer or _Timer()
    configs = {
        name: load_config(name, settings)
        for name in ("cleaning", "detection", "triage", "forecast")
    }
    rules = configs["cleaning"]
    with timer("ingest"):
        raw = ingest.load_raw(settings.raw_dir)
    with timer("clean"):
        tx, issues = clean.clean_transactions(raw.x_train, raw.x_test, rules)
    with timer("privacy"):
        tx = privacy.tokenize_pan(tx, settings.pan_secret)
    with timer("features"):
        template = features.prepare_keys(raw.template)
        labels = features.prepare_keys(raw.y_train)
        labels["is_anomaly"] = pd.to_numeric(labels["is_anomaly"], errors="raise").astype(int)
        test_start = pd.Timestamp(rules["windows"]["test"][0])
        end_day = pd.Timestamp(rules["windows"]["test"][1])
        merchants = features.build_merchants(tx, template, test_start)
        grid = features.build_grid(merchants, template, end_day, test_start)
        channels = sorted(set(rules["channel_map"].values()) | {"other"})
        daily = features.build_daily(tx, grid, channels)
        daily = daily.merge(
            merchants.loc[:, ["merchant_id", "category"]], on="merchant_id", how="left"
        )
        holidays = features.load_holidays(settings.config_dir / "holidays_dz_2026.csv")
        daily = features.add_calendar(daily, holidays)
        daily = features.attach_labels(daily, labels)
        missing = template.merge(daily, on=["merchant_id", "day"], how="left", indicator=True)
        if not missing["_merge"].eq("both").all():
            raise AssertionError("grid is missing template merchant-days")
    return Prepared(raw, tx, issues, merchants, template, labels, daily, channels, configs)


def run_pipeline(
    settings: Settings, run_id: str | None = None, write_db: bool = True
) -> RunSummary:
    run_id = run_id or f"run-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    timer = _Timer()
    p = prepare(settings, timer)
    det_cfg = p.configs["detection"]

    with timer("detect"):
        det = run_detector(p.daily, det_cfg, p.channels)
    with timer("score"):
        scored = add_confidence(score_from_config(det, det_cfg), det_cfg)
        scored = add_criticality(scored, det_cfg)
    with timer("explain"):
        explained = explain.explain_anomalies(
            scored,
            p.configs["triage"]["actions"],
            det_cfg,
            p.configs["cleaning"]["channel_labels"],
            p.channels,
        )
    with timer("evaluate"):
        ev = det_cfg["evaluation"]
        metrics = evaluate(
            scored,
            bootstrap_reps=ev["bootstrap_reps"],
            seed=ev["seed"],
            strict_share=ev["strict_episode_share"],
        )
        test = scored[scored["split"] == "test"]
        train = scored[scored["label"].notna()]
        metrics["flag_rate_train"] = float(train["is_anomaly"].mean())
        metrics["flag_rate_test"] = float(test["is_anomaly"].mean())
    with timer("challengers"):
        ev_kw = {
            "bootstrap_reps": ev["bootstrap_reps"],
            "seed": ev["seed"],
            "strict_share": ev["strict_episode_share"],
        }
        challenger_metrics = [
            {
                "model_name": ch.model_name,
                "split_name": ch.split_name,
                "metrics": evaluate(ch.frame, **ev_kw),
            }
            for ch in run_challengers(p.daily, det, det_cfg)
        ]
    with timer("export"):
        sub = export.build_submission(p.template, scored)
        export.validate_submission(sub, p.raw.template)
        sha = export.write_submission(sub, settings.submission_path)
    with timer("forecast"):
        outlook, backtests = forecast.build_outlook(scored, settings, p.configs["forecast"])

    summary = RunSummary(
        run_id=run_id,
        status="succeeded",
        submission_path=settings.submission_path,
        submission_sha256=sha,
        threshold=float(det_cfg["scoring"]["threshold_surprise"]),
        n_anomalies_test=int(test["is_anomaly"].sum()),
        metrics=metrics,
        stage_seconds=timer.seconds,
        challengers=challenger_metrics,
    )
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    (settings.reports_dir / "run_summary.json").write_text(
        json.dumps(asdict(summary), indent=2, default=str), encoding="utf-8"
    )

    if write_db:
        with timer("store"):
            tables = _tables(p, scored, explained, summary)
            tables["forecasts"] = outlook.assign(run_id=run_id)
            tables["forecast_backtest"] = backtests.assign(run_id=run_id)
            store.write_tables(tables, settings.db_path)
    return summary


def _tables(
    p: Prepared, scored: pd.DataFrame, explained: pd.DataFrame, s: RunSummary
) -> dict[str, pd.DataFrame]:
    runs = pd.DataFrame(
        [
            {
                "run_id": s.run_id,
                "status": s.status,
                "finished_at": datetime.now(UTC).isoformat(),
                "submission_sha256": s.submission_sha256,
                "threshold": s.threshold,
                "input_hashes": json.dumps(p.raw.input_hashes, sort_keys=True),
                "params": json.dumps(p.configs["detection"], sort_keys=True),
                "stage_seconds": json.dumps(s.stage_seconds),
            }
        ]
    )
    score_cols = [
        "merchant_id",
        "day",
        "split",
        "surprise",
        "surprise_eff",
        "signal_type",
        "anomaly_score",
        "is_anomaly",
        "continued",
        "baseline_source",
        "confidence",
    ]
    metrics = pd.DataFrame(
        [
            _metric_row(s.run_id, "B1_statistical", "train_labelled", s.metrics, s),
            *(
                _metric_row(s.run_id, c["model_name"], c["split_name"], c["metrics"], s)
                for c in s.challengers
            ),
        ]
    )
    return {
        "pipeline_runs": runs,
        "merchants": p.merchants,
        "transactions": p.transactions.drop(columns=["source_file"]),
        "data_quality_issues": p.issues,
        "merchant_daily": scored.drop(columns=["label", "anomaly_type"], errors="ignore"),
        "labels": p.labels.loc[:, ["merchant_id", "day", "is_anomaly", "anomaly_type"]],
        "anomaly_scores": scored.loc[:, score_cols].assign(run_id=s.run_id),
        "anomaly_explanations": explained.assign(run_id=s.run_id),
        "model_metrics": metrics,
    }
