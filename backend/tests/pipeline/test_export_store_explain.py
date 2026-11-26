import json
import re

import duckdb
import pandas as pd
import pytest

from satim.pipeline.explain import JARGON_RE, NUMBER_RE, evidence_numbers, rarity
from satim.pipeline.export import build_submission, validate_submission, write_submission
from satim.pipeline.store import write_tables
from satim.wording import find_forbidden


@pytest.fixture
def template():
    t = pd.DataFrame(
        {
            "merchant_id": ["B", "A", "A"],
            "date": ["2026-10-25", "2026-10-25", "2026-10-26"],
            "is_anomaly": "",
            "anomaly_score": "",
        }
    )
    return t.assign(day=pd.to_datetime(t["date"]))


@pytest.fixture
def scores(template):
    return template.loc[:, ["merchant_id", "day"]].assign(
        is_anomaly=[True, False, False], anomaly_score=[0.9, 0.1, 0.123456789]
    )


def test_submission_matches_template_order(template, scores):
    sub = build_submission(template, scores.iloc[::-1])
    validate_submission(sub, template)
    assert sub["merchant_id"].tolist() == ["B", "A", "A"] and sub["is_anomaly"].tolist() == [
        1,
        0,
        0,
    ]


def test_missing_score_raises(template, scores):
    with pytest.raises(ValueError, match="missing"):
        validate_submission(build_submission(template, scores.iloc[:2]), template)


def test_write_is_byte_stable_and_date_preserved(template, scores, tmp_path):
    sub = build_submission(template, scores)
    a = write_submission(sub, tmp_path / "a.csv")
    b = write_submission(sub, tmp_path / "b.csv")
    assert a == b
    text = (tmp_path / "a.csv").read_text()
    assert "2026-10-25" in text and "0.123457" in text and "\r" not in text


def test_atomic_swap_keeps_old_db_on_failure(tmp_path):
    db = tmp_path / "satim.duckdb"
    write_tables({"merchants": pd.DataFrame({"merchant_id": ["M1"]})}, db)
    with pytest.raises(ValueError):
        write_tables(
            {"merchants": pd.DataFrame({"merchant_id": ["M2"]}), "not_a_table": pd.DataFrame()}, db
        )
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.sql("select merchant_id from merchants").fetchall() == [("M1",)]
    assert not db.with_suffix(".duckdb.tmp").exists()


def test_store_refuses_pan_column(tmp_path):
    with pytest.raises(ValueError, match="masked_pan"):
        write_tables({"transactions": pd.DataFrame({"masked_pan": ["x"]})}, tmp_path / "x.duckdb")


def test_rarity_wording():
    assert rarity(4.2) == "about once in 10,000 days"
    assert rarity(9) == "less than once in 1,000,000 days"


# --------------------------------------------------------- explanations on a real run
def _explanations(pipeline_result):
    s, _, _ = pipeline_result
    with duckdb.connect(str(s.db_path), read_only=True) as con:
        return con.sql("select * from anomaly_explanations").df()


def test_every_anomaly_explained_with_numbers_and_action(pipeline_result):
    ex = _explanations(pipeline_result)
    assert len(ex) > 0
    assert ex.explanation.str.contains(r"\d").all() and ex.recommended_action.str.len().gt(0).all()


def test_numbers_in_text_come_from_evidence(pipeline_result):
    for _, r in _explanations(pipeline_result).iterrows():
        nums = set(NUMBER_RE.findall(r.explanation))
        allowed = evidence_numbers(json.loads(r.evidence))
        assert nums <= allowed, (r.anomaly_id, nums - allowed)


def test_no_forbidden_words_or_jargon_and_short_sentences(pipeline_result):
    for t in _explanations(pipeline_result).explanation:
        assert find_forbidden(t) == [] and not JARGON_RE.search(t), t
        assert max(len(s.split()) for s in re.split(r"(?<=[.!?])\s", t)) <= 25, t
