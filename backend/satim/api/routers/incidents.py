from __future__ import annotations

from datetime import date

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from satim.api.accounts import User
from satim.api.actions import ActionStore
from satim.api.calendar import Explainer
from satim.api.deps import get_app_settings, get_db
from satim.api.filters import FilterParams, as_of_param, filter_params
from satim.api.repositories import incidents as repo
from satim.api.schemas import (
    ActionCreated,
    ActionIn,
    Criticality,
    GroupBy,
    Incident,
    IncidentDetail,
    IncidentStatus,
    Page,
)
from satim.api.security import current_user
from satim.config import Settings, load_config
from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

router = APIRouter(prefix="/incidents", tags=["incidents"])

IncidentId = Path(..., max_length=80, pattern=r"^INC-[0-9]{8}-[a-z]+-[a-z0-9-]+$")


def get_actions(request: Request) -> ActionStore:
    return request.app.state.actions


def ranked_queue(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    store: ActionStore,
    as_of: date | None = None,
) -> list[dict]:
    """The queue ranked as of a day (default: all data). Operator actions are shown as they
    stand now: they carry a real timestamp, not a data day."""
    triage = load_config("triage", settings)
    acked = store.acked()
    labels = load_config("cleaning", settings).get("channel_labels", {})
    explainer = Explainer.load(settings.actions_db_path, load_config("calendar", settings))
    out = repo.queue(con, triage["incidents"], triage["actions"], as_of, labels, explainer)
    for inc in out:
        inc["acked"] = inc["incident_id"] in acked
    return out


def _find(queue: list[dict], incident_id: str) -> dict:
    for inc in queue:
        if inc["incident_id"] == incident_id:
            return inc
    raise HTTPException(404, f"Incident {incident_id} not found.")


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
    store: ActionStore = Depends(get_actions),
) -> Page[Incident]:
    queue = ranked_queue(con, settings, store, f.as_of)
    items = repo.select(queue, f, status, criticality, group_by)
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
    as_of: date | None = Depends(as_of_param),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    store: ActionStore = Depends(get_actions),
) -> IncidentDetail:
    inc = _find(ranked_queue(con, settings, store, as_of), incident_id)
    return IncidentDetail.model_validate(
        {**inc, "timeline": repo.timeline(inc), "actions": store.for_incident(incident_id)}
    )


@router.post(
    "/{incident_id}/actions",
    response_model=ActionCreated,
    status_code=201,
    summary="Acknowledge an incident or add a note (supervisor, or the manager of its category)",
    description="Stored in SQLite, never in DuckDB. A manager may act only when every merchant "
    "of the incident is in their category. Recovery is not an action: it is detected from data.",
)
def add_action(
    body: ActionIn,
    incident_id: str = IncidentId,
    user: User = Depends(current_user),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    store: ActionStore = Depends(get_actions),
) -> ActionCreated:
    if body.action == "note" and not body.note:
        raise HTTPException(422, "A note needs text.")
    # card data must never be persisted; served text must respect the vocabulary policy.
    # The refused text is not echoed back or logged.
    if body.note and (contains_pan(body.note) or find_forbidden(body.note)):
        raise HTTPException(422, "The note contains a card number or wording that is not allowed.")
    inc = _find(ranked_queue(con, settings, store), incident_id)
    if user.role != "supervisor" and {m["category"] for m in inc["members"]} != {user.category}:
        raise HTTPException(403, "You can only act on incidents of your own category.")
    return ActionCreated.model_validate(
        store.add(incident_id, body.action, body.note, user.username)
    )
