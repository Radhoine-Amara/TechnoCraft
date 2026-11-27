"""Live payments in their own SQLite file. The official DuckDB file is never written."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

_SCHEMA = """
CREATE TABLE IF NOT EXISTS live_transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    row_key      TEXT NOT NULL UNIQUE,
    ts           TEXT NOT NULL,
    day          TEXT NOT NULL,
    hour         INTEGER NOT NULL,
    merchant_id  TEXT NOT NULL,
    card_ref     TEXT NOT NULL,
    amount       REAL,
    amount_valid INTEGER NOT NULL,
    channel      TEXT NOT NULL,
    status       TEXT NOT NULL,
    category     TEXT NOT NULL,
    received_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_live_day ON live_transactions (day);
CREATE TABLE IF NOT EXISTS live_closed_days (
    day       TEXT PRIMARY KEY,
    closed_at TEXT NOT NULL
);
"""
_COLUMNS = (
    "ts",
    "merchant_id",
    "card_ref",
    "amount",
    "amount_valid",
    "channel",
    "status",
    "category",
)


class LiveStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.executescript(_SCHEMA)
        return con

    def add(self, clean: pd.DataFrame) -> list[int]:
        """Insert cleaned payments; returns the ``source_row`` of those already stored."""
        now = datetime.now(UTC).isoformat(timespec="seconds")
        repeated = []
        with closing(self._connect()) as con, con:
            for r in clean.itertuples(index=False):
                amount = None if pd.isna(r.amount) else float(r.amount)
                cur = con.execute(
                    "INSERT OR IGNORE INTO live_transactions (row_key, ts, day, hour, merchant_id, "
                    "card_ref, amount, amount_valid, channel, status, category, received_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        r.row_key,
                        r.ts.isoformat(),
                        r.day.date().isoformat(),
                        int(r.hour),
                        r.merchant_id,
                        r.card_ref,
                        amount,
                        int(bool(r.amount_valid)),
                        r.channel,
                        r.status,
                        r.category,
                        now,
                    ],
                )
                if cur.rowcount == 0:
                    repeated.append(int(r.source_row))
        return repeated

    def latest_day(self) -> date | None:
        with closing(self._connect()) as con:
            (day,) = con.execute("SELECT max(day) FROM live_transactions").fetchone()
        return date.fromisoformat(day) if day else None

    def close(self, day: date) -> None:
        """Mark a day as ended before a later day's payment has arrived."""
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with closing(self._connect()) as con, con:
            con.execute(
                "INSERT OR IGNORE INTO live_closed_days (day, closed_at) VALUES (?, ?)",
                [day.isoformat(), now],
            )

    def closed_through(self) -> date | None:
        """Last ended day: the latest if it was closed, otherwise the day before it."""
        with closing(self._connect()) as con:
            first, latest = con.execute(
                "SELECT min(day), max(day) FROM live_transactions"
            ).fetchone()
            if latest is None:
                return None
            closed = con.execute(
                "SELECT 1 FROM live_closed_days WHERE day = ?", [latest]
            ).fetchone()
        end = date.fromisoformat(latest)
        end = end if closed else end - timedelta(days=1)
        return end if end >= date.fromisoformat(first) else None

    def version(self) -> tuple:
        """Changes whenever a payment is added or a day is closed (results cache key)."""
        with closing(self._connect()) as con:
            return con.execute(
                "SELECT (SELECT count(*) FROM live_transactions), "
                "(SELECT max(id) FROM live_transactions), "
                "(SELECT count(*) FROM live_closed_days)"
            ).fetchone()

    def status(self) -> dict:
        with closing(self._connect()) as con:
            day, last, total = con.execute(
                "SELECT max(day), max(received_at), count(*) FROM live_transactions"
            ).fetchone()
            (today,) = con.execute(
                "SELECT count(*) FROM live_transactions WHERE day = ?", [day]
            ).fetchone()
        return {
            "current_day": day,
            "last_received_at": last,
            "payments_today": today,
            "payments_total": total,
            "closed_through": self.closed_through(),
        }

    def page(self, page: int, page_size: int) -> tuple[list[dict], int]:
        with closing(self._connect()) as con:
            (total,) = con.execute("SELECT count(*) FROM live_transactions").fetchone()
            rows = con.execute(
                f"SELECT {', '.join(_COLUMNS)} FROM live_transactions "
                "ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?",
                [page_size, (page - 1) * page_size],
            ).fetchall()
        return [dict(zip(_COLUMNS, r, strict=True)) for r in rows], total

    def frame(self) -> pd.DataFrame:
        """Every live payment, shaped like the pipeline's cleaned transactions."""
        with closing(self._connect()) as con:
            df = pd.read_sql_query(
                "SELECT ts, day, hour, merchant_id, card_ref, amount, amount_valid, channel, "
                "status, category FROM live_transactions ORDER BY ts, id",
                con,
            )
        df["ts"] = pd.to_datetime(df["ts"])
        df["day"] = pd.to_datetime(df["day"])
        df["amount_valid"] = df["amount_valid"].astype(bool)
        return df

    def reset(self) -> None:
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM live_transactions")
            con.execute("DELETE FROM live_closed_days")
