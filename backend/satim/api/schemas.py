"""Response models: the API contract. The frontend's TypeScript types are generated from the
OpenAPI document these produce (``make openapi`` -> ``frontend/openapi.json``)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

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


class AssistantQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    lang: Literal["auto", "en", "fr"] = Field(
        "auto", description="Language of refusal messages; the model replies in the question's."
    )


class EvidenceItem(BaseModel):
    label: str
    value: str
    link: str | None = Field(description="API path with the underlying data.")


class AssistantAnswer(BaseModel):
    answer: str
    refused: bool
    reason: (
        Literal[
            "cardholder", "off_topic", "vocabulary", "ungrounded", "too_many_steps", "model_error"
        ]
        | None
    ) = Field(description="Why the question or the model's answer was refused.")
    evidence: list[EvidenceItem] = Field(description="Figures the answer is based on, with links.")
    tools_used: list[str]
    engine: Literal["llm"]
    model: str


class ComplianceCheck(BaseModel):
    name: Literal[
        "no_card_number_column",
        "no_card_numbers_in_responses",
        "no_forbidden_terms_in_responses",
        "api_is_read_only",
    ]
    passed: bool
    endpoints_scanned: int = Field(description="0 for the table check, which reads the schema.")
    hits_count: int = Field(description="Matches found. The matched text is never returned.")


class Compliance(BaseModel):
    timestamp: str = Field(description="When the scan ran (UTC). Results are cached briefly.")
    checks: list[ComplianceCheck]
    limitations: list[str] = Field(description="What this self-check does not prove.")


class TracedRequirement(BaseModel):
    id: str = Field(description="FR-/NFR- requirement or F# dashboard feature.")
    title: str
    endpoints: list[str] = Field(description="`METHOD /api/v1/path`.")
    tests: list[str] = Field(description="pytest node ids, relative to backend/.")


class Traceability(BaseModel):
    run_id: str | None
    submission_sha256: str | None = Field(description="Recorded by the pipeline run.")
    submission_file_sha256: str | None = Field(description="Of the file served by the export.")
    submission_matches_run: bool
    requirements: list[TracedRequirement]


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
Benchmark = Literal["own_history", "peer_category_channel", "peer_category", "network"]


class MerchantHealth(BaseModel):
    health_score: float = Field(description="0-100, see config/triage.yaml `health`.")
    health_band: HealthBand
    is_new: bool = Field(description="Fewer own days than `health.new_merchant_days`.")
    benchmark: Benchmark = Field(
        description="Limited own history: compared with `peer_category_channel`, `peer_category` "
        "or the whole `network`."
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


class ExplainedBy(BaseModel):
    event_id: str
    name: str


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
        description="Reference used: `own` history; on cold start `peer_category_channel`, "
        "`peer_category` or `network`."
    )
    explained_by: list[ExplainedBy] = Field(
        default_factory=list, description="Holidays or events that explain it (calendar)."
    )
    original_criticality: Criticality | None = Field(
        None, description="Criticality before the calendar lowered it one level; null if not."
    )


class Drilldown(BaseModel):
    transactions_query: str = Field(description="GET path listing the underlying transactions.")
    date_from: date = Field(description="First day covered (earlier than `day` for windows).")
    date_to: date


IncidentStatus = Literal["Active", "Recovered"]
IncidentPhase = Literal["ongoing", "recovering", "recovered"]
GroupBy = Literal["merchant_category", "payment_channel", "merchant"]


class PriorityComponents(BaseModel):
    """`priority_score` is the product of these five factors (DL-010, config/triage.yaml)."""

    impact_dzd_at_risk: Money = Field(
        description="DZD departing from normal (missing, extra-declined, extra-reversed or "
        "unexplained transactions at the reference ticket), floored so it is never 0."
    )
    severity: Ratio = Field(description="Highest member criticality: Critical 1 ... Low 0.25.")
    confidence: Ratio = Field(
        description="Mean member confidence (floored): the anomaly score, lowered when the "
        "reference is a peer or network fallback."
    )
    urgency: Ratio = Field(description="ongoing 1.0, recovering 0.75, recovered 0.5.")
    actionability: Ratio = Field(description="One owner 1.0, several 0.75, unknown 0.5.")


class Incident(BaseModel):
    incident_id: str
    rank: int = Field(
        description="Position in the full queue, 1 = handle first. Kept when filtered."
    )
    priority_score: Num
    priority_components: PriorityComponents
    status: IncidentStatus = Field(
        description="`Recovered` once the day after the last flagged day is back to normal."
    )
    phase: IncidentPhase
    title: str
    group_by: GroupBy
    group_value: str = Field(description="Category, channel code or merchant id.")
    group_label: str = Field(description="`group_value` as display text, e.g. `POS terminal`.")
    start_day: date
    end_day: date
    criticality: Criticality
    signal_type: str
    owner_team: str | None
    first_action: str | None
    n_merchants: int
    n_member_days: int
    merchants: list[str]
    explained_by: list[ExplainedBy] = Field(
        default_factory=list, description="Holidays or events that explain it (calendar)."
    )
    original_criticality: Criticality | None = Field(
        None, description="Criticality before the calendar lowered it one level; null if not."
    )
    categories: list[str]
    acked: bool = Field(description="An operator acknowledged it (POST .../actions).")


class IncidentMember(BaseModel):
    anomaly_id: str = Field(description="Open with GET /anomalies/{anomaly_id}.")
    merchant_id: str
    day: date
    category: str | None
    signal_type: str
    signal_label: str
    criticality: Criticality
    anomaly_score: Ratio
    observed_tx: int
    expected_tx: Num | None
    impact_dzd: Money


class TimelineDay(BaseModel):
    day: date
    n_merchants: int
    observed_tx: int
    expected_tx: Num


class IncidentAction(BaseModel):
    id: int
    action: Literal["ack", "note"]
    note: str | None
    at: str = Field(description="UTC timestamp, ISO 8601.")
    by: str | None = Field(
        None,
        description="Username of who did it (null for actions saved before sign-in was required).",
    )


class IncidentDetail(Incident):
    members: list[IncidentMember]
    timeline: list[TimelineDay]
    actions: list[IncidentAction] = Field(description="Operator actions, oldest first.")


class ActionIn(BaseModel):
    action: Literal["ack", "note"]
    note: str | None = Field(
        None,
        min_length=1,
        max_length=500,
        description="Required for `note`. Refused if it contains a card number or wording "
        "outside the vocabulary policy.",
    )


class ActionCreated(BaseModel):
    id: int
    at: str


class RunState(BaseModel):
    state: Literal["idle", "running", "succeeded", "failed"] = Field(
        description="Run started from this API process."
    )
    started_at: str | None
    finished_at: str | None


class PipelineRun(BaseModel):
    run_id: str
    status: str
    finished_at: str | None
    threshold: Num | None
    submission_sha256: str | None


class PipelineRuns(BaseModel):
    current: RunState
    runs: list[PipelineRun] = Field(description="Run stored in the served database.")


ForecastModel = Literal["holt_winters", "seasonal_naive"]


class HistoryDay(BaseModel):
    day: date
    value: int = Field(description="Observed transactions.")
    is_anomaly: bool = Field(description="Flagged day (always false for the network total).")
    is_holiday: bool


class ForecastDay(BaseModel):
    day: date
    yhat: Num = Field(description="Expected transactions.")
    lo: Num = Field(description="Lower edge of the prediction interval.")
    hi: Num = Field(description="Upper edge of the prediction interval.")
    is_holiday: bool
    holiday_name: str | None


class Forecast(BaseModel):
    merchant_id: str | None = Field(description="`null` for the network total.")
    model: ForecastModel
    fallback_reason: str | None = Field(
        description="Why `seasonal_naive` was used: short_history, constant_series, fit_failed."
    )
    interval_level: Ratio = Field(description="0.9 = 90% prediction interval.")
    history: list[HistoryDay]
    forecast: list[ForecastDay] = Field(description="The 7 days after the data ends.")


class BacktestRow(BaseModel):
    merchant_id: str | None = Field(description="`null` for the network and pooled rows.")
    model: ForecastModel | None
    n_days: int = Field(description="Days forecast in the rolling-origin backtest.")
    mape: Pct | None = Field(description="Mean absolute % error over days with activity.")
    mape_excluded_days: int = Field(description="Zero-activity days left out of MAPE.")
    wape: Pct | None = Field(description="Total absolute error / total activity, in %.")
    coverage: Ratio | None = Field(description="Share of days inside the interval.")
    baseline_mape: Pct | None = Field(description="Seasonal-naive on the same days.")
    baseline_wape: Pct | None


class Backtest(BaseModel):
    network: BacktestRow
    all_merchants: BacktestRow
    rows: list[BacktestRow] = Field(description="One per merchant.")


class BriefSection(BaseModel):
    id: Literal["overview", "anomalies", "incidents", "outlook", "notes"]
    title: str
    items: list[str] = Field(description="Ready-to-print sentences.")


class BriefEvidence(BaseModel):
    anomaly_id: str
    day: date
    signal_label: str
    criticality: Criticality
    explanation: str
    recommended_action: str
    owner_team: str
    transactions_query: str


class MerchantBrief(BaseModel):
    merchant_id: str
    category: str | None
    generated_at: str = Field(description="UTC timestamp, ISO 8601.")
    window: Window = Field(description="The last 30 data days.")
    sections: list[BriefSection]
    kpis: Kpis
    incidents: list[Incident]
    evidence: list[BriefEvidence] = Field(description="Flagged days, newest first.")
    outlook: Forecast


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


Role = Literal["supervisor", "manager"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class UserInfo(BaseModel):
    username: str
    role: Role
    category: str | None = Field(description="The only category a manager may change.")


class LoginResponse(BaseModel):
    token: str = Field(description="Send as `Authorization: Bearer <token>`.")
    expires_at: datetime
    user: UserInfo


LiveText = Annotated[str, Field(max_length=100)]


class LivePayment(BaseModel):
    """One payment, with the same seven columns as the official files."""

    merchant_id: LiveText
    masked_pan: LiveText = Field(description="Replaced by `card_ref` on arrival; never stored.")
    transaction_date: LiveText = Field(description="`YYYY-MM-DD HH:MM:SS`")
    amount: LiveText
    payment_channel: LiveText
    transaction_status: LiveText
    merchant_category: LiveText

    @field_validator("amount", mode="before")
    @classmethod
    def _number_as_text(cls, v: object) -> object:
        return str(v) if isinstance(v, int | float) and not isinstance(v, bool) else v


class LiveBatch(BaseModel):
    transactions: list[LivePayment] = Field(min_length=1)


class LiveRejected(BaseModel):
    row: int = Field(description="Position in the request, from 0.")
    reason: str


class LiveIngestResult(BaseModel):
    accepted: int
    rejected: list[LiveRejected]
    current_day: date | None = Field(description="Latest live day received.")


class LiveStatus(BaseModel):
    current_day: date | None
    last_received_at: datetime | None
    payments_today: int
    payments_total: int
    closed_through: date | None = Field(description="Last live day that has ended and is judged.")
    open_alerts: int = Field(description="Alerts not acknowledged and not cleared.")


class LiveTransaction(BaseModel):
    ts: datetime
    merchant_id: str
    card_ref: str = Field(description="Pseudonymous card token (HMAC), not reversible.")
    amount: Money | None
    amount_valid: bool
    channel: str
    status: str
    category: str


class LiveAnomaly(BaseModel):
    anomaly_id: str
    merchant_id: str
    day: date
    signal_type: str
    signal_label: str
    criticality: Criticality
    anomaly_score: Ratio
    explanation: str
    recommended_action: str
    owner_team: str
    explained_by: list[ExplainedBy] = Field(
        default_factory=list, description="Holidays or events that explain it (calendar)."
    )
    original_criticality: Criticality | None = Field(
        None, description="Criticality before the calendar lowered it one level; null if not."
    )


class LiveAnomalies(BaseModel):
    closed_through: date | None = Field(
        description="Days up to this one have ended (a later day arrived, or it was closed)."
    )
    items: list[LiveAnomaly]


class LiveClosed(BaseModel):
    closed_through: date


AlertLevel = Literal["early_warning", "confirmed", "day_result", "cleared"]


class Alert(BaseModel):
    alert_id: int = Field(description="Stable for a merchant-day; updated in place.")
    seq: int = Field(description="Change number: grows each time this alert changes level.")
    created_at: datetime
    updated_at: datetime
    merchant_id: str
    category: str | None
    day: date
    level: AlertLevel = Field(
        description="`early_warning` may still return to normal; `confirmed` will be flagged; "
        "`day_result` is the final result of an ended day; `cleared` ended without a flag."
    )
    signal_type: str
    signal_label: str
    criticality: Criticality
    message: str
    explanation: str
    recommended_action: str
    owner_team: str
    acked: bool
    explained_by: list[ExplainedBy] = Field(
        default_factory=list, description="Holidays or events that explain it (calendar)."
    )
    original_criticality: Criticality | None = Field(
        None, description="Criticality before the calendar lowered it one level; null if not."
    )


class Alerts(BaseModel):
    items: list[Alert] = Field(description="Oldest change first.")
    last_id: int = Field(description="Pass as `since_id` next time to get only newer changes.")


class AlertAck(BaseModel):
    alert_id: int
    at: datetime


class LiveMerchant(BaseModel):
    merchant_id: str
    category: str | None
    payments_today: int
    expected_today: Num = Field(description="Expected for the whole day, not for the time so far.")
    declined_rate: Ratio
    state: Literal["normal", "warning", "confirmed"]


class LiveMerchants(BaseModel):
    day: date | None
    items: list[LiveMerchant]


class LiveUploadResult(LiveIngestResult):
    new_alerts: int = Field(description="Alerts created or changed by this upload.")


CalendarScope = Literal["network", "category", "merchant"]
Effect = Literal["higher", "lower", "none"]


class CalendarEntryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["holiday", "event"] = Field(description="Holidays are network-wide (supervisor).")
    start_day: date
    end_day: date
    scope: CalendarScope
    scope_value: str | None = Field(None, max_length=100, description="Category or merchant id.")
    expected_effect: Effect = Field(description="Expected change in payments on these days.")


class CalendarEntry(BaseModel):
    event_id: str = Field(description="`fx-<day>` for fixed holidays, `ev-<n>` for entries.")
    name: str
    kind: Literal["fixed_holiday", "holiday", "event"]
    start_day: date
    end_day: date
    scope: CalendarScope
    scope_value: str | None
    expected_effect: Effect
    created_by: str
    created_at: datetime | None
    editable: bool = Field(description="Whether the caller may change or delete it.")


class CalendarList(BaseModel):
    items: list[CalendarEntry]


class SummarySection(BaseModel):
    id: Literal["overview", "merchants", "anomalies", "incidents", "outlook", "notes"]
    title: str
    items: list[str] = Field(description="Ready-to-print sentences.")


class SummaryReport(BaseModel):
    scope: Literal["network", "category", "merchant"]
    value: str | None
    window: Window
    generated_at: str = Field(description="UTC timestamp, ISO 8601.")
    detail: Literal["summary", "detailed"]
    kpis: Kpis
    sections: list[SummarySection]
    incidents: list[Incident]
    anomalies: list[AnomalySummary] = Field(description="Every flagged day (detailed only).")


Channel = Literal["email", "sms"]
_EMAIL = r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$"
_PHONE = r"^\+?[0-9 ]{8,20}$"


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    email: str | None = Field(None, max_length=120, pattern=_EMAIL)
    phone: str | None = Field(None, max_length=20, pattern=_PHONE)
    category: str | None = Field(None, max_length=100, description="null: every category.")
    channels: list[Channel] = Field(min_length=1, max_length=2)
    min_criticality: Literal["Critical", "High"]

    @model_validator(mode="after")
    def _addresses(self) -> ContactIn:
        if "email" in self.channels and not self.email:
            raise ValueError("an email channel needs an email address")
        if "sms" in self.channels and not self.phone:
            raise ValueError("an sms channel needs a phone number")
        return self


class Contact(BaseModel):
    contact_id: int
    name: str
    email_masked: str | None
    phone_masked: str | None
    category: str | None
    channels: list[Channel]
    min_criticality: Literal["Critical", "High"]


class ContactList(BaseModel):
    items: list[Contact]


class Notification(BaseModel):
    id: int
    created_at: datetime
    channel: Channel
    to_name: str
    to_masked: str
    category: str | None
    alert_id: int | None
    merchant_id: str | None
    day: date | None
    subject: str
    body: str
    status: Literal["simulated", "sent", "failed"]


class NotificationPage(Page[Notification]):
    mode: Literal["dry_run", "smtp"] = Field(description="dry_run: messages are listed, not sent.")


class MerchantContactIn(BaseModel):
    contact_name: str = Field(min_length=1, max_length=60, description="Person or desk to call.")
    email: str | None = Field(None, max_length=120, pattern=_EMAIL)
    phone: str | None = Field(None, max_length=20, pattern=_PHONE)

    @model_validator(mode="after")
    def _one_address(self) -> MerchantContactIn:
        if not self.email and not self.phone:
            raise ValueError("give an email or a phone number")
        return self


class MerchantContact(BaseModel):
    contact_name: str
    email: str | None
    phone: str | None
    updated_by: str
    updated_at: datetime


class MerchantContactView(BaseModel):
    merchant_id: str
    contact: MerchantContact | None
    editable: bool = Field(description="Whether the caller may change it.")


class MerchantContactUpload(BaseModel):
    saved: int
    skipped: int = Field(description="Rows with no name, email or phone (left empty).")
    rejected: list[LiveRejected]


class ReportScheduleIn(BaseModel):
    scope: Literal["network", "category", "merchant"]
    value: str | None = Field(None, max_length=100, description="Category name or merchant id.")
    detail: Literal["summary", "detailed"] = "summary"
    every_days: int = Field(ge=1, le=31, description="Sent every N days; covers the last N days.")
    contact_id: int = Field(ge=1, description="An alert contact with an email.")


class ReportSchedule(BaseModel):
    schedule_id: int
    scope: Literal["network", "category", "merchant"]
    value: str | None
    detail: Literal["summary", "detailed"]
    every_days: int
    contact_id: int
    contact_name: str
    created_by: str
    next_run_at: datetime
    last_sent_at: datetime | None


class ReportSchedules(BaseModel):
    items: list[ReportSchedule]
