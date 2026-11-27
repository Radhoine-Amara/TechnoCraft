"""The demo replay: official test payments sent through the live API, hour by hour."""

from __future__ import annotations

from datetime import date

import pytest

from satim.live import replay

KEY = {"X-API-Key": "live-demo-key"}


def _row(ts: str, merchant: str = "M001") -> dict:
    return {
        "merchant_id": merchant,
        "masked_pan": "5054 35** **** 1666",
        "transaction_date": ts,
        "amount": "10",
        "payment_channel": "TPE / POS Terminal",
        "transaction_status": "Accepted",
        "merchant_category": "Food",
    }


def test_rows_are_read_in_time_order_for_the_chosen_days(api_settings):
    rows = replay.load_rows(
        api_settings.raw_dir / "X_test_transactions.csv", date(2026, 10, 26), date(2026, 10, 27)
    )
    days = {r["transaction_date"][:10] for r in rows}
    assert days == {"2026-10-26", "2026-10-27"}
    assert [r["transaction_date"] for r in rows] == sorted(r["transaction_date"] for r in rows)
    assert set(rows[0]) == set(replay.TX_COLUMNS)


def test_payments_are_grouped_by_time_slot():
    rows = [_row("2026-10-25 09:05:00"), _row("2026-10-25 09:55:00"), _row("2026-10-25 11:00:00")]
    slots = replay.slots(rows, minutes=60)
    assert [(label, len(batch)) for label, batch in slots] == [
        ("2026-10-25 09:00", 2),
        ("2026-10-25 11:00", 1),
    ]


def test_an_unreadable_date_travels_with_the_previous_slot():
    rows = [_row("2026-10-25 09:05:00"), _row("garbage"), _row("2026-10-25 10:00:00")]
    assert [len(b) for _, b in replay.slots(rows, minutes=60)] == [2, 1]


def test_replay_sends_each_slot_then_waits_by_the_speed():
    rows = [_row(f"2026-10-25 {h:02d}:10:00") for h in (8, 8, 9)]
    sent, waits = [], []
    summary = replay.run(rows, sent.append, waits.append, minutes=60, speed=3600)
    assert [len(b) for b in sent] == [2, 1]
    assert waits == [1.0]  # one simulated hour at 3600x is one second; none after the last
    assert summary == {"slots": 2, "payments": 3}


def test_large_slots_are_split_to_respect_the_api_limit():
    rows = [_row("2026-10-25 09:00:00") for _ in range(2500)]
    sent = []
    replay.run(rows, sent.append, lambda s: None, minutes=60, speed=1, max_batch=1000)
    assert [len(b) for b in sent] == [1000, 1000, 500]


@pytest.mark.parametrize("speed", [0, -1])
def test_speed_must_be_positive(speed):
    with pytest.raises(ValueError):
        replay.run([_row("2026-10-25 09:00:00")], lambda b: None, lambda s: None, 60, speed)


def test_replayed_days_raise_the_official_flags(client, api_settings):
    def send(batch):
        r = client.post("/api/v1/live/transactions", json={"transactions": batch}, headers=KEY)
        assert r.status_code == 202

    path = api_settings.raw_dir / "X_test_transactions.csv"
    rows = replay.load_rows(path, date(2026, 10, 25), date(2026, 10, 28))
    replay.run(rows, send, lambda s: None, minutes=60, speed=1)
    flagged = {(a["merchant_id"], a["day"]) for a in client.get("/api/v1/alerts").json()["items"]}
    assert ("M002", "2026-10-27") in flagged  # fixture: M002 silent on 27 Oct


def test_a_missing_file_is_reported_plainly(tmp_path, capsys):
    assert replay.main(["--file", str(tmp_path / "absent.csv")]) == 1
    assert "not found" in capsys.readouterr().out


def test_an_unreachable_api_is_reported_plainly(api_settings, capsys):
    path = str(api_settings.raw_dir / "X_test_transactions.csv")
    assert replay.main(["--file", path, "--url", "http://127.0.0.1:9", "--speed", "1e9"]) == 2
    assert "Cannot reach" in capsys.readouterr().err
