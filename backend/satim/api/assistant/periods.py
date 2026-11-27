"""Period words in a question (English and French) resolved to dates in code.

The model gets the resolved dates as a hint, so "yesterday" or "depuis le 1er novembre" always means
the same days. Everything is relative to the last day of data, not the calendar date.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from satim.api.assistant.guard import fold

MONTHS = {
    "january": 1, "janvier": 1, "february": 2, "fevrier": 2, "march": 3, "mars": 3,
    "april": 4, "avril": 4, "may": 5, "mai": 5, "june": 6, "juin": 6, "july": 7,
    "juillet": 7, "august": 8, "aout": 8, "september": 9, "septembre": 9, "october": 10,
    "octobre": 10, "november": 11, "novembre": 11, "december": 12, "decembre": 12,
}  # fmt: skip
_MONTH = "|".join(MONTHS)


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    label: str


def _days(last: date, n: int) -> tuple[date, date]:
    return last - timedelta(days=n - 1), last


def _month_bounds(month: int, year: int) -> tuple[date, date]:
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


def _match(q: str, last: date, test_start: date | None) -> tuple[date, date, str] | None:
    """The first period phrase found, most specific first."""
    if m := re.search(r"\b(?:since|depuis(?: le)?)\s+(\d{4}-\d{2}-\d{2})\b", q):
        return date.fromisoformat(m.group(1)), last, f"since {m.group(1)}"
    if m := re.search(
        rf"\b(?:since|depuis(?: le)?)\s+(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th|er)?\s+({_MONTH})\b", q
    ):
        start = date(last.year, MONTHS[m.group(2)], int(m.group(1)))
        return start, last, f"since {start}"
    if m := re.search(
        r"\b(?:last|past|over the last|les|des)?\s*(\d{1,3})\s*(?:days|derniers jours|jours)\b", q
    ):
        n = int(m.group(1))
        return *_days(last, n), f"the last {n} days of data"
    if re.search(r"\b(?:week before|previous week|semaine precedente|semaine d'avant)\b", q):
        start, end = _days(last - timedelta(days=7), 7)
        return start, end, "the week before last"
    if re.search(
        r"\b(?:this week|last week|past week|recently|cette semaine|semaine derniere|"
        r"semaine passee|derniere semaine|ces derniers jours)\b",
        q,
    ):
        return *_days(last, 7), "the last 7 days of data"
    if re.search(r"\b(?:yesterday|hier)\b", q):
        d = last - timedelta(days=1)
        return d, d, "the day before the last day of data"
    if re.search(r"\b(?:today|aujourd'hui|aujourd hui)\b", q):
        return last, last, "the last day of data"
    if re.search(r"\b(?:this month|ce mois|mois en cours)\b", q):
        return last.replace(day=1), last, "this month (up to the last day of data)"
    if test_start and re.search(r"\b(?:test period|periode de test)\b", q):
        return test_start, last, "the test period"
    if m := re.search(rf"\b(?:in|en|during|pendant|durant)\s+({_MONTH})\b", q):
        month = MONTHS[m.group(1)]
        start, end = _month_bounds(month, last.year if month <= last.month else last.year - 1)
        return start, end, m.group(1)
    return None


def resolve(question: str, last: date, first: date, test_start: date | None) -> Period | None:
    """The period a question refers to, clipped to the data, or None if it names no period."""
    found = _match(fold(question), last, test_start)
    if found is None:
        return None
    start, end, label = found
    start, end = max(start, first), min(end, last)
    return Period(start, end, label) if start <= end else None
