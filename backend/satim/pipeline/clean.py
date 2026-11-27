"""Deterministic cleaning of raw transactions (modeling plan §P2).

Invariant: ``rows_in == rows_kept + rows_dropped`` and every dropped/fixed/flagged row has a
logged reason in the issues table. Rule order:
parse date -> window -> required fields -> exact duplicates -> amount policy -> status ->
channel -> category imputation -> key-field duplicates (flag only).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

ISSUE_COLUMNS = ("source_file", "source_row", "issue_type", "action", "detail")

CLEAN_COLUMNS = (
    "merchant_id",
    "masked_pan",
    "ts",
    "day",
    "hour",
    "amount",
    "amount_valid",
    "channel",
    "status",
    "category",
    "split",
    "source_file",
    "source_row",
)


def _issues(
    rows: pd.DataFrame, issue_type: str, action: str, detail: str | pd.Series
) -> pd.DataFrame:
    out = rows.loc[:, ["source_file", "source_row"]].copy()
    out["issue_type"] = issue_type
    out["action"] = action
    out["detail"] = detail
    return out


def _parse_dates(raw: pd.Series, formats: list[str]) -> pd.Series:
    parsed = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    for fmt in formats:
        todo = parsed.isna()
        if not todo.any():
            break
        parsed.loc[todo] = pd.to_datetime(raw[todo].str.strip(), format=fmt, errors="coerce")
    return parsed


def clean_transactions(
    x_train: pd.DataFrame, x_test: pd.DataFrame, rules: dict[str, Any]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean train and test together (category imputation needs both). Returns (clean, issues)."""
    df = pd.concat([x_train.assign(split="train"), x_test.assign(split="test")], ignore_index=True)
    rows_in = len(df)
    issues: list[pd.DataFrame] = []

    # 1. timestamps
    df["ts"] = _parse_dates(df["transaction_date"], rules["date_formats"])
    bad = df["ts"].isna()
    issues.append(_issues(df[bad], "unparseable_date", "dropped", df.loc[bad, "transaction_date"]))
    df = df[~bad]

    # 2. split windows
    day = df["ts"].dt.normalize()
    in_window = pd.Series(False, index=df.index)
    for split, (start, end) in rules["windows"].items():
        lo, hi = pd.Timestamp(start), pd.Timestamp(end)
        in_window |= (df["split"] == split) & (day >= lo) & (day <= hi)
    issues.append(_issues(df[~in_window], "out_of_window", "dropped", df.loc[~in_window, "split"]))
    df = df[in_window]

    # 3. required fields
    df = df.assign(merchant_id=df["merchant_id"].str.strip())
    bad = df["merchant_id"] == ""
    issues.append(_issues(df[bad], "missing_merchant", "dropped", ""))
    df = df[~bad]

    # 4. exact duplicates (all official columns) -> keep first
    dup = df.duplicated(subset=rules["exact_duplicate_keys"], keep="first")
    issues.append(_issues(df[dup], "exact_duplicate", "dropped", "identical to an earlier row"))
    df = df[~dup]

    # 5. amounts: invalid -> keep row, exclude from amount statistics
    amount = pd.to_numeric(df["amount"].str.strip(), errors="coerce")
    missing = amount.isna()
    non_pos = amount.notna() & (amount <= 0)
    issues.append(_issues(df[missing], "missing_amount", "flagged", df.loc[missing, "amount"]))
    issues.append(
        _issues(df[non_pos], "non_positive_amount", "flagged", amount[non_pos].astype(str))
    )
    df = df.assign(amount=amount, amount_valid=~(missing | non_pos))

    # 6. status
    status_raw = df["transaction_status"].str.strip()
    status = status_raw.map(rules["status_map"])
    unknown = status.isna()
    issues.append(_issues(df[unknown], "unknown_status", "flagged", status_raw[unknown]))
    df = df.assign(status=status.fillna("other"))

    # 7. channel (blank -> unknown is a documented fix)
    channel_raw = df["payment_channel"].str.strip()
    channel = channel_raw.map(rules["channel_map"])
    blank = channel_raw == ""
    unknown = channel.isna()
    issues.append(_issues(df[blank], "blank_channel", "fixed", "set to unknown"))
    issues.append(_issues(df[unknown], "unknown_channel", "flagged", channel_raw[unknown]))
    df = df.assign(channel=channel.fillna("other"))

    # 8. category: impute blanks from the merchant's category (majority if conflicting)
    cat_raw = df["merchant_category"].str.strip()
    known = df.loc[cat_raw != "", ["merchant_id"]].assign(category=cat_raw[cat_raw != ""])
    counts = known.groupby(["merchant_id", "category"]).size().reset_index(name="n")
    counts = counts.sort_values(["merchant_id", "n", "category"], ascending=[True, False, True])
    per_merchant = counts.drop_duplicates("merchant_id").set_index("merchant_id")["category"]
    n_cats = counts.groupby("merchant_id").size()
    imputed = df["merchant_id"].map(per_merchant)
    blank = cat_raw == ""
    issues.append(_issues(df[blank], "blank_category", "fixed", imputed[blank].fillna("unknown")))
    conflicted = df["merchant_id"].map(n_cats).fillna(1) > 1
    changed = conflicted & ~blank & (cat_raw != imputed)
    issues.append(_issues(df[changed], "category_conflict", "fixed", imputed[changed]))
    df = df.assign(category=imputed.fillna("Unknown"))

    # 9. key-field duplicates: kept, flagged
    keydup = df.duplicated(subset=rules["key_duplicate_keys"], keep="first")
    issues.append(_issues(df[keydup], "key_duplicate", "flagged", "same card/time/amount"))

    df = df.assign(day=df["ts"].dt.normalize(), hour=df["ts"].dt.hour.astype("int8"))
    df = df.sort_values(["ts", "merchant_id", "split", "source_row"], kind="mergesort")
    clean = df.loc[:, list(CLEAN_COLUMNS)].reset_index(drop=True)
    clean.insert(0, "tx_id", np.arange(len(clean), dtype="int64"))

    found = [i for i in issues if len(i)]
    issue_df = (
        pd.concat(found, ignore_index=True) if found else pd.DataFrame(columns=list(ISSUE_COLUMNS))
    )
    issue_df = issue_df.loc[:, list(ISSUE_COLUMNS)].astype({"detail": str})

    dropped = int((issue_df["action"] == "dropped").sum())
    if len(clean) + dropped != rows_in:  # defensive invariant check
        raise AssertionError(f"row accounting broken: {len(clean)} + {dropped} != {rows_in}")
    return clean, issue_df
