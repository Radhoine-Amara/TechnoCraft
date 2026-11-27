"""Challenger protocol: LOEO folds, no label leakage, determinism, FPR budget (E6/E9)."""

import numpy as np
import pandas as pd
import pytest
from test_detector_scoring import CHANNELS, make_daily

from satim.config import load_config
from satim.pipeline import challengers
from satim.pipeline.detector import run_detector

TARGET_FPR = 0.003
# Four episode merchants with different signatures, three days each (day indices 40-42).
EPISODES = {1: {"n": 0}, 3: {"n": 45}, 5: {"dec_p": 0.6}, 7: {"n": 0}}


@pytest.fixture(scope="module")
def det():
    edits = {(m, j): e for m, e in EPISODES.items() for j in range(40, 43)}
    d = run_detector(make_daily(edits=edits), load_config("detection"), CHANNELS)
    pos = d.merchant_id.isin([f"M{m:02d}" for m in EPISODES]) & d.day.isin(
        pd.date_range("2026-09-01", periods=60)[40:43]
    )
    return d.assign(label=pos.astype(int))


def test_folds_hold_out_one_episode_merchant_and_cover_every_row_once(det):
    folds = challengers.episode_merchant_folds(det)
    assert len(folds) == len(EPISODES)
    allidx = np.concatenate(folds)
    assert len(allidx) == len(det) and len(np.unique(allidx)) == len(det)
    for idx in folds:
        held = det.iloc[idx]
        assert held.loc[held.label == 1, "merchant_id"].nunique() == 1


def test_folds_require_a_positive_merchant(det):
    with pytest.raises(ValueError, match="no positive merchants"):
        challengers.episode_merchant_folds(det.assign(label=0))


def test_relative_features_are_finite(det):
    f = challengers.relative_features(det)
    assert len(f) == len(det) and np.isfinite(f.to_numpy()).all()


@pytest.mark.parametrize("fn", [challengers.logistic_loeo, challengers.lightgbm_loeo])
def test_loeo_output_contract_and_fpr_budget(det, fn):
    out = fn(det, TARGET_FPR, seed=42)
    assert len(out) == det.label.notna().sum()
    assert out.anomaly_score.between(0, 1).all()
    m = out.merge(det[["merchant_id", "day", "label"]], on=["merchant_id", "day"])
    normal = m[m.label == 0]
    assert normal.is_anomaly.mean() <= TARGET_FPR


def test_lightgbm_is_deterministic(det):
    a = challengers.lightgbm_loeo(det, TARGET_FPR, seed=42)
    b = challengers.lightgbm_loeo(det, TARGET_FPR, seed=42)
    pd.testing.assert_frame_equal(a, b)


def test_lightgbm_held_out_scores_ignore_own_labels(det):
    """A merchant's scores come from a model that never saw that merchant's labels."""
    held = "M01"
    flipped = det.assign(label=np.where((det.merchant_id == held) & (det.label == 1), 0, det.label))
    flipped.loc[(flipped.merchant_id == held) & (flipped.day.dt.day == 1), "label"] = 1
    a = challengers.lightgbm_loeo(det, TARGET_FPR, seed=42)
    b = challengers.lightgbm_loeo(flipped, TARGET_FPR, seed=42)
    sa = a[a.merchant_id == held].anomaly_score.to_numpy()
    sb = b[b.merchant_id == held].anomaly_score.to_numpy()
    np.testing.assert_allclose(sa, sb)
