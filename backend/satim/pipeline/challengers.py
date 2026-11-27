"""Alternative detectors evaluated under the same protocol as B1 (modeling plan §P6, §P7).

* B0  — naive ratio rule ("a junior analyst with Excel").
* E6  — logistic regression on B1's surprise features, leave-one-episode-merchant-out.
* E7  — IsolationForest on merchant-relative features (unsupervised).
* E9  — LightGBM on B1's surprises + merchant-relative features, leave-one-episode-merchant-out.

Each function returns a frame with ``merchant_id, day, is_anomaly, anomaly_score`` for every
row of the detector output, so :func:`evaluate.evaluate` can score them identically.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from satim.pipeline.detector import SIGNALS
from satim.pipeline.scoring import threshold_for_fpr

KEYS = ["merchant_id", "day"]


def b0_naive(daily: pd.DataFrame, min_days: int = 7) -> pd.DataFrame:
    """Flag n < 0.5*mean, n > 2*mean or decline rate > 0.3 (mean = all own past days)."""
    df = daily.sort_values(KEYS).copy()
    g = df.groupby("merchant_id")["n_tx"]
    past_mean = g.transform(lambda s: s.shift().expanding().mean())
    past_n = g.cumcount()
    ok = (past_n >= min_days) & (past_mean > 0)
    mean = past_mean.where(ok, np.nan)
    raw = np.fmax.reduce(
        [
            (0.5 * mean / df["n_tx"].clip(lower=0.5)).fillna(0).to_numpy(),
            (df["n_tx"] / (2 * mean)).fillna(0).to_numpy(),
            (df["decline_rate"] / 0.3).where(ok, 0).to_numpy(),
        ]
    )
    df["is_anomaly"] = raw >= 1.0
    df["anomaly_score"] = raw / (1.0 + raw)
    return df.loc[:, [*KEYS, "is_anomaly", "anomaly_score"]]


def _with_persistence(det: pd.DataFrame) -> pd.DataFrame:
    df = det.sort_values(KEYS).copy()
    df["s_max_prev1"] = df.groupby("merchant_id")["surprise"].shift().fillna(0.0)
    return df


def episode_merchant_folds(labelled: pd.DataFrame, label_col: str = "label") -> list[np.ndarray]:
    """One fold per episode merchant; normal merchants are spread round-robin across folds."""
    pos_m = sorted(labelled.loc[labelled[label_col] == 1, "merchant_id"].unique())
    neg_m = sorted(set(labelled["merchant_id"]) - set(pos_m))
    if not pos_m:
        raise ValueError("no positive merchants for leave-one-episode-out folds")
    groups: list[list[str]] = [[m] for m in pos_m]
    for i, m in enumerate(neg_m):
        groups[i % len(groups)].append(m)
    mids = labelled["merchant_id"].to_numpy()
    return [np.flatnonzero(np.isin(mids, g)) for g in groups]


def relative_features(det: pd.DataFrame) -> pd.DataFrame:
    """Merchant-relative features (today vs. the detector's past-only reference), NaN -> 0."""
    return pd.DataFrame(
        {
            "count_ratio": np.log((det["n_tx"] + 1) / (det["lambda_expected"] + 1)),
            "decline_excess": det["decline_rate"] - det["r0_decline"],
            "reversal_excess": det["reversal_rate"] - det["r0_reversal"],
            "amount_z": det["amt_z"],
            "window_ratio": np.log((det["window_n"] + 1) / (det["window_lambda"] + 1)),
            "mix": det["s_S5_mix"],
        },
        index=det.index,
    ).fillna(0.0)


def _loeo_scored(
    lab: pd.DataFrame,
    X: np.ndarray,
    make_model: Callable[[], Any],
    target_fpr: float,
    label_col: str,
) -> pd.DataFrame:
    """Out-of-fold probabilities over episode-merchant folds, thresholded at ``target_fpr``.

    Every labelled row is scored by a model that never saw its merchant, so the pooled scores
    can be thresholded and evaluated exactly like B1's.
    """
    y = lab[label_col].astype(int).to_numpy()
    oof = np.zeros(len(lab))
    for test_idx in episode_merchant_folds(lab, label_col):
        train = np.setdiff1d(np.arange(len(lab)), test_idx)
        model = make_model()
        model.fit(X[train], y[train])
        oof[test_idx] = model.predict_proba(X[test_idx])[:, 1]
    cut = threshold_for_fpr(oof, y == 0, target_fpr)
    out = lab.loc[:, KEYS].copy()
    out["anomaly_score"] = oof
    out["is_anomaly"] = oof >= cut
    return out


def logistic_loeo(
    det: pd.DataFrame, target_fpr: float, seed: int = 42, label_col: str = "label"
) -> pd.DataFrame:
    df = _with_persistence(det)
    features = [f"s_{s}" for s in SIGNALS] + ["s_max_prev1"]
    lab = df[df[label_col].notna()].reset_index(drop=True)
    return _loeo_scored(
        lab,
        lab[features].to_numpy(),
        lambda: make_pipeline(
            StandardScaler(),
            LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000, random_state=seed),
        ),
        target_fpr,
        label_col,
    )


# Fixed, deliberately small and regularised. Not tuned: with 31 positive days in 7 episodes any
# search over these would be fitted to the evaluation folds themselves (modeling plan §P6).
LGBM_PARAMS: dict[str, Any] = {
    "n_estimators": 200,
    "learning_rate": 0.05,
    "num_leaves": 7,
    "max_depth": 3,
    "min_child_samples": 5,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "class_weight": "balanced",
    "deterministic": True,
    "force_row_wise": True,
    "n_jobs": 1,
    "verbose": -1,
}


def lightgbm_loeo(
    det: pd.DataFrame, target_fpr: float, seed: int = 42, label_col: str = "label"
) -> pd.DataFrame:
    """E9 — gradient-boosted trees on B1's surprises + merchant-relative features, LOEO-trained.

    The design the modeling plan superseded (``docs/design/02-architecture.md`` §6.1), kept as a
    challenger so the decision is backed by numbers under the same protocol as E6.
    """
    from lightgbm import LGBMClassifier  # optional heavy import, only for this experiment

    df = _with_persistence(det)
    lab = df[df[label_col].notna()].reset_index(drop=True)
    X = pd.concat(
        [lab[[f"s_{s}" for s in SIGNALS] + ["s_max_prev1"]], relative_features(lab)], axis=1
    ).to_numpy(dtype=float)
    return _loeo_scored(
        lab,
        X,
        lambda: LGBMClassifier(random_state=seed, **LGBM_PARAMS),
        target_fpr,
        label_col,
    )


def isolation_forest(
    det: pd.DataFrame, target_fpr: float, seed: int = 42, label_col: str = "label"
) -> pd.DataFrame:
    df = det.sort_values(KEYS).copy()
    feats = relative_features(df)
    fit_rows = (df["split"] == "train").to_numpy() & df["lambda_expected"].notna().to_numpy()
    model = IsolationForest(n_estimators=300, random_state=seed)
    model.fit(feats[fit_rows])
    raw = -model.score_samples(feats)
    lo, hi = raw.min(), raw.max()
    score = (raw - lo) / (hi - lo) if hi > lo else np.zeros_like(raw)
    normal = df[label_col].eq(0).to_numpy()
    cut = threshold_for_fpr(score, normal, target_fpr)
    out = df.loc[:, KEYS].copy()
    out["anomaly_score"] = score
    out["is_anomaly"] = score >= cut
    return out
