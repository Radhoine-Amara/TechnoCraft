from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import APIKeyHeader

from satim.api.accounts import Accounts, User
from satim.api.schemas import (
    LiveAnomalies,
    LiveBatch,
    LiveClosed,
    LiveIngestResult,
    LiveStatus,
    LiveTransaction,
    Page,
)
from satim.api.security import get_accounts, require_supervisor
from satim.live.service import LiveService, NothingToClose

router = APIRouter(prefix="/live", tags=["live"])
api_key = APIKeyHeader(name="X-API-Key", auto_error=False, description="Key of the sending system.")


def get_live(request: Request) -> LiveService:
    return request.app.state.live


def require_sender(
    key: str | None = Depends(api_key), live: LiveService = Depends(get_live)
) -> None:
    expected = live.settings.live_api_key.encode("utf-8")
    if not key or not hmac.compare_digest(key.encode("utf-8"), expected):
        raise HTTPException(401, "A valid X-API-Key is required to send live payments.")


@router.post(
    "/transactions",
    response_model=LiveIngestResult,
    status_code=202,
    dependencies=[Depends(require_sender)],
    summary="Receive live payments (the sending system's key)",
    responses={401: {"description": "Missing or wrong X-API-Key."}},
)
def receive(body: LiveBatch, live: LiveService = Depends(get_live)) -> LiveIngestResult:
    limit = int(live.cfg["max_batch_rows"])
    if len(body.transactions) > limit:
        raise HTTPException(422, f"At most {limit} payments per request.")
    rows = [t.model_dump() for t in body.transactions]
    return LiveIngestResult.model_validate(live.receive(rows))


@router.get("/status", response_model=LiveStatus, summary="Latest live day and counts")
def status(live: LiveService = Depends(get_live)) -> LiveStatus:
    return LiveStatus.model_validate(live.store.status())


@router.get(
    "/transactions",
    response_model=Page[LiveTransaction],
    summary="Live payments, newest first",
)
def transactions(
    page: int = Query(1, ge=1, le=100_000),
    page_size: int = Query(50, ge=1, le=200),
    live: LiveService = Depends(get_live),
) -> Page[LiveTransaction]:
    items, total = live.store.page(page, page_size)
    return Page[LiveTransaction](items=items, total=total, page=page, page_size=page_size)


@router.post("/reset", status_code=204, summary="Delete every live payment (supervisor)")
def reset(
    user: User = Depends(require_supervisor),
    accounts: Accounts = Depends(get_accounts),
    live: LiveService = Depends(get_live),
) -> None:
    live.store.reset()
    accounts.record(user, "live_reset")


@router.get(
    "/anomalies",
    response_model=LiveAnomalies,
    summary="Flags of live days that have ended, newest first",
)
def anomalies(live: LiveService = Depends(get_live)) -> LiveAnomalies:
    return LiveAnomalies.model_validate(live.results())


@router.post(
    "/days/close",
    response_model=LiveClosed,
    summary="End the latest live day now, so it is judged (supervisor)",
    responses={409: {"description": "No open live day."}},
)
def close_day(
    user: User = Depends(require_supervisor),
    accounts: Accounts = Depends(get_accounts),
    live: LiveService = Depends(get_live),
) -> LiveClosed:
    try:
        day = live.close_day()
    except NothingToClose:
        raise HTTPException(409, "There is no open live day to close.") from None
    accounts.record(user, "live_day_closed", day.isoformat())
    return LiveClosed(closed_through=day)
