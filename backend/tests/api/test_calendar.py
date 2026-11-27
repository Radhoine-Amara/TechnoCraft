"""Calendar: fixed holidays built in; entries added by signed-in users within their role."""

from __future__ import annotations

import pytest

from satim.config import load_config
from satim.pipeline.features import load_holidays

CAL = "/api/v1/calendar"
NOV = f"{CAL}?from=2026-11-01&to=2026-11-30"


def _event(**kw) -> dict:
    body = {
        "name": "Food festival",
        "kind": "event",
        "start_day": "2026-11-05",
        "end_day": "2026-11-06",
        "scope": "category",
        "scope_value": "Food & Dining",
        "expected_effect": "higher",
    }
    return body | kw


@pytest.fixture
def food_manager(manager_headers):
    return manager_headers  # manager.food: "Food & Dining" (M001, M005, M008 in the fixture)


def test_fixed_holidays_repeat_every_year(client):
    days = {
        e["start_day"]: e
        for e in client.get(f"{CAL}?from=2027-01-01&to=2027-12-31").json()["items"]
    }
    assert {"2027-01-01", "2027-01-12", "2027-05-01", "2027-07-05", "2027-11-01"} <= set(days)
    nov = days["2027-11-01"]
    assert nov["kind"] == "fixed_holiday" and nov["scope"] == "network"
    assert nov["expected_effect"] == "lower" and nov["editable"] is False


def test_the_pipeline_holiday_file_holds_only_the_fixed_dates():
    rules = {r["month_day"] for r in load_config("calendar")["fixed_holidays"]}
    in_file = {d.strftime("%m-%d") for d in load_holidays_file()["day"]}
    assert in_file == rules  # moving holidays (Eid and others) are entered by the supervisor


def load_holidays_file():
    from satim.config import REPO_ROOT

    return load_holidays(REPO_ROOT / "config" / "holidays_dz_2026.csv")


def test_a_manager_adds_an_event_for_their_category(client, food_manager):
    r = client.post(CAL, json=_event(), headers=food_manager)
    assert r.status_code == 201
    item = r.json()
    assert item["created_by"] == "manager.food" and item["editable"] is True
    listed = client.get(NOV).json()["items"]
    assert item["event_id"] in {e["event_id"] for e in listed}
    anonymous = next(e for e in listed if e["event_id"] == item["event_id"])
    assert anonymous["editable"] is False  # visible to everyone, editable only when signed in


@pytest.mark.parametrize(
    "change, status",
    [
        ({"scope_value": "Retail & Apparel"}, 403),  # another category
        ({"scope": "network", "scope_value": None}, 403),  # network events: supervisor only
        ({"kind": "holiday", "scope": "network", "scope_value": None}, 403),
        ({"scope": "merchant", "scope_value": "M006"}, 403),  # a merchant of another category
    ],
)
def test_a_manager_cannot_act_outside_their_category(client, food_manager, change, status):
    assert client.post(CAL, json=_event(**change), headers=food_manager).status_code == status


def test_a_manager_can_target_a_merchant_of_their_category(client, food_manager):
    r = client.post(CAL, json=_event(scope="merchant", scope_value="M001"), headers=food_manager)
    assert r.status_code == 201


def test_the_supervisor_adds_a_moving_holiday(client, supervisor_headers):
    body = _event(
        name="Eid al-Fitr",
        kind="holiday",
        scope="network",
        scope_value=None,
        expected_effect="lower",
    )
    assert client.post(CAL, json=body, headers=supervisor_headers).status_code == 201


@pytest.mark.parametrize(
    "change",
    [
        {"end_day": "2026-11-04"},  # ends before it starts
        {"end_day": "2027-01-30"},  # longer than the limit
        {"scope_value": "Nowhere"},  # unknown category
        {"scope": "network", "scope_value": "Food & Dining"},  # network takes no value
        {"kind": "holiday", "scope": "category"},  # holidays are network-wide
        {"name": "possible fraud day"},  # vocabulary policy
        {"name": "card 5054 35** **** 1666"},
        {"expected_effect": "maybe"},
    ],
)
def test_invalid_entries_are_refused_without_echo(client, supervisor_headers, change):
    r = client.post(CAL, json=_event(**change), headers=supervisor_headers)
    assert r.status_code == 422
    assert "fraud" not in r.text and "1666" not in r.text


def test_signing_in_is_required_to_change_the_calendar(client):
    assert client.post(CAL, json=_event()).status_code == 401


def test_edit_and_delete_follow_the_same_limits(client, food_manager, supervisor_headers):
    mine = client.post(CAL, json=_event(), headers=food_manager).json()["event_id"]
    network = client.post(
        CAL, json=_event(scope="network", scope_value=None), headers=supervisor_headers
    ).json()["event_id"]
    r = client.put(f"{CAL}/{mine}", json=_event(name="Food week"), headers=food_manager)
    assert r.status_code == 200 and r.json()["name"] == "Food week"
    assert client.put(f"{CAL}/{network}", json=_event(), headers=food_manager).status_code == 403
    assert client.delete(f"{CAL}/{network}", headers=food_manager).status_code == 403
    assert client.delete(f"{CAL}/{mine}", headers=food_manager).status_code == 204
    assert client.delete(f"{CAL}/{mine}", headers=food_manager).status_code == 404
    assert client.delete(f"{CAL}/fx-2026-11-01", headers=supervisor_headers).status_code == 404
    actions = [a["action"] for a in client.app.state.accounts.audit()]
    assert {"calendar_added", "calendar_changed", "calendar_deleted"} <= set(actions)


def test_listing_needs_an_ordered_short_range(client):
    assert client.get(f"{CAL}?from=2026-12-01&to=2026-11-01").status_code == 422
    assert client.get(f"{CAL}?from=2026-01-01&to=2030-01-01").status_code == 422
    assert client.get(CAL).status_code == 200  # default: the year of the data
