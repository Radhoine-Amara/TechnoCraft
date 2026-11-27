"""Live payments through the API: checked, card values replaced, kept apart from official data."""

from __future__ import annotations

import hashlib

import pytest

from satim.config import load_config

POST = "/api/v1/live/transactions"
KEY = {"X-API-Key": "live-demo-key"}
PAN = "5054 35** **** 1666"


def _row(day="2026-10-25", hour=10, merchant="M001", **kw) -> dict:
    row = {
        "merchant_id": merchant,
        "masked_pan": PAN,
        "transaction_date": f"{day} {hour:02d}:15:00",
        "amount": "1500.00",
        "payment_channel": "TPE / POS Terminal",
        "transaction_status": "Accepted",
        "merchant_category": "Food & Dining",
    }
    row.update(kw)
    return row


def _send(client, rows, headers=KEY):
    return client.post(POST, json={"transactions": rows}, headers=headers)


def test_payments_are_stored_with_a_card_token_only(client, api_settings):
    r = _send(client, [_row(hour=h) for h in (9, 10, 11)])
    assert r.status_code == 202
    assert r.json() == {"accepted": 3, "rejected": [], "current_day": "2026-10-25"}
    page = client.get("/api/v1/live/transactions").json()
    assert page["total"] == 3
    first = page["items"][0]
    assert first["ts"] == "2026-10-25T11:15:00" and first["channel"] == "pos"
    assert len(first["card_ref"]) == 12 and "masked_pan" not in first
    assert PAN.encode() not in api_settings.live_db_path.read_bytes()
    status = client.get("/api/v1/live/status").json()
    assert status["current_day"] == "2026-10-25" and status["payments_today"] == 3


def test_numbers_are_accepted_for_the_amount(client):
    assert _send(client, [_row(amount=1500.5)]).json()["accepted"] == 1


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
def test_the_sender_needs_the_live_key(client, headers):
    r = _send(client, [_row()], headers=headers)
    assert r.status_code == 401
    assert client.get("/api/v1/live/status").json()["payments_total"] == 0


def test_days_of_the_official_history_are_refused(client):
    r = _send(client, [_row(day="2026-10-24")])
    assert r.json()["accepted"] == 0
    assert r.json()["rejected"] == [{"row": 0, "reason": "Date is before the live period."}]


def test_days_must_arrive_in_order(client):
    r = _send(client, [_row(day="2026-10-27")])  # 25 and 26 Oct would look silent
    assert r.json()["rejected"][0]["reason"] == "Date is more than one day after the latest day."
    r = _send(client, [_row(day="2026-10-25"), _row(day="2026-10-26")])  # one batch, in order
    assert r.json()["accepted"] == 2 and r.json()["current_day"] == "2026-10-26"
    assert _send(client, [_row(day="2026-10-25", hour=20)]).json()["accepted"] == 1  # late is fine


def test_duplicates_are_stored_once(client):
    r = _send(client, [_row(), _row()])
    assert r.json()["accepted"] == 1
    assert r.json()["rejected"] == [{"row": 1, "reason": "Duplicate of an earlier payment."}]
    r = _send(client, [_row()])  # sent again later
    assert r.json() == {
        "accepted": 0,
        "rejected": [{"row": 0, "reason": "Duplicate of an earlier payment."}],
        "current_day": "2026-10-25",
    }
    assert client.get("/api/v1/live/status").json()["payments_total"] == 1


def test_unusable_rows_are_rejected_without_echoing_them(client):
    rows = [_row(), _row(transaction_date="yesterday"), _row(merchant=" "), _row(amount="")]
    body = _send(client, rows).json()
    assert body["accepted"] == 2  # a missing amount is kept for counts, as in the official data
    assert body["rejected"] == [
        {"row": 1, "reason": "Date cannot be read."},
        {"row": 2, "reason": "Merchant is missing."},
    ]
    assert PAN not in str(body)


def test_a_blank_category_takes_the_merchant_category(client, api_settings):
    import duckdb

    con = duckdb.connect(str(api_settings.db_path), read_only=True)
    (known,) = con.execute("SELECT category FROM merchants WHERE merchant_id = 'M001'").fetchone()
    con.close()
    _send(client, [_row(merchant_category="")])
    assert client.get("/api/v1/live/transactions").json()["items"][0]["category"] == known


def test_batch_size_and_shape_are_checked(client):
    limit = load_config("live")["max_batch_rows"]
    r = _send(client, [_row(hour=h % 24) for h in range(limit + 1)])
    assert r.status_code == 422
    r = client.post(POST, json={"transactions": [{"masked_pan": PAN}]}, headers=KEY)
    assert r.status_code == 422 and PAN not in r.text


def test_reset_needs_the_supervisor(client, supervisor_headers, manager_headers):
    _send(client, [_row()])
    assert client.post("/api/v1/live/reset").status_code == 401
    assert client.post("/api/v1/live/reset", headers=manager_headers).status_code == 403
    assert client.post("/api/v1/live/reset", headers=supervisor_headers).status_code == 204
    assert client.get("/api/v1/live/status").json() == {
        "current_day": None,
        "last_received_at": None,
        "payments_today": 0,
        "payments_total": 0,
        "closed_through": None,
        "open_alerts": 0,
    }


def test_the_official_database_is_never_written(client, api_settings):
    before = hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest()
    _send(client, [_row(), _row(day="2026-10-26")])
    assert hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest() == before
