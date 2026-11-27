"""Response models: the API contract. The frontend's TypeScript types are generated from the
OpenAPI document these produce (``make openapi`` -> ``frontend/openapi.json``)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, Field

T = TypeVar("T")

# Numbers are rounded at the API boundary: clients never need float noise such as
# 0.9367293964957819, and long digit runs would also trip the PAN-pattern scan (NFR-3).
Ratio = Annotated[float, AfterValidator(lambda v: round(v, 6))]  # rates and shares, 0-1
Num = Annotated[float, AfterValidator(lambda v: round(v, 6))]  # counts, expected values
Money = Annotated[float, AfterValidator(lambda v: round(v, 2))]  # DZD
Pct = Annotated[float, AfterValidator(lambda v: round(v, 2))]  # percent or percentage points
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
    amount_sum: Money = Field(description="Value of accepted, valid-amount transactions (DZD).")
    approval_rate: Ratio = Field(description="Accepted / all transactions, 0-1.")
    reject_rate: Ratio = Field(description="Declined / all transactions, 0-1.")
    cancel_rate: Ratio = Field(description="(Cancelled + refunded) / all transactions, 0-1.")
    active_merchants: int = Field(description="Merchants with at least one transaction.")
    deltas: dict[str, Pct | None] = Field(
        description=(
            "Change vs `reference`: tx_count, amount_sum, active_merchants in % (relative); "
            "approval_rate, reject_rate, cancel_rate in percentage points. "
            "`null` when the reference value is 0."
        )
    )
    anomalies: dict[Criticality, int] = Field(
        description="Flagged merchant-days in `window` by criticality (merchant/category filters)."
    )


Metric = Literal["tx_count", "amount_sum", "reject_rate", "cancel_rate"]
Granularity = Literal["day", "hour"]


class TimePoint(BaseModel):
    t: str = Field(description="`YYYY-MM-DD` (day) or `YYYY-MM-DDTHH:00` (hour).")
    value: Num | None = Field(description="Metric value; `null` for a rate with no transactions.")
    baseline: Num | None = Field(
        description="Expected value from the detector's normal reference (tx_count, by day, "
        "without channel/status filters); `null` otherwise."
    )
    lo: Num | None = Field(description="Lower edge of the normal band (95%).")
    hi: Num | None = Field(description="Upper edge of the normal band (95%).")
    anomaly_count: int | None = Field(description="Flagged merchant-days (day points only).")
    is_holiday: bool
    holiday_name: str | None
    is_weekend: bool = Field(description="Algerian weekend: Friday and Saturday.")


class Timeseries(BaseModel):
    metric: Metric
    granularity: Granularity
    window: Window
    points: list[TimePoint]


BreakdownBy = Literal["channel", "category", "merchant"]


class BreakdownRow(BaseModel):
    key: str
    label: str
    tx_count: int
    amount_sum: Money
    reject_rate: Ratio
    anomalies: int | None = Field(description="Flagged merchant-days; `null` for channels.")


class Breakdown(BaseModel):
    by: BreakdownBy
    window: Window
    rows: list[BreakdownRow]


HealthBand = Literal["critical", "watch", "healthy"]
Benchmark = Literal["own_history", "network"]


class MerchantHealth(BaseModel):
    health_score: float = Field(description="0-100, see config/triage.yaml `health`.")
    health_band: HealthBand
    is_new: bool = Field(description="Fewer own days than `health.new_merchant_days`.")
    benchmark: Benchmark = Field(
        description="`network`: scored against the network benchmark (limited own history)."
    )


class MerchantSummary(MerchantHealth):
    merchant_id: str
    category: str | None
    tx_count: int
    delta_tx_pct: Pct | None = Field(description="vs the previous equal period, in %.")
    decline_rate: Ratio
    anomalies: int = Field(description="Flagged days in the window.")
    last_anomaly_day: date | None = Field(description="Most recent flagged day up to window end.")


class Page(BaseModel, Generic[T]):  # noqa: UP046 (project targets Python 3.11)
    items: list[T]
    total: int
    page: int
    page_size: int


class MerchantProfile(BaseModel):
    merchant_id: str
    category: str | None
    first_seen: date
    last_seen: date
    is_new_in_test: bool
    health: MerchantHealth | None = Field(
        description="`null` when the merchant has no days in the window (not yet onboarded)."
    )
    kpis: Kpis
    channel_mix: dict[str, Ratio] = Field(description="Share of transactions per channel code.")


class HeatCell(BaseModel):
    day: date
    hour: int
    tx_count: int
    declined: int


class Hourly(BaseModel):
    merchant_id: str
    window: Window
    cells: list[HeatCell]


class Transaction(BaseModel):
    """One cleaned record. Card numbers are never stored or served; `card_ref` is a keyed token."""

    tx_id: int
    ts: datetime
    merchant_id: str
    card_ref: str | None = Field(description="Pseudonymous card token (HMAC), not reversible.")
    amount: Money | None = Field(description="DZD; `null` when the source amount was missing.")
    amount_valid: bool = Field(description="`false` for missing or non-positive amounts.")
    channel: str
    status: str
    category: str | None


def _round_evidence(ev: dict[str, Any]) -> dict[str, Any]:
    return {k: round(v, 6) if isinstance(v, float) else v for k, v in ev.items()}


class AnomalySummary(BaseModel):
    anomaly_id: str = Field(description="`<merchant_id>-<YYYY-MM-DD>`.")
    merchant_id: str
    day: date
    category: str | None
    signal_type: str = Field(description="Strongest signal, e.g. `S1_sustained_drop`.")
    signal_label: str
    criticality: Criticality
    anomaly_score: Ratio = Field(description="0-1, from the detector's surprise score.")
    baseline_source: str | None = Field(
        description="Reference used: `own` history or `network` benchmark (cold start)."
    )


class Drilldown(BaseModel):
    transactions_query: str = Field(description="GET path listing the underlying transactions.")


class ModelMetrics(BaseModel):
    model_name: str = Field(description="e.g. `B1_statistical` (submitted) or a rejected one.")
    split_name: str = Field(description="Evaluation set or fold, e.g. `train_labelled`.")
    precision: Ratio | None
    recall: Ratio | None
    f1: Ratio | None
    fpr: Ratio | None = Field(description="False-positive rate on normal merchant-days.")
    pr_auc: Ratio | None
    episode_precision_overlap: Ratio | None = Field(
        description="Share of predicted episodes that touch a true anomaly day."
    )
    episode_precision_strict: Ratio | None = Field(
        description="Same, but at least half of the episode's days must be true anomalies."
    )
    episode_recall: Ratio | None
    n_pred_episodes: int | None
    n_true_episodes: int | None
    tp: int | None
    fp: int | None
    fn: int | None
    tn: int | None


class ModelReport(BaseModel):
    run_id: str | None
    threshold: Num | None = Field(description="Surprise threshold S* chosen by FPR calibration.")
    models: list[ModelMetrics] = Field(
        description="Rejected alternatives appear here once the experiments store them."
    )
    flag_rate_train: Ratio | None = Field(description="Share of training days flagged.")
    flag_rate_test: Ratio | None = Field(description="Share of test days flagged.")


class QualityIssue(BaseModel):
    issue_type: str = Field(description="e.g. `exact_duplicate`, `blank_channel`.")
    action: str = Field(description="`dropped`, `fixed` or `flagged`.")
    count: int


class DataQuality(BaseModel):
    rows_in: int = Field(description="Rows read from the official files.")
    rows_out: int = Field(description="Rows kept after cleaning.")
    rows_dropped: int
    issues: list[QualityIssue] = Field(description="Largest first.")


class AnomalyDetail(AnomalySummary):
    explanation: str
    recommended_action: str
    owner_team: str
    evidence: Annotated[dict[str, Any], AfterValidator(_round_evidence)] = Field(
        description="Every number quoted in `explanation`, as computed by the pipeline."
    )
    drilldown: Drilldown
