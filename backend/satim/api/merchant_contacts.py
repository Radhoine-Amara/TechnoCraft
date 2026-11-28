"""Merchant business contacts (who to call), in the operator SQLite file.

Shown in full to signed-in users only, so an operator can act on "call the merchant". They are
never added to reports, downloads, assistant answers or logs. No cardholder data is stored.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS merchant_contacts (
    merchant_id  TEXT PRIMARY KEY,
    contact_name TEXT NOT NULL,
    email        TEXT,
    phone        TEXT,
    updated_by   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
"""
_COLS = ("contact_name", "email", "phone", "updated_by", "updated_at")


class MerchantContacts:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.executescript(_SCHEMA)
        return con

    def get(self, merchant_id: str) -> dict | None:
        with closing(self._connect()) as con:
            row = con.execute(
                f"SELECT {', '.join(_COLS)} FROM merchant_contacts WHERE merchant_id = ?",
                [merchant_id],
            ).fetchone()
        return dict(zip(_COLS, row, strict=True)) if row else None

    def save(self, merchant_id: str, contact: dict, username: str) -> dict:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with closing(self._connect()) as con, con:
            con.execute(
                "INSERT INTO merchant_contacts (merchant_id, contact_name, email, phone, "
                "updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (merchant_id) DO UPDATE SET contact_name = excluded.contact_name, "
                "email = excluded.email, phone = excluded.phone, "
                "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                [
                    merchant_id,
                    contact["contact_name"],
                    contact["email"],
                    contact["phone"],
                    username,
                    now,
                ],
            )
        return self.get(merchant_id)

    def delete(self, merchant_id: str) -> None:
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM merchant_contacts WHERE merchant_id = ?", [merchant_id])
