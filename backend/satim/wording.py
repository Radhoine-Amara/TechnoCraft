"""Forbidden-vocabulary guard (B4). Applied to every generated sentence and displayed label."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from satim.config import load_config


class WordingViolation(ValueError):
    """Generated text contains forbidden vocabulary."""


def _fold(text: str) -> str:
    """Lowercase and strip accents so 'FRAUDÉ' matches 'fraude'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


@lru_cache(maxsize=1)
def _rules() -> tuple[
    tuple[tuple[str, re.Pattern[str]], ...], tuple[tuple[re.Pattern[str], str], ...]
]:
    cfg = load_config("wording")
    forbidden = tuple(
        (term, re.compile(rf"(?<![a-z0-9]){re.escape(_fold(term))}(?![a-z0-9])"))
        for term in cfg.get("forbidden", [])
    )
    scrub = tuple((re.compile(pat), repl) for pat, repl in cfg.get("label_scrub", {}).items())
    return forbidden, scrub


def find_forbidden(text: str) -> list[str]:
    folded = _fold(text)
    return [term for term, pattern in _rules()[0] if pattern.search(folded)]


def assert_clean(text: str) -> str:
    hits = find_forbidden(text)
    if hits:
        raise WordingViolation(f"forbidden vocabulary {hits} in: {text!r}")
    return text


def scrub_label(text: str) -> str:
    """Neutralise a label coming from data (e.g. an anomaly_type value) before display."""
    out = text
    for pattern, repl in _rules()[1]:
        out = pattern.sub(repl, out)
    for term in find_forbidden(out):
        out = re.sub(re.escape(term), "irregular activity", out, flags=re.IGNORECASE)
    return out
