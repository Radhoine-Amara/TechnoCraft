"""Submission export and validation (modeling plan §P12)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

SUBMISSION_COLUMNS = ("merchant_id", "date", "is_anomaly", "anomaly_score")


def build_submission(template: pd.DataFrame, scores: pd.DataFrame) -> pd.DataFrame:
    """Left-join scores onto the template keys, preserving template order and date strings."""
    keyed = template.loc[:, ["merchant_id", "date", "day"]].reset_index(drop=True)
    s = scores.loc[:, ["merchant_id", "day", "is_anomaly", "anomaly_score"]]
    sub = keyed.merge(s, on=["merchant_id", "day"], how="left", validate="one_to_one")
    sub["is_anomaly"] = sub["is_anomaly"].astype("boolean").astype("Int64")
    return sub.loc[:, list(SUBMISSION_COLUMNS)]


def validate_submission(sub: pd.DataFrame, template: pd.DataFrame) -> None:
    if tuple(sub.columns) != SUBMISSION_COLUMNS:
        raise ValueError(f"columns {list(sub.columns)} != {list(SUBMISSION_COLUMNS)}")
    if len(sub) != len(template):
        raise ValueError(f"{len(sub)} rows, template has {len(template)}")
    same = (sub["merchant_id"].to_numpy() == template["merchant_id"].to_numpy()) & (
        sub["date"].to_numpy() == template["date"].to_numpy()
    )
    if not same.all():
        raise ValueError(f"keys/order differ from template at {int((~same).sum())} rows")
    if sub[["is_anomaly", "anomaly_score"]].isna().any().any():
        raise ValueError("submission contains missing values")
    if not sub["is_anomaly"].isin([0, 1]).all():
        raise ValueError("is_anomaly must be 0 or 1")
    score = sub["anomaly_score"].to_numpy(dtype=float)
    if not ((score >= 0) & (score <= 1)).all() or not np.isfinite(score).all():
        raise ValueError("anomaly_score must be finite and within [0, 1]")


def write_submission(sub: pd.DataFrame, path: Path) -> str:
    """Write a byte-stable CSV (%.6f floats, LF endings) and its .sha256; return the digest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = sub.copy()
    out["is_anomaly"] = out["is_anomaly"].astype(int)
    data = out.to_csv(index=False, float_format="%.6f", lineterminator="\n").encode("utf-8")
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    path.with_suffix(".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return digest
