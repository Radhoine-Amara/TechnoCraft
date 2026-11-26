"""Synthetic TEST-ONLY dataset with known injected patterns. Never used for training or tuning.

Merchants M001..M008 trade from 1 Sep; M009 is new on 3 Nov. Injected patterns:
* train  M003 declines 50% on 17-19 Oct (labelled SPIKE_DECLINED)
* train  M004 zero activity 20-22 Oct (labelled INTERRUPTION)
* test   M002 zero activity on 27 Oct
* test   M005 volume x3.5 on 2-4 Nov
* test   M006 amounts x4 on 6-8 Nov
Dirty rows: 3 exact duplicates, a missing amount, a negative amount, blank channels/categories.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

CHANNELS = ["E-commerce (CIB / Edahabia)", "TPE / POS Terminal", "Mobile App", "Contactless / NFC"]
CATS = {
    f"M00{i}": c
    for i, c in enumerate(
        [
            "Food & Dining",
            "Retail & Apparel",
            "Groceries & Supermarkets",
            "Electronics & Tech",
            "Food & Dining",
            "Retail & Apparel",
            "Healthcare & Pharmacy",
            "Food & Dining",
            "Retail & Apparel",
        ],
        1,
    )
}
TRAIN = pd.date_range("2026-09-01", "2026-10-24")
TEST = pd.date_range("2026-10-25", "2026-11-13")


def _day_tx(rng, merchant, day, n, decline_p=0.03, amount_scale=1.0):
    rows = []
    for _ in range(n):
        ts = day + pd.Timedelta(seconds=int(rng.integers(0, 86400)))
        status = rng.choice(
            ["Accepted", "Declined", "Cancelled", "Refunded"],
            p=[0.95 - decline_p, decline_p, 0.025, 0.025],
        )
        rows.append(
            {
                "merchant_id": merchant,
                "masked_pan": f"5054 {rng.integers(10, 99)}** **** {rng.integers(1000, 9999)}",
                "transaction_date": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "amount": f"{rng.lognormal(np.log(6000), 0.65) * amount_scale:.2f}",
                "payment_channel": rng.choice(CHANNELS),
                "transaction_status": status,
                "merchant_category": CATS[merchant],
            }
        )
    return rows


def make_raw_dataset(out_dir: Path, seed: int = 7) -> Path:
    rng = np.random.default_rng(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    train_rows, test_rows, labels = [], [], []
    for m in [f"M00{i}" for i in range(1, 10)]:
        start = pd.Timestamp("2026-11-03") if m == "M009" else TRAIN[0]
        for day in TRAIN.append(TEST):
            if day < start:
                continue
            lam = 12 * (1.1 if day.day_of_week in (4, 5) else 1.0)
            n, dp, amt = rng.poisson(lam), 0.03, 1.0
            label = "NORMAL"
            if m == "M003" and pd.Timestamp("2026-10-17") <= day <= pd.Timestamp("2026-10-19"):
                dp, label = 0.5, "SPIKE_DECLINED"
            if m == "M004" and pd.Timestamp("2026-10-20") <= day <= pd.Timestamp("2026-10-22"):
                n, label = 0, "INTERRUPTION"
            if m == "M002" and day == pd.Timestamp("2026-10-27"):
                n = 0
            if m == "M005" and pd.Timestamp("2026-11-02") <= day <= pd.Timestamp("2026-11-04"):
                n = rng.poisson(lam * 3.5)
            if m == "M006" and pd.Timestamp("2026-11-06") <= day <= pd.Timestamp("2026-11-08"):
                amt = 4.0
            rows = _day_tx(rng, m, day, n, dp, amt)
            (train_rows if day in TRAIN else test_rows).extend(rows)
            if day in TRAIN:
                labels.append(
                    {
                        "merchant_id": m,
                        "date": day.strftime("%Y-%m-%d"),
                        "is_anomaly": int(label != "NORMAL"),
                        "anomaly_type": label,
                    }
                )
    train = pd.DataFrame(train_rows).sort_values("transaction_date").reset_index(drop=True)
    train = pd.concat([train, train.iloc[[5, 6, 7]]], ignore_index=True)  # exact duplicates
    train.loc[10, "amount"] = ""
    train.loc[11, "amount"] = "-50.00"
    train.loc[12, "payment_channel"] = ""
    train.loc[13, "merchant_category"] = ""
    test = pd.DataFrame(test_rows).sort_values("transaction_date").reset_index(drop=True)
    tpl = [
        {"merchant_id": m, "date": d.strftime("%Y-%m-%d"), "is_anomaly": "", "anomaly_score": ""}
        for m in sorted(CATS)
        for d in TEST
        if not (m == "M009" and d < pd.Timestamp("2026-11-03"))
    ]
    train.to_csv(out_dir / "X_train_transactions.csv", index=False)
    test.to_csv(out_dir / "X_test_transactions.csv", index=False)
    pd.DataFrame(labels).to_csv(out_dir / "y_train_labels.csv", index=False)
    pd.DataFrame(tpl).to_csv(out_dir / "y_pred_template.csv", index=False)
    return out_dir
