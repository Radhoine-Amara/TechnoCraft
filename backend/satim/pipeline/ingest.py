"""Load the four official CSVs with schema validation. Everything is read as text;
typing happens in :mod:`satim.pipeline.clean`."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

TX_COLUMNS: tuple[str, ...] = (
    "merchant_id",
    "masked_pan",
    "transaction_date",
    "amount",
    "payment_channel",
    "transaction_status",
    "merchant_category",
)
FILES: dict[str, tuple[str, ...]] = {
    "X_train_transactions.csv": TX_COLUMNS,
    "X_test_transactions.csv": TX_COLUMNS,
    "y_train_labels.csv": ("merchant_id", "date", "is_anomaly", "anomaly_type"),
    "y_pred_template.csv": ("merchant_id", "date", "is_anomaly", "anomaly_score"),
}


class SchemaError(ValueError):
    """An input file is missing or lacks required columns."""


@dataclass(frozen=True)
class RawData:
    x_train: pd.DataFrame
    x_test: pd.DataFrame
    y_train: pd.DataFrame
    template: pd.DataFrame
    input_hashes: dict[str, str]


def _read(path: Path, required: tuple[str, ...]) -> pd.DataFrame:
    if not path.is_file():
        raise SchemaError(f"missing input file: {path.name} (expected in {path.parent})")
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise SchemaError(f"{path.name}: missing columns {missing}; expected {list(required)}")
    df = df.loc[:, list(required)].copy()
    df["source_row"] = range(len(df))
    df["source_file"] = path.name
    return df


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_raw(raw_dir: Path) -> RawData:
    frames = {name: _read(raw_dir / name, cols) for name, cols in FILES.items()}
    hashes = {name: sha256_file(raw_dir / name) for name in FILES}
    return RawData(
        x_train=frames["X_train_transactions.csv"],
        x_test=frames["X_test_transactions.csv"],
        y_train=frames["y_train_labels.csv"],
        template=frames["y_pred_template.csv"],
        input_hashes=hashes,
    )
