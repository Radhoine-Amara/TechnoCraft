"""Grounded plain-language explanations (ADR-008, modeling plan §P12).

Every flagged merchant-day gets an ``evidence`` dict of *pre-formatted* values computed by the
detector, and an explanation rendered from templates that may only use those values. The
grounding guarantee is mechanical: :func:`evidence_numbers` extracts every number from the
evidence, and tests assert that every number in the text belongs to that set.

Sentence plan (B4): 1) what & when, observed vs usual; 2) how rare; 3) likely operational
cause; 4) first action. Cause and action sentences live in config/triage.yaml (B4).
No sentence over 25 words, no statistical jargon, no forbidden terms.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

import numpy as np
import pandas as pd

from satim.pipeline.detector import SIGNAL_LABELS, SIGNALS
from satim.pipeline.impact import add_criticality
from satim.wording import assert_clean

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
JARGON_RE = re.compile(
    r"(?i)z-score|poisson|binomial|\bchi\b|chi-square|lambda|\bmad\b|\bmodel\b|surprise|\blog\b"
)
# What a cold-start day was compared with (detector.BASELINE_SOURCES); "own" needs no note.
REFERENCE_NOTES: dict[str, str] = {
    "peer_category_channel": "the typical activity of merchants in the same category with the "
    "same main payment channel",
    "peer_category": "the typical activity of merchants in the same category",
    "network": "the typical activity across all merchants",
}


# ----------------------------------------------------------------------------- formatting helpers
def fmt_int(x: float) -> str:
    return f"{round(float(x)):,}"


def fmt_pct(x: float) -> str:
    return f"{round(100 * float(x))}%"


def fmt_delta(observed: float, expected: float) -> str:
    if expected <= 0:
        return "no usual activity"
    d = round(100 * (observed - expected) / expected)
    return f"{d:+d}%".replace("-", "−") if d else "no change"


def rarity(surprise: float) -> str:
    """Surprise -> plain words, e.g. 4.2 -> 'about once in 10,000 days'."""
    k = int(math.floor(surprise))
    if k >= 6:
        return "less than once in 1,000,000 days"
    return f"about once in {10 ** max(k, 1):,} days"


def evidence_numbers(evidence: dict[str, Any]) -> set[str]:
    nums: set[str] = set()
    for v in evidence.values():
        if isinstance(v, str | int | float) and not isinstance(v, bool):
            nums.update(NUMBER_RE.findall(str(v)))
    return nums


# ----------------------------------------------------------------------------- evidence
def build_evidence(
    row: pd.Series, channel_labels: dict[str, str], channels: list[str], window_days: int
) -> dict[str, Any]:
    sig = row["signal_type"]
    day = pd.Timestamp(row["day"])
    n, expected = float(row["n_tx"]), float(row["lambda_adjusted"])
    ev: dict[str, Any] = {
        "merchant_id": row["merchant_id"],
        "category": row["category"],
        "day": day.strftime("%Y-%m-%d"),
        "day_display": day.strftime("%a %d %b %Y"),
        "dow_name": day.strftime("%A"),
        "signal_type": sig,
        "signal_label": SIGNAL_LABELS.get(sig, sig),
        "rarity": rarity(float(row["surprise"])),
        "continued": bool(row.get("continued", False)),
        "baseline_source": row["baseline_source"],
        "history_days": fmt_int(row["n_ref_days"]),
        "is_holiday": bool(row.get("is_holiday", False)),
        "holiday_name": row.get("holiday_name") if isinstance(row.get("holiday_name"), str) else "",
        "observed_tx": fmt_int(n),
        "expected_tx": fmt_int(expected),
        "tx_delta": fmt_delta(n, expected),
    }
    reference = row.get("value_reference_dzd")
    if reference is not None and pd.notna(reference):  # the money behind the criticality
        ev.update(
            value_observed_dzd=fmt_int(row["amt_sum"]),
            value_reference_dzd=fmt_int(reference),
        )
        if pd.notna(row.get("impact_dzd")):
            ev["impact_dzd"] = fmt_int(row["impact_dzd"])
    if sig == "S1_sustained_drop":
        wn, wl = float(row["window_n"]), float(row["window_lambda"])
        ev.update(
            window_days=str(window_days),
            window_observed=fmt_int(wn),
            window_expected=fmt_int(wl),
            window_delta=fmt_delta(wn, wl),
        )
    elif sig == "S2_volume":
        ev["expected_tx"] = fmt_int(row["lambda_expected"])
        ev["tx_delta"] = fmt_delta(n, float(row["lambda_expected"]))
    elif sig == "S2_amount":
        obs, ref = float(row["amt_median"]), float(row["amt_ref_median"])
        ev.update(
            observed_amount=fmt_int(obs),
            reference_amount=fmt_int(ref),
            amount_delta=fmt_delta(obs, ref),
        )
    elif sig in ("S3_decline", "S6_reversal"):
        k = row["n_declined"] if sig == "S3_decline" else row["n_reversal"]
        r0 = row["r0_decline"] if sig == "S3_decline" else row["r0_reversal"]
        ev.update(affected=fmt_int(k), rate=fmt_pct(k / max(n, 1)), usual_rate=fmt_pct(r0))
    elif sig == "S5_mix":
        shares = np.array([row[f"ch_{c}"] for c in channels], dtype=float) / max(n, 1)
        top = int(np.argmax(shares))
        ev.update(
            channel=channel_labels.get(channels[top], channels[top]),
            channel_share=fmt_pct(shares[top]),
        )
    return ev


# ----------------------------------------------------------------------------- rendering
def render_explanation(ev: dict[str, Any], action: str, cause: str) -> str:
    sig = ev["signal_type"]
    who = f"{ev['merchant_id']} ({ev['category']})"
    when = f"On {ev['day_display']}"
    if sig == "S1_sustained_drop":
        first = (
            f"Over the last {ev['window_days']} days, {who} processed {ev['window_observed']} "
            f"transactions, versus about {ev['window_expected']} expected ({ev['window_delta']})."
        )
    elif sig == "S2_amount":
        first = (
            f"{when}, the typical payment at {who} was {ev['observed_amount']} DZD, "
            f"versus about {ev['reference_amount']} DZD usually ({ev['amount_delta']})."
        )
    elif sig == "S3_decline":
        first = (
            f"{when}, {ev['affected']} of {ev['observed_tx']} payments at {who} were declined "
            f"({ev['rate']}), versus about {ev['usual_rate']} usually."
        )
    elif sig == "S6_reversal":
        first = (
            f"{when}, {ev['affected']} of {ev['observed_tx']} payments at {who} were cancelled "
            f"or refunded ({ev['rate']}), versus about {ev['usual_rate']} usually."
        )
    elif sig == "S5_mix":
        first = (
            f"{when}, {ev['channel']} carried {ev['channel_share']} of payments at {who}, "
            f"an unusual share for this merchant."
        )
    else:  # S1_drop, S4_interruption, S2_volume
        first = (
            f"{when}, {who} processed {ev['observed_tx']} transactions, versus about "
            f"{ev['expected_tx']} expected for a {ev['dow_name']} ({ev['tx_delta']})."
        )
    if ev["continued"]:
        second = "This continues the unusual activity seen the previous day."
    else:
        second = f"A day like this happens {ev['rarity']} for this merchant."
    parts = [first, second, cause, f"First action: {action}"]
    reference = REFERENCE_NOTES.get(ev["baseline_source"])
    if reference:
        parts.append(
            f"Note: this merchant has limited history, so {reference} was used as the reference."
        )
    if ev["is_holiday"] and ev["holiday_name"]:
        parts.append(f"This day was a public holiday ({ev['holiday_name']}).")
    return assert_clean(" ".join(parts))


def explain_anomalies(
    scored: pd.DataFrame,
    actions: dict[str, dict[str, str]],
    detection_cfg: dict[str, Any],
    channel_labels: dict[str, str],
    channels: list[str],
) -> pd.DataFrame:
    """One row per flagged merchant-day with explanation, evidence and action."""
    missing = {s for s in SIGNALS if not {"owner", "action", "cause"} <= set(actions.get(s, {}))}
    if missing:
        raise ValueError(f"triage.yaml actions need owner/action/cause for {sorted(missing)}")
    window_days = int(detection_cfg["signals"]["sustained_window_days"])
    if "criticality" not in scored.columns:  # needs the full history: add it before filtering
        scored = add_criticality(scored, detection_cfg)
    flagged = scored[scored["is_anomaly"]].copy()
    records = []
    for _, row in flagged.iterrows():
        ev = build_evidence(row, channel_labels, channels, window_days)
        act = actions[row["signal_type"]]
        records.append(
            {
                "anomaly_id": f"{row['merchant_id']}-{ev['day']}",
                "merchant_id": row["merchant_id"],
                "day": row["day"],
                "signal_type": row["signal_type"],
                "signal_label": ev["signal_label"],
                "criticality": row["criticality"],
                "anomaly_score": float(row["anomaly_score"]),
                "explanation": render_explanation(ev, act["action"], act["cause"]),
                "recommended_action": act["action"],
                "owner_team": act["owner"],
                "evidence": json.dumps(ev, sort_keys=True, ensure_ascii=False),
            }
        )
    cols = [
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
        "evidence",
    ]
    return pd.DataFrame(records, columns=cols)
