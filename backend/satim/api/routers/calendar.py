from __future__ import annotations

from datetime import date

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from satim.api.accounts import Accounts, User
from satim.api.calendar import CalendarStore, fixed_holidays
from satim.api.deps import get_app_settings, get_db
from satim.api.schemas import CalendarEntry, CalendarEntryIn, CalendarList
from satim.api.security import current_user, get_accounts, optional_user
from satim.config import Settings, load_config
from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

router = APIRouter(prefix="/calendar", tags=["calendar"])


def get_calendar(request: Request) -> CalendarStore:
    return request.app.state.calendar


def _merchants(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    return dict(con.execute("SELECT merchant_id, category FROM merchants").fetchall())


def _category_of(entry: dict, merchants: dict[str, str]) -> str | None:
    """The category an entry is limited to; None for a network-wide entry."""
    if entry["scope"] == "category":
        return entry["scope_value"]
    if entry["scope"] == "merchant":
        return merchants.get(entry["scope_value"])
    return None


def _may_change(user: User | None, entry: dict, merchants: dict[str, str]) -> bool:
    if user is None or entry["kind"] == "fixed_holiday":
        return False
    if user.role == "supervisor":
        return True
    return entry["kind"] == "event" and _category_of(entry, merchants) == user.category


def _validated(body: CalendarEntryIn, merchants: dict[str, str], cfg: dict) -> dict:
    """Checks that depend on the data and the config. Messages never repeat the name."""
    entry = body.model_dump()
    if entry["end_day"] < entry["start_day"]:
        raise HTTPException(422, "The end day is before the start day.")
    if (entry["end_day"] - entry["start_day"]).days + 1 > int(cfg["max_event_days"]):
        raise HTTPException(422, f"An entry lasts at most {cfg['max_event_days']} days.")
    if find_forbidden(entry["name"]) or contains_pan(entry["name"]):
        raise HTTPException(422, "The name uses words or numbers that are not allowed.")
    if entry["kind"] == "holiday" and entry["scope"] != "network":
        raise HTTPException(422, "A holiday applies to the whole network.")
    if entry["scope"] == "network":
        if entry["scope_value"] is not None:
            raise HTTPException(422, "A network-wide entry takes no scope value.")
    elif entry["scope"] == "category" and entry["scope_value"] not in set(merchants.values()):
        raise HTTPException(422, "Unknown category.")
    elif entry["scope"] == "merchant" and entry["scope_value"] not in merchants:
        raise HTTPException(422, "Unknown merchant.")
    return entry


def _entry_id(event_id: str) -> int:
    if event_id.startswith("ev-") and event_id[3:].isdigit():
        return int(event_id[3:])
    raise HTTPException(404, "Calendar entry not found (fixed holidays cannot be changed).")


@router.get("", response_model=CalendarList, summary="Holidays and events in a period")
def list_entries(
    first: date | None = Query(None, alias="from"),
    last: date | None = Query(None, alias="to"),
    user: User | None = Depends(optional_user),
    store: CalendarStore = Depends(get_calendar),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> CalendarList:
    cfg = load_config("calendar", settings)
    if first is None or last is None:
        (latest,) = con.execute("SELECT max(CAST(day AS DATE)) FROM merchant_daily").fetchone()
        year = (latest or date.today()).year
        first, last = first or date(year, 1, 1), last or date(year, 12, 31)
    if last < first or (last - first).days > int(cfg["max_range_days"]):
        raise HTTPException(
            422, f"Ask for an ordered period of at most {cfg['max_range_days']} days."
        )
    merchants = _merchants(con)
    items = fixed_holidays(cfg, first, last) + store.between(first, last)
    items.sort(key=lambda e: (e["start_day"], e["event_id"]))
    return CalendarList(
        items=[CalendarEntry(**e, editable=_may_change(user, e, merchants)) for e in items]
    )


def _write_guard(user: User, entry: dict, merchants: dict[str, str]) -> None:
    if not _may_change(user, entry, merchants):
        raise HTTPException(403, "You can only change entries of your own category.")


@router.post("", response_model=CalendarEntry, status_code=201, summary="Add a holiday or event")
def add_entry(
    body: CalendarEntryIn,
    user: User = Depends(current_user),
    store: CalendarStore = Depends(get_calendar),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> CalendarEntry:
    merchants = _merchants(con)
    entry = _validated(body, merchants, load_config("calendar", settings))
    _write_guard(user, entry, merchants)
    saved = store.add(entry, user.username)
    accounts.record(user, "calendar_added", saved["event_id"])
    return CalendarEntry(**saved, editable=True)


@router.put("/{event_id}", response_model=CalendarEntry, summary="Change a holiday or event")
def change_entry(
    event_id: str,
    body: CalendarEntryIn,
    user: User = Depends(current_user),
    store: CalendarStore = Depends(get_calendar),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> CalendarEntry:
    entry_id = _entry_id(event_id)
    current = store.get(entry_id)
    if current is None:
        raise HTTPException(404, "Calendar entry not found.")
    merchants = _merchants(con)
    entry = _validated(body, merchants, load_config("calendar", settings))
    _write_guard(user, current, merchants)  # allowed on the entry as it is ...
    _write_guard(user, entry, merchants)  # ... and as it will be
    saved = store.update(entry_id, entry)
    accounts.record(user, "calendar_changed", event_id)
    return CalendarEntry(**saved, editable=True)


@router.delete("/{event_id}", status_code=204, summary="Delete a holiday or event")
def delete_entry(
    event_id: str,
    user: User = Depends(current_user),
    store: CalendarStore = Depends(get_calendar),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> None:
    entry_id = _entry_id(event_id)
    current = store.get(entry_id)
    if current is None:
        raise HTTPException(404, "Calendar entry not found.")
    _write_guard(user, current, _merchants(con))
    store.delete(entry_id)
    accounts.record(user, "calendar_deleted", event_id)
