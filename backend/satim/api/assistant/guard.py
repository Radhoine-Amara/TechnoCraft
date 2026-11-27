"""Checks around the model: questions refused before it runs, answers refused after it runs."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any

from satim.api.compliance import count_card_numbers
from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

# Thousands separators: space, no-break space (U+00A0), narrow no-break space (U+202F).
_SPACES = " " + chr(0xA0) + chr(0x202F)
# A number as written in an answer: "3082", "3,082", "3 082", "2.9", "2,9" (French decimal comma).
_NUMBER = re.compile(
    r"(?<![\w.,])(\d{1,3}(?:[" + _SPACES + r",]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![\w])"
)
SMALL_INTEGERS = 10  # counts such as "top 3" or "7 days" are always allowed


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


@lru_cache(maxsize=4)
def _patterns(items: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(fold(p)) for p in items)


def refusal_reason(question: str, refuse_cfg: Mapping[str, Iterable[str]]) -> str | None:
    """``cardholder`` | ``vocabulary`` | ``off_topic`` | None (the question may go to the model)."""
    folded = fold(question)
    if (
        count_card_numbers(question)
        or contains_pan(question)
        or any(p.search(folded) for p in _patterns(tuple(refuse_cfg["cardholder"])))
    ):
        return "cardholder"
    if find_forbidden(question):
        return "vocabulary"
    if any(p.search(folded) for p in _patterns(tuple(refuse_cfg["off_topic"]))):
        return "off_topic"
    return None


def _parse(token: str) -> tuple[float, int]:
    """Value and number of decimals of a written number."""
    t = re.sub(f"[{_SPACES}]", "", token)
    # "3,082" or "44,181,234.56" use commas for thousands; otherwise a comma is a French decimal
    thousands = re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", t)
    t = t.replace(",", "") if thousands else t.replace(",", ".")
    decimals = len(t.split(".")[1]) if "." in t else 0
    return float(t), decimals


def _numbers_in(text: str) -> list[tuple[float, int]]:
    return [_parse(m.group(1)) for m in _NUMBER.finditer(text)]


def _known_values(facts: Iterable[Any], question: str) -> list[float]:
    values: list[float] = [v for v, _ in _numbers_in(question)]

    def walk(x: Any) -> None:
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, int | float):
            v = float(x)
            # the same fact written as a percentage, in thousands or in millions
            # the fact as a percentage, in thousands or millions; signs are often dropped in
            # words ("fell by 1.58 points" for -1.58), so the absolute value counts too
            for x in (v, v * 100, v / 1_000, v / 1_000_000):
                values.extend((x, abs(x)))
        elif isinstance(x, str):
            values.extend(v for v, _ in _numbers_in(x))
        elif isinstance(x, Mapping):
            for item in x.values():
                walk(item)
        elif isinstance(x, list | tuple):
            for item in x:
                walk(item)

    walk(list(facts))
    return values


def ungrounded_numbers(answer: str, facts: Iterable[Any], question: str) -> list[str]:
    """Numbers in ``answer`` that do not match any tool result (after rounding as written)."""
    known = _known_values(facts, question)
    out = []
    for value, decimals in _numbers_in(answer):
        if value.is_integer() and value <= SMALL_INTEGERS:
            continue
        if not any(abs(round(k, decimals) - value) < 1e-9 for k in known):
            out.append(str(int(value)) if value.is_integer() else str(value))
    return out


def answer_problem(answer: str, facts: Iterable[Any], question: str) -> str | None:
    """Why an answer must not be served, or None."""
    if not answer.strip():
        return "ungrounded"
    if find_forbidden(answer):
        return "vocabulary"
    if count_card_numbers(answer) or contains_pan(answer):
        return "cardholder"
    if ungrounded_numbers(answer, facts, question):
        return "ungrounded"
    return None
