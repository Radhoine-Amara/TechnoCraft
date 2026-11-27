from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from satim.api.deps import get_app_settings, get_db
from satim.api.filters import FilterParams, filter_params
from satim.api.repositories import incidents as repo
from satim.api.schemas import (
    Criticality,
    GroupBy,
    Incident,
    IncidentDetail,
    IncidentStatus,
    Page,
)
from satim.config import Settings, load_config

router = APIRouter(prefix="/incidents", tags=["incidents"])

IncidentId = Path(..., max_length=80, pattern=r"^INC-[0-9]{8}-[a-z]+-[a-z0-9-]+$")


def _queue(con: duckdb.DuckDBPyConnection, settings: Settings) -> list[dict]:
    triage = load_config("triage", settings)
    return repo.queue(con, triage["incidents"], triage["actions"])


@router.get(
    "",
    response_model=Page[Incident],
    summary="Ranked triage queue: what to handle first",
    description="Ranks are computed on the whole queue; filters select from it without "
    "re-ranking. `channel` and `status` (transaction) filters do not apply.",
)
def list_incidents(
    status: IncidentStatus | None = Query(None),
    criticality: Criticality | None = Query(None),
    group_by: GroupBy | None = Query(None),
    page: int = Query(1, ge=1, le=100_000),
    page_size: int = Query(50, ge=1, le=200),
    f: FilterParams = Depends(filter_params),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Page[Incident]:
    items = repo.select(_queue(con, settings), f, status, criticality, group_by)
    start = (page - 1) * page_size
    return Page[Incident].model_validate(
        {
            "items": items[start : start + page_size],
            "total": len(items),
            "page": page,
            "page_size": page_size,
        }
    )


@router.get("/{incident_id}", response_model=IncidentDetail, summary="Incident with members")
def get_incident(
    incident_id: str = IncidentId,
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> IncidentDetail:
    for inc in _queue(con, settings):
        if inc["incident_id"] == incident_id:
            return IncidentDetail.model_validate({**inc, "timeline": repo.timeline(inc)})
    raise HTTPException(404, f"Incident {incident_id} not found.")
