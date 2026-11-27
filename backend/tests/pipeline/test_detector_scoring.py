import numpy as np
import pandas as pd
import pytest

from satim.config import load_config
from satim.pipeline.detector import run_detector
from satim.pipeline.evaluate import episode_scores, episodes
from satim.pipeline.scoring import apply_threshold, calibrate_threshold, threshold_for_fpr

CHANNELS = ["ecommerce", "pos"]


def make_daily(n_merchants=12, n_days=60, seed=0, edits=None):
    """Synthetic daily aggregates.

    ``edits`` = {(merchant, day_index): dict(n=.., dec_p=.., amt=..)}.
    """
    rng = np.random.default_rng(seed)
    days = pd.date_range("2026-09-01", periods=n_days)
    rows = []
    for m in range(n_merchants):
        for j, d in enumerate(days):
            e = (edits or {}).get((m, j), {})
            n = e.get("n", rng.poisson(12))
            dec = rng.binomial(n, e.get("dec_p", 0.03))
            la = rng.normal(np.log(6000 * e.get("amt", 1.0)), 0.65, size=n)
            ch = rng.multinomial(n, [0.5, 0.5]) if n else np.zeros(2, int)
            rows.append(
                {
                    "merchant_id": f"M{m:02d}",
                    "day": d,
                    "n_tx": n,
                    "n_declined": dec,
                    "n_reversal": 0,
                    "n_amt_valid": n,
                    "log_amt_median": np.median(la) if n else np.nan,
                    "amt_median": np.exp(np.median(la)) if n else np.nan,
                    "log_amt_sum": la.sum(),
                    "log_amt_sumsq": (la**2).sum(),
                    "ch_ecommerce": ch[0],
                    "ch_pos": ch[1],
                    "label": 0,
                    "split": "train",
                }
            )
    df = pd.DataFrame(rows)
    df["decline_rate"] = np.where(df.n_tx > 0, df.n_declined / df.n_tx.clip(lower=1), 0.0)
    df["reversal_rate"] = 0.0
    return df


@pytest.fixture(scope="module")
def cfg():
    return load_config("detection")


def _row(det, m, j):
    return det[
        (det.merchant_id == f"M{m:02d}")
        & (det.day == pd.Timestamp("2026-09-01") + pd.Timedelta(days=j))
    ].iloc[0]


@pytest.mark.parametrize(
    "edit,signal",
    [
        ({"n": 0}, "S4_interruption"),
        ({"n": 45}, "S2_volume"),
        ({"dec_p": 0.6}, "S3_decline"),
        ({"amt": 4.0}, "S2_amount"),
    ],
)
def test_each_signal_fires_on_its_pattern(cfg, edit, signal):
    det = run_detector(make_daily(edits={(3, 40): edit}), cfg, CHANNELS)
    r = _row(det, 3, 40)
    assert r.signal_type == signal and r.surprise >= cfg["scoring"]["threshold_surprise"]


def test_sustained_drop_catches_gradual_episode(cfg):
    edits = {(2, j): {"n": 4} for j in range(40, 44)}
    det = run_detector(make_daily(edits=edits), cfg, CHANNELS)
    later = [_row(det, 2, j) for j in (42, 43)]
    assert all(r.signal_type == "S1_sustained_drop" and r.surprise >= 3.25 for r in later)


def test_normal_series_rarely_flags(cfg):
    det = run_detector(make_daily(seed=3), cfg, CHANNELS)
    assert (det.surprise >= cfg["scoring"]["threshold_surprise"]).mean() < 0.01


def test_no_look_ahead(cfg):
    """Features for day d must not change when data after d is deleted."""
    full = make_daily(seed=5)
    cut = pd.Timestamp("2026-10-10")
    a = run_detector(full, cfg, CHANNELS)
    b = run_detector(full[full.day <= cut], cfg, CHANNELS)
    cols = ["lambda_expected", "surprise", "r0_decline", "amt_ref_median"]
    pd.testing.assert_frame_equal(
        a[a.day <= cut][cols].reset_index(drop=True), b[cols].reset_index(drop=True)
    )


def test_contaminated_days_excluded_from_reference(cfg):
    edits = {(1, j): {"n": 0} for j in range(40, 48)}
    det = run_detector(make_daily(edits=edits), cfg, CHANNELS)
    assert not _row(det, 1, 41).in_reference
    assert _row(det, 1, 47).lambda_expected > 8  # an 8-day outage never becomes "normal"


def test_holiday_network_drop_not_flagged(cfg):
    df = make_daily(seed=11)
    hol = df.day == pd.Timestamp("2026-10-15")
    df.loc[hol, "n_tx"] = (df.loc[hol, "n_tx"] * 0.6).round().astype(int)
    df.loc[hol, "n_declined"] = np.minimum(df.loc[hol, "n_declined"], df.loc[hol, "n_tx"])
    det = run_detector(df, cfg, CHANNELS)
    h = det[det.day == pd.Timestamp("2026-10-15")]
    assert h.net_ratio.iloc[0] < 0.8 and (h.surprise < cfg["scoring"]["threshold_surprise"]).all()


def test_cold_start_uses_network_prior(cfg):
    df = make_daily(seed=2)
    df = df[~((df.merchant_id == "M05") & (df.day < pd.Timestamp("2026-10-20")))]
    det = run_detector(df, cfg, CHANNELS)
    new = det[det.merchant_id == "M05"].sort_values("day")
    assert new.baseline_source.iloc[0] == "network" and new.lambda_expected.iloc[0] > 5


def test_unknown_signal_rejected(cfg):
    bad = {**cfg, "signals": {**cfg["signals"], "enabled": ["S9_magic"]}}
    with pytest.raises(ValueError, match="S9_magic"):
        run_detector(make_daily(n_days=10), bad, CHANNELS)


# ----------------------------------------------------------------------------- scoring
def _frame(surprises):
    return pd.DataFrame(
        {
            "merchant_id": "M1",
            "day": pd.date_range("2026-10-01", periods=len(surprises)),
            "surprise": surprises,
            "label": 0,
        }
    )


def test_hysteresis_continues_and_score_agrees_with_flag():
    out = apply_threshold(_frame([0, 5, 3, 3, 1, 3]), s_star=4.0, ratio=0.7)
    assert out.is_anomaly.tolist() == [False, True, True, True, False, False]
    assert ((out.anomaly_score >= 0.5) == out.is_anomaly).all()
    assert out.anomaly_score.between(0, 1).all()


def test_no_hysteresis():
    out = apply_threshold(_frame([0, 5, 3]), s_star=4.0, hysteresis=False)
    assert out.is_anomaly.tolist() == [False, True, False]


def test_calibration_respects_target_fpr(cfg):
    df = _frame(list(np.linspace(0, 10, 1000)))
    cal = calibrate_threshold(df, cfg)
    assert cal.achieved_fpr <= cfg["calibration"]["target_fpr"]


def test_threshold_for_fpr():
    scores = np.arange(1000) / 1000
    cut = threshold_for_fpr(scores, np.ones(1000, bool), 0.003)
    assert (scores >= cut).sum() <= 3


# ----------------------------------------------------------------------------- evaluation
def _flags(m, bits, col="flag"):
    return pd.DataFrame(
        {"merchant_id": m, "day": pd.date_range("2026-10-01", periods=len(bits)), col: bits}
    )


def test_episodes_split_on_gap():
    assert len(episodes(_flags("M1", [1, 1, 0, 1]), "flag")) == 2


def test_episode_precision_partial_overlap():
    df = _flags("M1", [1, 1, 0, 0, 1]).assign(label=[0, 1, 0, 0, 0])
    s = episode_scores(df, "flag", "label")
    assert s["episode_precision_overlap"] == 0.5 and s["episode_precision_strict"] == 0.5
    assert s["episode_recall"] == 1.0


def _holiday_daily():
    df = make_daily(seed=11)
    hol = df.day == pd.Timestamp("2026-10-15")
    df.loc[hol, "n_tx"] = (df.loc[hol, "n_tx"] * 0.1).round().astype(int)
    df.loc[hol, "n_declined"] = 0  # isolate the volume drop from the decline signal
    return df


def _drop_surprise(det):
    return det[["s_S1_drop", "s_S4_interruption"]].max(axis=1)


def test_holiday_policy_flag_judges_network_drops_per_merchant(cfg):
    day = pd.Timestamp("2026-10-15")
    suppress = run_detector(_holiday_daily(), cfg, CHANNELS)
    flag_cfg = {**cfg, "systemic": {"holiday_policy": "flag"}}
    flagged = run_detector(_holiday_daily(), flag_cfg, CHANNELS)
    s_star = cfg["scoring"]["threshold_surprise"]
    on = suppress.day == day
    assert suppress.loc[on, "net_ratio"].iloc[0] < cfg["network"]["holiday_ratio_threshold"]
    assert (_drop_surprise(suppress[on]) < s_star).all()  # suppress: an expected network drop
    assert (_drop_surprise(flagged[on]) >= s_star).mean() > 0.5  # flag: judged per merchant
    before = suppress.day < day  # days before the drop cannot depend on the policy
    pd.testing.assert_series_equal(
        suppress.loc[before, "surprise"], flagged.loc[before, "surprise"], check_names=False
    )


def test_unknown_holiday_policy_rejected(cfg):
    bad = {**cfg, "systemic": {"holiday_policy": "ignore"}}
    with pytest.raises(ValueError, match="holiday_policy"):
        run_detector(make_daily(n_days=10), bad, CHANNELS)
