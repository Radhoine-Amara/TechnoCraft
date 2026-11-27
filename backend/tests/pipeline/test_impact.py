"""Criticality from money at risk (B1, DL-021): levels, floors, duration, recurrence."""

from __future__ import annotations

import copy

import pandas as pd
import pytest

from satim.config import load_config
from satim.pipeline.impact import add_criticality, level_without_value

DAYS = pd.date_range("2026-09-01", periods=56)  # 8 weeks, starting on a Tuesday


@pytest.fixture
def cfg():
    return load_config("detection")


def _frame(usual: float = 100_000, flags: dict[int, tuple[str, float]] | None = None):
    """One merchant with ``usual`` accepted value a day; ``flags`` = {day index: (signal,
    value)}."""
    flags = flags or {}
    rows = []
    for i, day in enumerate(DAYS):
        signal, value = flags.get(i, ("none", usual))
        rows.append(
            {
                "merchant_id": "M1",
                "day": day,
                "amt_sum": value,
                "signal_type": signal,
                "is_anomaly": i in flags,
                "in_reference": i not in flags,
            }
        )
    return pd.DataFrame(rows)


def _level(frame, cfg, i):
    return add_criticality(frame, cfg).set_index("day").loc[DAYS[i], "criticality"]


@pytest.mark.parametrize(
    "usual, expected",
    [(250_000, "Critical"), (200_000, "Critical"), (60_000, "High"), (20_000, "Medium")],
)
def test_a_loss_is_ranked_by_the_money_missing(cfg, usual, expected):
    assert _level(_frame(usual, {40: ("S1_drop", 0.0)}), cfg, 40) == expected


@pytest.mark.parametrize(
    "signal, expected",
    [
        ("S4_interruption", "High"),
        ("S1_drop", "Medium"),
        ("S1_sustained_drop", "Medium"),
        ("S3_decline", "Medium"),
        ("S2_amount", "Low"),
        ("S2_volume", "Low"),
        ("S6_reversal", "Low"),
    ],
)
def test_each_type_has_a_minimum_level(cfg, signal, expected):
    assert _level(_frame(1_000, {40: (signal, 0.0)}), cfg, 40) == expected


def test_upward_anomalies_count_a_tenth_of_the_extra_value(cfg):
    assert _level(_frame(100_000, {40: ("S2_volume", 700_000)}), cfg, 40) == "High"  # 60,000
    assert _level(_frame(100_000, {40: ("S2_amount", 2_200_000)}), cfg, 40) == "Critical"
    # a surge that took less money than usual is not a loss
    assert _level(_frame(500_000, {40: ("S2_volume", 0.0)}), cfg, 40) == "Low"


def test_a_third_consecutive_loss_day_is_raised_one_level(cfg):
    frame = _frame(20_000, {i: ("S1_drop", 0.0) for i in (40, 41, 42, 43)})
    assert [_level(frame, cfg, i) for i in (40, 41, 42, 43)] == ["Medium", "Medium", "High", "High"]


def test_long_upward_runs_are_not_raised(cfg):
    frame = _frame(100_000, {i: ("S2_volume", 100_000) for i in (40, 41, 42)})
    assert _level(frame, cfg, 42) == "Low"


def test_a_second_episode_within_two_weeks_is_raised(cfg):
    soon = _frame(20_000, {30: ("S1_drop", 0.0), 36: ("S1_drop", 0.0)})
    assert (_level(soon, cfg, 30), _level(soon, cfg, 36)) == ("Medium", "High")
    late = _frame(20_000, {20: ("S1_drop", 0.0), 40: ("S1_drop", 0.0)})
    assert _level(late, cfg, 40) == "Medium"
    other = _frame(20_000, {30: ("S3_decline", 0.0), 36: ("S1_drop", 0.0)})
    assert _level(other, cfg, 36) == "Medium"  # a different type is not a recurrence


def test_the_total_raise_is_one_level_and_critical_is_the_top(cfg):
    both = _frame(20_000, {i: ("S1_drop", 0.0) for i in (30, 40, 41, 42)})
    assert _level(both, cfg, 42) == "High"
    top = _frame(900_000, {i: ("S4_interruption", 0.0) for i in (40, 41, 42)})
    assert _level(top, cfg, 42) == "Critical"


def test_the_usual_value_comes_from_earlier_same_weekdays_without_flagged_days(cfg):
    frame = _frame(1_000, {47: ("S1_drop", 0.0), 40: ("S4_interruption", 0.0)})
    # earlier same weekdays of day 47 are 40 (flagged, excluded), 33, 26, 19, 12
    frame.loc[frame.index.isin([12, 19, 26, 33]), "amt_sum"] = 300_000
    out = add_criticality(frame, cfg).set_index("day")
    assert out.loc[DAYS[47], "value_reference_dzd"] == 300_000
    assert out.loc[DAYS[47], "impact_dzd"] == 300_000


def test_later_days_never_change_an_earlier_level(cfg):
    frame = _frame(60_000, {40: ("S1_drop", 0.0)})
    changed = frame.copy()
    changed.loc[changed.index > 40, "amt_sum"] = 9_000_000
    cut = frame[frame["day"] <= DAYS[40]]
    for other in (changed, cut):
        assert _level(other, cfg, 40) == _level(frame, cfg, 40) == "High"


def test_without_any_history_the_type_minimum_applies(cfg):
    frame = _frame(500_000, {0: ("S4_interruption", 0.0)})
    out = add_criticality(frame, cfg).set_index("day")
    assert out.loc[DAYS[0], "criticality"] == "High"
    assert pd.isna(out.loc[DAYS[0], "impact_dzd"])


def test_unflagged_days_have_no_level_and_row_order_is_kept(cfg):
    frame = _frame(flags={40: ("S1_drop", 0.0)}).sample(frac=1, random_state=3)
    out = add_criticality(frame, cfg)
    assert list(out.index) == list(frame.index)
    assert set(out.loc[~out["is_anomaly"], "criticality"]) == {"None"}


def test_a_half_finished_day_uses_the_type_minimum_only(cfg):
    assert level_without_value("S3_decline", cfg) == "Medium"
    assert level_without_value("S2_volume", cfg) == "Low"


@pytest.mark.parametrize(
    "change",
    [
        lambda c: c["da_thresholds"].update(high=500_000),  # not ordered
        lambda c: c["type_floor"].pop("S3_decline"),
        lambda c: c["type_floor"].update(S3_decline="Urgent"),
        lambda c: c.update(exposure_weight=2),
        lambda c: c.update(duration_days=0),
    ],
)
def test_invalid_configuration_is_rejected(cfg, change):
    bad = copy.deepcopy(cfg)
    change(bad["criticality"])
    with pytest.raises(ValueError, match="criticality"):
        add_criticality(_frame(), bad)
