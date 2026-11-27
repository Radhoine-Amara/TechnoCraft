"""E3 triage: grouping, lifecycle and ranking (DL-010). Pure logic on hand-made inputs."""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date, timedelta

import pytest

from satim.config import ConfigError, Settings, load_config
from satim.pipeline.incidents import DayState, MemberDay, build_incidents, validate_config

D = date(2026, 11, 3)
SETTINGS = Settings(_env_file=None, pan_secret="test")


@pytest.fixture
def cfg():
    return load_config("triage", SETTINGS)


def _member(mid="M1", day=D, **kw) -> MemberDay:
    base = dict(
        merchant_id=mid,
        day=day,
        category="Food",
        channel="pos",
        signal_type="S1_drop",
        signal_label="Sharp drop in activity",
        criticality="High",
        anomaly_score=0.8,
        n_tx=2,
        lambda_adjusted=20.0,
        n_declined=0,
        r0_decline=0.05,
        n_reversal=0,
        r0_reversal=0.01,
        ticket=1000.0,
    )
    base.update(kw)
    base.setdefault("confidence", base["anomaly_score"])  # same unless a test says otherwise
    return MemberDay(**base)


def _normal_next(members, n=20, lam=20.0, flagged=False):
    return {(m.merchant_id, m.day + timedelta(days=1)): DayState(n, lam, flagged) for m in members}


def _build(members, cfg, days=None, last_day=D + timedelta(days=5)):
    days = _normal_next(members) if days is None else days
    return build_incidents(members, days, last_day, cfg["incidents"], cfg["actions"])


def test_same_category_same_day_is_one_incident(cfg):
    ms = [_member("M1"), _member("M2", channel="ecommerce")]
    (inc,) = _build(ms, cfg)
    assert inc["group_by"] == "merchant_category" and inc["group_value"] == "Food"
    assert inc["n_merchants"] == 2 and len(inc["members"]) == 2


def test_channel_grouping_when_categories_differ(cfg):
    ms = [_member("M1", category="Food"), _member("M2", category="Fuel")]
    (inc,) = _build(ms, cfg)
    assert (inc["group_by"], inc["group_value"]) == ("payment_channel", "pos")


def test_channel_incident_uses_the_display_label(cfg):
    ms = [_member("M1", category="Food"), _member("M2", category="Fuel")]
    (inc,) = build_incidents(
        ms,
        _normal_next(ms),
        D + timedelta(days=5),
        cfg["incidents"],
        cfg["actions"],
        {"pos": "POS terminal"},
    )
    assert inc["group_value"] == "pos" and inc["group_label"] == "POS terminal"
    assert inc["title"].endswith("on channel POS terminal")


def test_unrelated_merchants_stay_separate(cfg):
    ms = [
        _member("M1", category="Food", channel="pos"),
        _member("M2", category="Fuel", channel="ecommerce"),
    ]
    incs = _build(ms, cfg)
    assert {(i["group_by"], i["group_value"]) for i in incs} == {
        ("merchant", "M1"),
        ("merchant", "M2"),
    }


def test_consecutive_days_merge_into_one_incident(cfg):
    ms = [_member("M1", day=D), _member("M1", day=D + timedelta(days=1))]
    days = _normal_next(ms[1:])
    (inc,) = _build(ms, cfg, days=days)
    assert inc["start_day"] == D and inc["end_day"] == D + timedelta(days=1)
    assert len(inc["members"]) == 2


def test_recovered_when_next_day_back_in_band(cfg):
    (inc,) = _build([_member()], cfg)
    assert inc["status"] == "Recovered" and inc["phase"] == "recovered"
    assert inc["priority_components"]["urgency"] == cfg["incidents"]["urgency"]["recovered"]


def test_recovering_when_next_day_still_outside_band(cfg):
    m = _member()
    (inc,) = _build([m], cfg, days=_normal_next([m], n=5))  # 5 vs 20 +/- 8.8
    assert inc["status"] == "Active" and inc["phase"] == "recovering"


def test_ongoing_when_no_next_day_or_flagged_again(cfg):
    m = _member()
    (no_data,) = _build([m], cfg, days={}, last_day=D)
    assert no_data["status"] == "Active" and no_data["phase"] == "ongoing"
    other = _member("M9", day=D + timedelta(days=1), category="Fuel", channel="mobile")
    days = {**_normal_next([m], flagged=True), **_normal_next([other])}
    incs = {i["group_value"]: i for i in _build([m, other], cfg, days=days)}
    assert incs["M1"]["phase"] == "ongoing"


def test_episode_continues_when_its_grouping_changes(cfg):
    # day 1: M1+M2 share a category; day 2: M1 alone (different grouping) -> same incident
    d2 = D + timedelta(days=1)
    ms = [_member("M1"), _member("M2", channel="ecommerce"), _member("M1", day=d2)]
    days = {**_normal_next(ms[2:]), ("M2", d2): DayState(20, 20.0, False)}
    (inc,) = _build(ms, cfg, days=days)
    assert inc["group_by"] == "merchant_category" and inc["end_day"] == d2
    assert len(inc["members"]) == 3 and inc["status"] == "Recovered"


def test_priority_is_the_product_of_components(cfg):
    (inc,) = _build([_member()], cfg)
    c = inc["priority_components"]
    expected = (
        c["impact_dzd_at_risk"]
        * c["severity"]
        * c["confidence"]
        * c["urgency"]
        * c["actionability"]
    )
    assert inc["priority_score"] == pytest.approx(expected)
    assert c["impact_dzd_at_risk"] == pytest.approx(18 * 1000.0)  # 20 expected - 2 seen
    assert c["severity"] == 0.75 and c["confidence"] == pytest.approx(0.8)


def test_confidence_comes_from_the_engine_column_not_the_score(cfg):  # MD-09
    ms = [
        _member("M1", anomaly_score=0.9, confidence=0.45),
        _member("M2", anomaly_score=0.7, confidence=0.55),
    ]
    (inc,) = _build(ms, cfg)
    assert inc["priority_components"]["confidence"] == pytest.approx(0.5)  # mean confidence
    assert [m["anomaly_score"] for m in inc["members"]] == [0.9, 0.7]  # scores stay as stored


def test_ranks_are_strict_and_contiguous(cfg):
    ms = [
        _member(f"M{i}", category=f"C{i}", channel=None, n_tx=i, anomaly_score=0.5 + i / 100)
        for i in range(8)
    ]
    incs = _build(ms, cfg)
    assert [i["rank"] for i in incs] == list(range(1, 9))
    scores = [i["priority_score"] for i in incs]
    assert scores == sorted(scores, reverse=True)


def test_tie_break_is_impact_then_recent_start_then_id(cfg):
    # identical priority, different impact: severity offsets the impact difference
    big = _member("MA", category="A", channel=None, lambda_adjusted=40.0, n_tx=0, criticality="Low")
    small = _member("MB", category="B", channel=None, lambda_adjusted=20.0, n_tx=0)
    small = replace(small, criticality="Medium")  # 20k * 0.5 == 40k * 0.25
    incs = _build([small, big], cfg)
    assert incs[0]["priority_score"] == pytest.approx(incs[1]["priority_score"])
    assert [i["group_value"] for i in incs] == ["MA", "MB"]  # larger impact first

    early = _member("MC", day=D, category="C", channel=None)
    late = _member("MD", day=D + timedelta(days=1), category="D", channel=None)
    incs = _build([early, late], cfg)
    assert [i["group_value"] for i in incs] == ["MD", "MC"]  # more recent start first

    twins = [_member("MF", category="F", channel=None), _member("ME", category="E", channel=None)]
    incs = _build(twins, cfg)
    assert [i["incident_id"] for i in incs] == sorted(i["incident_id"] for i in incs)


def test_no_factor_zeroes_out_an_incident(cfg):
    # a surge with no missing activity, unknown owner, weakest score: still a positive priority
    m = _member(
        signal_type="S9_unknown",
        n_tx=20,
        lambda_adjusted=20.0,
        anomaly_score=0.0,
        criticality="Low",
        ticket=None,
    )
    (inc,) = _build([m], cfg, days={}, last_day=D)
    c = inc["priority_components"]
    assert inc["priority_score"] > 0
    assert c["impact_dzd_at_risk"] == cfg["incidents"]["impact_floor_dzd"]
    assert c["actionability"] == cfg["incidents"]["actionability"]["unknown"] >= 0.5
    assert c["confidence"] == cfg["incidents"]["confidence_floor"]


def test_inputs_are_not_mutated(cfg):
    ms = [_member("M1"), _member("M2")]
    before = copy.deepcopy(ms)
    cfg_before = copy.deepcopy(cfg)
    _build(ms, cfg)
    assert ms == before and cfg == cfg_before


def test_deterministic_ids_and_order(cfg):
    ms = [_member("M1"), _member("M2"), _member("M3", category="Fuel", channel="mobile")]
    assert _build(ms, cfg) == _build(list(reversed(ms)), cfg)
    ids = [i["incident_id"] for i in _build(ms, cfg)]
    assert all(i.startswith("INC-20261103-") for i in ids) and len(set(ids)) == len(ids)


@pytest.mark.parametrize(
    "path, value",
    [
        (("urgency", "recovered"), 0.4),
        (("actionability", "unknown"), 1.2),
        (("impact_floor_dzd",), 0),
        (("min_group_merchants",), 1),
    ],
)
def test_config_bounds_are_enforced(cfg, path, value):
    inc_cfg = copy.deepcopy(cfg["incidents"])
    target = inc_cfg
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ConfigError):
        validate_config(inc_cfg)
