"""PAN tokenisation (ADR-011). ``masked_pan`` must never leave this module's caller:
it is replaced by ``card_ref`` before any table is stored or any feature is built."""

from __future__ import annotations

import hashlib
import hmac
import re

import pandas as pd

# A masked card number (e.g. "5054 35** **** 1666"), or a bare run of 13-19 digits that is not
# part of a longer token (a hex hash, a longer number) or the decimals of a float.
PAN_PATTERN = re.compile(
    r"\b\d{4,6}[ ]?\d{0,2}[*Xx•]{2,}[ *Xx•]*\d{2,4}\b|(?<![\w.])\d{13,19}(?!\w)"
)


def contains_pan(text: str) -> bool:
    return bool(PAN_PATTERN.search(text))


def _token(secret: bytes, value: str) -> str:
    return hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest()[:12]


def tokenize_pan(df: pd.DataFrame, secret: str) -> pd.DataFrame:
    """Return a copy with ``card_ref`` (HMAC-SHA256 token, 12 hex chars) and no ``masked_pan``."""
    if not secret:
        raise ValueError("PAN secret must not be empty")
    key = secret.encode("utf-8")
    out = df.copy()
    pans = out["masked_pan"].astype(str)
    mapping = {p: _token(key, p) for p in pans.unique()}
    out["card_ref"] = pans.map(mapping)
    return out.drop(columns=["masked_pan"])
