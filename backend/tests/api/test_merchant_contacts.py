"""Merchant business contacts: signed-in users see them in full; managers edit their own."""

from __future__ import annotations

import pytest

from satim.config import REPO_ROOT

URL = "/api/v1/merchants/{}/contact"
BODY = {
    "contact_name": "Shop manager",
    "email": "shop.m001@example.dz",
    "phone": "+213 555 00 00 01",
}


@pytest.fixture
def retail(client):
    r = client.post("/api/v1/auth/login", json={"username": "manager.retail", "password": "retail"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_signed_in_users_see_the_full_contact(client, supervisor_headers, manager_headers):
    assert client.put(URL.format("M001"), json=BODY, headers=supervisor_headers).status_code == 200
    for headers in (supervisor_headers, manager_headers):
        body = client.get(URL.format("M001"), headers=headers).json()
        assert (
            body["contact"]["email"] == BODY["email"] and body["contact"]["phone"] == BODY["phone"]
        )
        assert body["contact"]["updated_by"] == "supervisor"


def test_visitors_see_nothing(client, supervisor_headers):
    client.put(URL.format("M001"), json=BODY, headers=supervisor_headers)
    r = client.get(URL.format("M001"))
    assert r.status_code == 401 and BODY["email"] not in r.text


def test_a_merchant_without_contact(client, supervisor_headers):
    assert client.get(URL.format("M002"), headers=supervisor_headers).json() == {
        "merchant_id": "M002",
        "contact": None,
        "editable": True,
    }
    assert client.get(URL.format("M999"), headers=supervisor_headers).status_code == 404


def test_a_manager_edits_only_their_category(client, manager_headers, retail):
    # manager.food: M001 is Food & Dining, M002 is Retail & Apparel
    assert client.put(URL.format("M001"), json=BODY, headers=manager_headers).status_code == 200
    assert client.put(URL.format("M002"), json=BODY, headers=manager_headers).status_code == 403
    assert client.get(URL.format("M002"), headers=manager_headers).json()["editable"] is False
    assert client.delete(URL.format("M001"), headers=retail).status_code == 403
    assert client.delete(URL.format("M001"), headers=manager_headers).status_code == 204
    assert client.get(URL.format("M001"), headers=manager_headers).json()["contact"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"email": "not-an-email"},
        {"phone": "12ab"},
        {"email": None, "phone": None},
        {"contact_name": "possible fraud desk"},
        {"contact_name": ""},
    ],
)
def test_invalid_contacts_are_refused_without_echo(client, supervisor_headers, change):
    r = client.put(URL.format("M001"), json=BODY | change, headers=supervisor_headers)
    assert r.status_code == 422 and "fraud" not in r.text and "not-an-email" not in r.text


def test_changes_are_recorded_without_the_details(client, supervisor_headers):
    client.put(URL.format("M001"), json=BODY, headers=supervisor_headers)
    rows = [a for a in client.app.state.accounts.audit() if a["action"] == "merchant_contact_saved"]
    assert rows and rows[0]["detail"] == "M001" and BODY["email"] not in str(rows)


def test_contacts_never_reach_reports_or_downloads(client, supervisor_headers):
    client.put(URL.format("M005"), json=BODY, headers=supervisor_headers)
    for path in (
        "/api/v1/reports/summary?scope=merchant&value=M005&detail=detailed",
        "/api/v1/reports/summary.csv?scope=merchant&value=M005",
        "/api/v1/reports/merchant-brief/M005",
        "/api/v1/merchants/M005",
    ):
        r = client.get(path, headers=supervisor_headers)
        assert BODY["email"] not in r.text and "555 00 00 01" not in r.text, path


def test_the_supervisor_loads_a_csv(client, supervisor_headers, manager_headers):
    text = (
        "merchant_id,contact_name,email,phone\n"
        "M001,Desk A,a@example.dz,+213 555 00 00 01\n"
        "M002,Desk B,,+213 555 00 00 02\n"
        "M999,Unknown,x@example.dz,\n"
        "M003,Bad,not-an-email,\n"
        "M004,,,\n"
    )
    r = client.post(
        "/api/v1/merchant-contacts/upload",
        content=text.encode(),
        headers={"Content-Type": "text/csv", **supervisor_headers},
    )
    assert r.status_code == 200
    assert r.json() == {
        "saved": 2,
        "skipped": 1,  # an empty template row is not an error
        "rejected": [
            {"row": 2, "reason": "Unknown merchant."},
            {"row": 3, "reason": "Invalid email or phone, or a missing name."},
        ],
    }
    r = client.post(
        "/api/v1/merchant-contacts/upload",
        content=text.encode(),
        headers={"Content-Type": "text/csv", **manager_headers},
    )
    assert r.status_code == 403


def test_the_demo_file_matches_the_real_merchants():
    lines = (REPO_ROOT / "config" / "demo" / "merchant_contacts.csv").read_text(encoding="utf-8")
    rows = [ln.split(",") for ln in lines.strip().splitlines()[1:]]
    assert len(rows) == 36 and all(r[2].endswith("@example.dz") for r in rows)
