"""Holidays and events: fixed holidays from config/calendar.yaml, entries added by signed-in users
in the operator SQLite file. The official DuckDB file is never written."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS calendar_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('holiday', 'event')),
    start_day       TEXT NOT NULL,
    end_day         TEXT NOT NULL,
    scope           TEXT NOT NULL CHECK (scope IN ('network', 'category', 'merchant')),
    scope_value     TEXT,
    expected_effect TEXT NOT NULL CHECK (expected_effect IN ('higher', 'lower', 'none')),
    created_by      TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
"""
FIELDS = ("name", "kind", "start_day", "end_day", "scope", "scope_value", "expected_effect")


def fixed_holidays(cfg: Mapping, first: date, last: date) -> list[dict]:
    """The yearly fixed holidays that fall in ``first``..``last``."""
    out = []
    for year in range(first.year, last.year + 1):
        for rule in cfg["fixed_holidays"]:
            month, day = (int(x) for x in str(rule["month_day"]).split("-"))
            d = date(year, month, day)
            if first <= d <= last:
                out.append(
                    {
                        "event_id": f"fx-{d.isoformat()}",
                        "name": rule["name"],
                        "kind": "fixed_holiday",
                        "start_day": d,
                        "end_day": d,
                        "scope": "network",
                        "scope_value": None,
                        "expected_effect": "lower",
                        "created_by": "official calendar",
                        "created_at": None,
                    }
                )
    return out


class CalendarStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.executescript(_SCHEMA)
        return con

    @staticmethod
    def _item(row: tuple) -> dict:
        item = dict(zip(("id", *FIELDS, "created_by", "created_at"), row, strict=True))
        item["event_id"] = f"ev-{item.pop('id')}"
        item["start_day"] = date.fromisoformat(item["start_day"])
        item["end_day"] = date.fromisoformat(item["end_day"])
        return item

    _SELECT = f"SELECT id, {', '.join(FIELDS)}, created_by, created_at FROM calendar_events"

    def between(self, first: date, last: date) -> list[dict]:
        with closing(self._connect()) as con:
            rows = con.execute(
                f"{self._SELECT} WHERE end_day >= ? AND start_day <= ? ORDER BY start_day, id",
                [first.isoformat(), last.isoformat()],
            ).fetchall()
        return [self._item(r) for r in rows]

    def get(self, entry_id: int) -> dict | None:
        with closing(self._connect()) as con:
            row = con.execute(f"{self._SELECT} WHERE id = ?", [entry_id]).fetchone()
        return self._item(row) if row else None

    def add(self, entry: Mapping, username: str) -> dict:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        values = [str(entry[f]) if isinstance(entry[f], date) else entry[f] for f in FIELDS]
        with closing(self._connect()) as con, con:
            cur = con.execute(
                f"INSERT INTO calendar_events ({', '.join(FIELDS)}, created_by, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [*values, username, now, now],
            )
        return self.get(int(cur.lastrowid))

    def update(self, entry_id: int, entry: Mapping) -> dict:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        values = [str(entry[f]) if isinstance(entry[f], date) else entry[f] for f in FIELDS]
        with closing(self._connect()) as con, con:
            con.execute(
                f"UPDATE calendar_events SET {', '.join(f'{f} = ?' for f in FIELDS)}, "
                "updated_at = ? WHERE id = ?",
                [*values, now, entry_id],
            )
        return self.get(entry_id)

    def delete(self, entry_id: int) -> None:
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM calendar_events WHERE id = ?", [entry_id])
