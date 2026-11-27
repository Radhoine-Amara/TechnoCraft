import pandas as pd
import pytest

from satim.config import load_config
from satim.pipeline.clean import clean_transactions
from satim.pipeline.ingest import SchemaError, load_raw


@pytest.fixture
def rules():
    return load_config("cleaning")


def test_load_raw_reads_all_files(raw_dir):
    raw = load_raw(raw_dir)
    assert set(raw.input_hashes) == {
        "X_train_transactions.csv",
        "y_train_labels.csv",
        "X_test_transactions.csv",
        "y_pred_template.csv",
    }
    assert raw.x_train["source_row"].iloc[0] == 0


def test_missing_column_raises(raw_dir):
    p = raw_dir / "X_test_transactions.csv"
    pd.read_csv(p).drop(columns=["amount"]).to_csv(p, index=False)
    with pytest.raises(SchemaError, match="amount"):
        load_raw(raw_dir)


def test_missing_file_raises(raw_dir):
    (raw_dir / "y_pred_template.csv").unlink()
    with pytest.raises(SchemaError, match="y_pred_template.csv"):
        load_raw(raw_dir)


def test_row_accounting_and_rules(raw_dir, rules):
    raw = load_raw(raw_dir)
    clean, issues = clean_transactions(raw.x_train, raw.x_test, rules)
    dropped = (issues["action"] == "dropped").sum()
    assert len(clean) + dropped == len(raw.x_train) + len(raw.x_test)
    assert (issues["issue_type"] == "exact_duplicate").sum() == 3
    assert (issues["issue_type"] == "missing_amount").sum() == 1
    assert (issues["issue_type"] == "non_positive_amount").sum() == 1
    assert set(clean["status"]) <= {"accepted", "declined", "cancelled", "refunded"}
    assert "unknown" in set(clean["channel"])  # blank channel kept as unknown
    assert (clean["category"] != "").all()  # blank category imputed
    assert clean["amount_valid"].sum() == len(clean) - 2
    assert clean["tx_id"].is_unique


def test_out_of_window_dropped(raw_dir, rules):
    raw = load_raw(raw_dir)
    x_test = raw.x_test.copy()
    x_test.loc[0, "transaction_date"] = "2026-10-01 10:00:00"  # train date inside the test file
    clean, issues = clean_transactions(raw.x_train, x_test, rules)
    assert (issues["issue_type"] == "out_of_window").sum() == 1
    assert clean.loc[clean["split"] == "test", "day"].min() >= pd.Timestamp("2026-10-25")


def test_cleaning_is_deterministic(raw_dir, rules):
    raw = load_raw(raw_dir)
    a, _ = clean_transactions(raw.x_train, raw.x_test, rules)
    b, _ = clean_transactions(raw.x_train, raw.x_test, rules)
    pd.testing.assert_frame_equal(a, b)


def test_clean_rows_give_an_empty_issue_table(raw_dir, rules):
    raw = load_raw(raw_dir)
    tidy = raw.x_test[raw.x_test["merchant_id"] == "M001"].head(3)
    tidy = tidy.assign(merchant_category="Food", payment_channel="TPE / POS Terminal")
    clean, issues = clean_transactions(raw.x_train.iloc[0:0], tidy, rules)
    assert len(clean) == 3 and issues.empty
    assert list(issues.columns) == ["source_file", "source_row", "issue_type", "action", "detail"]
