"""Operator actions (SQLite, never DuckDB) and pipeline runs (one at a time)."""

from __future__ import annotations

import hashlib
import sqlite3
import threading

import duckdb
from fastapi.testclient import TestClient

from satim.api.actions import ActionStore
from satim.api.main import create_app


def _first_incident(client) -> str:
    return client.get("/api/v1/incidents?page_size=1").json()["items"][0]["incident_id"]


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _incidents(client) -> list[dict]:
    return client.get("/api/v1/incidents?page_size=200").json()["items"]


def _categories(client, incident_id: str) -> set[str]:
    members = client.get(f"/api/v1/incidents/{incident_id}").json()["members"]
    return {m["category"] for m in members}


def test_visitors_cannot_act_on_incidents(client):
    inc = _first_incident(client)
    url = f"/api/v1/incidents/{inc}/actions"
    assert client.post(url, json={"action": "ack"}).status_code == 401
    assert client.post(url, json={"action": "note", "note": "hello"}).status_code == 401
    detail = client.get(f"/api/v1/incidents/{inc}").json()
    assert detail["actions"] == [] and detail["acked"] is False


def test_each_action_records_who_did_it(client, supervisor_headers):
    inc = _first_incident(client)
    url = f"/api/v1/incidents/{inc}/actions"
    assert client.post(url, json={"action": "ack"}, headers=supervisor_headers).status_code == 201
    (action,) = client.get(f"/api/v1/incidents/{inc}").json()["actions"]
    assert action["by"] == "supervisor"


def test_a_manager_acts_only_on_incidents_of_their_category(client, manager_headers):
    cats = {i["incident_id"]: _categories(client, i["incident_id"]) for i in _incidents(client)}
    own = [i for i, c in cats.items() if c == {"Food & Dining"}]
    other = [i for i, c in cats.items() if "Food & Dining" not in c]
    assert own and other, cats  # the fixture has both kinds
    ack = {"action": "ack"}
    r = client.post(f"/api/v1/incidents/{own[0]}/actions", json=ack, headers=manager_headers)
    assert r.status_code == 201
    r = client.post(f"/api/v1/incidents/{other[0]}/actions", json=ack, headers=manager_headers)
    assert r.status_code == 403
    assert client.get(f"/api/v1/incidents/{other[0]}").json()["actions"] == []
    by = client.get(f"/api/v1/incidents/{own[0]}").json()["actions"][0]["by"]
    assert by == "manager.food"


def test_an_older_actions_file_keeps_its_rows(tmp_path):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as s:  # the table as it was before actions recorded their author
        s.execute(
            "CREATE TABLE incident_actions (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "incident_id TEXT NOT NULL, action TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL)"
        )
        s.execute("INSERT INTO incident_actions VALUES (1, 'INC-1', 'ack', NULL, '2026-11-27')")
    store = ActionStore(path)
    store.add("INC-1", "note", "Followed up.", "supervisor")
    assert [(a["action"], a["by"]) for a in store.for_incident("INC-1")] == [
        ("ack", None),
        ("note", "supervisor"),
    ]
    assert store.acked() == {"INC-1"}


def test_ack_persists_and_does_not_touch_duckdb(client, api_settings, supervisor_headers):
    inc = _first_incident(client)
    before = _sha(api_settings.db_path)
    url = f"/api/v1/incidents/{inc}/actions"
    r = client.post(url, json={"action": "ack"}, headers=supervisor_headers)
    assert r.status_code == 201 and r.json()["id"] >= 1 and r.json()["at"]
    note = {"action": "note", "note": "Merchant confirmed a terminal swap."}
    assert client.post(url, json=note, headers=supervisor_headers).status_code == 201

    with TestClient(create_app(api_settings)) as fresh:  # a restarted API sees the same state
        detail = fresh.get(f"/api/v1/incidents/{inc}").json()
        listed = fresh.get("/api/v1/incidents?page_size=200").json()["items"]
    assert detail["acked"] is True
    assert [a["action"] for a in detail["actions"]] == ["ack", "note"]
    assert detail["actions"][1]["note"] == note["note"]
    assert {i["incident_id"]: i["acked"] for i in listed}[inc] is True

    assert _sha(api_settings.db_path) == before
    con = duckdb.connect(str(api_settings.db_path), read_only=True)
    tables = {t for (t,) in con.execute("SHOW TABLES").fetchall()}
    con.close()
    assert "incident_actions" not in tables and "transactions" in tables
    with sqlite3.connect(api_settings.actions_db_path) as s:
        assert s.execute("SELECT count(*) FROM incident_actions").fetchone()[0] == 2


def test_action_validation(client, supervisor_headers):
    inc = _first_incident(client)
    url = f"/api/v1/incidents/{inc}/actions"
    h = supervisor_headers
    assert client.post(url, json={"action": "resolve"}, headers=h).status_code == 422
    assert client.post(url, json={"action": "note"}, headers=h).status_code == 422  # text needed
    assert (
        client.post(url, json={"action": "note", "note": "x" * 501}, headers=h).status_code == 422
    )
    missing = "/api/v1/incidents/INC-20000101-mer-x/actions"
    assert client.post(missing, json={"action": "ack"}, headers=h).status_code == 404


def test_notes_with_card_numbers_or_forbidden_words_are_refused(
    client, api_settings, supervisor_headers
):
    inc = _first_incident(client)
    url = f"/api/v1/incidents/{inc}/actions"
    for text in ("card 5054 12** **** 3456 retried", "possible fraud here"):
        r = client.post(url, json={"action": "note", "note": text}, headers=supervisor_headers)
        assert r.status_code == 422
        assert text not in r.text  # refused text is never echoed back
    assert client.get(f"/api/v1/incidents/{inc}").json()["actions"] == []


def test_pipeline_runs_list_the_stored_run(client, api_settings):
    con = duckdb.connect(str(api_settings.db_path), read_only=True)
    (run_id,) = con.execute("SELECT run_id FROM pipeline_runs").fetchone()
    con.close()
    body = client.get("/api/v1/pipeline/runs").json()
    assert body["current"]["state"] == "idle"
    assert [r["run_id"] for r in body["runs"]] == [run_id]


def test_second_pipeline_run_conflict_409(client, supervisor_headers):  # Review Focus
    release, started = threading.Event(), threading.Event()

    def slow_run(settings):
        started.set()
        release.wait(5)

    client.app.state.runner.target = slow_run
    first = client.post("/api/v1/pipeline/runs", headers=supervisor_headers)
    assert first.status_code == 202 and first.json()["state"] == "running"
    assert started.wait(5)
    second = client.post("/api/v1/pipeline/runs", headers=supervisor_headers)
    assert second.status_code == 409
    assert second.headers["content-type"] == "application/problem+json"
    release.set()
    client.app.state.runner.join(5)
    assert client.get("/api/v1/pipeline/runs").json()["current"]["state"] == "succeeded"


def test_failed_run_is_reported_without_internals(client, supervisor_headers):
    def broken(settings):
        raise RuntimeError("/secret/path exploded")

    client.app.state.runner.target = broken
    started = client.post("/api/v1/pipeline/runs", headers=supervisor_headers)
    assert started.status_code == 202
    client.app.state.runner.join(5)
    current = client.get("/api/v1/pipeline/runs").json()["current"]
    assert current["state"] == "failed" and "/secret/path" not in str(current)
