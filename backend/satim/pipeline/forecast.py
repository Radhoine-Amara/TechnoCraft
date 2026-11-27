"""E1 seven-day outlook of daily transaction counts (DL-011). Pure functions, no database access.

Holt-Winters (additive weekly season) with a bootstrap prediction interval; seasonal-naive when a
series is too short or the fit fails. Flagged and holiday days are replaced before fitting, and a
future holiday (from ``config/holidays_dz_2026.csv``) scales the forecast by the effect seen on past
holidays. The backtest uses only data before each origin.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
from scipy.stats import poisson

from satim.config import ConfigError, Settings
from satim.pipeline.features import load_holidays

log = logging.getLogger("satim.pipeline.forecast")


@dataclass(frozen=True)
class Series:
    """One daily series: consecutive days, counts, and the detector's flags."""

    days: tuple[date, ...]
    values: tuple[float, ...]
    flagged: tuple[bool, ...]

    def head(self, n: int) -> Series:
        return Series(self.days[:n], self.values[:n], self.flagged[:n])


def load_holiday_dates(settings: Settings) -> frozenset[date]:
    table = load_holidays(settings.config_dir / "holidays_dz_2026.csv")
    return frozenset(d.date() for d in table["day"])


def validate_config(cfg: Mapping) -> None:
    if not 0.5 <= float(cfg["interval_level"]) < 1:
        raise ConfigError("forecast.interval_level must be in [0.5, 1)")
    if int(cfg["horizon"]) < 1 or int(cfg["season"]) < 2 or int(cfg["simulations"]) < 100:
        raise ConfigError("forecast: horizon >= 1, season >= 2 and simulations >= 100 required")
    if int(cfg["min_history_days"]) < 2 * int(cfg["season"]):
        raise ConfigError("forecast.min_history_days must cover at least two seasons")
    if cfg["trend"] not in (None, "add"):
        raise ConfigError("forecast.trend must be null or add")


def _usual_values(series: Series, usable: Sequence[bool]) -> dict[int, float]:
    """Median per weekday over usable days (all days when a weekday has none)."""
    overall = [v for v, ok in zip(series.values, usable, strict=True) if ok] or list(series.values)
    out = {}
    for weekday in range(7):
        same = [
            v
            for d, v, ok in zip(series.days, series.values, usable, strict=True)
            if ok and d.weekday() == weekday
        ]
        out[weekday] = float(np.median(same or overall))
    return out


def training_values(series: Series, holidays: frozenset[date]) -> list[float]:
    """Counts with flagged and holiday days replaced by the usual value for that weekday."""
    usable = [
        not flag and d not in holidays for d, flag in zip(series.days, series.flagged, strict=True)
    ]
    usual = _usual_values(series, usable)
    return [
        v if ok else usual[d.weekday()]
        for d, v, ok in zip(series.days, series.values, usable, strict=True)
    ]


def holiday_factor(series: Series, holidays: frozenset[date]) -> float:
    """Mean ratio of holiday activity to the usual weekday value, over holidays in ``series``.

    Fed with the network series, so one small merchant's noise cannot dominate. 1.0 when the
    series contains no holiday.
    """
    usable = [d not in holidays for d in series.days]
    if all(usable) or not any(usable):
        return 1.0
    usual = _usual_values(series, usable)
    ratios = [
        v / usual[d.weekday()]
        for d, v in zip(series.days, series.values, strict=True)
        if d in holidays and usual[d.weekday()] > 0
    ]
    return float(np.mean(ratios)) if ratios else 1.0


def _seasonal_naive(values: Sequence[float], cfg: Mapping) -> tuple[np.ndarray, ...]:
    """Repeat the last season; the interval comes from past season-to-season differences."""
    horizon, season = int(cfg["horizon"]), int(cfg["season"])
    y = np.asarray(values, dtype=float)
    if len(y) > season:
        yhat = np.array([y[len(y) - season + (h % season)] for h in range(horizon)])
        residuals = y[season:] - y[:-season]
    else:  # not even one full week: flat mean, spread around it
        yhat = np.full(horizon, y.mean())
        residuals = y - y.mean()
    tail = (1 - float(cfg["interval_level"])) / 2
    low, high = np.quantile(residuals, [tail, 1 - tail])
    return yhat, yhat + low, yhat + high


def _holt_winters(values: Sequence[float], cfg: Mapping, seed: int) -> tuple[np.ndarray, ...]:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    horizon = int(cfg["horizon"])
    fit = ExponentialSmoothing(
        np.asarray(values, dtype=float),
        trend=cfg["trend"],
        seasonal="add",
        seasonal_periods=int(cfg["season"]),
        initialization_method="estimated",
    ).fit()
    yhat = np.asarray(fit.forecast(horizon), dtype=float)
    paths = np.asarray(
        fit.simulate(
            horizon,
            repetitions=int(cfg["simulations"]),
            error="add",
            random_errors="bootstrap",
            rng=np.random.default_rng(seed),
        ),
        dtype=float,
    )
    tail = (1 - float(cfg["interval_level"])) / 2
    lo, hi = np.quantile(paths, [tail, 1 - tail], axis=1)
    # in-sample residuals understate the error of a fitted model: degrees-of-freedom correction
    # (parameters: level and smoothing terms plus one state per season position)
    n, n_params = len(values), int(cfg["season"]) + 2
    widen = np.sqrt(n / max(n - n_params, 1))
    lo, hi = yhat + (lo - yhat) * widen, yhat + (hi - yhat) * widen
    if not (np.isfinite(yhat).all() and np.isfinite(lo).all() and np.isfinite(hi).all()):
        raise ValueError("non-finite forecast")
    return yhat, lo, hi


def forecast(
    series: Series, holidays: frozenset[date], factor: float, cfg: Mapping, seed: int
) -> dict:
    """``horizon`` days after the series ends: ``{model, fallback_reason, rows}``."""
    validate_config(cfg)
    values = training_values(series, holidays)
    reason = None
    if len(values) < int(cfg["min_history_days"]):
        reason = "short_history"
    elif len(set(values)) == 1:
        reason = "constant_series"
    if reason is None:
        try:
            yhat, lo, hi = _holt_winters(values, cfg, seed)
        except Exception:  # any optimizer failure: one series must not stop the whole run
            log.warning("Holt-Winters fit failed; using seasonal-naive", exc_info=True)
            reason = "fit_failed"
    if reason is not None:
        yhat, lo, hi = _seasonal_naive(values, cfg)

    # counts vary at least as much as a Poisson process around their expectation
    tail = (1 - float(cfg["interval_level"])) / 2
    expected = np.maximum(yhat, 0)
    lo = np.minimum(lo, poisson.ppf(tail, expected))
    hi = np.maximum(hi, poisson.ppf(1 - tail, expected))

    rows = []
    for h in range(int(cfg["horizon"])):
        day = series.days[-1] + timedelta(days=h + 1)
        scale = factor if day in holidays else 1.0
        mid = max(0.0, float(yhat[h])) * scale
        rows.append(
            {
                "day": day,
                "yhat": mid,
                "lo": min(mid, max(0.0, float(lo[h])) * scale),
                "hi": max(mid, max(0.0, float(hi[h])) * scale),
                "is_holiday": day in holidays,
            }
        )
    model = "holt_winters" if reason is None else "seasonal_naive"
    return {"model": model, "fallback_reason": reason, "rows": rows}


def error_metrics(
    actual: Sequence[float],
    predicted: Sequence[float],
    lo: Sequence[float] | None = None,
    hi: Sequence[float] | None = None,
) -> dict:
    """MAPE skips days with zero actual activity (and says how many); WAPE weighs by volume."""
    a, p = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    err = np.abs(a - p)
    nonzero = a > 0
    coverage = None
    if len(a) and lo is not None and hi is not None:
        coverage = float(np.mean((a >= np.asarray(lo)) & (a <= np.asarray(hi))))
    return {
        "n_days": int(len(a)),
        "mape": float(100 * np.mean(err[nonzero] / a[nonzero])) if nonzero.any() else None,
        "mape_excluded_days": int((~nonzero).sum()),
        "wape": float(100 * err.sum() / a.sum()) if a.sum() > 0 else None,
        "coverage": coverage,
    }


def backtest(
    series: Series, network: Series, holidays: frozenset[date], cfg: Mapping, seed: int
) -> dict:
    """Rolling origin: forecast ``horizon`` days from each origin using only earlier data.

    The baseline is seasonal-naive on the same training data and the same days.
    """
    validate_config(cfg)
    horizon = int(cfg["horizon"])
    points: list[dict] = []
    origin = int(cfg["backtest"]["min_train_days"])
    while origin + horizon <= len(series.days):
        train = series.head(origin)
        seen = [i for i, d in enumerate(network.days) if d <= train.days[-1]]
        factor = holiday_factor(network.head(len(seen)), holidays)
        ours = forecast(train, holidays, factor, cfg, seed)
        base_yhat, _, _ = _seasonal_naive(training_values(train, holidays), cfg)
        for h, row in enumerate(ours["rows"]):
            scale = factor if row["is_holiday"] else 1.0
            points.append(
                {
                    "day": row["day"],
                    "actual": series.values[origin + h],
                    "yhat": row["yhat"],
                    "lo": row["lo"],
                    "hi": row["hi"],
                    "baseline": max(0.0, float(base_yhat[h])) * scale,
                }
            )
        origin += int(cfg["backtest"]["step_days"])
    return {"points": points, **score(points)}


def score(points: Sequence[Mapping]) -> dict:
    """Metrics of the model and of the baseline over backtest points (also used to pool series)."""
    actual = [p["actual"] for p in points]
    return {
        "metrics": error_metrics(
            actual,
            [p["yhat"] for p in points],
            [p["lo"] for p in points],
            [p["hi"] for p in points],
        ),
        "baseline": error_metrics(actual, [p["baseline"] for p in points]),
    }


NETWORK = "network"  # series id of the network total
ALL_MERCHANTS = "all_merchants"  # backtest row pooling every merchant


def _series(frame: pd.DataFrame) -> Series:
    frame = frame.sort_values("day")
    return Series(
        tuple(d.date() for d in pd.to_datetime(frame["day"])),
        tuple(float(v) for v in frame["n_tx"]),
        tuple(bool(v) for v in frame["is_anomaly"]),
    )


def _backtest_row(series_id: str, model: str | None, result: Mapping) -> dict:
    ours, base = result["metrics"], result["baseline"]
    return {
        "series_id": series_id,
        "model": model,
        **ours,
        "baseline_mape": base["mape"],
        "baseline_wape": base["wape"],
    }


def build_outlook(
    daily: pd.DataFrame, settings: Settings, cfg: Mapping
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The ``forecasts`` and ``forecast_backtest`` tables from the scored merchant-day grid
    (columns ``merchant_id, day, n_tx, is_anomaly``). Network days are never marked flagged."""
    holidays = load_holiday_dates(settings)
    table = load_holidays(settings.config_dir / "holidays_dz_2026.csv")
    names = {d.date(): n for d, n in zip(table["day"], table["holiday_name"], strict=True)}
    network = _series(daily.groupby("day", as_index=False)["n_tx"].sum().assign(is_anomaly=False))
    factor = holiday_factor(network, holidays)
    series = {NETWORK: network}
    series.update({mid: _series(g) for mid, g in daily.groupby("merchant_id")})

    forecasts, scores, pooled = [], [], []
    for series_id, s in series.items():
        out = forecast(s, holidays, factor, cfg, settings.seed)
        forecasts += [
            {
                "series_id": series_id,
                **row,
                "holiday_name": names.get(row["day"]),
                "model": out["model"],
                "fallback_reason": out["fallback_reason"],
                "interval_level": float(cfg["interval_level"]),
            }
            for row in out["rows"]
        ]
        result = backtest(s, network, holidays, cfg, settings.seed)
        scores.append(_backtest_row(series_id, out["model"], result))
        if series_id != NETWORK:
            pooled += result["points"]
    scores.append(_backtest_row(ALL_MERCHANTS, None, score(pooled)))
    frame = pd.DataFrame(forecasts)
    frame["day"] = pd.to_datetime(frame["day"])
    return frame, pd.DataFrame(scores)
