"""Sign-in endpoints and what each role may do over HTTP."""

from __future__ import annotations

import pytest

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"
RUNS = "/api/v1/pipeline/runs"


def _login(client, username, password):
    return client.post(LOGIN, json={"username": username, "password": password})


def test_login_returns_a_token_and_the_user(client):
    r = _login(client, "manager.food", "manager")
    assert r.status_code == 200
    body = r.json()
    assert body["token"] and body["expires_at"]
    assert body["user"] == {
        "username": "manager.food",
        "role": "manager",
        "category": "Food & Dining",
    }
    assert r.headers["cache-control"] == "no-store"


def test_wrong_password_and_unknown_user_get_the_same_401(client):
    a = _login(client, "supervisor", "wrong")
    b = _login(client, "nobody", "wrong")
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"]
    assert a.headers["content-type"] == "application/problem+json"


def test_repeated_failures_are_429(client):
    for _ in range(5):
        assert _login(client, "supervisor", "wrong").status_code == 401
    assert _login(client, "supervisor", "supervisor").status_code == 429


@pytest.mark.parametrize("password", ["", "p4ss-" * 100])
def test_invalid_login_body_does_not_echo_the_password(client, password):
    r = _login(client, "supervisor", password)
    assert r.status_code == 422
    assert "p4ss-" not in r.text


def test_me_needs_a_valid_token(client, supervisor_headers):
    assert client.get(ME).status_code == 401
    assert client.get(ME, headers={"Authorization": "Bearer made-up"}).status_code == 401
    assert client.get(ME, headers={"Authorization": "Basic abc"}).status_code == 401
    me = client.get(ME, headers=supervisor_headers)
    assert me.status_code == 200 and me.json()["role"] == "supervisor"


def test_logout_ends_the_session(client, supervisor_headers):
    assert client.post(LOGOUT, headers=supervisor_headers).status_code == 204
    assert client.get(ME, headers=supervisor_headers).status_code == 401
    assert client.post(LOGOUT).status_code == 401


def test_only_the_supervisor_can_rerun_the_pipeline(client, supervisor_headers, manager_headers):
    started = []
    client.app.state.runner.target = lambda settings: started.append(True)
    assert client.post(RUNS).status_code == 401
    assert client.post(RUNS, headers=manager_headers).status_code == 403
    assert started == []
    assert client.post(RUNS, headers=supervisor_headers).status_code == 202
    client.app.state.runner.join(5)
    assert started == [True]
    actions = [(a["username"], a["action"]) for a in client.app.state.accounts.audit()]
    assert ("supervisor", "pipeline_run_started") in actions
    assert ("manager.food", "pipeline_run_started") not in actions


def test_reading_stays_open(client):
    for path in ("/api/v1/overview/kpis", "/api/v1/incidents", RUNS):
        assert client.get(path).status_code == 200


@pytest.mark.parametrize("method", ["PUT", "DELETE", "POST"])
def test_browser_preflight_allows_signed_in_writes(client, method):
    r = client.options(
        RUNS,
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "authorization, x-api-key, content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
