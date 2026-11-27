from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends

from satim.api.deps import get_app_settings, get_db
from satim.api.repositories import meta as repo
from satim.api.schemas import FilterOptions, Health, Option
from satim.config import Settings, load_config

router = APIRouter(tags=["meta"])


@router.get("/health", response_model=Health, summary="Liveness, database and assistant status")
def health(settings: Settings = Depends(get_app_settings)) -> Health:
    if not settings.db_path.is_file():
        return Health(status="degraded", db="missing", db_run_id=None, llm="disabled")
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        run_id = repo.latest_run_id(con)
    finally:
        con.close()
    return Health(status="ok", db="ok", db_run_id=run_id, llm="disabled")


@router.get("/meta/filters", response_model=FilterOptions, summary="Options for every filter")
def filters(
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> FilterOptions:
    channel_labels: dict[str, str] = load_config("cleaning", settings).get("channel_labels", {})
    date_min, date_max = repo.date_range(con)
    return FilterOptions(
        merchants=repo.merchants(con),
        categories=[Option(value=c, label=c) for c in repo.distinct_values(con, "category")],
        channels=[
            Option(value=c, label=channel_labels.get(c, c.capitalize()))
            for c in repo.distinct_values(con, "channel")
        ],
        statuses=[
            Option(value=s, label=s.capitalize()) for s in repo.distinct_values(con, "status")
        ],
        date_min=date_min,
        date_max=date_max,
        test_start=repo.test_start(con),
    )
