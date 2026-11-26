"""Response models: the API contract. The frontend's TypeScript types are generated from the
OpenAPI document these produce (``make openapi`` -> ``frontend/openapi.json``)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Criticality = Literal["Critical", "High", "Medium", "Low"]
CRITICALITY_LEVELS: tuple[str, ...] = ("Critical", "High", "Medium", "Low")


class Health(BaseModel):
    status: Literal["ok", "degraded"] = Field(description="`degraded` if the database is missing.")
    db: Literal["ok", "missing"]
    db_run_id: str | None = Field(description="Pipeline run that produced the served database.")
    llm: Literal["up", "down", "disabled"]


class Option(BaseModel):
    value: str = Field(description="Value to send back as a query parameter.")
    label: str = Field(description="Plain-language label to display.")


class MerchantOption(BaseModel):
    merchant_id: str
    category: str | None


class FilterOptions(BaseModel):
    merchants: list[MerchantOption]
    categories: list[Option]
    channels: list[Option]
    statuses: list[Option]
    date_min: date
    date_max: date
    test_start: date | None = Field(description="First day of the unlabelled (test) period.")


class Window(BaseModel):
    start: date
    end: date


class Kpis(BaseModel):
    window: Window = Field(description="Period the KPIs cover. Default: last 7 data days.")
    reference: Window = Field(description="Equal-length period immediately before `window`.")
    reference_label: str
    tx_count: int = Field(description="Transactions, all statuses.")
    amount_sum: float = Field(description="Value of accepted, valid-amount transactions (DZD).")
    approval_rate: float = Field(description="Accepted / all transactions, 0-1.")
    reject_rate: float = Field(description="Declined / all transactions, 0-1.")
    cancel_rate: float = Field(description="(Cancelled + refunded) / all transactions, 0-1.")
    active_merchants: int = Field(description="Merchants with at least one transaction.")
    deltas: dict[str, float | None] = Field(
        description=(
            "Change vs `reference`: tx_count, amount_sum, active_merchants in % (relative); "
            "approval_rate, reject_rate, cancel_rate in percentage points. "
            "`null` when the reference value is 0."
        )
    )
    anomalies: dict[Criticality, int] = Field(
        description="Flagged merchant-days in `window` by criticality (merchant/category filters)."
    )
