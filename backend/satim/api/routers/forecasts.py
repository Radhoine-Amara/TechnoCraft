from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query

from satim.api.deps import get_db
from satim.api.repositories import forecasts as repo
from satim.api.schemas import Backtest, Forecast

router = APIRouter(prefix="/forecasts", tags=["forecasts"])


@router.get(
    "",
    response_model=Forecast,
    summary="Seven-day outlook with a 90% interval (network total, or one merchant)",
)
def get_forecast(
    merchant_id: str | None = Query(None, max_length=40, description="Omit for the network."),
    history_days: int = Query(28, ge=1, le=90, description="Observed days to return with it."),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Forecast:
    repo.require_tables(con)
    out = repo.outlook(con, merchant_id, history_days)
    if out is None:
        raise HTTPException(404, f"No forecast for merchant {merchant_id}.")
    return Forecast.model_validate(out)


@router.get(
    "/backtest",
    response_model=Backtest,
    summary="Rolling-origin accuracy against the seasonal-naive baseline",
)
def get_backtest(con: duckdb.DuckDBPyConnection = Depends(get_db)) -> Backtest:
    repo.require_tables(con)
    return Backtest.model_validate(repo.backtest(con))
