"""GET /model/report, GET /data-quality, GET /export/predictions."""

from __future__ import annotations

import hashlib

import duckdb
import pytest

from satim.wording import find_forbidden


def _sql(settings, query):
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute(query).fetchall()
    finally:
        con.close()


def test_model_report_serves_stored_metrics(client, api_settings):
    rows = _sql(api_settings, "SELECT model_name, split_name, precision FROM model_metrics")
    ((threshold, run_id),) = _sql(api_settings, "SELECT threshold, run_id FROM pipeline_runs")
    body = client.get("/api/v1/model/report").json()
    assert body["run_id"] == run_id and body["threshold"] == threshold
    served = {(m["model_name"], m["split_name"]): m["precision"] for m in body["models"]}
    assert served == {(n, s): pytest.approx(p, abs=1e-6) for n, s, p in rows}
    assert 0 <= body["flag_rate_test"] <= 1


def test_data_quality_accounts_for_every_row(client, api_settings):
    ((kept,),) = _sql(api_settings, "SELECT count(*) FROM transactions")
    ((dropped,),) = _sql(
        api_settings, "SELECT count(*) FROM data_quality_issues WHERE action = 'dropped'"
    )
    body = client.get("/api/v1/data-quality").json()
    assert body["rows_out"] == kept and body["rows_dropped"] == dropped
    assert body["rows_in"] == kept + dropped
    ((n_issues,),) = _sql(api_settings, "SELECT count(*) FROM data_quality_issues")
    assert sum(i["count"] for i in body["issues"]) == n_issues > 0
    counts = [i["count"] for i in body["issues"]]
    assert counts == sorted(counts, reverse=True)
    assert all(set(i) == {"issue_type", "action", "count"} for i in body["issues"])


def test_export_serves_the_exact_submission_bytes(client, api_settings):
    path = api_settings.outputs_dir / "y_pred_anomalies.csv"
    r = client.get("/api/v1/export/predictions")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    assert r.content == path.read_bytes()
    digest = hashlib.sha256(r.content).hexdigest()
    ((stored,),) = _sql(api_settings, "SELECT submission_sha256 FROM pipeline_runs")
    assert r.headers["x-content-sha256"] == digest == stored
    assert r.content.splitlines()[0] == b"merchant_id,date,is_anomaly,anomaly_score"
    assert find_forbidden(r.text) == []


def test_export_without_file_is_503(api_settings, tmp_path):
    from fastapi.testclient import TestClient

    from satim.api.main import create_app

    s = api_settings.model_copy(update={"outputs_dir": tmp_path / "empty"})
    with TestClient(create_app(s)) as c:
        r = c.get("/api/v1/export/predictions")
    assert r.status_code == 503 and r.headers["content-type"] == "application/problem+json"
    assert str(tmp_path) not in r.text  # no server paths in error bodies


def test_model_report_lists_b1_and_the_rejected_alternatives(client, api_settings):
    body = client.get("/api/v1/model/report").json()
    served = {m["model_name"]: m["split_name"] for m in body["models"]}
    assert served == {
        "B1_statistical": "train_labelled",
        "B0_naive_rule": "train_labelled",
        "E6_logistic": "train_loeo",
        "E7_isolation_forest": "train_labelled",
        "E9_lightgbm": "train_loeo",
    }
    rates = _sql(api_settings, "SELECT DISTINCT flag_rate_train, flag_rate_test FROM model_metrics")
    assert len(rates) == 1  # every row carries B1's flag rates; the API reads the first row
    assert body["flag_rate_train"] == pytest.approx(rates[0][0], abs=1e-4)
    for m in body["models"]:
        assert 0 <= m["fpr"] <= 1 and m["n_true_episodes"] >= 1
