"""Which alerts the live data calls for, one per merchant-day.

While a day is open only signals that later payments cannot undo are *confirmed*: a payment-count
surge (the count only grows, so the final surprise is at least today's). Declines, cancellations
and amounts are *early warnings*: later payments may bring them back to normal. Drops and silence
are only judged when the day has ended (*day_result*), because a half-finished day always looks
low. The store turns an early warning that ended without a flag into *cleared*.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import pandas as pd

from satim.live.detect import channels
from satim.pipeline import explain
from satim.pipeline.impact import level_without_value

CONFIRMING = "S2_volume"
WARNING_SIGNALS = ("S3_decline", "S6_reversal", "S2_amount")
_PHRASES = {
    "confirmed": "confirmed while the day is in progress",
    "early_warning": "early warning, the day is not over",
}


def _message(item: Mapping[str, Any]) -> str:
    phrase = _PHRASES.get(item["level"], f"{item['criticality']}, the day has ended")
    names = ", ".join(e["name"] for e in item.get("explained_by", []))
    note = f" Explained by event: {names}." if names else ""
    return f"{item['merchant_id']}: {item['signal_label']} ({phrase}).{note}"


def _open_day_rows(scored: pd.DataFrame, day: date, detection: Mapping[str, Any]) -> pd.DataFrame:
    """Rows of the open day that call for an alert, with ``signal_type`` and ``level`` set."""
    s_star = float(detection["scoring"]["threshold_surprise"])
    enabled = set(detection["signals"]["enabled"])
    rows = scored[scored["day"] == pd.Timestamp(day)]
    picked = []
    for _, row in rows.iterrows():
        raw = float(row["surprise_raw"])
        factor = float(row["surprise"]) / raw if raw > 0 else 1.0  # early-days damping
        found = {
            s: float(row[f"s_{s}"]) * factor
            for s in (CONFIRMING, *WARNING_SIGNALS)
            if s in enabled and float(row[f"s_{s}"]) * factor >= s_star
        }
        if not found:
            continue
        signal = CONFIRMING if CONFIRMING in found else max(found, key=found.get)
        level = "confirmed" if signal == CONFIRMING else "early_warning"
        picked.append(
            row.copy().to_dict()
            | {
                "signal_type": signal,
                "level": level,
                # a half-finished day has no meaningful value yet: the type's minimum level
                "criticality": level_without_value(signal, detection),
                "value_reference_dzd": None,
                "impact_dzd": None,
            }
        )
    return pd.DataFrame(picked)


def desired(
    scored: pd.DataFrame,
    judged_items: list[dict],
    open_day: date | None,
    cleaning: Mapping[str, Any],
    detection: Mapping[str, Any],
    actions: Mapping[str, Any],
    explainer: Any = None,
) -> list[dict]:
    """Alerts for the ended days (from ``judged_items``) and for the open day.

    ``explainer`` (a calendar ``Explainer``) adds ``explained_by`` and lowers the criticality of
    alerts that a holiday or event explains."""
    category = (
        scored.drop_duplicates("merchant_id").set_index("merchant_id")["category"].to_dict()
        if not scored.empty
        else {}
    )
    out = [
        {
            **{k: a[k] for k in _FIELDS},
            "level": "day_result",
            "category": category.get(a["merchant_id"]),
        }
        for a in judged_items
    ]
    if open_day is not None and not scored.empty:
        rows = _open_day_rows(scored, open_day, detection)
        if not rows.empty:
            levels = dict(zip(rows["merchant_id"], rows["level"], strict=True))
            table = explain.explain_anomalies(
                rows.assign(is_anomaly=True),
                dict(actions),
                dict(detection),
                dict(cleaning["channel_labels"]),
                channels(cleaning),
            )
            for r in table.to_dict("records"):
                out.append(
                    {**{k: r[k] for k in _FIELDS}, "day": r["day"].date()}
                    | {
                        "level": levels[r["merchant_id"]],
                        "category": category.get(r["merchant_id"]),
                    }
                )
    if explainer is not None:
        out = [explainer.apply(a) for a in out]
    else:
        out = [a | {"explained_by": [], "original_criticality": None} for a in out]
    return [a | {"message": _message(a)} for a in out]


_FIELDS = (
    "merchant_id",
    "day",
    "signal_type",
    "signal_label",
    "criticality",
    "explanation",
    "recommended_action",
    "owner_team",
)
