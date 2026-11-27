"""E1 forecast: Holt-Winters with a 90% interval, naive fallback, rolling-origin backtest."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest
from scipy.stats import poisson

from satim.config import ConfigError, Settings, load_config
from satim.pipeline import forecast as fc

SETTINGS = Settings(_env_file=None, pan_secret="test")
START = date(2026, 9, 1)


@pytest.fixture
def cfg():
    return load_config("forecast", SETTINGS)


def _series(n=60, noise=2.0, flagged=(), seed=1) -> fc.Series:
    rng = np.random.default_rng(seed)
    days = tuple(START + timedelta(d) for d in range(n))
    base = np.array([20, 22, 24, 26, 40, 45, 18])
    values = tuple(float(max(0, round(base[d.weekday()] + rng.normal(0, noise)))) for d in days)
    return fc.Series(days, values, tuple(d in {days[i] for i in flagged} for d in days))


def test_seven_rows_with_ordered_bounds(cfg):
    s = _series()
    out = fc.forecast(s, frozenset(), 1.0, cfg, seed=42)
    assert out["model"] == "holt_winters"
    assert [r["day"] for r in out["rows"]] == [s.days[-1] + timedelta(h) for h in range(1, 8)]
    for r in out["rows"]:
        assert 0 <= r["lo"] <= r["yhat"] <= r["hi"] and r["lo"] < r["hi"]


def test_interval_is_never_narrower_than_count_noise(cfg):
    for s in (_series(noise=0), _series(n=10, noise=0)):  # model and fallback
        for r in fc.forecast(s, frozenset(), 1.0, cfg, seed=42)["rows"]:
            low, high = poisson.ppf([0.05, 0.95], r["yhat"])
            assert r["lo"] <= low and r["hi"] >= high


def test_same_seed_gives_the_same_forecast(cfg):
    s = _series()
    first = fc.forecast(s, frozenset(), 1.0, cfg, seed=42)
    assert first == fc.forecast(s, frozenset(), 1.0, cfg, seed=42)


def test_short_series_falls_back_to_seasonal_naive(cfg):
    s = _series(n=cfg["min_history_days"] - 1, noise=0)
    out = fc.forecast(s, frozenset(), 1.0, cfg, seed=42)
    assert out["model"] == "seasonal_naive" and out["fallback_reason"] == "short_history"
    assert [r["yhat"] for r in out["rows"]] == list(s.values[-7:])


def test_very_short_series_still_gives_seven_rows(cfg):
    out = fc.forecast(_series(n=3), frozenset(), 1.0, cfg, seed=42)
    assert len(out["rows"]) == 7
    assert all(0 <= r["lo"] <= r["yhat"] <= r["hi"] for r in out["rows"])


def test_failed_fit_falls_back(cfg, monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("did not converge")

    monkeypatch.setattr(fc, "_holt_winters", boom)
    out = fc.forecast(_series(), frozenset(), 1.0, cfg, seed=42)
    assert out["model"] == "seasonal_naive" and out["fallback_reason"] == "fit_failed"


@pytest.mark.parametrize("error", [RuntimeError, IndexError, ZeroDivisionError])
def test_any_fit_error_falls_back_instead_of_stopping_the_run(cfg, monkeypatch, error):
    def boom(*args, **kwargs):
        raise error("optimizer failure")

    monkeypatch.setattr(fc, "_holt_winters", boom)
    out = fc.forecast(_series(), frozenset(), 1.0, cfg, seed=42)
    assert out["model"] == "seasonal_naive" and out["fallback_reason"] == "fit_failed"


def test_all_zero_series_is_handled(cfg):
    days = tuple(START + timedelta(d) for d in range(30))
    s = fc.Series(days, (0.0,) * 30, (False,) * 30)
    out = fc.forecast(s, frozenset(), 1.0, cfg, seed=42)
    assert all(r["lo"] == r["yhat"] == r["hi"] == 0 for r in out["rows"])


def test_metrics_exclude_zero_actuals_from_mape():
    m = fc.error_metrics(actual=[0, 10, 20], predicted=[5, 12, 15], lo=[0, 8, 16], hi=[9, 14, 19])
    assert m["mape"] == pytest.approx(100 * (2 / 10 + 5 / 20) / 2)
    assert m["mape_excluded_days"] == 1 and m["n_days"] == 3
    assert m["wape"] == pytest.approx(100 * (5 + 2 + 5) / 30)
    assert m["coverage"] == pytest.approx(2 / 3)


def test_metrics_with_only_zero_actuals():
    m = fc.error_metrics([0, 0], [1, 0], [0, 0], [2, 0])
    assert m["mape"] is None and m["wape"] is None and m["mape_excluded_days"] == 2


def test_flagged_and_holiday_days_do_not_train_the_model(cfg):
    clean = _series(noise=0)
    spiked = list(clean.values)
    for i in (10, 17):
        spiked[i] = 500.0
    dirty = fc.Series(clean.days, tuple(spiked), tuple(i == 10 for i in range(len(spiked))))
    holidays = frozenset({clean.days[17]})
    assert fc.training_values(dirty, holidays) == pytest.approx(list(clean.values))


def test_holiday_factor_comes_from_past_holidays_only():
    days = tuple(START + timedelta(d) for d in range(35))
    values = [100.0] * 35
    values[21] = 60.0
    s = fc.Series(days, tuple(values), (False,) * 35)
    assert fc.holiday_factor(s, frozenset({days[21]})) == pytest.approx(0.6)
    assert fc.holiday_factor(s, frozenset({days[-1] + timedelta(3)})) == 1.0


def test_future_holiday_is_scaled_and_marked(cfg):
    s = _series(noise=0)
    target = s.days[-1] + timedelta(3)
    plain = fc.forecast(s, frozenset(), 0.5, cfg, seed=42)["rows"]
    adjusted = fc.forecast(s, frozenset({target}), 0.5, cfg, seed=42)["rows"]
    for p, a in zip(plain, adjusted, strict=True):
        factor = 0.5 if a["day"] == target else 1.0
        assert a["yhat"] == pytest.approx(p["yhat"] * factor)
        assert a["is_holiday"] is (a["day"] == target)


def test_holidays_are_read_from_the_config_file():
    holidays = fc.load_holiday_dates(SETTINGS)
    assert date(2026, 11, 1) in holidays


def test_backtest_has_no_look_ahead(cfg):
    s = _series(n=70)
    full = fc.backtest(s, s, frozenset(), cfg, seed=42)
    cut = cfg["backtest"]["min_train_days"] + 7
    short = fc.Series(s.days[:cut], s.values[:cut], s.flagged[:cut])
    first = fc.backtest(short, short, frozenset(), cfg, seed=42)
    assert first["points"] == full["points"][: len(first["points"])]
    assert len(first["points"]) == 7


def test_backtest_reports_model_and_baseline(cfg):
    s = _series(n=70)
    r = fc.backtest(s, s, frozenset(), cfg, seed=42)
    assert r["metrics"]["n_days"] == len(r["points"]) == 35
    assert r["baseline"]["n_days"] == 35
    assert (
        r["metrics"]["wape"] < r["baseline"]["wape"]
    )  # smoothing beats naive on noisy weekly data


def test_backtest_needs_enough_history(cfg):
    s = _series(n=20)
    r = fc.backtest(s, s, frozenset(), cfg, seed=42)
    assert r["points"] == [] and r["metrics"]["mape"] is None


@pytest.mark.parametrize(
    "key, value", [("interval_level", 1.2), ("horizon", 0), ("min_history_days", 7)]
)
def test_config_is_validated(cfg, key, value):
    with pytest.raises(ConfigError):
        fc.validate_config({**cfg, key: value})
