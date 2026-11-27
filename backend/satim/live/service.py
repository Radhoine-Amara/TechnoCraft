"""Receiving live payments: one batch at a time, so the day order check cannot race."""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

import duckdb
import pandas as pd

from satim.api.calendar import Explainer
from satim.config import Settings, load_config
from satim.live import alerts
from satim.live.detect import TX_COLUMNS, judged, score_live
from satim.live.ingest import DUPLICATE, clean_batch
from satim.live.store import LiveStore
from satim.pipeline.features import load_holidays


class NothingToClose(Exception):
    """No live day received yet, or the latest one is already closed."""


class LiveService:
    def __init__(self, settings: Settings, notifier=None) -> None:
        self.settings = settings
        self.notifier = notifier  # sends messages for final alerts (optional)
        self.cfg = load_config("live", settings)
        self.rules = load_config("cleaning", settings)
        self.history_end = date.fromisoformat(str(self.cfg["history_end"]))
        self.store = LiveStore(settings.live_db_path)
        self.detection = load_config("detection", settings)
        self.actions = load_config("triage", settings)["actions"]
        self.holidays = load_holidays(settings.config_dir / "holidays_dz_2026.csv")
        self._lock = threading.Lock()
        self._history: tuple[float, pd.DataFrame] | None = None
        self._results: tuple[tuple, dict] | None = None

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
            self._refresh()
            rejected = sorted(
                rejected + [{"row": r, "reason": DUPLICATE} for r in repeated],
                key=lambda r: r["row"],
            )
            return {
                "accepted": len(clean) - len(repeated),
                "rejected": rejected,
                "current_day": self.store.latest_day(),
            }

    def close_day(self) -> date:
        with self._lock:
            latest = self.store.latest_day()
            if latest is None or self.store.closed_through() == latest:
                raise NothingToClose
            self.store.close(latest)
            self._refresh()
            return latest

    def _history_tx(self) -> pd.DataFrame:
        """Official cleaned payments up to ``history_end``, re-read when the database changes."""
        mtime = self.settings.db_path.stat().st_mtime
        if self._history is None or self._history[0] != mtime:
            con = duckdb.connect(str(self.settings.db_path), read_only=True)
            try:
                frame = con.execute(
                    f"SELECT {', '.join(TX_COLUMNS)} FROM transactions "
                    "WHERE CAST(day AS DATE) <= ?",
                    [self.history_end],
                ).df()
            finally:
                con.close()
            self._history = (mtime, frame)
        return self._history[1]

    def _compute(self) -> dict:
        """Scored live days and judged flags, cached until new data arrives (call under lock)."""
        key = (self.store.version(), self.settings.db_path.stat().st_mtime)
        if self._results is None or self._results[0] != key:
            closed = self.store.closed_through()
            scored = score_live(
                self._history_tx(),
                self.store.frame(),
                self.rules,
                self.detection,
                self.holidays,
                self.history_end + timedelta(days=1),
            )
            items = judged(scored, closed, self.rules, self.detection, self.actions)
            self._results = (key, {"closed_through": closed, "items": items, "scored": scored})
        return self._results[1]

    def _open_day(self, closed: date | None) -> date | None:
        latest = self.store.latest_day()
        return latest if latest is not None and latest != closed else None

    def _refresh(self) -> None:
        """Bring the stored alerts up to date with the data (call under lock)."""
        r = self._compute()
        wanted = alerts.desired(
            r["scored"],
            r["items"],
            self._open_day(r["closed_through"]),
            self.rules,
            self.detection,
            self.actions,
            self._explainer(),
        )
        before = self.store.last_seq()
        self.store.sync_alerts(wanted, r["closed_through"])
        if self.notifier is not None:
            changed, _ = self.store.alerts(before, "all", 100_000)
            self.notifier.notify(changed)

    def _explainer(self) -> Explainer:
        return Explainer.load(self.settings.actions_db_path, load_config("calendar", self.settings))

    def results(self) -> dict:
        """Judged live days: ``{closed_through, items}``."""
        with self._lock:
            r = self._compute()
            explainer = self._explainer()
            items = [explainer.apply(a) for a in r["items"]]
            return {"closed_through": r["closed_through"], "items": items}

    def merchants(self) -> dict:
        """Each merchant on the latest live day: observed against expected, and its alert state."""
        with self._lock:
            r = self._compute()
            day = self.store.latest_day()
            if day is None or r["scored"].empty:
                return {"day": None, "items": []}
            rows = r["scored"][r["scored"]["day"] == pd.Timestamp(day)]
            states = {
                "confirmed": "confirmed",
                "day_result": "confirmed",
                "early_warning": "warning",
            }
            levels = self.store.alert_levels(day)
            items = [
                {
                    "merchant_id": m.merchant_id,
                    "category": m.category,
                    "payments_today": int(m.n_tx),
                    "expected_today": float(m.lambda_expected),
                    "declined_rate": float(m.decline_rate),
                    "state": states.get(levels.get(m.merchant_id, ""), "normal"),
                }
                for m in rows.sort_values("merchant_id").itertuples()
            ]
            return {"day": day, "items": items}
