"""Period words in questions (EN/FR) resolved in code, relative to the last day of data."""

from __future__ import annotations

from datetime import date

import pytest

from satim.api.assistant.periods import resolve

LAST = date(2026, 11, 13)  # a Friday
FIRST = date(2026, 9, 1)
TEST_START = date(2026, 10, 25)


@pytest.mark.parametrize(
    "question, start, end",
    [
        ("How many payments yesterday?", "2026-11-12", "2026-11-12"),
        ("Combien de paiements hier ?", "2026-11-12", "2026-11-12"),
        ("What happened today?", "2026-11-13", "2026-11-13"),
        ("Qu'est-ce qui s'est passé aujourd'hui ?", "2026-11-13", "2026-11-13"),
        ("Unusual activity this week?", "2026-11-07", "2026-11-13"),
        ("Activité inhabituelle cette semaine ?", "2026-11-07", "2026-11-13"),
        ("payments last week", "2026-11-07", "2026-11-13"),
        ("les paiements la semaine dernière", "2026-11-07", "2026-11-13"),
        ("compare with the week before", "2026-10-31", "2026-11-06"),
        ("et la semaine précédente ?", "2026-10-31", "2026-11-06"),
        ("over the last 14 days", "2026-10-31", "2026-11-13"),
        ("sur les 30 derniers jours", "2026-10-15", "2026-11-13"),
        ("since 1 November", "2026-11-01", "2026-11-13"),
        ("depuis le 1er novembre", "2026-11-01", "2026-11-13"),
        ("since 2026-11-05", "2026-11-05", "2026-11-13"),
        ("in October", "2026-10-01", "2026-10-31"),
        ("en octobre", "2026-10-01", "2026-10-31"),
        ("in September", "2026-09-01", "2026-09-30"),
        ("during the test period", "2026-10-25", "2026-11-13"),
        ("pendant la période de test", "2026-10-25", "2026-11-13"),
        ("this month", "2026-11-01", "2026-11-13"),
        ("ce mois-ci", "2026-11-01", "2026-11-13"),
    ],
)
def test_period_words(question, start, end):
    p = resolve(question, LAST, FIRST, TEST_START)
    assert p is not None, question
    assert (str(p.start), str(p.end)) == (start, end)


@pytest.mark.parametrize(
    "question",
    ["Which merchants have the lowest health score?", "Why was MER-1000 flagged on 2026-11-02?"],
)
def test_no_period_word_means_no_hint(question):
    assert resolve(question, LAST, FIRST, TEST_START) is None


def test_periods_are_clipped_to_the_data():
    p = resolve("in August", LAST, FIRST, TEST_START)
    assert p is None  # entirely before the data
    p = resolve("over the last 200 days", LAST, FIRST, TEST_START)
    assert (p.start, p.end) == (FIRST, LAST)
