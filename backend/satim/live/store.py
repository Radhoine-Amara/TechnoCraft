"""Live payments in their own SQLite file. The official DuckDB file is never written."""

from __future__ import annotations

import json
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
CREATE TABLE IF NOT EXISTS live_alerts (
    alert_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    seq                INTEGER NOT NULL,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    merchant_id        TEXT NOT NULL,
    category           TEXT,
    day                TEXT NOT NULL,
    level              TEXT NOT NULL,
    signal_type        TEXT NOT NULL,
    signal_label       TEXT NOT NULL,
    criticality        TEXT NOT NULL,
    message            TEXT NOT NULL,
    explanation        TEXT NOT NULL,
    recommended_action TEXT NOT NULL,
    owner_team         TEXT NOT NULL,
    acked              INTEGER NOT NULL DEFAULT 0,
    explained_by       TEXT NOT NULL DEFAULT '[]',
    original_criticality TEXT,
    UNIQUE (merchant_id, day)
);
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
        have = {row[1] for row in con.execute("PRAGMA table_info(live_alerts)")}
        for column, kind in (
            ("explained_by", "TEXT NOT NULL DEFAULT '[]'"),
            ("original_criticality", "TEXT"),
        ):
            if column not in have:  # files written before the calendar existed
                con.execute(f"ALTER TABLE live_alerts ADD COLUMN {column} {kind}")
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
            "open_alerts": self.open_alerts(),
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
            con.execute("DELETE FROM live_alerts")

    # ------------------------------------------------------------------ alerts
    def sync_alerts(self, desired: list[dict], judged_through: date | None) -> None:
        """Make the stored alerts match ``desired`` (one per merchant-day).

        An alert gets a new change number (``seq``) only when its level, signal or criticality
        changes, so a poller sees each real change once. A changed level is shown again even if it
        was acknowledged. Warnings of ended days (up to ``judged_through``) that are no longer
        desired become ``cleared``.
        """
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with closing(self._connect()) as con, con:
            (seq,) = con.execute("SELECT coalesce(max(seq), 0) FROM live_alerts").fetchone()
            wanted = set()
            for a in desired:
                day = a["day"].isoformat()
                wanted.add((a["merchant_id"], day))
                row = con.execute(
                    "SELECT alert_id, level, signal_type, criticality FROM live_alerts "
                    "WHERE merchant_id = ? AND day = ?",
                    [a["merchant_id"], day],
                ).fetchone()
                text = [a["signal_label"], a["message"], a["explanation"], a["recommended_action"]]
                calendar = [json.dumps(a.get("explained_by", [])), a.get("original_criticality")]
                if row is None:
                    seq += 1
                    con.execute(
                        "INSERT INTO live_alerts (seq, created_at, updated_at, merchant_id, "
                        "category, day, level, signal_type, signal_label, criticality, message, "
                        "explanation, recommended_action, owner_team, explained_by, "
                        "original_criticality) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            seq,
                            now,
                            now,
                            a["merchant_id"],
                            a["category"],
                            day,
                            a["level"],
                            a["signal_type"],
                            *text[:1],
                            a["criticality"],
                            *text[1:],
                            a["owner_team"],
                            *calendar,
                        ],
                    )
                elif tuple(row[1:]) != (a["level"], a["signal_type"], a["criticality"]):
                    seq += 1
                    con.execute(
                        "UPDATE live_alerts SET seq = ?, updated_at = ?, level = ?, "
                        "signal_type = ?, signal_label = ?, criticality = ?, message = ?, "
                        "explanation = ?, recommended_action = ?, owner_team = ?, "
                        "explained_by = ?, original_criticality = ?, "
                        "acked = CASE WHEN level = ? THEN acked ELSE 0 END WHERE alert_id = ?",
                        [
                            seq,
                            now,
                            a["level"],
                            a["signal_type"],
                            text[0],
                            a["criticality"],
                            *text[1:],
                            a["owner_team"],
                            *calendar,
                            a["level"],
                            row[0],
                        ],
                    )
            if judged_through is not None:
                stale = con.execute(
                    "SELECT alert_id, merchant_id, day FROM live_alerts WHERE day <= ? "
                    "AND level IN ('early_warning', 'confirmed') ORDER BY alert_id",
                    [judged_through.isoformat()],
                ).fetchall()
                for alert_id, merchant, day in stale:
                    if (merchant, day) not in wanted:
                        seq += 1
                        con.execute(
                            "UPDATE live_alerts SET seq = ?, updated_at = ?, level = 'cleared', "
                            "message = ? WHERE alert_id = ?",
                            [
                                seq,
                                now,
                                f"{merchant}: back to normal by the end of the day.",
                                alert_id,
                            ],
                        )

    def alerts(self, since: int, status: str, limit: int) -> tuple[list[dict], int]:
        """Alerts changed after ``since``, oldest change first, and the last change number seen."""
        where = "seq > ?" + (" AND acked = 0 AND level != 'cleared'" if status == "open" else "")
        cols = (
            "alert_id",
            "seq",
            "created_at",
            "updated_at",
            "merchant_id",
            "category",
            "day",
            "level",
            "signal_type",
            "signal_label",
            "criticality",
            "message",
            "explanation",
            "recommended_action",
            "owner_team",
            "acked",
            "explained_by",
            "original_criticality",
        )
        with closing(self._connect()) as con:
            rows = con.execute(
                f"SELECT {', '.join(cols)} FROM live_alerts WHERE {where} ORDER BY seq LIMIT ?",
                [since, limit],
            ).fetchall()
        items = [dict(zip(cols, r, strict=True)) for r in rows]
        for item in items:
            item["acked"] = bool(item["acked"])
            item["explained_by"] = json.loads(item["explained_by"])
        return items, (items[-1]["seq"] if items else since)

    def ack(self, alert_id: int) -> bool:
        with closing(self._connect()) as con, con:
            cur = con.execute("UPDATE live_alerts SET acked = 1 WHERE alert_id = ?", [alert_id])
            return cur.rowcount == 1

    def last_seq(self) -> int:
        with closing(self._connect()) as con:
            (n,) = con.execute("SELECT coalesce(max(seq), 0) FROM live_alerts").fetchone()
        return n

    def open_alerts(self) -> int:
        with closing(self._connect()) as con:
            (n,) = con.execute(
                "SELECT count(*) FROM live_alerts WHERE acked = 0 AND level != 'cleared'"
            ).fetchone()
        return n

    def alert_levels(self, day: date) -> dict[str, str]:
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT merchant_id, level FROM live_alerts WHERE day = ?", [day.isoformat()]
            ).fetchall()
        return dict(rows)
