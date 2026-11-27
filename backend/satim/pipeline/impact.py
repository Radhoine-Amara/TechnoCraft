"""Criticality from money at risk (business rule B1, DL-021). It never changes flags or scores.

For a flagged merchant-day:

1. usual value = median accepted value of the previous ``reference_weekdays`` same weekdays that
   are not themselves unusual (else of all earlier usual days; unknown without history);
2. impact (DZD per day) = missing value for loss types (drop, interruption, declines), or
   ``exposure_weight`` x extra value for upward types;
3. level = the higher of the level for that impact and the minimum level of the signal;
4. raised one level (never more, Critical is the top) for a loss lasting ``duration_days``
   consecutive days, or a second episode of the same type within ``recurrence_days``.

Everything uses that day and earlier days only, so replay and live results agree.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from satim.pipeline.detector import SIGNALS

LEVELS = ("Low", "Medium", "High", "Critical")
# business types of B1: which signals belong together, and which of them lose money
TYPE_OF = {
    "S1_drop": "drop",
    "S1_sustained_drop": "drop",
    "S4_interruption": "interruption",
    "S3_decline": "decline",
    "S2_amount": "amount",
    "S2_volume": "surge",
    "S6_reversal": "surge",
    "S5_mix": "surge",
}
LOSS_TYPES = frozenset({"drop", "interruption", "decline"})
_ONE_DAY = pd.Timedelta(days=1)


def _validated(cfg: Mapping[str, Any]) -> Mapping[str, Any]:
    c = cfg["criticality"]
    t = c["da_thresholds"]
    if not float(t["critical"]) > float(t["high"]) > float(t["medium"]) > 0:
        raise ValueError("criticality.da_thresholds must be critical > high > medium > 0")
    floors = c["type_floor"]
    missing = set(SIGNALS) - set(floors)
    if missing or not set(floors.values()) <= set(LEVELS):
        raise ValueError(f"criticality.type_floor needs a valid level for every signal: {missing}")
    if not 0 <= float(c["exposure_weight"]) <= 1:
        raise ValueError("criticality.exposure_weight must be in [0, 1]")
    for key in ("reference_weekdays", "duration_days", "recurrence_days"):
        if int(c[key]) < 1:
            raise ValueError(f"criticality.{key} must be at least 1")
    return c


def level_without_value(signal: str, cfg: Mapping[str, Any]) -> str:
    """Level of a day whose value cannot be judged yet (live, day in progress)."""
    return _validated(cfg)["type_floor"][signal]


def _from_impact(impact: float, thresholds: Mapping[str, Any]) -> str:
    for level, key in (("Critical", "critical"), ("High", "high"), ("Medium", "medium")):
        if impact >= float(thresholds[key]):
            return level
    return "Low"


def _usual_values(days: list, values: np.ndarray, usual: np.ndarray, n: int) -> np.ndarray:
    """For each row, the usual accepted value computed from earlier usual days only."""
    out = np.full(len(days), np.nan)
    by_weekday: dict[int, list[float]] = {}
    every: list[float] = []
    for i, day in enumerate(days):
        past = by_weekday.get(day.day_of_week) or every
        if past:
            out[i] = float(np.median(past[-n:] if past is not every else past))
        if usual[i]:
            by_weekday.setdefault(day.day_of_week, []).append(float(values[i]))
            every.append(float(values[i]))
    return out


def _merchant_levels(rows: pd.DataFrame, c: Mapping[str, Any]) -> pd.DataFrame:
    days = list(rows["day"])
    values = rows["amt_sum"].to_numpy(dtype=float)
    ref = _usual_values(
        days, values, rows["in_reference"].to_numpy(dtype=bool), int(c["reference_weekdays"])
    )
    level = np.full(len(days), "None", dtype=object)
    impact = np.full(len(days), np.nan)
    last_seen: dict[str, pd.Timestamp] = {}  # type -> latest flagged day
    repeated: dict[str, bool] = {}  # type -> the running episode is a recurrence
    loss_run, loss_last = 0, None
    for i, (day, signal, flagged) in enumerate(
        zip(days, rows["signal_type"], rows["is_anomaly"], strict=True)
    ):
        if not flagged:
            continue
        kind = TYPE_OF[signal]
        previous = last_seen.get(kind)
        if previous is None or day - previous > _ONE_DAY:  # a new episode of this type
            repeated[kind] = previous is not None and (day - previous).days <= int(
                c["recurrence_days"]
            )
        last_seen[kind] = day
        if kind in LOSS_TYPES:
            loss_run = loss_run + 1 if loss_last == day - _ONE_DAY else 1
            loss_last = day

        found = LEVELS.index(c["type_floor"][signal])
        if np.isfinite(ref[i]):
            if kind in LOSS_TYPES:
                impact[i] = max(0.0, ref[i] - values[i])
            else:
                impact[i] = float(c["exposure_weight"]) * max(0.0, values[i] - ref[i])
            found = max(found, LEVELS.index(_from_impact(impact[i], c["da_thresholds"])))
        long_loss = kind in LOSS_TYPES and loss_run >= int(c["duration_days"])
        if long_loss or repeated[kind]:
            found = min(found + 1, len(LEVELS) - 1)
        level[i] = LEVELS[found]
    return pd.DataFrame(
        {"criticality": level, "value_reference_dzd": ref, "impact_dzd": impact}, index=rows.index
    )


def add_criticality(scored: pd.DataFrame, cfg: Mapping[str, Any]) -> pd.DataFrame:
    """``scored`` (every merchant-day, history included) with ``criticality``,
    ``value_reference_dzd`` and ``impact_dzd``. Row order is unchanged."""
    c = _validated(cfg)
    parts = [
        _merchant_levels(rows, c)
        for _, rows in scored.sort_values(["merchant_id", "day"]).groupby("merchant_id", sort=False)
    ]
    added = pd.concat(parts)
    out = scored.copy()
    for column in added.columns:
        out[column] = added[column].reindex(out.index)
    return out
