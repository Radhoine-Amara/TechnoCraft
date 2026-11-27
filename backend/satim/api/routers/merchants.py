from __future__ import annotations

from dataclasses import replace
from typing import Literal

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from satim.api.deps import get_app_settings, get_db
from satim.api.filters import FilterParams, scoped_filter_params
from satim.api.filters import filter_params as full_filter_params
from satim.api.repositories import merchants as repo
from satim.api.repositories import overview
from satim.api.routers.overview import series
from satim.api.schemas import (
    Granularity,
    Hourly,
    MerchantProfile,
    MerchantSummary,
    Metric,
    Page,
    Timeseries,
)
from satim.config import Settings, load_config

router = APIRouter(prefix="/merchants", tags=["merchants"])

MerchantId = Path(..., max_length=40, description="Merchant id, e.g. `MER-1000`.")
SortKey = Literal["health", "tx_count", "delta_tx", "decline_rate", "anomalies", "merchant_id"]


def _health_cfg(settings: Settings) -> dict:
    return load_config("triage", settings)["health"]


def _for_merchant(con: duckdb.DuckDBPyConnection, f: FilterParams, merchant_id: str):
    if repo.profile_row(con, merchant_id) is None:
        raise HTTPException(404, f"Merchant {merchant_id} not found.")
    return replace(f, merchant_id=[merchant_id])


@router.get(
    "",
    response_model=Page[MerchantSummary],
    summary="Merchant health leaderboard (lowest score first by default)",
)
def list_merchants(
    search: str | None = Query(None, max_length=40, description="Substring of id or category."),
    sort: SortKey = Query("health"),
    order: Literal["asc", "desc"] = Query("asc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    f: FilterParams = Depends(full_filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Page[MerchantSummary]:
    items = repo.summaries(con, f, _health_cfg(settings))
    return Page[MerchantSummary].model_validate(
        repo.sort_and_page(items, search, sort, order, page, page_size)
    )


@router.get("/{merchant_id}", response_model=MerchantProfile, summary="Merchant profile")
def merchant_profile(
    merchant_id: str = MerchantId,
    f: FilterParams = Depends(scoped_filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> MerchantProfile:
    mf = _for_merchant(con, f, merchant_id)
    row = repo.profile_row(con, merchant_id)
    summary = repo.summaries(con, replace(mf, channel=None, status=None), _health_cfg(settings))
    health_keys = ("health_score", "health_band", "is_new", "benchmark")
    return MerchantProfile.model_validate(
        {
            **row,
            "health": {k: summary[0][k] for k in health_keys} if summary else None,
            "kpis": overview.kpis(con, mf),
            "channel_mix": repo.channel_mix(con, mf),
        }
    )


@router.get(
    "/{merchant_id}/timeseries",
    response_model=Timeseries,
    summary="Merchant trend with normal band (zero-activity days included)",
)
def merchant_timeseries(
    merchant_id: str = MerchantId,
    metric: Metric = Query("tx_count"),
    granularity: Granularity = Query("day"),
    f: FilterParams = Depends(scoped_filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Timeseries:
    return series(con, _for_merchant(con, f, merchant_id), metric, granularity)


@router.get("/{merchant_id}/hourly", response_model=Hourly, summary="Day x hour heatmap")
def merchant_hourly(
    merchant_id: str = MerchantId,
    f: FilterParams = Depends(scoped_filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Hourly:
    mf = _for_merchant(con, f, merchant_id)
    start, end = overview.resolve_window(con, mf)
    if (end - start).days + 1 > repo.MAX_HEATMAP_DAYS:
        raise HTTPException(
            422, f"The heatmap is limited to {repo.MAX_HEATMAP_DAYS} days; narrow the period."
        )
    return Hourly(
        merchant_id=merchant_id,
        window={"start": start, "end": end},
        cells=repo.hourly(con, mf, start, end),
    )
