"""Alternative detectors evaluated under the same protocol as B1 (modeling plan §P6, §P7).

* B0  — naive ratio rule ("a junior analyst with Excel").
* E6  — logistic regression on B1's surprise features, leave-one-episode-merchant-out.
* E7  — IsolationForest on merchant-relative features (unsupervised).

Each function returns a frame with ``merchant_id, day, is_anomaly, anomaly_score`` for every
row of the detector output, so :func:`evaluate.evaluate` can score them identically.
"""

from __future__ import annotations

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


def logistic_loeo(
    det: pd.DataFrame, target_fpr: float, seed: int = 42, label_col: str = "label"
) -> pd.DataFrame:
    df = _with_persistence(det)
    features = [f"s_{s}" for s in SIGNALS] + ["s_max_prev1"]
    lab = df[df[label_col].notna()].reset_index(drop=True)
    y = lab[label_col].astype(int).to_numpy()
    X = lab[features].to_numpy()
    oof = np.zeros(len(lab))
    for test_idx in episode_merchant_folds(lab, label_col):
        train = np.setdiff1d(np.arange(len(lab)), test_idx)
        clf = make_pipeline(
            StandardScaler(),
            LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000, random_state=seed),
        )
        clf.fit(X[train], y[train])
        oof[test_idx] = clf.predict_proba(X[test_idx])[:, 1]
    cut = threshold_for_fpr(oof, y == 0, target_fpr)
    out = lab.loc[:, KEYS].copy()
    out["anomaly_score"] = oof
    out["is_anomaly"] = oof >= cut
    return out


def isolation_forest(
    det: pd.DataFrame, target_fpr: float, seed: int = 42, label_col: str = "label"
) -> pd.DataFrame:
    df = det.sort_values(KEYS).copy()
    feats = pd.DataFrame(
        {
            "count_ratio": np.log((df["n_tx"] + 1) / (df["lambda_expected"] + 1)),
            "decline_excess": df["decline_rate"] - df["r0_decline"],
            "reversal_excess": df["reversal_rate"] - df["r0_reversal"],
            "amount_z": df["amt_z"],
            "window_ratio": np.log((df["window_n"] + 1) / (df["window_lambda"] + 1)),
            "mix": df["s_S5_mix"],
        }
    ).fillna(0.0)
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
