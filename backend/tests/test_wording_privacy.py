import pandas as pd
import pytest

from satim.pipeline.privacy import contains_pan, tokenize_pan
from satim.wording import WordingViolation, assert_clean, find_forbidden, scrub_label


def test_find_forbidden_case_and_accents():
    assert find_forbidden("Possible FRAUDE détectée") == ["fraude"]
    assert find_forbidden("Activity dropped 93%") == []


def test_word_boundaries_avoid_false_hits():
    assert find_forbidden("suspected") == []  # 'suspect' only as a whole word
    assert find_forbidden("a suspect day") == ["suspect"]


def test_assert_clean_raises():
    with pytest.raises(WordingViolation):
        assert_clean("suspicious merchant")


def test_label_text_is_scrubbed():
    assert find_forbidden(scrub_label("fraud_spike")) == []


def test_tokenize_removes_pan_and_is_deterministic():
    df = pd.DataFrame(
        {"masked_pan": ["5054 35** **** 1666", "5054 35** **** 1666", "6280 51** **** 8466"]}
    )
    out = tokenize_pan(df, "s")
    assert "masked_pan" not in out.columns
    assert out["card_ref"].str.len().eq(12).all()
    assert out["card_ref"][0] == out["card_ref"][1] != out["card_ref"][2]
    assert tokenize_pan(df, "other")["card_ref"][0] != out["card_ref"][0]


def test_tokenize_requires_secret():
    with pytest.raises(ValueError):
        tokenize_pan(pd.DataFrame({"masked_pan": ["x"]}), "")


def test_contains_pan():
    assert contains_pan("card 5054 35** **** 1666 failed")
    assert contains_pan("5234********1234")
    assert not contains_pan("MER-1741 on 2026-11-03 processed 14 transactions (−93%)")


def test_contains_pan_ignores_float_decimals_but_not_bare_card_numbers():
    assert not contains_pan("score 0.9367293964957819 for MER-1741")
    assert not contains_pan('{"anomaly_score": 0.12345678901234567}')
    assert contains_pan("card 5054356512341666 failed")
    assert contains_pan("5054356512341666")
    assert not contains_pan("12345678901234567890123")  # longer than any card number
    assert not contains_pan("sha256 3ccc299f1234567890123456ab")  # digits inside a hex hash
