"""Experiment runner (modeling plan §P7). Fixed protocol for every row:
detector variant -> FPR-controlled threshold on normal training days -> evaluate on the 1,890
labelled merchant-days. Never touches test labels (there are none) nor uses test rows to choose.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from satim.pipeline import challengers
from satim.pipeline.detector import run_detector
from satim.pipeline.evaluate import evaluate
from satim.pipeline.scoring import calibrate_threshold, score_from_config

log = logging.getLogger("satim.pipeline")


@dataclass(frozen=True)
class ChallengerResult:
    """One rejected alternative, scored under the same protocol as B1.

    ``frame`` has ``merchant_id, day, is_anomaly, anomaly_score, label, anomaly_type`` and can be
    passed straight to :func:`evaluate.evaluate`.
    """

    id: str
    model_name: str
    split_name: str
    hypothesis: str
    frame: pd.DataFrame


def run_challengers(
    daily: pd.DataFrame, base_det: pd.DataFrame, cfg: dict[str, Any]
) -> list[ChallengerResult]:
    """B0, E6, E7 and E9 on the B1 detector output ``base_det`` (which carries the labels).

    ``split_name`` says what each row is measured on: ``train_loeo`` = out-of-fold scores from
    leave-one-episode-merchant-out training; ``train_labelled`` = every labelled day, for methods
    that never see labels. Skipped with a warning instead of failing the run (the submission
    must never depend on a validation step): the label-trained E6/E9 when no labelled anomaly
    exists, and E9 when LightGBM or its native OpenMP library cannot be loaded. Any other error
    propagates.
    """
    seed = int(cfg["evaluation"]["seed"])
    target = float(cfg["calibration"]["target_fpr"])
    # (id, model_name, split_name, hypothesis, fit, trained on labels, optional native dependency)
    specs: tuple[tuple[str, str, str, str, Callable[[], pd.DataFrame], bool, bool], ...] = (
        (
            "B0",
            "B0_naive_rule",
            "train_labelled",
            "Naive ratio rule (the bar to beat)",
            lambda: challengers.b0_naive(daily),
            False,
            False,
        ),
        (
            "E6",
            "E6_logistic",
            "train_loeo",
            "Logistic regression on surprises, LOEO-trained",
            lambda: challengers.logistic_loeo(base_det, target, seed),
            True,
            False,
        ),
        (
            "E7",
            "E7_isolation_forest",
            "train_labelled",
            "IsolationForest on merchant-relative features",
            lambda: challengers.isolation_forest(base_det, target, seed),
            False,
            False,
        ),
        (
            "E9",
            "E9_lightgbm",
            "train_loeo",
            "LightGBM on surprises + relative features, LOEO-trained",
            lambda: challengers.lightgbm_loeo(base_det, target, seed),
            True,
            True,
        ),
    )
    truth = base_det.loc[:, ["merchant_id", "day", "label", "anomaly_type"]]
    results: list[ChallengerResult] = []
    has_positives = bool(base_det["label"].eq(1).any())
    for cid, name, split, hypothesis, fit, supervised, optional in specs:
        if supervised and not has_positives:
            log.warning("challenger %s skipped: no labelled anomaly to train on", name)
            continue
        try:
            frame = fit()
        except (ImportError, OSError) as exc:  # missing package or native library (libgomp)
            if not optional:
                raise
            log.warning("challenger %s skipped: %s", name, exc)
            continue
        merged = frame.merge(truth, on=["merchant_id", "day"])
        results.append(ChallengerResult(cid, name, split, hypothesis, merged))
    return results


@dataclass(frozen=True)
class Experiment:
    id: str
    hypothesis: str
    change: str
    mutate: Callable[[dict[str, Any]], None] | None = None


def _disable(signal: str) -> Callable[[dict[str, Any]], None]:
    def f(cfg: dict[str, Any]) -> None:
        cfg["signals"]["enabled"] = [s for s in cfg["signals"]["enabled"] if s != signal]

    return f


def _enable(signal: str) -> Callable[[dict[str, Any]], None]:
    def f(cfg: dict[str, Any]) -> None:
        if signal not in cfg["signals"]["enabled"]:
            cfg["signals"]["enabled"] = [*cfg["signals"]["enabled"], signal]

    return f


def _set(section: str, key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def f(cfg: dict[str, Any]) -> None:
        cfg[section][key] = value

    return f


DETECTOR_EXPERIMENTS: tuple[Experiment, ...] = (
    Experiment("B1", "Statistical detector (selected configuration)", "—"),
    Experiment(
        "E2",
        "Negative Binomial beats Poisson where overdispersed",
        "count_model.family = auto",
        _set("count_model", "family", "auto"),
    ),
    Experiment(
        "E3",
        "Expanding reference >= trailing 28 days",
        "reference.window = trailing",
        _set("reference", "window", "trailing"),
    ),
    Experiment(
        "E4",
        "Excluding surprising days avoids reference contamination",
        "exclusion off",
        _set("reference", "exclude_contaminated", False),
    ),
    Experiment(
        "E5",
        "Hysteresis keeps episodes whole",
        "hysteresis off",
        _set("scoring", "hysteresis", False),
    ),
    Experiment(
        "E5b",
        "Sustained-drop window catches gradual drops",
        "S1_sustained_drop off",
        _disable("S1_sustained_drop"),
    ),
    Experiment("E8", "Channel-mix test adds signal, not noise", "S5_mix on", _enable("S5_mix")),
)


def _summary(m: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "precision",
        "recall",
        "f1",
        "fpr",
        "pr_auc",
        "fp",
        "n_pred_episodes",
        "episode_precision_overlap",
        "episode_precision_strict",
        "episodes_detected",
        "n_true_episodes",
    )
    return {k: m[k] for k in keys} | {"recall_by_type": m["recall_by_type"]}


def run_experiments(
    daily: pd.DataFrame, cfg: dict[str, Any], channels: list[str]
) -> list[dict[str, Any]]:
    seed = int(cfg["evaluation"]["seed"])
    ev_kw = {
        "bootstrap_reps": 200,
        "seed": seed,
        "strict_share": cfg["evaluation"]["strict_episode_share"],
    }
    rows: list[dict[str, Any]] = []
    base_det = None
    for exp in DETECTOR_EXPERIMENTS:
        c = copy.deepcopy(cfg)
        if exp.mutate:
            exp.mutate(c)
        det = run_detector(daily, c, channels)
        if exp.id == "B1":
            base_det = det
        cal = calibrate_threshold(det, c)
        scored = score_from_config(det, c, cal.threshold)
        rows.append(
            {
                "id": exp.id,
                "hypothesis": exp.hypothesis,
                "change": exp.change,
                "threshold": cal.threshold,
                **_summary(evaluate(scored, **ev_kw)),
            }
        )
    assert base_det is not None
    for ch in run_challengers(daily, base_det, cfg):
        rows.append(
            {
                "id": ch.id,
                "hypothesis": ch.hypothesis,
                "change": "replace detector",
                "threshold": None,
                **_summary(evaluate(ch.frame, **ev_kw)),
            }
        )
    return rows


def experiments_markdown(rows: list[dict[str, Any]]) -> str:
    head = (
        "| ID | Hypothesis | Change | S* | Ep. precision (overlap / strict) | Episodes found | "
        "Day recall | FPR | FP days | PR-AUC |\n|---|---|---|---|---|---|---|---|---|---|\n"
    )
    body = ""
    for r in rows:
        thr = f"{r['threshold']:.2f}" if r["threshold"] is not None else "—"
        body += (
            f"| {r['id']} | {r['hypothesis']} | {r['change']} | {thr} | "
            f"{r['episode_precision_overlap']:.2f} / {r['episode_precision_strict']:.2f} "
            f"({r['n_pred_episodes']} predicted) | "
            f"{r['episodes_detected']} of {r['n_true_episodes']} | "
            f"{r['recall']:.2f} | {100 * r['fpr']:.2f}% | {r['fp']} | {r['pr_auc']:.3f} |\n"
        )
    return head + body
