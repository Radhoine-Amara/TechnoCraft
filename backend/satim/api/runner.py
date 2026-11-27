"""Run the pipeline from the API, one run at a time, in a background thread.

The pipeline writes a new DuckDB file and swaps it in atomically, so the API keeps serving the
previous run until the swap.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from satim.config import Settings

log = logging.getLogger("satim.api.runner")


def _default_target(settings: Settings) -> object:
    from satim.pipeline.run import run_pipeline  # heavy import, only when a run starts

    return run_pipeline(settings)


class RunInProgress(RuntimeError):
    pass


class PipelineRunner:
    def __init__(self, settings: Settings, target: Callable[[Settings], object] | None = None):
        self.settings = settings
        self.target = target or _default_target
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.state: dict = {"state": "idle", "started_at": None, "finished_at": None}

    def start(self) -> dict:
        if not self._lock.acquire(blocking=False):
            raise RunInProgress
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self.state = {"state": "running", "started_at": now, "finished_at": None}
        self._thread = threading.Thread(target=self._run, name="pipeline-run", daemon=True)
        self._thread.start()
        return dict(self.state)

    def _run(self) -> None:
        outcome = "succeeded"
        try:
            self.target(self.settings)
        except Exception:  # reported as "failed"; details stay in the server log only
            log.exception("pipeline run failed")
            outcome = "failed"
        finally:
            self.state = {
                **self.state,
                "state": outcome,
                "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            self._lock.release()

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)
