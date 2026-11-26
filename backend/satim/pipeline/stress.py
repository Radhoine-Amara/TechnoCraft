"""Stress tests for what the training labels cannot show (modeling plan §P8.5, §P10).

Synthetic patterns are injected into *normal* training merchant-days at the daily-aggregate
level, the detector is re-run with the frozen configuration and threshold, and we measure how
often the injected days are flagged. Validation only — never used for training or threshold
selection (official-data rule).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from satim.pipeline.detector import run_detector
from satim.pipeline.scoring import score_from_config

COUNT_COLS = (
    "n_tx",
    "n_accepted",
    "n_declined",
    "n_cancelled",
    "n_refunded",
    "n_reversal",
    "n_amt_valid",
    "n_cards",
)


def _scale_counts(
    df: pd.DataFrame,
    idx: np.ndarray,
    factor: np.ndarray,
    rng: np.random.Generator,
    channels: list[str],
) -> None:
    """Thin (factor < 1) or inflate (factor > 1) a day's activity, keeping its composition."""
    n_old = df.loc[idx, "n_tx"].to_numpy(dtype=float)
    n_new = rng.poisson(np.maximum(n_old * factor, 0.0))
    share = np.divide(n_new, n_old, out=np.zeros_like(n_old), where=n_old > 0)
    cols = [*COUNT_COLS, *[f"ch_{c}" for c in channels], "amt_sum", "log_amt_sum", "log_amt_sumsq"]
    for col in cols:
        vals = df.loc[idx, col].to_numpy(dtype=float) * share
        df.loc[idx, col] = np.rint(vals) if col.startswith(("n_", "ch_")) else vals
    df.loc[idx, "n_tx"] = n_new
    no_amt = df.loc[idx, "n_amt_valid"].to_numpy() < 1
    df.loc[idx[no_amt], ["amt_median", "log_amt_median"]] = np.nan


def _rates(df: pd.DataFrame) -> None:
    for col in ("n_declined", "n_reversal", "n_amt_valid"):
        df[col] = np.minimum(df[col], df["n_tx"])
    n = df["n_tx"].clip(lower=1)
    df["decline_rate"] = np.where(df["n_tx"] > 0, df["n_declined"] / n, 0.0)
    df["reversal_rate"] = np.where(df["n_tx"] > 0, df["n_reversal"] / n, 0.0)


def _targets(daily: pd.DataFrame, rng: np.random.Generator, k: int) -> np.ndarray:
    """k normal labelled days after 1 Oct, from merchants without a labelled episode."""
    bad_m = set(daily.loc[daily["label"] == 1, "merchant_id"])
    pool = daily[
        (daily["label"] == 0) & (daily["day"] >= "2026-10-01") & ~daily["merchant_id"].isin(bad_m)
    ]
    pool = pool.drop_duplicates(
        "merchant_id"
    )  # one target per merchant keeps injections independent
    return np.sort(rng.choice(pool.index.to_numpy(), size=min(k, len(pool)), replace=False))


def _flag_rate(
    daily: pd.DataFrame, cfg: dict[str, Any], channels: list[str], rows: pd.DataFrame
) -> float:
    scored = score_from_config(run_detector(daily, cfg, channels), cfg)
    hit = scored.merge(rows, on=["merchant_id", "day"])
    return float(hit["is_anomaly"].mean()) if len(hit) else float("nan")


def run_stress_tests(
    daily: pd.DataFrame, cfg: dict[str, Any], channels: list[str], seed: int = 42, k: int = 12
) -> list[dict[str, Any]]:
    base = daily.sort_values(["day", "merchant_id"]).reset_index(drop=True)
    results: list[dict[str, Any]] = []

    def injected(
        name: str,
        expect: str,
        mutate: Callable[[pd.DataFrame, np.ndarray, np.random.Generator], None],
    ) -> None:
        rng = np.random.default_rng(seed)
        df = base.copy()
        idx = _targets(df, rng, k)
        mutate(df, idx, rng)
        _rates(df)
        rate = _flag_rate(df, cfg, channels, df.loc[idx, ["merchant_id", "day"]])
        results.append({"test": name, "expectation": expect, "n_days": len(idx), "flag_rate": rate})

    injected(
        "drop -60% (one day)",
        "detect",
        lambda d, i, r: _scale_counts(d, i, np.full(len(i), 0.4), r, channels),
    )
    injected(
        "surge x3 (one day)",
        "detect",
        lambda d, i, r: _scale_counts(d, i, np.full(len(i), 3.0), r, channels),
    )

    def declines(d: pd.DataFrame, i: np.ndarray, r: np.random.Generator) -> None:
        d.loc[i, "n_declined"] = r.binomial(d.loc[i, "n_tx"].to_numpy(), 0.4)

    injected("decline rate 40%", "detect", declines)
    injected(
        "zero-transaction day",
        "detect",
        lambda d, i, r: _scale_counts(d, i, np.zeros(len(i)), r, channels),
    )

    # holiday: every merchant -40% on one day -> expect no flags
    df = base.copy()
    hday = pd.Timestamp("2026-10-07")
    idx = df.index[df["day"] == hday].to_numpy()
    _scale_counts(df, idx, np.full(len(idx), 0.6), np.random.default_rng(seed), channels)
    _rates(df)
    results.append(
        {
            "test": "holiday (all merchants -40%)",
            "expectation": "no flags",
            "n_days": len(idx),
            "flag_rate": _flag_rate(df, cfg, channels, df.loc[idx, ["merchant_id", "day"]]),
        }
    )

    # systemic outage: 3 merchants -60% on the same day -> expect all three flagged
    df = base.copy()
    mids = sorted(set(df["merchant_id"]) - set(df.loc[df["label"] == 1, "merchant_id"]))[:3]
    idx = df.index[
        (df["day"] == pd.Timestamp("2026-10-12")) & df["merchant_id"].isin(mids)
    ].to_numpy()
    _scale_counts(df, idx, np.full(len(idx), 0.4), np.random.default_rng(seed), channels)
    _rates(df)
    results.append(
        {
            "test": "systemic drop (3 merchants -60%)",
            "expectation": "detect",
            "n_days": len(idx),
            "flag_rate": _flag_rate(df, cfg, channels, df.loc[idx, ["merchant_id", "day"]]),
        }
    )

    # gradual drift +15% over two weeks -> expect no flags
    df = base.copy()
    m = mids[0]
    span = (df["merchant_id"] == m) & df["day"].between("2026-10-01", "2026-10-14")
    idx = df.index[span].to_numpy()
    ramp = 1.0 + 0.15 * np.linspace(0, 1, len(idx))
    _scale_counts(df, idx, ramp, np.random.default_rng(seed), channels)
    _rates(df)
    results.append(
        {
            "test": "drift +15% over 14 days",
            "expectation": "no flags",
            "n_days": len(idx),
            "flag_rate": _flag_rate(df, cfg, channels, df.loc[idx, ["merchant_id", "day"]]),
        }
    )

    # new merchant: hide the first 40 days of a normal merchant -> FPR on its first 11 days <= 1%
    flags, total = 0, 0
    for m in mids:
        first = base.loc[base["merchant_id"] == m, "day"].min()
        df = base[~((base["merchant_id"] == m) & (base["day"] < first + pd.Timedelta(days=40)))]
        scored = score_from_config(run_detector(df, cfg, channels), cfg)
        new = (
            scored[(scored["merchant_id"] == m) & (scored["label"] == 0)]
            .sort_values("day")
            .head(11)
        )
        flags += int(new["is_anomaly"].sum())
        total += len(new)
    results.append(
        {
            "test": "new merchant (first 11 days)",
            "expectation": "FPR <= 1%",
            "n_days": total,
            "flag_rate": flags / total if total else float("nan"),
        }
    )
    return results


def stress_markdown(rows: list[dict[str, Any]]) -> str:
    out = "| Stress test | Expectation | Days | Flagged |\n|---|---|---|---|\n"
    for r in rows:
        out += (
            f"| {r['test']} | {r['expectation']} | {r['n_days']} | {100 * r['flag_rate']:.0f}% |\n"
        )
    return out
