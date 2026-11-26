import duckdb
import pandas as pd

from satim.pipeline.cli import main
from satim.pipeline.privacy import contains_pan
from satim.pipeline.run import run_pipeline


def test_end_to_end_fixture(pipeline_result):
    s, summary, _ = pipeline_result
    sub = pd.read_csv(summary.submission_path, dtype={"date": str})
    tpl = pd.read_csv(s.raw_dir / "y_pred_template.csv", dtype={"date": str})
    assert summary.status == "succeeded"
    assert sub[["merchant_id", "date"]].equals(tpl[["merchant_id", "date"]])
    assert sub.anomaly_score.between(0, 1).all() and sub.is_anomaly.isin([0, 1]).all()


def test_injected_test_patterns_are_flagged(pipeline_result):
    _, summary, _ = pipeline_result
    sub = pd.read_csv(summary.submission_path, dtype={"date": str}).set_index(
        ["merchant_id", "date"]
    )
    assert sub.loc[("M002", "2026-10-27"), "is_anomaly"] == 1  # zero-activity day
    assert sub.loc[("M005", "2026-11-03"), "is_anomaly"] == 1  # volume surge
    assert sub.loc[("M006", "2026-11-07"), "is_anomaly"] == 1  # amount spike
    assert sub.loc[("M009", "2026-11-03"), "is_anomaly"] == 0  # new merchant, normal


def test_labelled_train_episodes_found(pipeline_result):
    _, summary, _ = pipeline_result
    assert summary.metrics["episodes_detected"] == summary.metrics["n_true_episodes"] == 2


def test_submission_covers_zero_activity_rows(settings):
    p = settings.raw_dir / "X_test_transactions.csv"
    df = pd.read_csv(p, dtype=str, keep_default_na=False)
    df[~((df.merchant_id == "M007") & df.transaction_date.str.startswith("2026-11-10"))].to_csv(
        p, index=False
    )
    sub = pd.read_csv(run_pipeline(settings, write_db=False).submission_path, dtype={"date": str})
    row = sub[(sub.merchant_id == "M007") & (sub.date == "2026-11-10")]
    assert len(row) == 1 and row.anomaly_score.iloc[0] > 0.5


def test_reproducible_sha(pipeline_result, tmp_path):
    s, summary, _ = pipeline_result
    other = s.model_copy(update={"outputs_dir": tmp_path / "o2", "db_path": tmp_path / "d2.duckdb"})
    assert run_pipeline(other, write_db=False).submission_sha256 == summary.submission_sha256


def test_no_pan_anywhere(pipeline_result):
    s, summary, _ = pipeline_result
    with duckdb.connect(str(s.db_path), read_only=True) as con:
        for (t,) in con.sql("show tables").fetchall():
            for col, typ, *_ in con.sql(f'describe "{t}"').fetchall():
                assert col != "masked_pan"
                if typ == "VARCHAR":
                    vals = con.sql(f'select distinct "{col}" from "{t}" limit 5000').fetchall()
                    assert not any(contains_pan(str(v[0])) for v in vals), (t, col)
    assert not contains_pan(summary.submission_path.read_text())


def test_cli_schema_error_exit_code(raw_dir, monkeypatch):
    monkeypatch.setenv("SATIM_PAN_SECRET", "x")
    (raw_dir / "y_train_labels.csv").unlink()
    assert main(["run", "--raw-dir", str(raw_dir)]) == 2
