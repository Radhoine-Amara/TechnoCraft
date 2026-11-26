"""Evaluation utilities (modeling plan §P8). Identical protocol for every method.

Episode = maximal run of consecutive flagged days for one merchant. Two variants of episode
precision are reported because the organisers' exact definition is unconfirmed:
``overlap`` (an episode is correct if it touches >= 1 true anomalous day) and ``strict``
(>= ``strict_share`` of its days are true anomalies).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score


def episodes(df: pd.DataFrame, flag_col: str) -> pd.DataFrame:
    """[merchant_id, start, end, n_days] for runs of consecutive flagged calendar days."""
    f = df.loc[df[flag_col].astype(bool), ["merchant_id", "day"]].sort_values(
        ["merchant_id", "day"]
    )
    if f.empty:
        return pd.DataFrame(columns=["merchant_id", "start", "end", "n_days"])
    new = (f["merchant_id"] != f["merchant_id"].shift()) | (
        f["day"] - f["day"].shift() != pd.Timedelta(days=1)
    )
    f = f.assign(ep=new.cumsum())
    ep = f.groupby("ep").agg(
        merchant_id=("merchant_id", "first"), start=("day", "min"), end=("day", "max")
    )
    ep["n_days"] = (ep["end"] - ep["start"]).dt.days + 1
    return ep.reset_index(drop=True)


def _true_days_in(ep: pd.Series, truth_days: dict[str, set]) -> int:
    days = pd.date_range(ep["start"], ep["end"], freq="D")
    return sum(d in truth_days.get(ep["merchant_id"], set()) for d in days)


def episode_scores(
    df: pd.DataFrame, flag_col: str, label_col: str, strict_share: float = 0.5
) -> dict[str, Any]:
    truth = df[df[label_col] == 1]
    truth_days: dict[str, set] = truth.groupby("merchant_id")["day"].apply(set).to_dict()
    pred_ep = episodes(df, flag_col)
    true_ep = episodes(df.assign(_t=df[label_col] == 1), "_t")
    hits = (
        pred_ep.apply(lambda e: _true_days_in(e, truth_days), axis=1)
        if len(pred_ep)
        else pd.Series(dtype=int)
    )
    n_pred = len(pred_ep)
    overlap_ok = int((hits > 0).sum()) if n_pred else 0
    strict_ok = int((hits >= strict_share * pred_ep["n_days"]).sum()) if n_pred else 0

    flagged = df[df[flag_col].astype(bool)].groupby("merchant_id")["day"].apply(set).to_dict()
    detected = 0
    for _, e in true_ep.iterrows():
        days = set(pd.date_range(e["start"], e["end"], freq="D"))
        detected += bool(days & flagged.get(e["merchant_id"], set()))
    return {
        "n_pred_episodes": n_pred,
        "n_true_episodes": len(true_ep),
        "episode_precision_overlap": overlap_ok / n_pred if n_pred else 0.0,
        "episode_precision_strict": strict_ok / n_pred if n_pred else 0.0,
        "episodes_detected": detected,
        "episode_recall": detected / len(true_ep) if len(true_ep) else 0.0,
    }


def point_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray) -> dict[str, float]:
    y_true, y_pred = y_true.astype(bool), y_pred.astype(bool)
    tp = int((y_true & y_pred).sum())
    fp = int((~y_true & y_pred).sum())
    fn = int((y_true & ~y_pred).sum())
    tn = int((~y_true & ~y_pred).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "fpr": fp / (fp + tn) if fp + tn else 0.0,
        "pr_auc": float(average_precision_score(y_true, y_score)) if y_true.any() else float("nan"),
    }


def bootstrap_fpr_ci(
    df: pd.DataFrame, flag_col: str, label_col: str, reps: int = 1000, seed: int = 42
) -> tuple[float, float]:
    """95% CI of the FPR on normal days, resampling merchants with replacement."""
    normal = df[df[label_col] == 0]
    per = normal.groupby("merchant_id").agg(fp=(flag_col, "sum"), n=(flag_col, "size"))
    rng = np.random.default_rng(seed)
    fp, n = per["fp"].to_numpy(dtype=float), per["n"].to_numpy(dtype=float)
    idx = rng.integers(0, len(per), size=(reps, len(per)))
    rates = fp[idx].sum(axis=1) / n[idx].sum(axis=1)
    return float(np.quantile(rates, 0.025)), float(np.quantile(rates, 0.975))


def recall_by_type(
    df: pd.DataFrame, flag_col: str, label_col: str, type_col: str
) -> dict[str, str]:
    """Per anomaly type: 'flagged days of total days' as counts, never false decimals."""
    pos = df[df[label_col] == 1]
    return {
        t: f"{int(g[flag_col].astype(bool).sum())} of {len(g)} days"
        for t, g in pos.groupby(type_col, sort=True)
    }


def evaluate(
    df: pd.DataFrame,
    flag_col: str = "is_anomaly",
    score_col: str = "anomaly_score",
    label_col: str = "label",
    type_col: str = "anomaly_type",
    strict_share: float = 0.5,
    bootstrap_reps: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Full metric set on the labelled rows of ``df``."""
    lab = df[df[label_col].notna()].copy()
    lab[label_col] = lab[label_col].astype(int)
    m = point_metrics(
        lab[label_col].to_numpy(), lab[flag_col].to_numpy(), lab[score_col].to_numpy()
    )
    m.update(episode_scores(lab, flag_col, label_col, strict_share))
    lo, hi = bootstrap_fpr_ci(lab, flag_col, label_col, bootstrap_reps, seed)
    m["fpr_ci95"] = [lo, hi]
    m["recall_by_type"] = recall_by_type(lab, flag_col, label_col, type_col)
    m["n_labelled"] = len(lab)
    m["n_normal"] = int((lab[label_col] == 0).sum())
    return m
