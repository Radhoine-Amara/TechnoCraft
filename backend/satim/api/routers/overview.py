from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query

from satim.api.deps import get_app_settings, get_db
from satim.api.filters import FilterParams, filter_params
from satim.api.repositories import overview as repo
from satim.api.schemas import (
    Breakdown,
    BreakdownBy,
    Granularity,
    Kpis,
    Metric,
    Timeseries,
)
from satim.config import Settings, load_config

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("/kpis", response_model=Kpis, summary="Network KPIs vs the previous equal period")
def kpis(
    f: FilterParams = Depends(filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Kpis:
    return Kpis.model_validate(repo.kpis(con, f))


def series(
    con: duckdb.DuckDBPyConnection, f: FilterParams, metric: str, granularity: str
) -> Timeseries:
    """Shared by the network and the merchant trend endpoints."""
    if granularity == "hour":
        start, end = repo.resolve_window(con, f)
        if (end - start).days + 1 > repo.MAX_HOURLY_DAYS:
            raise HTTPException(
                422, f"Hourly series are limited to {repo.MAX_HOURLY_DAYS} days; narrow the period."
            )
    return Timeseries.model_validate(repo.timeseries(con, f, metric, granularity))


@router.get(
    "/timeseries",
    response_model=Timeseries,
    summary="Daily or hourly trend with normal band, anomaly and holiday markers",
)
def timeseries(
    metric: Metric = Query("tx_count"),
    granularity: Granularity = Query("day"),
    f: FilterParams = Depends(filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Timeseries:
    return series(con, f, metric, granularity)


@router.get("/breakdown", response_model=Breakdown, summary="Totals by channel, category, merchant")
def breakdown(
    by: BreakdownBy = Query("channel"),
    f: FilterParams = Depends(filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Breakdown:
    labels = load_config("cleaning", settings).get("channel_labels", {}) if by == "channel" else {}
    return Breakdown.model_validate(repo.breakdown(con, f, by, labels))
