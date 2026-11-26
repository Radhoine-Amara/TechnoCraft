"""Calendar, merchants, the complete merchant×day grid and daily aggregates (modeling plan §P3).

The grid is never derived from transactions alone: every merchant has a row for every day from
its first-seen day to the last data day, plus every template pair, so silent days (zero
transactions) exist and are scored.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

WEEKEND_DOWS = (4, 5)  # Friday, Saturday (Algeria); Monday = 0

COUNT_COLUMNS = (
    "n_tx",
    "n_accepted",
    "n_declined",
    "n_cancelled",
    "n_refunded",
    "n_reversal",
    "n_amt_valid",
    "n_cards",
    "n_hours_active",
)


def load_holidays(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, comment="#", dtype=str)
    return pd.DataFrame({"day": pd.to_datetime(df["day"]), "holiday_name": df["name"]})


def add_calendar(df: pd.DataFrame, holidays: pd.DataFrame) -> pd.DataFrame:
    out = df.merge(holidays, on="day", how="left")
    out["dow"] = out["day"].dt.day_of_week.astype("int8")
    out["is_weekend"] = out["dow"].isin(WEEKEND_DOWS)
    out["is_holiday"] = out["holiday_name"].notna()
    return out


def build_merchants(
    tx: pd.DataFrame, template: pd.DataFrame, test_start: pd.Timestamp
) -> pd.DataFrame:
    seen = tx.groupby("merchant_id").agg(
        category=("category", "first"), first_seen=("day", "min"), last_seen=("day", "max")
    )
    tpl_first = template.groupby("merchant_id")["day"].min()
    # a template merchant with no transactions at all still gets a row
    seen = seen.reindex(seen.index.union(tpl_first.index))
    seen["category"] = seen["category"].fillna("Unknown")
    seen["first_seen"] = seen["first_seen"].fillna(tpl_first)
    seen["first_seen"] = pd.concat([seen["first_seen"], tpl_first], axis=1).min(axis=1)
    seen["history_days_at_test_start"] = (
        (test_start - seen["first_seen"]).dt.days.clip(lower=0).astype("int64")
    )
    seen["is_new_in_test"] = seen["first_seen"] >= test_start
    return seen.reset_index().rename(columns={"index": "merchant_id"})


def build_grid(
    merchants: pd.DataFrame, template: pd.DataFrame, end_day: pd.Timestamp, test_start: pd.Timestamp
) -> pd.DataFrame:
    parts = [
        pd.DataFrame({"merchant_id": m, "day": pd.date_range(first, end_day, freq="D")})
        for m, first in zip(merchants["merchant_id"], merchants["first_seen"], strict=True)
    ]
    grid = pd.concat([*parts, template.loc[:, ["merchant_id", "day"]]], ignore_index=True)
    grid = grid.drop_duplicates().sort_values(["day", "merchant_id"]).reset_index(drop=True)
    grid["split"] = np.where(grid["day"] >= test_start, "test", "train")
    return grid


def build_daily(tx: pd.DataFrame, grid: pd.DataFrame, channels: list[str]) -> pd.DataFrame:
    """Aggregate clean transactions to merchant-days, left-joined onto the full grid."""
    t = tx.assign(
        is_acc=tx["status"] == "accepted",
        is_dec=tx["status"] == "declined",
        is_can=tx["status"] == "cancelled",
        is_ref=tx["status"] == "refunded",
    )
    keys = ["merchant_id", "day"]
    g = t.groupby(keys)
    agg = pd.DataFrame(
        {
            "n_tx": g.size(),
            "n_accepted": g["is_acc"].sum(),
            "n_declined": g["is_dec"].sum(),
            "n_cancelled": g["is_can"].sum(),
            "n_refunded": g["is_ref"].sum(),
            "n_cards": g["card_ref"].nunique(),
            "n_hours_active": g["hour"].nunique(),
        }
    )
    agg["n_reversal"] = agg["n_cancelled"] + agg["n_refunded"]

    # amount statistics: accepted payments with a valid amount only
    valid = t[t["is_acc"] & t["amount_valid"]]
    valid = valid.assign(la=np.log(valid["amount"]), la2=np.log(valid["amount"]) ** 2)
    amt = valid.groupby(keys)["amount"]
    agg = agg.join(
        pd.DataFrame(
            {
                "n_amt_valid": amt.size(),
                "amt_sum": amt.sum(),
                "amt_median": amt.median(),
                "amt_p90": amt.quantile(0.9),
                # sufficient statistics for the pooled within-day log-amount variance
                "log_amt_sum": valid.groupby(keys)["la"].sum(),
                "log_amt_sumsq": valid.groupby(keys)["la2"].sum(),
            }
        ),
        how="left",
    )

    mix = t.pivot_table(index=keys, columns="channel", values="tx_id", aggfunc="size", fill_value=0)
    mix = mix.reindex(columns=channels, fill_value=0).add_prefix("ch_")
    agg = agg.join(mix, how="left")

    daily = grid.merge(agg.reset_index(), on=keys, how="left")
    fill_zero = [
        *COUNT_COLUMNS,
        "amt_sum",
        "log_amt_sum",
        "log_amt_sumsq",
        *[f"ch_{c}" for c in channels],
    ]
    daily[fill_zero] = daily[fill_zero].fillna(0)
    int_cols = [*COUNT_COLUMNS, *[f"ch_{c}" for c in channels]]
    daily[int_cols] = daily[int_cols].astype("int64")
    daily["log_amt_median"] = np.log(daily["amt_median"])
    daily["decline_rate"] = np.where(
        daily["n_tx"] > 0, daily["n_declined"] / daily["n_tx"].clip(lower=1), 0.0
    )
    daily["reversal_rate"] = np.where(
        daily["n_tx"] > 0, daily["n_reversal"] / daily["n_tx"].clip(lower=1), 0.0
    )
    return daily.sort_values(["day", "merchant_id"]).reset_index(drop=True)


def attach_labels(daily: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    lab = labels.loc[:, ["merchant_id", "day", "is_anomaly", "anomaly_type"]].rename(
        columns={"is_anomaly": "label"}
    )
    out = daily.merge(lab, on=["merchant_id", "day"], how="left")
    return out


def prepare_keys(df: pd.DataFrame) -> pd.DataFrame:
    """Template/label frames: parse ``date`` into a ``day`` timestamp, keep original string."""
    out = df.copy()
    out["merchant_id"] = out["merchant_id"].str.strip()
    out["day"] = pd.to_datetime(out["date"].str.strip(), format="%Y-%m-%d")
    return out
