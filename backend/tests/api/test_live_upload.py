"""CSV upload by the supervisor: same checks as the live API, never the official files."""

from __future__ import annotations

import csv
import io

UPLOAD = "/api/v1/live/upload"
PAN = "5054 35** **** 1666"
CSV = {"Content-Type": "text/csv"}


def _csv(settings, days) -> bytes:
    with open(settings.raw_dir / "X_test_transactions.csv", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = [r for r in reader if r["transaction_date"][:10] in days]
        fields = [f for f in reader.fieldnames if f != "source_row"]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def _post(client, body, headers):
    return client.post(UPLOAD, content=body, headers={**CSV, **headers})


def test_the_supervisor_uploads_days_and_gets_alerts(client, api_settings, supervisor_headers):
    body = _csv(api_settings, {"2026-10-25", "2026-10-26", "2026-10-27", "2026-10-28"})
    r = _post(client, body, supervisor_headers)
    assert r.status_code == 202
    result = r.json()
    assert result["accepted"] > 100 and result["current_day"] == "2026-10-28"
    assert result["new_alerts"] >= 1  # fixture: M002 is silent on 27 Oct
    flagged = {(a["merchant_id"], a["day"]) for a in client.get("/api/v1/alerts").json()["items"]}
    assert ("M002", "2026-10-27") in flagged
    actions = [a["action"] for a in client.app.state.accounts.audit()]
    assert "live_upload" in actions


def test_rows_are_numbered_from_the_first_data_line(client, supervisor_headers):
    body = (
        "merchant_id,masked_pan,transaction_date,amount,payment_channel,transaction_status,"
        f"merchant_category\nM001,{PAN},2026-10-25 09:00:00,10,TPE / POS Terminal,Accepted,Food\n"
        f"M001,{PAN},not a date,10,TPE / POS Terminal,Accepted,Food\n"
    ).encode()
    body = _post(client, body, supervisor_headers).json()
    assert body["accepted"] == 1
    assert body["rejected"] == [{"row": 1, "reason": "Date cannot be read."}]
    assert PAN not in str(body)


def test_only_the_supervisor_can_upload(client, api_settings, manager_headers):
    body = _csv(api_settings, {"2026-10-25"})
    assert _post(client, body, {}).status_code == 401
    assert _post(client, body, manager_headers).status_code == 403
    assert client.get("/api/v1/live/status").json()["payments_total"] == 0


def test_a_file_without_the_official_columns_is_refused(client, supervisor_headers):
    r = _post(client, f"merchant_id,masked_pan\nM001,{PAN}\n".encode(), supervisor_headers)
    assert r.status_code == 422
    assert "transaction_date" in r.json()["detail"] and PAN not in r.text


def test_an_unreadable_or_empty_file_is_refused(client, supervisor_headers):
    assert _post(client, b"\xff\xfe\x00bad", supervisor_headers).status_code == 422
    assert _post(client, b"", supervisor_headers).status_code == 422


def test_a_file_too_large_is_refused(client, api_settings, supervisor_headers):
    client.app.state.live.cfg["max_upload_bytes"] = 200
    r = _post(client, _csv(api_settings, {"2026-10-25"}), supervisor_headers)
    assert r.status_code == 413
    assert client.get("/api/v1/live/status").json()["payments_total"] == 0
