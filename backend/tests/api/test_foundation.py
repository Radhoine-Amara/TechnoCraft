import json
from pathlib import Path

import duckdb

from satim.api.openapi import render_openapi
from satim.pipeline.store import write_tables

FRONTEND_OPENAPI = Path(__file__).resolve().parents[3] / "frontend" / "openapi.json"


def test_health_ok(client):
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok" and body["db"] == "ok" and body["db_run_id"]


def test_health_reports_missing_db(client_without_db):
    r = client_without_db.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["db"] == "missing" and r.json()["status"] == "degraded"


def test_meta_filters_lists_channels(client):
    body = client.get("/api/v1/meta/filters").json()
    channels = {c["value"]: c["label"] for c in body["channels"]}
    assert {"pos", "ecommerce"} <= set(channels) and channels["pos"] == "POS terminal"
    assert body["merchants"] and body["categories"] and body["date_min"] < body["date_max"]


def test_db_missing_returns_503(client_without_db):
    r = client_without_db.get("/api/v1/meta/filters")
    assert r.status_code == 503
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["status"] == 503 and body["request_id"] and "duckdb" not in body["detail"]


def test_validation_error_is_problem_json(client):
    r = client.get("/api/v1/overview/kpis?from=not-a-date")
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")


def test_unknown_route_is_problem_json(client):
    r = client.get("/api/v1/no-such-thing")
    assert r.status_code == 404 and r.json()["status"] == 404


def test_request_id_echoed_and_sanitised(client):
    assert (
        client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"]
        == "abc-123"
    )
    generated = client.get("/api/v1/health", headers={"X-Request-ID": "bad\nid"}).headers[
        "X-Request-ID"
    ]
    assert generated != "bad\nid" and len(generated) == 32


def test_api_serves_during_swap(client, api_settings):  # Review Focus 3
    con = duckdb.connect(str(api_settings.db_path), read_only=True)  # a held reader
    try:
        tables = {
            t: con.sql(f'SELECT * FROM "{t}"').df()
            for t in ("pipeline_runs", "merchants", "transactions", "merchant_daily")
        }
        write_tables(tables, api_settings.db_path)
        assert client.get("/api/v1/meta/filters").status_code == 200
    finally:
        con.close()
    assert client.get("/api/v1/meta/filters").status_code == 200


def test_api_never_writes_duckdb(client, api_settings):
    before = api_settings.db_path.stat().st_mtime_ns
    for path in ("/api/v1/health", "/api/v1/meta/filters", "/api/v1/overview/kpis"):
        assert client.get(path).status_code == 200
    assert api_settings.db_path.stat().st_mtime_ns == before


def test_frontend_openapi_is_current():
    """frontend/openapi.json must be regenerated (make openapi) after every schema change."""
    assert FRONTEND_OPENAPI.is_file(), "run `make openapi`"
    committed = json.loads(FRONTEND_OPENAPI.read_text(encoding="utf-8"))
    assert committed == json.loads(render_openapi()), "stale openapi.json: run `make openapi`"
