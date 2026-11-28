"""Operator actions (acknowledge, note) in SQLite.

This is the API's only writable store. It never touches the pipeline's DuckDB file, so a pipeline
re-run (atomic swap) keeps every acknowledgement. Rows are keyed by ``incident_id``, which is
derived from the incident's start day and group, so it is stable across re-runs.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS incident_actions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL,
    action      TEXT NOT NULL CHECK (action IN ('ack', 'note')),
    note        TEXT,
    created_at  TEXT NOT NULL,
    created_by  TEXT
);
CREATE INDEX IF NOT EXISTS ix_actions_incident ON incident_actions (incident_id);
"""


class ActionStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.executescript(_SCHEMA)
        columns = {row[1] for row in con.execute("PRAGMA table_info(incident_actions)")}
        if "created_by" not in columns:  # files written before actions recorded their author
            con.execute("ALTER TABLE incident_actions ADD COLUMN created_by TEXT")
        return con

    def add(self, incident_id: str, action: str, note: str | None, username: str) -> dict:
        at = datetime.now(UTC).isoformat(timespec="seconds")
        with closing(self._connect()) as con, con:
            cur = con.execute(
                "INSERT INTO incident_actions (incident_id, action, note, created_at, created_by) "
                "VALUES (?, ?, ?, ?, ?)",
                [incident_id, action, note, at, username],
            )
            return {"id": cur.lastrowid, "at": at}

    def for_incident(self, incident_id: str) -> list[dict]:
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT id, action, note, created_at, created_by FROM incident_actions "
                "WHERE incident_id = ? ORDER BY id",
                [incident_id],
            ).fetchall()
        return [{"id": i, "action": a, "note": n, "at": t, "by": b} for i, a, n, t, b in rows]

    def acked(self) -> set[str]:
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT DISTINCT incident_id FROM incident_actions WHERE action = 'ack'"
            ).fetchall()
        return {r[0] for r in rows}
