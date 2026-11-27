"""GET /meta/compliance (feature #13) and GET /meta/traceability."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from satim.api import compliance
from satim.api.main import create_app
from satim.wording import find_forbidden

URL = "/api/v1/meta/compliance"
CHECKS = {
    "no_card_number_column",
    "no_card_numbers_in_responses",
    "no_forbidden_terms_in_responses",
    "api_is_read_only",
}
BACKEND = Path(__file__).resolve().parents[2]


def _write(settings, sql: str) -> None:
    con = duckdb.connect(str(settings.db_path))
    try:
        con.execute(sql)
    finally:
        con.close()


def _checks(body: dict) -> dict[str, dict]:
    return {c["name"]: c for c in body["checks"]}


# --- the card-number pattern -------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, hits",
    [
        ("card 5054 12** **** 3456 retried", 1),  # the masked format in the official files
        ("4111111111111111", 1),  # 16 digits passing the Luhn check
        ("4111 1111 1111 1111", 1),
        ("0.9367293964957819", 0),  # decimals of a score
        ("amount 1234567890123.45", 0),  # number with a decimal part
        ("4111111111111112", 0),  # fails the Luhn check
        ("MER-6434-2026-11-13", 0),  # anomaly id
        ("tx 33160, total 33161", 0),
        ("2026-11-13T23:58:09", 0),
    ],
)
def test_card_pattern(text, hits):
    assert compliance.count_card_numbers(text) == hits


# --- the endpoint ------------------------------------------------------------------------------


def test_compliance_passes_on_a_clean_database(client):
    body = client.get(URL).json()
    assert set(body) == {"timestamp", "checks", "limitations"}
    assert {c["name"] for c in body["checks"]} == CHECKS
    assert all(
        set(c) == {"name", "passed", "endpoints_scanned", "hits_count"} for c in body["checks"]
    )
    assert all(c["passed"] and c["hits_count"] == 0 for c in body["checks"]), body
    assert _checks(body)["no_forbidden_terms_in_responses"]["endpoints_scanned"] >= 20
    assert len(body["limitations"]) >= 4


def test_compliance_output_passes_its_own_scan(client):
    r = client.get(URL)
    assert find_forbidden(r.text) == [] and compliance.count_card_numbers(r.text) == 0


def test_forbidden_word_is_counted_but_never_echoed(client, api_settings):
    _write(
        api_settings,
        "UPDATE anomaly_explanations SET explanation = explanation || ' Possible fraud.'",
    )
    r = client.get(URL)
    check = _checks(r.json())["no_forbidden_terms_in_responses"]
    assert check["passed"] is False and check["hits_count"] >= 1
    assert "fraud" not in r.text.lower()


def test_card_number_is_counted_but_never_echoed(client, api_settings):
    _write(
        api_settings,
        "UPDATE anomaly_explanations SET explanation = explanation || ' card 5054 12** **** 3456'",
    )
    r = client.get(URL)
    check = _checks(r.json())["no_card_numbers_in_responses"]
    assert check["passed"] is False and check["hits_count"] >= 1
    assert "3456" not in r.text


def test_card_column_in_any_table_fails(client, api_settings):
    _write(api_settings, "ALTER TABLE merchants ADD COLUMN masked_pan VARCHAR")
    check = _checks(client.get(URL).json())["no_card_number_column"]
    assert check["passed"] is False and check["hits_count"] == 1


def test_scan_leaves_the_database_untouched(client, api_settings):
    before = hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest()
    assert _checks(client.get(URL).json())["api_is_read_only"]["passed"]
    assert hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest() == before


def test_result_is_cached_briefly(api_settings, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(compliance, "_now", lambda: clock[0])
    with TestClient(create_app(api_settings)) as c:
        first = c.get(URL).json()["timestamp"]
        clock[0] += 1
        assert c.get(URL).json()["timestamp"] == first
        _write(api_settings, "ALTER TABLE merchants ADD COLUMN masked_pan VARCHAR")
        clock[0] += compliance.cache_seconds(api_settings) + 1
        body = c.get(URL).json()
    assert _checks(body)["no_card_number_column"]["passed"] is False


def test_compliance_without_database_is_503(client_without_db):
    assert client_without_db.get(URL).status_code == 503


# --- traceability ------------------------------------------------------------------------------


def test_traceability_links_the_run_and_the_submission(client, api_settings):
    body = client.get("/api/v1/meta/traceability").json()
    con = duckdb.connect(str(api_settings.db_path), read_only=True)
    run_id, sha = con.execute("SELECT run_id, submission_sha256 FROM pipeline_runs").fetchone()
    con.close()
    assert body["run_id"] == run_id and body["submission_sha256"] == sha
    assert body["submission_file_sha256"] == sha and body["submission_matches_run"] is True


def test_every_traced_endpoint_and_test_exists(client):
    paths = client.get("/api/v1/openapi.json").json()["paths"]
    routes = {f"{m.upper()} {path}" for path, ops in paths.items() for m in ops}
    reqs = client.get("/api/v1/meta/traceability").json()["requirements"]
    assert len(reqs) >= 25 and len({r["id"] for r in reqs}) == len(reqs)
    for req in reqs:
        assert req["tests"], req["id"]
        for ep in req["endpoints"]:
            assert ep in routes, (req["id"], ep)
        for test in req["tests"]:
            path, name = test.split("::")
            source = (BACKEND / path).read_text(encoding="utf-8")
            assert re.search(rf"^def {name}\(", source, re.M), (req["id"], test)
