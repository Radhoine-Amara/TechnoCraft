"""Check and clean a batch of live payments with the pipeline's own rules.

The card value is replaced by ``card_ref`` before anything leaves this module, and rejection
reasons never repeat a row's content.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

import pandas as pd

from satim.pipeline import clean, privacy
from satim.pipeline.ingest import TX_COLUMNS

REASONS = {
    "unparseable_date": "Date cannot be read.",
    "out_of_window": "Date is before the live period.",
    "missing_merchant": "Merchant is missing.",
    "exact_duplicate": "Duplicate of an earlier payment.",
}
TOO_FAR = "Date is more than one day after the latest day."
DUPLICATE = REASONS["exact_duplicate"]


def _row_key(secret: bytes, values: Sequence[str]) -> str:
    """Identifies an exact duplicate (all official columns equal) without storing the row."""
    return hmac.new(secret, "\x1f".join(values).encode("utf-8"), hashlib.sha256).hexdigest()


def clean_batch(
    rows: Sequence[Mapping[str, str]],
    rules: Mapping[str, Any],
    history_end: date,
    latest: date | None,
    secret: str,
    categories: Mapping[str, str],
) -> tuple[pd.DataFrame, list[dict]]:
    """Clean rows (``row`` = position in the batch). Returns (clean payments, rejected rows).

    ``latest`` is the latest live day already stored; ``categories`` the known category of each
    merchant, used when a payment has none.
    """
    raw = pd.DataFrame([[str(r[c]) for c in TX_COLUMNS] for r in rows], columns=list(TX_COLUMNS))
    key = ("row:" + secret).encode("utf-8")
    keys = [
        _row_key(key, [str(r.merchant_id).strip(), *(str(v) for v in r[1:])])
        for r in raw.loc[:, list(TX_COLUMNS)].itertuples(index=False)
    ]
    blank = raw["merchant_category"].str.strip() == ""
    raw.loc[blank, "merchant_category"] = (
        raw.loc[blank, "merchant_id"].str.strip().map(categories).fillna("")
    )
    raw["source_row"] = range(len(raw))
    raw["source_file"] = "live"
    start = (history_end + timedelta(days=1)).isoformat()
    window_rules = {**rules, "windows": {"test": [start, "2099-12-31"]}}
    out, issues = clean.clean_transactions(raw.iloc[0:0], raw, window_rules)
    rejected = [
        {"row": int(i.source_row), "reason": REASONS[i.issue_type]}
        for i in issues.itertuples()
        if i.action == "dropped"
    ]
    out = privacy.tokenize_pan(out, secret)
    out["row_key"] = [keys[i] for i in out["source_row"]]

    # days in order: a gap would make every merchant look silent on the missing days
    allowed = (latest or history_end) + timedelta(days=1)
    cutoff = None
    for d in sorted({ts.date() for ts in out["day"]}):
        if d > allowed:
            cutoff = d
            break
        allowed = max(allowed, d + timedelta(days=1))
    if cutoff is not None:
        far = out["day"].dt.date >= cutoff
        rejected += [{"row": int(r), "reason": TOO_FAR} for r in out.loc[far, "source_row"]]
        out = out[~far]
    return out.reset_index(drop=True), sorted(rejected, key=lambda r: r["row"])
