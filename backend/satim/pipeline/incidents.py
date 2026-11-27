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


def _day_groups(members: list[MemberDay], cfg: Mapping) -> list[tuple[str, str, list[MemberDay]]]:
    """Category first, then channel, then one incident per remaining merchant (spec #5)."""
    need = int(cfg["min_group_merchants"])
    groups: list[tuple[str, str, list[MemberDay]]] = []
    left = sorted(members, key=lambda m: m.merchant_id)
    for by, key in (
        ("merchant_category", lambda m: m.category),
        ("payment_channel", lambda m: m.channel if m.channel in cfg["channels"] else None),
    ):
        buckets: dict[str, list[MemberDay]] = {}
        for m in left:
            if key(m):
                buckets.setdefault(key(m), []).append(m)
        taken = set()
        for value in sorted(buckets):
            if len({m.merchant_id for m in buckets[value]}) >= need:
                groups.append((by, value, buckets[value]))
                taken.update(id(m) for m in buckets[value])
        left = [m for m in left if id(m) not in taken]
    groups += [("merchant", m.merchant_id, [m]) for m in left]
    return groups


def _phase(
    merchants: set[str],
    end_day: date,
    days: Mapping[tuple[str, date], DayState],
    last_day: date,
    z: float,
) -> str:
    nxt = end_day + timedelta(days=1)
    if nxt > last_day:
        return "ongoing"
    phase = "recovered"
    for mid in sorted(merchants):
        state = days.get((mid, nxt))
        if state is None or state.is_anomaly:
            return "ongoing"
        lam = _finite(state.lambda_adjusted)
        if lam is not None and abs(state.n_tx - lam) > z * math.sqrt(max(lam, 0.0)):
            phase = "recovering"
    return phase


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
) -> dict:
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
    mean_score = sum(m.anomaly_score for m in members) / len(members)
    confidence = min(1.0, max(float(cfg["confidence_floor"]), mean_score))
    urgency = cfg["urgency"][phase]
    merchants = sorted({m.merchant_id for m in members})
    start = members[0].day
    return {
        "incident_id": f"INC-{start:%Y%m%d}-{GROUP_TAGS[by]}-{_slug(value)}",
        "title": _title(by, value, top.signal_label, len(merchants)),
        "group_by": by,
        "group_value": value,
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
                "signal_type": m.signal_type,
                "criticality": m.criticality,
                "anomaly_score": m.anomaly_score,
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
) -> list[dict]:
    """Group, merge consecutive days, classify recovery and rank. Returns incidents by rank."""
    validate_config(cfg)
    open_: dict[tuple[str, str], tuple[date, list[MemberDay]]] = {}
    closed: list[tuple[str, str, list[MemberDay]]] = []
    ordered = sorted(members, key=lambda m: (m.day, m.merchant_id))
    for day, todays in groupby(ordered, key=lambda m: m.day):
        for by, value, group in _day_groups(list(todays), cfg):
            prev = open_.get((by, value))
            if prev and prev[0] == day - timedelta(days=1):
                open_[(by, value)] = (day, prev[1] + group)
            else:
                if prev:
                    closed.append((by, value, prev[1]))
                open_[(by, value)] = (day, list(group))
    closed += [(by, value, ms) for (by, value), (_, ms) in open_.items()]

    z = float(cfg["recovery_band_z"])
    incidents = [
        _incident(
            by,
            value,
            ms,
            _phase({m.merchant_id for m in ms}, max(m.day for m in ms), days, last_day, z),
            cfg,
            actions,
        )
        for by, value, ms in closed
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
