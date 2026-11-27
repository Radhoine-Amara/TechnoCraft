"""Turn detector surprises into ``is_anomaly`` + ``anomaly_score`` (modeling plan §P6, §P9).

* ``is_anomaly = S >= S*`` — or, with hysteresis, ``S >= ratio * S*`` when the merchant's
  previous calendar day was flagged (a drop that eases slightly stays one episode).
* ``anomaly_score = 1 / (1 + exp(-(S_eff - S*) / T))`` where ``S_eff = S / ratio`` on continued
  days, so ``score >= 0.5  <=>  is_anomaly`` always holds.
* ``S*`` is the smallest value whose false-positive rate on normal training days is at most
  ``target_fpr`` — set from 1,859 negatives instead of 7 positive episodes, so it is stable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from satim.pipeline.detector import BASELINE_SOURCES


def apply_threshold(
    det: pd.DataFrame,
    s_star: float,
    temperature: float = 0.5,
    hysteresis: bool = True,
    ratio: float = 0.7,
    surprise_col: str = "surprise",
) -> pd.DataFrame:
    """Add ``is_anomaly``, ``anomaly_score``, ``surprise_eff`` and ``continued`` columns."""
    if s_star <= 0 or temperature <= 0 or not 0 < ratio <= 1:
        raise ValueError("s_star and temperature must be > 0 and ratio in (0, 1]")
    df = det.sort_values(["merchant_id", "day"]).copy()
    s = df[surprise_col].to_numpy(dtype=float)
    mids = df["merchant_id"].to_numpy()
    days = df["day"].to_numpy()
    flag = np.zeros(len(df), dtype=bool)
    cont = np.zeros(len(df), dtype=bool)
    eff = s.copy()
    one_day = np.timedelta64(1, "D")
    for i in range(len(df)):
        if s[i] >= s_star:
            flag[i] = True
        elif (
            hysteresis
            and i > 0
            and mids[i - 1] == mids[i]
            and days[i] - days[i - 1] == one_day
            and flag[i - 1]
            and s[i] >= ratio * s_star
        ):
            flag[i] = cont[i] = True
            eff[i] = s[i] / ratio
    df["surprise_eff"] = eff
    df["is_anomaly"] = flag
    df["continued"] = cont
    df["anomaly_score"] = 1.0 / (1.0 + np.exp(-(eff - s_star) / temperature))
    return df.sort_values(["day", "merchant_id"]).reset_index(drop=True)


def score_from_config(
    det: pd.DataFrame, cfg: dict[str, Any], s_star: float | None = None
) -> pd.DataFrame:
    sc = cfg["scoring"]
    return apply_threshold(
        det,
        s_star if s_star is not None else float(sc["threshold_surprise"]),
        float(sc["temperature"]),
        bool(sc["hysteresis"]),
        float(sc["hysteresis_ratio"]),
    )


def add_confidence(scored: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """Add ``confidence`` in [0, 1]: ``anomaly_score x reference reliability``.

    Reliability is ``confidence.reference_weight[baseline_source]``, multiplied by
    ``confidence.early_days_weight`` during a merchant's first ``cold_start.early_days`` days.
    A day judged against its own history keeps its score; the same score from a peer or network
    fallback, or from a merchant's first days, is less certain. Incident ranking uses it.
    """
    conf = cfg["confidence"]
    weights = {str(k): float(v) for k, v in conf["reference_weight"].items()}
    missing = set(BASELINE_SOURCES) - set(weights)
    if missing:
        raise ValueError(f"confidence.reference_weight is missing {sorted(missing)}")
    early = float(conf["early_days_weight"])
    if not all(0.0 <= w <= 1.0 for w in [*weights.values(), early]):
        raise ValueError("confidence weights must be within [0, 1]")
    unknown = set(scored["baseline_source"].unique()) - set(weights)
    if unknown:
        raise ValueError(f"no confidence weight for baseline_source {sorted(unknown)}")
    reliability = scored["baseline_source"].map(weights).astype(float)
    is_early = scored["age_days"] < int(cfg["cold_start"]["early_days"])
    reliability = reliability.where(~is_early, reliability * early)
    out = scored.copy()
    out["confidence"] = (out["anomaly_score"] * reliability).clip(0.0, 1.0)
    return out


@dataclass(frozen=True)
class Calibration:
    threshold: float
    target_fpr: float
    achieved_fpr: float
    n_normal: int
    n_false_positive: int
    curve: list[dict[str, float]]


def calibrate_threshold(
    det: pd.DataFrame, cfg: dict[str, Any], label_col: str = "label", surprise_col: str = "surprise"
) -> Calibration:
    """Smallest S* on the grid with FPR <= target on rows whose label is 0 (normal days)."""
    cal, sc = cfg["calibration"], cfg["scoring"]
    grid = np.round(np.arange(cal["grid_start"], cal["grid_stop"] + 1e-9, cal["grid_step"]), 6)
    normal = det[label_col].eq(0).to_numpy()
    if normal.sum() == 0:
        raise ValueError("calibration needs labelled normal days")
    curve: list[dict[str, float]] = []
    chosen: dict[str, float] | None = None
    for s_star in grid:
        scored = apply_threshold(
            det,
            float(s_star),
            sc["temperature"],
            sc["hysteresis"],
            sc["hysteresis_ratio"],
            surprise_col,
        )
        lab = scored[label_col]
        fp = int((scored["is_anomaly"] & lab.eq(0)).sum())
        tp = int((scored["is_anomaly"] & lab.eq(1)).sum())
        point = {"threshold": float(s_star), "fpr": fp / normal.sum(), "fp": fp, "tp": tp}
        curve.append(point)
        if chosen is None and point["fpr"] <= cal["target_fpr"]:
            chosen = point
    if chosen is None:
        chosen = curve[-1]
    return Calibration(
        threshold=chosen["threshold"],
        target_fpr=float(cal["target_fpr"]),
        achieved_fpr=chosen["fpr"],
        n_normal=int(normal.sum()),
        n_false_positive=int(chosen["fp"]),
        curve=curve,
    )


def threshold_for_fpr(scores: np.ndarray, normal: np.ndarray, target_fpr: float) -> float:
    """Generic FPR-controlled threshold for a continuous score (used for challengers)."""
    neg = np.sort(scores[normal])[::-1]
    allowed = int(np.floor(target_fpr * len(neg)))
    # flag if score > neg[allowed]  -> at most `allowed` negatives above the cut
    return float(np.nextafter(neg[allowed], np.inf)) if allowed < len(neg) else float(neg[-1])
