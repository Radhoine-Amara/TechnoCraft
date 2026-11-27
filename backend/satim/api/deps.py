"""Request-scoped dependencies.

Every request opens its own ``read_only=True`` DuckDB connection on the *current* file and closes it
afterwards. The pipeline replaces the file with an atomic rename, so a request either sees the old
database or the new one, never a half-written one, and the API can never modify analytics.
"""

from __future__ import annotations

from collections.abc import Iterator

import duckdb
from fastapi import Depends, Request

from satim.api.calendar import Explainer
from satim.config import Settings, load_config


class DbMissing(RuntimeError):
    """The analytical database has not been built yet (run ``make pipeline``)."""


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(settings: Settings = Depends(get_app_settings)) -> Iterator[duckdb.DuckDBPyConnection]:
    if not settings.db_path.is_file():
        raise DbMissing
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        yield con
    finally:
        con.close()


def get_explainer(settings: Settings = Depends(get_app_settings)) -> Explainer:
    """Calendar entries as they stand now (read per request, so a new entry applies at once)."""
    return Explainer.load(settings.actions_db_path, load_config("calendar", settings))
