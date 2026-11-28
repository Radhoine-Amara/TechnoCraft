"""Scheduled reports: chosen interval, sent by email through the outbox, within each role."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

SCHED = "/api/v1/report-schedules"
MESSAGES = "/api/v1/notifications?page_size=200"


def _contact(client, headers, **kw):
    body = {
        "name": "Ops desk",
        "email": "ops.desk@example.dz",
        "phone": None,
        "category": None,
        "channels": ["email"],
        "min_criticality": "High",
    } | kw
    r = client.post("/api/v1/contacts", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["contact_id"]


def _schedule(**kw):
    return {"scope": "network", "value": None, "detail": "summary", "every_days": 7} | kw


@pytest.fixture
def ops(client, supervisor_headers):
    return _contact(client, supervisor_headers)


def test_the_supervisor_schedules_a_weekly_report(client, supervisor_headers, ops):
    before = datetime.now(UTC)
    r = client.post(SCHED, json=_schedule(contact_id=ops), headers=supervisor_headers)
    assert r.status_code == 201
    s = r.json()
    assert s["every_days"] == 7 and s["contact_name"] == "Ops desk" and s["last_sent_at"] is None
    due = datetime.fromisoformat(s["next_run_at"])
    assert timedelta(days=6, hours=23) < due - before < timedelta(days=7, minutes=5)
    assert [
        x["schedule_id"] for x in client.get(SCHED, headers=supervisor_headers).json()["items"]
    ] == [s["schedule_id"]]


def test_send_now_writes_the_report_email(client, supervisor_headers, ops):
    s = client.post(SCHED, json=_schedule(contact_id=ops), headers=supervisor_headers).json()
    r = client.post(f"{SCHED}/{s['schedule_id']}/send", headers=supervisor_headers)
    assert r.status_code == 201
    (msg,) = client.get(MESSAGES, headers=supervisor_headers).json()["items"]
    assert msg["channel"] == "email" and msg["status"] == "simulated"
    assert msg["subject"].startswith("SATIM report: network")
    assert "2026-11-07 to 2026-11-13" in msg["subject"]  # the last 7 days of data
    assert "Payments:" in msg["body"] and "Flagged days" in msg["body"]
    after = client.get(SCHED, headers=supervisor_headers).json()["items"][0]
    assert after["last_sent_at"] is not None and after["next_run_at"] == s["next_run_at"]


def test_due_schedules_are_sent_and_moved_forward(client, supervisor_headers, ops):
    daily = client.post(
        SCHED, json=_schedule(contact_id=ops, every_days=1), headers=supervisor_headers
    ).json()
    weekly = client.post(
        SCHED, json=_schedule(contact_id=ops, every_days=7), headers=supervisor_headers
    ).json()
    scheduler = client.app.state.report_scheduler
    later = datetime.fromisoformat(daily["next_run_at"]) + timedelta(minutes=1)
    assert scheduler.run_due(now=later) == 1  # only the daily one is due
    items = {
        x["schedule_id"]: x for x in client.get(SCHED, headers=supervisor_headers).json()["items"]
    }
    moved = datetime.fromisoformat(items[daily["schedule_id"]]["next_run_at"])
    assert moved == datetime.fromisoformat(daily["next_run_at"]) + timedelta(days=1)
    assert items[weekly["schedule_id"]]["last_sent_at"] is None
    assert scheduler.run_due(now=later) == 0  # not sent twice
    assert len(client.get(MESSAGES, headers=supervisor_headers).json()["items"]) == 1


def test_a_manager_schedules_only_their_category(client, supervisor_headers, manager_headers):
    food = _contact(client, manager_headers, name="Food desk", category="Food & Dining")
    retail = _contact(client, supervisor_headers, name="Retail desk", category="Retail & Apparel")
    ok = _schedule(scope="category", value="Food & Dining", contact_id=food)
    assert client.post(SCHED, json=ok, headers=manager_headers).status_code == 201
    mine = _schedule(scope="merchant", value="M001", contact_id=food)
    assert client.post(SCHED, json=mine, headers=manager_headers).status_code == 201
    for bad in (
        _schedule(contact_id=food),  # network
        _schedule(scope="category", value="Retail & Apparel", contact_id=food),
        _schedule(scope="merchant", value="M002", contact_id=food),  # a Retail merchant
        _schedule(scope="category", value="Food & Dining", contact_id=retail),  # not their contact
    ):
        assert client.post(SCHED, json=bad, headers=manager_headers).status_code == 403, bad
    client.post(SCHED, json=_schedule(contact_id=retail), headers=supervisor_headers)
    assert len(client.get(SCHED, headers=manager_headers).json()["items"]) == 2
    assert len(client.get(SCHED, headers=supervisor_headers).json()["items"]) == 3


@pytest.mark.parametrize(
    "change, status",
    [
        ({"every_days": 0}, 422),
        ({"every_days": 32}, 422),
        ({"scope": "category", "value": "Nowhere"}, 422),
        ({"scope": "network", "value": "M001"}, 422),
        ({"scope": "merchant", "value": "M999"}, 404),
        ({"detail": "everything"}, 422),
    ],
)
def test_invalid_schedules_are_refused(client, supervisor_headers, ops, change, status):
    r = client.post(SCHED, json=_schedule(contact_id=ops) | change, headers=supervisor_headers)
    assert r.status_code == status


def test_the_recipient_needs_an_email(client, supervisor_headers):
    sms_only = _contact(
        client, supervisor_headers, email=None, phone="+213 555 00 00 09", channels=["sms"]
    )
    r = client.post(SCHED, json=_schedule(contact_id=sms_only), headers=supervisor_headers)
    assert r.status_code == 422
    assert (
        client.post(SCHED, json=_schedule(contact_id=999), headers=supervisor_headers).status_code
        == 404
    )


def test_visitors_and_deletion(client, supervisor_headers, manager_headers, ops):
    assert client.get(SCHED).status_code == 401
    s = client.post(SCHED, json=_schedule(contact_id=ops), headers=supervisor_headers).json()
    assert client.delete(f"{SCHED}/{s['schedule_id']}", headers=manager_headers).status_code == 403
    assert (
        client.delete(f"{SCHED}/{s['schedule_id']}", headers=supervisor_headers).status_code == 204
    )
    assert client.get(SCHED, headers=supervisor_headers).json()["items"] == []
