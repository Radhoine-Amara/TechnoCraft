"""Contacts and alert messages: role limits, masking, no repeats, test mode by default."""

from __future__ import annotations

import csv

import pytest

from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

CONTACTS = "/api/v1/contacts"
MESSAGES = "/api/v1/notifications"
KEY = {"X-API-Key": "live-demo-key"}
EMAIL, PHONE = "ops.lead@satim.dz", "+213 555 12 34 56"


def _contact(**kw):
    return {
        "name": "Retail desk",
        "email": EMAIL,
        "phone": PHONE,
        "category": "Retail & Apparel",
        "channels": ["email", "sms"],
        "min_criticality": "High",
    } | kw


@pytest.fixture
def retail(client):
    r = client.post("/api/v1/auth/login", json={"username": "manager.retail", "password": "retail"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _stream(client, settings, last="2026-10-28"):
    """Fixture: M002 (Retail & Apparel) is silent on 27 Oct, a day result of at least High."""
    with open(settings.raw_dir / "X_test_transactions.csv", encoding="utf-8") as fh:
        rows = [{k: v for k, v in r.items() if k != "source_row"} for r in csv.DictReader(fh)]
    rows = sorted(
        (r for r in rows if r["transaction_date"][:10] <= last), key=lambda r: r["transaction_date"]
    )
    for i in range(0, len(rows), 1000):
        client.post(
            "/api/v1/live/transactions", json={"transactions": rows[i : i + 1000]}, headers=KEY
        )


def test_contact_details_are_never_shown_in_full(client, supervisor_headers):
    r = client.post(CONTACTS, json=_contact(), headers=supervisor_headers)
    assert r.status_code == 201
    listed = client.get(CONTACTS, headers=supervisor_headers)
    for text in (r.text, listed.text):
        assert EMAIL not in text and "12 34 56" not in text
    item = listed.json()["items"][0]
    assert item["email_masked"] == "o***@satim.dz" and item["phone_masked"].endswith("56")


def test_signing_in_is_required(client):
    assert client.get(CONTACTS).status_code == 401
    assert client.post(CONTACTS, json=_contact()).status_code == 401
    assert client.get(MESSAGES).status_code == 401


def test_a_manager_manages_only_their_category(client, retail, supervisor_headers):
    assert client.post(CONTACTS, json=_contact(), headers=retail).status_code == 201
    assert (
        client.post(CONTACTS, json=_contact(category="Food & Dining"), headers=retail).status_code
        == 403
    )
    assert client.post(CONTACTS, json=_contact(category=None), headers=retail).status_code == 403
    other = client.post(
        CONTACTS,
        json=_contact(category="Food & Dining", name="Food desk"),
        headers=supervisor_headers,
    ).json()
    mine = client.get(CONTACTS, headers=retail).json()["items"]
    assert {c["category"] for c in mine} == {"Retail & Apparel"}
    assert client.delete(f"{CONTACTS}/{other['contact_id']}", headers=retail).status_code == 403
    assert client.delete(f"{CONTACTS}/{mine[0]['contact_id']}", headers=retail).status_code == 204
    assert client.delete(f"{CONTACTS}/{mine[0]['contact_id']}", headers=retail).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"email": "not-an-email"},
        {"phone": "12ab"},
        {"email": None, "phone": None},
        {"channels": ["email"], "email": None},  # a channel needs its address
        {"channels": []},
        {"name": "possible fraud desk"},
        {"category": "Nowhere"},
        {"min_criticality": "Medium"},  # messages are for Critical and High only
    ],
)
def test_invalid_contacts_are_refused_without_echo(client, supervisor_headers, change):
    r = client.post(CONTACTS, json=_contact(**change), headers=supervisor_headers)
    assert r.status_code == 422
    assert EMAIL not in r.text and "fraud" not in r.text


def test_final_live_alerts_send_one_message_per_contact_and_channel(
    client, api_settings, supervisor_headers, retail
):
    client.post(CONTACTS, json=_contact(), headers=retail)
    client.post(
        CONTACTS,
        json=_contact(name="Food desk", category="Food & Dining", channels=["email"]),
        headers=supervisor_headers,
    )
    _stream(client, api_settings)
    body = client.get(f"{MESSAGES}?page_size=200", headers=supervisor_headers).json()
    assert body["mode"] == "dry_run"
    silent = [m for m in body["items"] if "M002" in m["subject"] and "2026-10-27" in m["subject"]]
    assert {m["channel"] for m in silent} == {"email", "sms"}
    assert all(m["status"] == "simulated" for m in body["items"])
    assert all(m["to_masked"] != EMAIL for m in body["items"])
    for m in body["items"]:
        assert not contains_pan(m["body"]) and not find_forbidden(m["body"] + m["subject"])
    total = body["total"]
    _stream(client, api_settings)  # the same payments again: nothing new to say
    assert client.get(MESSAGES, headers=supervisor_headers).json()["total"] == total
    mine = client.get(f"{MESSAGES}?page_size=200", headers=retail).json()["items"]
    assert mine and all("Food desk" not in m["to_name"] for m in mine)


def test_the_criticality_choice_limits_messages(client, api_settings, supervisor_headers):
    client.post(
        CONTACTS,
        json=_contact(category=None, min_criticality="Critical", channels=["sms"]),
        headers=supervisor_headers,
    )
    _stream(client, api_settings)
    items = client.get(f"{MESSAGES}?page_size=200", headers=supervisor_headers).json()["items"]
    alerts = {
        (a["merchant_id"], a["day"]): a
        for a in client.get("/api/v1/alerts?page_size=200").json()["items"]
    }
    assert all(alerts[(m["merchant_id"], m["day"])]["criticality"] == "Critical" for m in items)


def test_a_test_message_and_a_failing_mail_server(client, supervisor_headers):
    contact = client.post(CONTACTS, json=_contact(), headers=supervisor_headers).json()
    client.app.state.notifier.cfg["mode"] = "smtp"
    client.app.state.notifier.cfg["smtp"] = {
        "host": "127.0.0.1",
        "port": 9,
        "timeout_seconds": 2,
        "sender": "alerts@satim.local",
        "starttls": False,
    }
    r = client.post(f"{CONTACTS}/{contact['contact_id']}/test", headers=supervisor_headers)
    assert r.status_code == 201
    statuses = {m["channel"]: m["status"] for m in r.json()["items"]}
    assert statuses == {"email": "failed", "sms": "simulated"}  # SMS is never really sent
