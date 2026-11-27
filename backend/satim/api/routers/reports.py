from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, timedelta
from typing import Literal

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from satim.api.actions import ActionStore
from satim.api.calendar import Explainer
from satim.api.deps import get_app_settings, get_db, get_explainer
from satim.api.repositories import forecasts, incidents, merchants, meta
from satim.api.repositories import reports as repo
from satim.api.repositories import summary as page
from satim.api.routers.incidents import get_actions, ranked_queue
from satim.api.routers.merchants import MerchantId
from satim.api.schemas import MerchantBrief, SummaryReport
from satim.config import Settings, load_config

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get(
    "/merchant-brief/{merchant_id}",
    response_model=MerchantBrief,
    summary="30-day merchant report as structured data (for the PDF export)",
)
def merchant_brief(
    merchant_id: str = MerchantId,
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    store: ActionStore = Depends(get_actions),
    explainer: Explainer = Depends(get_explainer),
) -> MerchantBrief:
    forecasts.require_tables(con)
    merchant = merchants.profile_row(con, merchant_id)
    if merchant is None:
        raise HTTPException(404, f"Merchant {merchant_id} not found.")
    f = replace(repo.window(con), merchant_id=[merchant_id])
    mine = incidents.select(ranked_queue(con, settings, store), f, None, None, None)
    health_cfg = load_config("triage", settings)["health"]
    return MerchantBrief.model_validate(repo.build(con, merchant, mine, health_cfg, explainer))


MAX_REPORT_DAYS = 366


def _scope(
    con: duckdb.DuckDBPyConnection,
    scope: str,
    value: str | None,
    first: date | None,
    last: date | None,
) -> tuple[date, date]:
    """Check the scope and resolve the period (default: the last 30 data days)."""
    if scope == "network" and value:
        raise HTTPException(422, "A network report takes no value.")
    if scope != "network" and not value:
        raise HTTPException(422, f"A {scope} report needs a value.")
    if scope == "category":
        known = {c for (c,) in con.execute("SELECT DISTINCT category FROM merchants").fetchall()}
        if value not in known:
            raise HTTPException(422, "Unknown category.")
    if scope == "merchant" and merchants.profile_row(con, value) is None:
        raise HTTPException(404, f"Merchant {value} not found.")
    _, data_end = meta.date_range(con)
    end = last or data_end
    start = first or end - timedelta(days=repo.BRIEF_DAYS - 1)
    if end < start or (end - start).days + 1 > MAX_REPORT_DAYS:
        raise HTTPException(422, f"Ask for an ordered period of at most {MAX_REPORT_DAYS} days.")
    return start, end


Scope = Literal["network", "category", "merchant"]
_VALUE = Query(None, max_length=100, description="Category name or merchant id.")


@router.get(
    "/summary",
    response_model=SummaryReport,
    summary="Report for the network, a category or a merchant over a period",
)
def summary_report(
    scope: Scope = Query(...),
    value: str | None = _VALUE,
    first: date | None = Query(None, alias="from"),
    last: date | None = Query(None, alias="to"),
    detail: Literal["summary", "detailed"] = Query("summary"),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    store: ActionStore = Depends(get_actions),
    explainer: Explainer = Depends(get_explainer),
) -> SummaryReport:
    forecasts.require_tables(con)
    start, end = _scope(con, scope, value, first, last)
    f = page.filters(scope, value, start, end)
    chosen = incidents.select(ranked_queue(con, settings, store), f, None, None, None)
    health_cfg = load_config("triage", settings)["health"]
    body = page.build(
        con, scope, value, start, end, detail == "detailed", chosen, health_cfg, explainer
    )
    return SummaryReport.model_validate(body)


@router.get(
    "/summary.csv",
    summary="Flagged days of a report as a CSV file",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def summary_csv(
    scope: Scope = Query(...),
    value: str | None = _VALUE,
    first: date | None = Query(None, alias="from"),
    last: date | None = Query(None, alias="to"),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    explainer: Explainer = Depends(get_explainer),
) -> Response:
    start, end = _scope(con, scope, value, first, last)
    items = page.flagged(con, page.filters(scope, value, start, end), explainer)
    slug = re.sub(r"[^a-z0-9]+", "-", f"{scope} {value or ''}".lower()).strip("-")
    name = f"report-{slug}-{start}-{end}.csv"
    return Response(
        page.to_csv(items),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
