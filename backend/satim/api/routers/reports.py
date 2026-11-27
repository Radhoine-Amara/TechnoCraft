from __future__ import annotations

from dataclasses import replace

import duckdb
from fastapi import APIRouter, Depends, HTTPException

from satim.api.actions import ActionStore
from satim.api.calendar import Explainer
from satim.api.deps import get_app_settings, get_db, get_explainer
from satim.api.repositories import forecasts, incidents, merchants
from satim.api.repositories import reports as repo
from satim.api.routers.incidents import get_actions, ranked_queue
from satim.api.routers.merchants import MerchantId
from satim.api.schemas import MerchantBrief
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
