from __future__ import annotations

from datetime import date
from typing import Literal

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from satim.api.calendar import Explainer
from satim.api.deps import get_db, get_explainer
from satim.api.filters import FilterParams, as_of_param, filter_params
from satim.api.repositories import records as repo
from satim.api.schemas import AnomalyDetail, AnomalySummary, Criticality, Page, Transaction

transactions_router = APIRouter(prefix="/transactions", tags=["records"])
anomalies_router = APIRouter(prefix="/anomalies", tags=["records"])

Order = Literal["asc", "desc"]
PageNo = Query(1, ge=1, le=100_000)
PageSize = Query(50, ge=1, le=200, description="At most 200.")


@transactions_router.get(
    "",
    response_model=Page[Transaction],
    summary="Cleaned transaction records (card token only, never card numbers)",
)
def list_transactions(
    hour: int | None = Query(None, ge=0, le=23, description="Hour of day, 0-23."),
    sort: Literal["ts", "amount", "merchant_id"] = Query("ts"),
    order: Order = Query("desc"),
    page: int = PageNo,
    page_size: int = PageSize,
    f: FilterParams = Depends(filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Page[Transaction]:
    return Page[Transaction].model_validate(
        repo.transactions(con, f, hour, sort, order, page, page_size)
    )


@anomalies_router.get(
    "",
    response_model=Page[AnomalySummary],
    summary="Flagged merchant-days (highest score first by default)",
    description="`channel` and `status` filters do not apply: an anomaly is a merchant-day.",
)
def list_anomalies(
    criticality: Criticality | None = Query(None),
    signal: str | None = Query(None, max_length=40, description="e.g. `S3_decline`."),
    min_score: float | None = Query(None, ge=0, le=1),
    sort: Literal["anomaly_score", "day", "merchant_id"] = Query("anomaly_score"),
    order: Order = Query("desc"),
    page: int = PageNo,
    page_size: int = PageSize,
    f: FilterParams = Depends(filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    explainer: Explainer = Depends(get_explainer),
) -> Page[AnomalySummary]:
    return Page[AnomalySummary].model_validate(
        repo.anomalies(
            con, f, criticality, signal, min_score, sort, order, page, page_size, explainer
        )
    )


@anomalies_router.get(
    "/{anomaly_id}",
    response_model=AnomalyDetail,
    summary="Full explanation, evidence and drill-down for one flagged merchant-day",
)
def get_anomaly(
    anomaly_id: str = Path(..., max_length=60, pattern=r"^[A-Za-z0-9_-]+$"),
    as_of: date | None = Depends(as_of_param),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    explainer: Explainer = Depends(get_explainer),
) -> AnomalyDetail:
    row = repo.anomaly(con, anomaly_id, explainer)
    if row is None or (as_of is not None and row["day"] > as_of):
        raise HTTPException(404, f"Anomaly {anomaly_id} not found.")
    return AnomalyDetail.model_validate(row)
