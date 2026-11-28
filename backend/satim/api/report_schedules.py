"""Scheduled reports: the report page's content, emailed every N days to an alert contact.

Each report covers the last N days of data (N = the schedule's interval). Messages go through the
notification outbox, so ``dry_run`` lists them and ``smtp`` sends them. A background thread checks
for due schedules; "send now" sends one at once without moving its next date.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from satim.api.actions import ActionStore
from satim.api.calendar import Explainer
from satim.api.notifications import Notifier
from satim.api.repositories import incidents, meta
from satim.api.repositories import summary as page
from satim.config import Settings, load_config

log = logging.getLogger("satim.reports")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS report_schedules (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    scope        TEXT NOT NULL,
    value        TEXT,
    detail       TEXT NOT NULL,
    every_days   INTEGER NOT NULL,
    contact_id   INTEGER NOT NULL,
    created_by   TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    next_run_at  TEXT NOT NULL,
    last_sent_at TEXT
);
"""
_COLS = (
    "id",
    "scope",
    "value",
    "detail",
    "every_days",
    "contact_id",
    "created_by",
    "next_run_at",
    "last_sent_at",
)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds")


class ScheduleStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.executescript(_SCHEMA)
        return con

    def all(self) -> list[dict]:
        with closing(self._connect()) as con:
            rows = con.execute(f"SELECT {', '.join(_COLS)} FROM report_schedules ORDER BY id")
            return [dict(zip(_COLS, r, strict=True)) for r in rows.fetchall()]

    def get(self, schedule_id: int) -> dict | None:
        return next((s for s in self.all() if s["id"] == schedule_id), None)

    def add(self, s: dict, username: str, now: datetime) -> dict:
        with closing(self._connect()) as con, con:
            cur = con.execute(
                "INSERT INTO report_schedules (scope, value, detail, every_days, contact_id, "
                "created_by, created_at, next_run_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    s["scope"],
                    s["value"],
                    s["detail"],
                    s["every_days"],
                    s["contact_id"],
                    username,
                    _iso(now),
                    _iso(now + timedelta(days=s["every_days"])),
                ],
            )
        return self.get(int(cur.lastrowid))

    def delete(self, schedule_id: int) -> None:
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM report_schedules WHERE id = ?", [schedule_id])

    def mark_sent(self, schedule_id: int, sent: datetime, next_run: datetime | None) -> None:
        with closing(self._connect()) as con, con:
            if next_run is None:
                con.execute(
                    "UPDATE report_schedules SET last_sent_at = ? WHERE id = ?",
                    [_iso(sent), schedule_id],
                )
            else:
                con.execute(
                    "UPDATE report_schedules SET last_sent_at = ?, next_run_at = ? WHERE id = ?",
                    [_iso(sent), _iso(next_run), schedule_id],
                )


def _text(report: dict) -> str:
    lines = []
    for section in report["sections"]:
        lines += ["", section["title"], *(f"- {item}" for item in section["items"])]
    return "\n".join(lines).strip()


class ReportScheduler:
    def __init__(self, settings: Settings, notifier: Notifier, store: ScheduleStore) -> None:
        self.settings = settings
        self.notifier = notifier
        self.store = store
        self._lock = threading.Lock()

    def send(self, schedule: dict) -> list[int]:
        """Build the report for the schedule's last N data days and email it to its contact."""
        contact = self.notifier.contact(schedule["contact_id"])
        if contact is None or not contact["email"]:
            return []
        con = duckdb.connect(str(self.settings.db_path), read_only=True)
        try:
            _, end = meta.date_range(con)
            start = end - timedelta(days=int(schedule["every_days"]) - 1)
            f = page.filters(schedule["scope"], schedule["value"], start, end)
            triage = load_config("triage", self.settings)
            labels = load_config("cleaning", self.settings).get("channel_labels", {})
            explainer = Explainer.load(
                self.settings.actions_db_path, load_config("calendar", self.settings)
            )
            queue = incidents.queue(
                con, triage["incidents"], triage["actions"], None, labels, explainer
            )
            acked = ActionStore(self.settings.actions_db_path).acked()
            for inc in queue:
                inc["acked"] = inc["incident_id"] in acked
            chosen = incidents.select(queue, f, None, None, None)
            report = page.build(
                con,
                schedule["scope"],
                schedule["value"],
                start,
                end,
                schedule["detail"] == "detailed",
                chosen,
                triage["health"],
                explainer,
            )
        finally:
            con.close()
        what = schedule["scope"] + (f" {schedule['value']}" if schedule["value"] else "")
        subject = f"SATIM report: {what}, {start} to {end}"
        return self.notifier._send({**contact, "channels": ["email"]}, None, subject, _text(report))

    def run_due(self, now: datetime | None = None) -> int:
        """Send every schedule whose date has come; move each one forward. Returns the count."""
        now = now or datetime.now(UTC)
        sent = 0
        with self._lock:
            for s in self.store.all():
                due = datetime.fromisoformat(s["next_run_at"])
                if due > now:
                    continue
                try:
                    self.send(s)
                except Exception:  # one broken schedule must not stop the others
                    log.exception("scheduled report %s failed", s["id"])
                    continue
                step = timedelta(days=int(s["every_days"]))
                while due <= now:  # skip missed runs instead of sending them all at once
                    due += step
                self.store.mark_sent(s["id"], now, due)
                sent += 1
        return sent

    def start(self, every_seconds: float) -> None:
        def loop() -> None:
            while not stop.wait(every_seconds):
                try:
                    self.run_due()
                except Exception:
                    log.exception("report scheduler check failed")

        stop = threading.Event()
        self._stop = stop
        threading.Thread(target=loop, name="report-scheduler", daemon=True).start()
