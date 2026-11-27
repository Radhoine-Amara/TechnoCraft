"""E3 triage: group flagged merchant-days into incidents, track recovery, rank them (DL-010).

Pure functions with no I/O. The API feeds them stored flags, either all of them or only the days up
to ``as_of`` for replay, so the same code produces both views. Inputs are never mutated.

    priority = impact_dzd_at_risk * severity * confidence * urgency * actionability
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import groupby

from satim.config import ConfigError

GROUP_TAGS = {"merchant_category": "cat", "payment_channel": "ch", "merchant": "mer"}


@dataclass(frozen=True)
class MemberDay:
    """One flagged merchant-day with the reference values the detector stored for it."""

    merchant_id: str
    day: date
    category: str | None
    channel: str | None  # dominant channel up to this day
    signal_type: str
    signal_label: str
    criticality: str
    anomaly_score: float
    confidence: float  # the engine's anomaly_scores.confidence (MD-09)
    n_tx: int
    lambda_adjusted: float | None
    n_declined: int
    r0_decline: float | None
    n_reversal: int
    r0_reversal: float | None
    ticket: float | None  # reference median ticket (DZD)


@dataclass(frozen=True)
class DayState:
    """Any merchant-day: enough to decide whether the day after an incident is back to normal."""

    n_tx: int
    lambda_adjusted: float | None
    is_anomaly: bool


def validate_config(cfg: Mapping) -> None:
    def bounded(name: str, values: Mapping, lo: float, hi: float) -> None:
        for key, v in values.items():
            if not lo <= float(v) <= hi:
                raise ConfigError(f"incidents.{name}.{key} must be in [{lo}, {hi}], got {v}")

    bounded("urgency", cfg["urgency"], 0.5, 1.0)
    bounded("actionability", cfg["actionability"], 0.5, 1.0)
    bounded("severity", cfg["severity"], 0.01, 1.0)
    if not 0 < float(cfg["confidence_floor"]) <= 1:
        raise ConfigError("incidents.confidence_floor must be in (0, 1]")
    if float(cfg["impact_floor_dzd"]) <= 0:
        raise ConfigError("incidents.impact_floor_dzd must be positive")
    if int(cfg["min_group_merchants"]) < 2:
        raise ConfigError("incidents.min_group_merchants must be at least 2")
    if float(cfg["recovery_band_z"]) <= 0:
        raise ConfigError("incidents.recovery_band_z must be positive")


def _finite(x: float | None) -> float | None:
    return None if x is None or not math.isfinite(x) else float(x)


def _excess(observed: float, expected: float | None) -> float:
    return 0.0 if expected is None else max(observed - expected, 0.0)


def member_impact(m: MemberDay) -> float:
    """DZD departing from normal on one merchant-day, priced at the reference ticket."""
    ticket = _finite(m.ticket)
    if not ticket or ticket <= 0:
        return 0.0
    lam = _finite(m.lambda_adjusted)
    r_dec, r_rev = _finite(m.r0_decline), _finite(m.r0_reversal)
    units = 0.0 if lam is None else _excess(lam, m.n_tx)  # missing transactions
    units += _excess(m.n_tx, lam)  # unexplained extra activity
    units += _excess(m.n_declined, None if r_dec is None else m.n_tx * r_dec)
    units += _excess(m.n_reversal, None if r_rev is None else m.n_tx * r_rev)
    return units * ticket


def _episodes(members: Sequence[MemberDay]) -> list[list[MemberDay]]:
    """Split each merchant's flagged days into runs of consecutive days."""
    out: list[list[MemberDay]] = []
    ordered = sorted(members, key=lambda m: (m.merchant_id, m.day))
    for _, ms in groupby(ordered, key=lambda m: m.merchant_id):
        run: list[MemberDay] = []
        for m in ms:
            if run and m.day != run[-1].day + timedelta(days=1):
                out.append(run)
                run = []
            run.append(m)
        out.append(run)
    return out


def _components(episodes: list[list[MemberDay]]) -> list[list[list[MemberDay]]]:
    """Chain episodes whose date ranges share at least one day."""
    comps: list[list[list[MemberDay]]] = []
    for ep in sorted(episodes, key=lambda e: (e[0].day, e[0].merchant_id)):
        if comps and ep[0].day <= max(e[-1].day for e in comps[-1]):
            comps[-1].append(ep)
        else:
            comps.append([ep])
    return comps


def _group_episodes(
    episodes: list[list[MemberDay]], cfg: Mapping
) -> list[tuple[str, str, list[list[MemberDay]]]]:
    """Category first, then channel, then one incident per remaining episode (spec #5).

    Episodes with the same key whose date ranges share a day are chained into one group; a group
    needs ``min_group_merchants`` distinct merchants.
    """
    need = int(cfg["min_group_merchants"])
    groups: list[tuple[str, str, list[list[MemberDay]]]] = []
    left = episodes
    for by, key in (
        ("merchant_category", lambda ep: ep[0].category),
        ("payment_channel", lambda ep: ep[0].channel if ep[0].channel in cfg["channels"] else None),
    ):
        buckets: dict[str, list[list[MemberDay]]] = {}
        for ep in left:
            if key(ep):
                buckets.setdefault(key(ep), []).append(ep)
        taken: list[list[MemberDay]] = []
        for value in sorted(buckets):
            for comp in _components(buckets[value]):
                if len({ep[0].merchant_id for ep in comp}) >= need:
                    groups.append((by, value, comp))
                    taken += comp
        left = [ep for ep in left if all(ep is not t for t in taken)]
    groups += [("merchant", ep[0].merchant_id, [ep]) for ep in left]
    return groups


def _episode_phase(
    ep: list[MemberDay], days: Mapping[tuple[str, date], DayState], last_day: date, z: float
) -> str:
    nxt = ep[-1].day + timedelta(days=1)
    state = days.get((ep[0].merchant_id, nxt))
    if nxt > last_day or state is None or state.is_anomaly:
        return "ongoing"
    lam = _finite(state.lambda_adjusted)
    if lam is not None and abs(state.n_tx - lam) > z * math.sqrt(max(lam, 0.0)):
        return "recovering"
    return "recovered"


def _phase(
    episodes: list[list[MemberDay]],
    days: Mapping[tuple[str, date], DayState],
    last_day: date,
    z: float,
) -> str:
    """The most urgent phase among the incident's episodes."""
    order = ("ongoing", "recovering", "recovered")
    return min((_episode_phase(ep, days, last_day, z) for ep in episodes), key=order.index)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "x"


def _title(by: str, value: str, label: str, n_merchants: int) -> str:
    if by == "merchant":
        return f"{label}: {value}"
    where = "in" if by == "merchant_category" else "on channel"
    return f"{label}: {n_merchants} merchants {where} {value}"


def _incident(
    by: str,
    value: str,
    members: list[MemberDay],
    phase: str,
    cfg: Mapping,
    actions: Mapping,
    labels: Mapping[str, str],
) -> dict:
    label = labels.get(value, value) if by == "payment_channel" else value
    severity_of = cfg["severity"]
    lowest = min(severity_of.values())
    members = sorted(members, key=lambda m: (m.day, m.merchant_id))
    top = min(
        members,
        key=lambda m: (-severity_of.get(m.criticality, lowest), -m.anomaly_score, m.merchant_id),
    )
    known = [actions[m.signal_type] for m in members if m.signal_type in actions]
    owners = {a["owner"] for a in known if a.get("owner") and a.get("action")}
    act_cfg = cfg["actionability"]
    actionability = (
        act_cfg["unknown"]
        if not owners
        else act_cfg["single_owner"]
        if len(owners) == 1
        else act_cfg["multiple_owners"]
    )
    top_action = actions.get(top.signal_type, {})
    impact = max(sum(member_impact(m) for m in members), float(cfg["impact_floor_dzd"]))
    severity = severity_of.get(top.criticality, lowest)
    mean_confidence = sum(m.confidence for m in members) / len(members)
    confidence = min(1.0, max(float(cfg["confidence_floor"]), mean_confidence))
    urgency = cfg["urgency"][phase]
    merchants = sorted({m.merchant_id for m in members})
    start = members[0].day
    return {
        "incident_id": f"INC-{start:%Y%m%d}-{GROUP_TAGS[by]}-{_slug(value)}",
        "title": _title(by, label, top.signal_label, len(merchants)),
        "group_by": by,
        "group_value": value,
        "group_label": label,
        "start_day": start,
        "end_day": members[-1].day,
        "status": "Recovered" if phase == "recovered" else "Active",
        "phase": phase,
        "criticality": top.criticality,
        "signal_type": top.signal_type,
        "owner_team": top_action.get("owner"),
        "first_action": top_action.get("action"),
        "n_merchants": len(merchants),
        "merchants": merchants,
        "priority_score": impact * severity * confidence * urgency * actionability,
        "priority_components": {
            "impact_dzd_at_risk": impact,
            "severity": severity,
            "confidence": confidence,
            "urgency": urgency,
            "actionability": actionability,
        },
        "members": [
            {
                "anomaly_id": f"{m.merchant_id}-{m.day.isoformat()}",
                "merchant_id": m.merchant_id,
                "day": m.day,
                "category": m.category,
                "signal_type": m.signal_type,
                "signal_label": m.signal_label,
                "criticality": m.criticality,
                "anomaly_score": m.anomaly_score,
                "observed_tx": m.n_tx,
                "expected_tx": _finite(m.lambda_adjusted),
                "impact_dzd": member_impact(m),
            }
            for m in members
        ],
    }


def build_incidents(
    members: Sequence[MemberDay],
    days: Mapping[tuple[str, date], DayState],
    last_day: date,
    cfg: Mapping,
    actions: Mapping,
    channel_labels: Mapping[str, str] | None = None,
) -> list[dict]:
    """Group, merge consecutive days, classify recovery and rank. Returns incidents by rank."""
    validate_config(cfg)
    z = float(cfg["recovery_band_z"])
    incidents = [
        _incident(
            by,
            value,
            [m for ep in eps for m in ep],
            _phase(eps, days, last_day, z),
            cfg,
            actions,
            channel_labels or {},
        )
        for by, value, eps in _group_episodes(_episodes(members), cfg)
    ]
    incidents.sort(
        key=lambda i: (
            -i["priority_score"],
            -i["priority_components"]["impact_dzd_at_risk"],
            -i["start_day"].toordinal(),
            i["incident_id"],
        )
    )
    for rank, inc in enumerate(incidents, start=1):
        inc["rank"] = rank
    return incidents
