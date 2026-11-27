"""Accounts: sign-in, lockout, sessions and the audit log (pure logic, no HTTP)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta

import pytest

from satim.api.accounts import Accounts, LockedOut, LoginRefused
from satim.config import ConfigError, Settings, load_config

SETTINGS = Settings(_env_file=None, pan_secret="test")
CATEGORIES = ["telecom", "electronics", "food", "groceries", "health", "retail", "travel"]


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def cfg():
    return load_config("users", SETTINGS)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def accounts(cfg, clock, tmp_path):
    return Accounts(cfg, {}, tmp_path / "state.sqlite", now=clock)


@pytest.mark.parametrize(
    "username, password",
    [("supervisor", "supervisor"), *((f"manager.{c}", c) for c in CATEGORIES)],
)
def test_each_account_has_its_own_demo_password(accounts, username, password):
    assert accounts.login(username, password)[2].username == username


def test_passwords_can_be_replaced_per_account(cfg, clock, tmp_path):
    store = Accounts(cfg, {"manager.food": "new-secret"}, tmp_path / "s.sqlite", now=clock)
    store.login("manager.food", "new-secret")
    with pytest.raises(LoginRefused):
        store.login("manager.food", "food")  # the demo password no longer works
    store.login("manager.retail", "retail")  # others keep theirs


@pytest.mark.parametrize("override", [{"manager.fod": "x"}, {"manager.food": ""}])
def test_a_mistyped_or_empty_replacement_is_rejected(cfg, clock, tmp_path, override):
    with pytest.raises(ConfigError):
        Accounts(cfg, override, tmp_path / "s.sqlite", now=clock)


def test_replacements_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("SATIM_PASSWORDS", '{"manager.food": "new-secret"}')
    assert Settings(_env_file=None, pan_secret="t").passwords == {"manager.food": "new-secret"}
    monkeypatch.delenv("SATIM_PASSWORDS")
    assert Settings(_env_file=None, pan_secret="t").passwords == {}


def test_one_supervisor_and_one_manager_per_category(cfg):
    roles = [u["role"] for u in cfg["users"]]
    assert roles.count("supervisor") == 1 and roles.count("manager") == 7
    assert len({u["category"] for u in cfg["users"] if u["role"] == "manager"}) == 7


def test_login_returns_the_role_and_category(accounts, clock):
    token, expires_at, user = accounts.login("supervisor", "supervisor")
    assert (user.role, user.category) == ("supervisor", None)
    assert expires_at == clock.now + timedelta(hours=8) and len(token) >= 32
    _, _, manager = accounts.login("manager.food", "food")
    assert (manager.role, manager.category) == ("manager", "Food & Dining")
    assert accounts.user_for(token) == user


@pytest.mark.parametrize(
    "username, password",
    [
        ("supervisor", "food"),
        ("manager.food", "retail"),  # another manager's password
        ("manager.food", "manager"),
        ("nobody", "supervisor"),
    ],
)
def test_wrong_password_and_unknown_name_are_refused_alike(accounts, username, password):
    with pytest.raises(LoginRefused):
        accounts.login(username, password)


def test_five_failures_lock_the_name_for_a_minute(accounts, clock):
    for _ in range(5):
        with pytest.raises(LoginRefused):
            accounts.login("supervisor", "wrong")
    with pytest.raises(LockedOut):
        accounts.login("supervisor", "supervisor")  # even with the right password
    accounts.login("manager.food", "food")  # other names are not affected
    clock.advance(seconds=61)
    accounts.login("supervisor", "supervisor")


def test_a_success_resets_the_failure_count(accounts):
    for _ in range(2):
        for _ in range(4):
            with pytest.raises(LoginRefused):
                accounts.login("supervisor", "wrong")
        accounts.login("supervisor", "supervisor")


def test_sessions_expire_and_logout_ends_them(accounts, clock):
    token, _, _ = accounts.login("supervisor", "supervisor")
    clock.advance(hours=7, minutes=59)
    assert accounts.user_for(token) is not None
    clock.advance(minutes=2)
    assert accounts.user_for(token) is None
    token, _, _ = accounts.login("supervisor", "supervisor")
    accounts.logout(token)
    assert accounts.user_for(token) is None
    assert accounts.user_for("made-up") is None


def test_a_restart_signs_everyone_out(cfg, clock, tmp_path, accounts):
    token, _, _ = accounts.login("supervisor", "supervisor")
    restarted = Accounts(cfg, {}, tmp_path / "state.sqlite", now=clock)
    assert restarted.user_for(token) is None


def test_audit_log_records_who_did_what_without_passwords(accounts):
    _, _, user = accounts.login("manager.food", "food")
    accounts.record(user, "event_added", "Food festival")
    rows = accounts.audit()
    assert [(r["username"], r["role"], r["action"]) for r in rows] == [
        ("manager.food", "manager", "signed_in"),
        ("manager.food", "manager", "event_added"),
    ]
    assert rows[1]["detail"] == "Food festival"


def test_passwords_and_tokens_are_never_written_to_disk(cfg, clock, tmp_path):
    path = tmp_path / "secrets.sqlite"
    passwords = {"supervisor": "zq-9f3k-super", "manager.food": "zq-7h2m-mgr"}
    store = Accounts(cfg, passwords, path, now=clock)
    token, _, user = store.login("supervisor", "zq-9f3k-super")
    store.record(user, "event_added")
    data = path.read_bytes()
    assert b"zq-9f3k-super" not in data and b"zq-7h2m-mgr" not in data
    assert token.encode() not in data


@pytest.mark.parametrize(
    "change",
    [
        lambda c: c["users"][1].pop("category"),  # a manager needs a category
        lambda c: c["users"][0].update(category="Food & Dining"),  # a supervisor has none
        lambda c: c["users"].append(dict(c["users"][0])),  # duplicate name
        lambda c: c["users"][0].update(role="admin"),
        lambda c: c.update(max_failed_attempts=0),
        lambda c: c["users"][1].pop("demo_password"),
    ],
)
def test_invalid_configuration_is_rejected(cfg, clock, tmp_path, change):
    bad = copy.deepcopy(cfg)
    change(bad)
    with pytest.raises(ConfigError):
        Accounts(bad, {}, tmp_path / "state.sqlite", now=clock)
