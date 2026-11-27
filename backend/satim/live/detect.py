"""Score live days with the official engine: the pipeline's history plus live payments.

Nothing here is new detection logic: the same features, detector, threshold and explanations as
``satim.pipeline.run``. Streaming the official test days through it gives the official results.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import pandas as pd

from satim.pipeline import explain, features
from satim.pipeline.detector import run_detector
from satim.pipeline.impact import add_criticality
from satim.pipeline.scoring import add_confidence, score_from_config

TX_COLUMNS = (
    "merchant_id",
    "ts",
    "day",
    "hour",
    "card_ref",
    "amount",
    "amount_valid",
    "channel",
    "status",
    "category",
)
_NO_TEMPLATE = pd.DataFrame(
    {"merchant_id": pd.Series(dtype=str), "day": pd.Series(dtype="datetime64[ns]")}
)


def channels(cleaning: Mapping[str, Any]) -> list[str]:
    return sorted(set(cleaning["channel_map"].values()) | {"other"})


def score_live(
    history: pd.DataFrame,
    live: pd.DataFrame,
    cleaning: Mapping[str, Any],
    detection: Mapping[str, Any],
    holidays: pd.DataFrame,
    live_start: date,
) -> pd.DataFrame:
    """Every merchant-day from the first live day on, scored. Empty without live payments."""
    if live.empty:
        return pd.DataFrame()
    tx = pd.concat(
        [history.loc[:, list(TX_COLUMNS)], live.loc[:, list(TX_COLUMNS)]], ignore_index=True
    )
    tx["day"] = pd.to_datetime(tx["day"])
    tx["tx_id"] = range(len(tx))
    start = pd.Timestamp(live_start)
    chans = channels(cleaning)
    merchants = features.build_merchants(tx, _NO_TEMPLATE, start)
    grid = features.build_grid(merchants, _NO_TEMPLATE, tx["day"].max(), start)
    daily = features.build_daily(tx, grid, chans)
    daily = daily.merge(merchants.loc[:, ["merchant_id", "category"]], on="merchant_id", how="left")
    daily = features.add_calendar(daily, holidays)
    det = run_detector(daily, dict(detection), chans)
    scored = add_confidence(score_from_config(det, dict(detection)), dict(detection))
    scored = add_criticality(scored, detection)  # before filtering: it needs the history
    return scored[scored["day"] >= start].reset_index(drop=True)


def judged(
    scored: pd.DataFrame,
    closed_through: date | None,
    cleaning: Mapping[str, Any],
    detection: Mapping[str, Any],
    actions: Mapping[str, Any],
) -> list[dict]:
    """Explained flags of the days that have ended, newest first."""
    if scored.empty or closed_through is None:
        return []
    done = scored[scored["day"] <= pd.Timestamp(closed_through)]
    table = explain.explain_anomalies(
        done, dict(actions), dict(detection), dict(cleaning["channel_labels"]), channels(cleaning)
    )
    keep = (
        "anomaly_id",
        "merchant_id",
        "day",
        "signal_type",
        "signal_label",
        "criticality",
        "anomaly_score",
        "explanation",
        "recommended_action",
        "owner_team",
    )
    table = table.sort_values(["day", "anomaly_score"], ascending=[False, False])
    return [{**{k: r[k] for k in keep}, "day": r["day"].date()} for r in table.to_dict("records")]
