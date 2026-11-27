"""Holidays and events: fixed holidays from config/calendar.yaml, entries added by signed-in users
in the operator SQLite file. The official DuckDB file is never written."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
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

# What an expected effect can explain. Silence (S4), declines (S3), cancellations (S6) and amounts
# (S2_amount) are never explained by an event: they point at a problem, not at a busy or quiet day.
EXPLAINS = {
    "higher": frozenset({"S2_volume"}),
    "lower": frozenset({"S1_drop", "S1_sustained_drop"}),
}
LOWER = {"Critical": "High", "High": "Medium", "Medium": "Low", "Low": "Low"}
SEVERITY_ORDER = ("Critical", "High", "Medium", "Low")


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


class Explainer:
    """Matches flagged merchant-days with calendar entries. Read-only; applied when results are
    served, so scores, flags and the official database never change."""

    def __init__(self, entries: Sequence[Mapping], cfg: Mapping) -> None:
        self.entries = list(entries)
        self.fixed = {str(r["month_day"]): r["name"] for r in cfg["fixed_holidays"]}

    @classmethod
    def none(cls) -> Explainer:
        """An explainer with no entries (results exactly as stored)."""
        return cls([], {"fixed_holidays": []})

    @classmethod
    def load(cls, path: Path, cfg: Mapping) -> Explainer:
        return cls(CalendarStore(path).between(date.min, date.max), cfg)

    def events(
        self, merchant_id: str, category: str | None, day: date, signal_type: str
    ) -> list[dict]:
        found = []
        name = self.fixed.get(day.strftime("%m-%d"))
        if name and signal_type in EXPLAINS["lower"]:
            found.append({"event_id": f"fx-{day.isoformat()}", "name": name})
        for e in self.entries:
            if not e["start_day"] <= day <= e["end_day"]:
                continue
            if signal_type not in EXPLAINS.get(e["expected_effect"], ()):
                continue
            scope_ok = (
                e["scope"] == "network"
                or (e["scope"] == "category" and e["scope_value"] == category)
                or (e["scope"] == "merchant" and e["scope_value"] == merchant_id)
            )
            if scope_ok:
                found.append({"event_id": e["event_id"], "name": e["name"]})
        return found

    def apply(self, item: dict) -> dict:
        """``item`` with ``explained_by`` and ``original_criticality``; criticality one level lower
        when an entry explains it."""
        found = self.events(
            item["merchant_id"], item.get("category"), item["day"], item["signal_type"]
        )
        if not found:
            return {**item, "explained_by": [], "original_criticality": None}
        return {
            **item,
            "explained_by": found,
            "original_criticality": item["criticality"],
            "criticality": LOWER[item["criticality"]],
        }
