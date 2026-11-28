from __future__ import annotations

from datetime import UTC, datetime

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Path, Request

from satim.api.accounts import Accounts, User
from satim.api.deps import get_db
from satim.api.notifications import Notifier
from satim.api.report_schedules import ReportScheduler
from satim.api.routers.notifications import get_notifier
from satim.api.routers.reports import _scope
from satim.api.schemas import NotificationPage, ReportSchedule, ReportScheduleIn, ReportSchedules
from satim.api.security import current_user, get_accounts

router = APIRouter(prefix="/report-schedules", tags=["reports"])
ScheduleId = Path(ge=1, le=10**9)


def get_scheduler(request: Request) -> ReportScheduler:
    return request.app.state.report_scheduler


def _category_of(con: duckdb.DuckDBPyConnection, scope: str, value: str | None) -> str | None:
    if scope == "category":
        return value
    if scope == "merchant":
        row = con.execute(
            "SELECT category FROM merchants WHERE merchant_id = ?", [value]
        ).fetchone()
        return row[0] if row else None
    return None


def _allowed(user: User, category: str | None) -> bool:
    return user.role == "supervisor" or (category is not None and category == user.category)


def _shown(s: dict, notifier: Notifier) -> ReportSchedule:
    contact = notifier.contact(s["contact_id"])
    return ReportSchedule(
        schedule_id=s["id"],
        scope=s["scope"],
        value=s["value"],
        detail=s["detail"],
        every_days=s["every_days"],
        contact_id=s["contact_id"],
        contact_name=contact["name"] if contact else "(deleted contact)",
        created_by=s["created_by"],
        next_run_at=s["next_run_at"],
        last_sent_at=s["last_sent_at"],
    )


def _own(scheduler: ReportScheduler, con, user: User, schedule_id: int) -> dict:
    s = scheduler.store.get(schedule_id)
    if s is None:
        raise HTTPException(404, "Schedule not found.")
    if not _allowed(user, _category_of(con, s["scope"], s["value"])):
        raise HTTPException(403, "You can only manage reports of your own category.")
    return s


@router.get("", response_model=ReportSchedules, summary="Scheduled reports (signed in)")
def list_schedules(
    user: User = Depends(current_user),
    scheduler: ReportScheduler = Depends(get_scheduler),
    notifier: Notifier = Depends(get_notifier),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> ReportSchedules:
    items = [
        _shown(s, notifier)
        for s in scheduler.store.all()
        if _allowed(user, _category_of(con, s["scope"], s["value"]))
    ]
    return ReportSchedules(items=items)


@router.post("", response_model=ReportSchedule, status_code=201, summary="Schedule a report")
def add_schedule(
    body: ReportScheduleIn,
    user: User = Depends(current_user),
    scheduler: ReportScheduler = Depends(get_scheduler),
    notifier: Notifier = Depends(get_notifier),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> ReportSchedule:
    s = body.model_dump()
    _scope(con, s["scope"], s["value"], None, None)  # 422 / 404 for a bad scope
    contact = notifier.contact(s["contact_id"])
    if contact is None:
        raise HTTPException(404, "Contact not found.")
    if not contact["email"]:
        raise HTTPException(422, "Reports are sent by email: choose a contact with an email.")
    category = _category_of(con, s["scope"], s["value"])
    if not _allowed(user, category) or not (
        user.role == "supervisor" or contact["category"] == user.category
    ):
        raise HTTPException(403, "You can only schedule reports of your own category.")
    saved = scheduler.store.add(s, user.username, datetime.now(UTC))
    accounts.record(user, "report_scheduled", f"schedule {saved['id']}")
    return _shown(saved, notifier)


@router.delete("/{schedule_id}", status_code=204, summary="Stop a scheduled report")
def delete_schedule(
    schedule_id: int = ScheduleId,
    user: User = Depends(current_user),
    scheduler: ReportScheduler = Depends(get_scheduler),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> None:
    _own(scheduler, con, user, schedule_id)
    scheduler.store.delete(schedule_id)
    accounts.record(user, "report_schedule_deleted", f"schedule {schedule_id}")


@router.post(
    "/{schedule_id}/send",
    response_model=NotificationPage,
    status_code=201,
    summary="Send this report now (its next date does not move)",
)
def send_now(
    schedule_id: int = ScheduleId,
    user: User = Depends(current_user),
    scheduler: ReportScheduler = Depends(get_scheduler),
    notifier: Notifier = Depends(get_notifier),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> NotificationPage:
    s = _own(scheduler, con, user, schedule_id)
    ids = scheduler.send(s)
    scheduler.store.mark_sent(schedule_id, datetime.now(UTC), None)
    items, total = notifier.messages(None, ids, 1, 10)
    return NotificationPage(
        mode=notifier.cfg["mode"], items=items, total=total, page=1, page_size=10
    )
