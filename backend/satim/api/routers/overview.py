from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends

from satim.api.deps import get_db
from satim.api.filters import FilterParams, filter_params
from satim.api.repositories import overview as repo
from satim.api.schemas import Kpis

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("/kpis", response_model=Kpis, summary="Network KPIs vs the previous equal period")
def kpis(
    f: FilterParams = Depends(filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Kpis:
    return Kpis.model_validate(repo.kpis(con, f))
