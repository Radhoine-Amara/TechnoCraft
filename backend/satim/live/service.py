"""Receiving live payments: one batch at a time, so the day order check cannot race."""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from datetime import date

import duckdb

from satim.config import Settings, load_config
from satim.live.ingest import DUPLICATE, clean_batch
from satim.live.store import LiveStore


class LiveService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.cfg = load_config("live", settings)
        self.rules = load_config("cleaning", settings)
        self.history_end = date.fromisoformat(str(self.cfg["history_end"]))
        self.store = LiveStore(settings.live_db_path)
        self._lock = threading.Lock()

    def _categories(self) -> dict[str, str]:
        if not self.settings.db_path.is_file():
            return {}
        con = duckdb.connect(str(self.settings.db_path), read_only=True)
        try:
            return dict(con.execute("SELECT merchant_id, category FROM merchants").fetchall())
        finally:
            con.close()

    def receive(self, rows: Sequence[Mapping[str, str]]) -> dict:
        with self._lock:
            clean, rejected = clean_batch(
                rows,
                self.rules,
                self.history_end,
                self.store.latest_day(),
                self.settings.pan_secret,
                self._categories(),
            )
            repeated = self.store.add(clean)
            rejected = sorted(
                rejected + [{"row": r, "reason": DUPLICATE} for r in repeated],
                key=lambda r: r["row"],
            )
            return {
                "accepted": len(clean) - len(repeated),
                "rejected": rejected,
                "current_day": self.store.latest_day(),
            }
