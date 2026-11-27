from __future__ import annotations

import csv
import hmac
import io
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import APIKeyHeader

from satim.api.accounts import Accounts, User
from satim.api.schemas import (
    AlertAck,
    Alerts,
    LiveAnomalies,
    LiveBatch,
    LiveClosed,
    LiveIngestResult,
    LiveMerchants,
    LiveStatus,
    LiveTransaction,
    LiveUploadResult,
    Page,
)
from satim.api.security import get_accounts, require_supervisor
from satim.live.service import LiveService, NothingToClose
from satim.pipeline.ingest import TX_COLUMNS

router = APIRouter(prefix="/live", tags=["live"])
alerts_router = APIRouter(prefix="/alerts", tags=["live"])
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


@router.get("/merchants", response_model=LiveMerchants, summary="Merchants on the latest live day")
def merchants(live: LiveService = Depends(get_live)) -> LiveMerchants:
    return LiveMerchants.model_validate(live.merchants())


@alerts_router.get(
    "",
    response_model=Alerts,
    summary="Live alerts changed after `since_id` (poll with the returned `last_id`)",
)
def list_alerts(
    since_id: int = Query(
        0, ge=0, description="`last_id` of the previous call; 0 = from the start."
    ),
    status: Literal["open", "all"] = Query("all"),
    page_size: int = Query(50, ge=1, le=200),
    live: LiveService = Depends(get_live),
) -> Alerts:
    items, last = live.store.alerts(since_id, status, page_size)
    return Alerts(items=items, last_id=last)


@alerts_router.post(
    "/{alert_id}/ack",
    response_model=AlertAck,
    status_code=201,
    summary="Mark an alert as seen (no sign-in needed)",
)
def ack_alert(
    alert_id: int = Path(ge=1, le=10**12), live: LiveService = Depends(get_live)
) -> AlertAck:
    if not live.store.ack(alert_id):
        raise HTTPException(404, f"Alert {alert_id} not found.")
    return AlertAck(alert_id=alert_id, at=datetime.now(UTC))


def _csv_rows(data: bytes) -> list[dict[str, str]]:
    """Rows of an uploaded file with the official columns. Errors never quote the content."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "The file must be UTF-8 text (CSV).") from None
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in TX_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise HTTPException(422, f"The file lacks the official columns: {', '.join(missing)}.")
    rows = [{c: r[c] or "" for c in TX_COLUMNS} for r in reader]
    if not rows:
        raise HTTPException(422, "The file has no payment rows.")
    return rows


@router.post(
    "/upload",
    response_model=LiveUploadResult,
    status_code=202,
    summary="Upload a CSV of payments as live data (supervisor)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"text/csv": {"schema": {"type": "string"}}},
            "description": "The seven official columns; `row` counts data lines from 0.",
        }
    },
    responses={
        413: {"description": "File larger than `max_upload_bytes`."},
        422: {"description": "Not UTF-8, no rows, or missing official columns."},
    },
)
async def upload(
    request: Request,
    user: User = Depends(require_supervisor),
    accounts: Accounts = Depends(get_accounts),
    live: LiveService = Depends(get_live),
) -> LiveUploadResult:
    limit = int(live.cfg["max_upload_bytes"])
    if int(request.headers.get("content-length") or 0) > limit:
        raise HTTPException(413, f"The file is larger than {limit} bytes.")
    data = await request.body()
    if len(data) > limit:
        raise HTTPException(413, f"The file is larger than {limit} bytes.")
    rows = _csv_rows(data)
    before = live.store.last_seq()
    result = await run_in_threadpool(live.receive, rows)
    new_alerts = len(live.store.alerts(before, "all", 100_000)[0])
    accounts.record(user, "live_upload", f"{len(rows)} rows, {result['accepted']} accepted")
    return LiveUploadResult.model_validate(result | {"new_alerts": new_alerts})
