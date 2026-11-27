"""Challenger protocol: LOEO folds, no label leakage, determinism, FPR budget, pipeline stage."""

import numpy as np
import pandas as pd
import pytest
from test_detector_scoring import CHANNELS, make_daily

from satim.config import load_config
from satim.pipeline import challengers
from satim.pipeline.detector import run_detector
from satim.pipeline.experiments import run_challengers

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
    return d.assign(label=pos.astype(int), anomaly_type=np.where(pos, "INJECTED", "NORMAL"))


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


# ----------------------------------------------------------------- run_challengers (pipeline stage)
CFG = load_config("detection")
EXPECTED = {
    "B0_naive_rule": "train_labelled",
    "E6_logistic": "train_loeo",
    "E7_isolation_forest": "train_labelled",
    "E9_lightgbm": "train_loeo",
}


def _daily(det):
    return det.loc[:, [c for c in det.columns if c in make_daily().columns]]


def test_run_challengers_names_splits_and_evaluable_frames(det):
    results = run_challengers(_daily(det), det, CFG)
    assert {r.model_name: r.split_name for r in results} == EXPECTED
    for r in results:
        assert {"merchant_id", "day", "is_anomaly", "anomaly_score", "label"} <= set(r.frame)
        assert r.frame.label.notna().any() and r.frame.anomaly_score.between(0, 1).all()


def test_supervised_challengers_skipped_without_labelled_anomalies(det, caplog):
    no_pos = det.assign(label=0)
    names = {r.model_name for r in run_challengers(_daily(no_pos), no_pos, CFG)}
    assert names == {"B0_naive_rule", "E7_isolation_forest"}
    assert "no labelled anomaly" in caplog.text


def test_missing_lightgbm_skips_only_e9(det, monkeypatch, caplog):
    def unavailable(*args, **kwargs):
        raise OSError("libgomp.so.1: cannot open shared object file")

    monkeypatch.setattr(challengers, "lightgbm_loeo", unavailable)
    names = {r.model_name for r in run_challengers(_daily(det), det, CFG)}
    assert names == set(EXPECTED) - {"E9_lightgbm"}
    assert "E9_lightgbm skipped" in caplog.text


def test_other_failures_are_not_swallowed(det, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(challengers, "logistic_loeo", broken)
    with pytest.raises(OSError, match="disk full"):
        run_challengers(_daily(det), det, CFG)
