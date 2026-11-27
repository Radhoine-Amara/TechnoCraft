"""Alert contacts and the message outbox (operator SQLite file).

Messages are written for final live alerts (``confirmed`` or ``day_result``) at or above each
contact's chosen criticality. In ``dry_run`` mode (default) they are only listed; in ``smtp`` mode
email goes through the configured server. SMS is always simulated: a real provider would send data
outside the platform. Contact details are never logged and are shown masked.
"""

from __future__ import annotations

import json
import logging
import smtplib
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import closing
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path

from satim.wording import assert_clean

log = logging.getLogger("satim.notifications")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_contacts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    email           TEXT,
    phone           TEXT,
    category        TEXT,
    channels        TEXT NOT NULL,
    min_criticality TEXT NOT NULL,
    created_by      TEXT NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notification_outbox (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL,
    contact_id  INTEGER NOT NULL,
    to_name     TEXT NOT NULL,
    category    TEXT,
    channel     TEXT NOT NULL,
    to_masked   TEXT NOT NULL,
    alert_id    INTEGER,
    level       TEXT,
    merchant_id TEXT,
    day         TEXT,
    subject     TEXT NOT NULL,
    body        TEXT NOT NULL,
    status      TEXT NOT NULL,
    UNIQUE (contact_id, channel, alert_id, level)
);
"""
RANK = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
FINAL_LEVELS = ("confirmed", "day_result")


def mask_email(email: str | None) -> str | None:
    if not email:
        return None
    user, _, domain = email.partition("@")
    return f"{user[:1]}***@{domain}"


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = [c for c in phone if c.isdigit()]
    return "*" * max(len(digits) - 2, 0) + "".join(digits[-2:])


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Notifier:
    def __init__(self, path: Path, cfg: dict) -> None:
        self.path = path
        self.cfg = cfg

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.executescript(_SCHEMA)
        return con

    # ---------------------------------------------------------------- contacts
    _COLS = ("id", "name", "email", "phone", "category", "channels", "min_criticality")

    def _contact(self, row: tuple) -> dict:
        c = dict(zip(self._COLS, row, strict=True))
        c["channels"] = json.loads(c["channels"])
        return c

    def contacts(self) -> list[dict]:
        with closing(self._connect()) as con:
            rows = con.execute(f"SELECT {', '.join(self._COLS)} FROM alert_contacts ORDER BY id")
            return [self._contact(r) for r in rows.fetchall()]

    def contact(self, contact_id: int) -> dict | None:
        return next((c for c in self.contacts() if c["id"] == contact_id), None)

    def add_contact(self, c: Mapping, username: str) -> dict:
        with closing(self._connect()) as con, con:
            cur = con.execute(
                "INSERT INTO alert_contacts (name, email, phone, category, channels, "
                "min_criticality, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    c["name"],
                    c["email"],
                    c["phone"],
                    c["category"],
                    json.dumps(c["channels"]),
                    c["min_criticality"],
                    username,
                    _now(),
                ],
            )
        return self.contact(int(cur.lastrowid))

    def delete_contact(self, contact_id: int) -> None:
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM alert_contacts WHERE id = ?", [contact_id])

    # ---------------------------------------------------------------- messages
    def _deliver(self, channel: str, contact: Mapping, subject: str, body: str) -> str:
        if channel == "sms" or self.cfg["mode"] != "smtp":
            return "simulated"
        smtp = self.cfg["smtp"]
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = smtp["sender"], contact["email"], subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(
                smtp["host"], int(smtp["port"]), timeout=float(smtp["timeout_seconds"])
            ) as server:
                if smtp.get("starttls"):
                    server.starttls()
                if smtp.get("user"):
                    server.login(smtp["user"], smtp.get("password", ""))
                server.send_message(msg)
        except (OSError, smtplib.SMTPException) as exc:  # never log the address
            log.warning("email delivery failed: %s", type(exc).__name__)
            return "failed"
        return "sent"

    def _send(self, contact: Mapping, alert: Mapping | None, subject: str, body: str) -> list[int]:
        subject, body = assert_clean(subject), assert_clean(body)
        ids = []
        with closing(self._connect()) as con, con:
            for channel in contact["channels"]:
                key = (
                    contact["id"],
                    channel,
                    alert and alert["alert_id"],
                    alert and alert["level"],
                )
                if (
                    alert is not None
                    and con.execute(
                        "SELECT 1 FROM notification_outbox WHERE contact_id = ? AND channel = ? "
                        "AND alert_id = ? AND level = ?",
                        list(key),
                    ).fetchone()
                ):
                    continue  # already told this contact about this alert at this level
                to = (
                    mask_email(contact["email"])
                    if channel == "email"
                    else mask_phone(contact["phone"])
                )
                status = self._deliver(channel, contact, subject, body)
                cur = con.execute(
                    "INSERT INTO notification_outbox (created_at, contact_id, to_name, category, "
                    "channel, to_masked, alert_id, level, merchant_id, day, subject, body, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        _now(),
                        contact["id"],
                        contact["name"],
                        contact["category"],
                        channel,
                        to,
                        alert and alert["alert_id"],
                        alert and alert["level"],
                        alert and alert["merchant_id"],
                        alert and str(alert["day"]),
                        subject,
                        body,
                        status,
                    ],
                )
                ids.append(int(cur.lastrowid))
        return ids

    def notify(self, alerts: Iterable[Mapping]) -> int:
        """Messages for final alerts, to every contact whose category and level they match."""
        contacts, sent = self.contacts(), 0
        for a in alerts:
            if a["level"] not in FINAL_LEVELS:
                continue
            for c in contacts:
                if c["category"] not in (None, a["category"]):
                    continue
                if RANK[a["criticality"]] > RANK[c["min_criticality"]]:
                    continue
                subject = f"[{a['criticality']}] {a['merchant_id']} {a['day']}: {a['signal_label']}"
                action = a["recommended_action"]
                body = f"{a['message']}\n\n{a['explanation']}\n\nFirst action: {action}"
                sent += len(self._send(c, a, subject, body))
        return sent

    def test(self, contact: Mapping) -> list[int]:
        return self._send(
            contact,
            None,
            "SATIM test message",
            "This is a test of the alert contact. No action is needed.",
        )

    def messages(
        self, categories: set | None, ids: list[int] | None, page: int, size: int
    ) -> tuple[list[dict], int]:
        """Newest first. ``categories`` limits a manager to their contacts' category."""
        cols = (
            "id",
            "created_at",
            "channel",
            "to_name",
            "to_masked",
            "category",
            "alert_id",
            "merchant_id",
            "day",
            "subject",
            "body",
            "status",
        )
        where, params = "1 = 1", []
        if categories is not None:
            where += f" AND category IN ({', '.join('?' for _ in categories)})"
            params += sorted(categories)
        if ids is not None:
            where += f" AND id IN ({', '.join('?' for _ in ids) or 'NULL'})"
            params += ids
        with closing(self._connect()) as con:
            (total,) = con.execute(
                f"SELECT count(*) FROM notification_outbox WHERE {where}", params
            ).fetchone()
            rows = con.execute(
                f"SELECT {', '.join(cols)} FROM notification_outbox WHERE {where} "
                "ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, size, (page - 1) * size],
            ).fetchall()
        return [dict(zip(cols, r, strict=True)) for r in rows], total
