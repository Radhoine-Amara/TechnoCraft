# SATIM – Payment Anomaly Intelligence
## Part 1 — Discovery & Requirements

> **Source:** *TECHNOCRAFT 2026 · ENSIA × SATIM · Participant Specification* (26–28 Nov 2026).
> **Team assumptions (confirmed):** 4 people · Python + React/TypeScript · local LLM via Ollama for the conversational extension.
> **Status:** DRAFT — awaiting approval. No code will be written until the design and plan are approved.

Legend used throughout: **[F]** = fact stated in the specification · **[A]** = assumption we are making · **[R]** = our recommendation.

---

## 1. Discovery

### 1.1 The problem in one sentence

SATIM operators need to know — within seconds of opening a screen — *which merchants are behaving abnormally right now, how bad it is, why it happened, and what to do first*, from raw card-payment transactions. **[F]**

### 1.2 What is actually being scored (and therefore what drives design)

| Criterion | Weight | Who scores | Design consequence |
|---|---|---|---|
| Anomaly engine (`y_pred_anomalies.csv` + validation + rejected alternative) | **25%** | IT team, offline | The single biggest lever. Detection quality on unseen test scenarios must dominate early effort. |
| Value-added extensions (12% jury + 5% IT) | **17%** | Both | Extensions must be *real backend computations*, integrated, not demos. |
| Data understanding, cleaning, reproducibility | 10% | IT | Deterministic pipeline, documented cleaning rules, one-command re-run. |
| Core platform, filters, zero banned wording | 10% | IT | Automated wording guard + full filter set (merchant, period, category, channel). |
| Code architecture, README, timestamped Decision Log | 10% | IT | Decision Log from hour 1, committed incrementally (genuine git timestamps). |
| Dashboard UX (10-second clarity), navigation, plain-language explanations | 10% | Jury | Landing screen designed from B2 (Users & Decisions Map). |
| Business pack B1–B4 + traceability into product | 10% | Jury | Every B-document must change a concrete screen, rule, or parameter. |
| Final demo, honest limits, Q&A | 8% | Jury | Every team member must be able to defend every choice. |

**Hard gate [F]:** episode precision on the held-out test set **< 0.40 caps** the automated detection score. → We optimise for precision-first detection, not recall-at-all-costs. **[R]**

**Hard disqualifier [F]:** predictions edited by hand or hard-coded dates/merchants. → `y_pred_anomalies.csv` is produced only by `make pipeline`; CI-style test asserts it is regenerated identically.

### 1.3 Target users **[A — to validate with Client Question #5]**

| Persona | Role at SATIM | Primary decision | Must see in first 10 s |
|---|---|---|---|
| **Monitoring Operator** (primary) | Network/ops desk (NOC-style), watches the whole network during the day | "Is something wrong right now, and what do I escalate first?" | Count of open incidents by criticality, the #1 ranked incident, network activity vs normal today |
| **Merchant Relationship / Acquiring Analyst** | Handles merchant health with acquiring banks | "Is this merchant degrading? What do I tell the bank?" | Merchant health timeline, anomaly history, plain-language brief |
| **Ops Supervisor / Manager** | Owns SLAs and reporting | "How often do we miss incidents, and what does it cost?" | Weekly trend of incidents, MTTA proxy, value-at-risk |
| **Technical Support (gateway / terminals)** | Receives escalations | "What exactly failed, on which channel, from when?" | Affected channel/category, hourly profile, start/end time |

### 1.4 Business objectives

1. **Detect early** — reduce the time between an operational incident and operator awareness.
2. **Prioritise** — when many alerts fire together, show *one* ranked list of incidents (not 40 alerts).
3. **Explain** — explanations understandable without technical help, grounded in numbers the operator can verify.
4. **Anticipate** — show expected activity for the coming days to spot capacity peaks and expected drops (holidays).
5. **Stay compliant** — never expose card numbers; never use banned vocabulary; keep data local (Algerian data residency / banking secrecy).

### 1.5 Constraints **[F]**

- 48-hour build window (26–28 Nov 2026); runs **locally end-to-end** from the README without our help.
- Official dataset only (no replacement synthetic data). Public non-personal reference data allowed if cited (e.g., Algerian public holidays).
- All metrics/detections/explanations computed by the backend pipeline — no static notebook outputs.
- All models and extensions run inside the integrated platform, never as disconnected scripts.
- `masked_pan` never exposed in public outputs or unguarded interfaces.
- Banned vocabulary (listed in `config/wording.yaml`) must never appear in UI, model outputs, or extensions.
- Decision Log with ≥ 8 entries and genuine commit timestamps.
- 6 Client Questions per team — spend only on ambiguities that change design.

### 1.6 Data facts **[F]** and first inferences **[A]**

| File | Period | Content |
|---|---|---|
| `X_train_transactions.csv` | 1 Sep – 24 Oct 2026 (54 days) | Labelled-period transactions, 35 merchants |
| `y_train_labels.csv` | same | Daily labels: `merchant_id, date, is_anomaly, anomaly_type` |
| `X_test_transactions.csv` | 25 Oct – 13 Nov 2026 (20 days) | Unlabelled |
| `y_pred_template.csv` | test | **711** `(merchant_id, date)` rows to predict |

Transaction fields: `merchant_id, masked_pan, transaction_date, amount, payment_channel, transaction_status, merchant_category`.

Inferences to verify in EDA (H0–H4):
- 35 merchants × 20 days = 700 ≠ 711 → **at least one newly onboarded merchant appears in test** (consistent with "newly onboarded merchants" world rule) and/or some merchants have missing days. **[A]**
- **1 November (Revolution Day) is an Algerian public holiday inside the test window** (Sunday 1 Nov 2026). Expect network-wide behaviour shift. **[F: calendar] [A: effect present]**
- Algerian weekend is **Friday–Saturday** → weekday seasonality must be modelled on that basis. **[F]**
- "Realistic imperfections" likely include: duplicates, missing values, negative amounts (refunds/reversals?), inconsistent status/channel spellings, mixed date formats, timezone-free timestamps. **[A]**
- Label unit is **merchant-day** → our unit of analysis for scoring is fixed at merchant-day; hourly data is used as *sub-features* (interruptions, partial outages). **[F → R]**

### 1.7 Challenges to our own assumptions (Principal-Architect pushback)

1. **"More extensions = more points."** False. 17% rewards *integrated* extensions; a half-working E2 hurts the demo. We commit to **E3 (Triage) + E1 (Forecast)** as core extensions and **E2 (Assistant)** as a time-boxed stretch with a deterministic fallback; E4 is folded into E3 (cross-merchant grouping) + a templated bank brief.
2. **"A powerful supervised model will win."** Risky. Test contains unseen patterns (holidays, new merchants, multi-merchant outages). A model trained only on labels will over-fit. We use **interpretable baseline-deviation signals + a supervised model on merchant-relative features** so unseen patterns still trigger.
3. **"Let the LLM write explanations."** Rejected for the core. Explanations must be provably grounded; deterministic templates filled with computed numbers are verifiable and fast. The LLM is confined to the optional Q&A extension and can only call whitelisted read-only tools.
4. **"We need authentication."** Not for scoring, and it costs time. PAN protection is achieved by **tokenising `masked_pan` at ingestion** so no API can leak it. A minimal role toggle is post-MVP.
5. **"We need PostgreSQL + Docker everything."** Over-engineering for 35 merchants. An embedded analytical DB (DuckDB) gives SQL and speed with zero ops. Docker Compose is kept only because it de-risks the reproducibility audit.
6. **"Darija support."** Nice for originality, but unreliable with 7B local models. French + English are required-quality; Darija is best-effort and openly documented as a limit.

### 1.8 Client Questions to spend (6 available) — ordered by design impact **[R]**

| # | Question | Why it changes design |
|---|---|---|
| 1 | On a public holiday (e.g., 1 Nov), is a network-wide drop an anomaly or expected behaviour? | Determines whether holiday features *suppress* or *flag* — directly moves `y_pred`. |
| 2 | In a multi-merchant outage, should **every** affected merchant-day be `is_anomaly = 1`? | Determines label propagation across merchants and incident grouping. |
| 3 | How should newly onboarded merchants be treated in their first days (ramp-up = normal)? | Cold-start policy for the new test merchant(s). |
| 4 | Does a partial-day interruption (e.g., 4 silent hours) count as an anomalous day? | Sets the S4 interruption threshold. |
| 5 | Who is the primary daily user and which decision do they take first? | Drives B2 and the landing screen layout. |
| 6 | What is the relative cost of a missed outage vs a false alarm (analyst minutes, merchant revenue/fees)? | Drives B1 impact matrix, B3 value case, threshold choice. |

Observable facts (status values, channel names, anomaly types in labels) are **not** worth a question — they come from EDA.

---

## 2. Requirements

### 2.1 User roles

| Role | Capabilities |
|---|---|
| **Operator** (default) | View all dashboards, filters, anomalies, explanations, incidents, forecasts; acknowledge incidents; ask the assistant. Sees only tokenised card references. |
| **Admin** (post-MVP, demo toggle) | Everything above + trigger a pipeline re-run, view pipeline run logs. |

### 2.2 Functional requirements

IDs are referenced by the roadmap and the implementation plan (traceability).

#### Data management
- **FR-D1** Load the four official CSVs from `data/raw/` with schema validation and row counts reported.
- **FR-D2** Clean data with documented, deterministic rules: parse dates, normalise categorical spellings (status, channel, category), handle duplicates, missing values, negative/zero amounts; every removed or modified row is logged in a `data_quality_issues` table with reason.
- **FR-D3** Tokenise `masked_pan` into a non-reversible `card_ref` (keyed HMAC) at ingestion; raw PAN never persisted in the analytical store.
- **FR-D4** Inspect merchants (list, search, profile) and transactions (paginated table).
- **FR-D5** Filter every view by **merchant, period, category, payment channel** (and status where relevant); filters persist in the URL.
- **FR-D6** Data Quality page: what was cleaned, how many rows, why.

#### Activity monitoring
- **FR-M1** Network overview KPIs: transaction count, total value, approval / rejection / cancellation rates, active merchants, change vs reference period.
- **FR-M2** Trend charts at **daily** and **hourly** granularity with anomaly markers.
- **FR-M3** Breakdowns by merchant, channel, category.
- **FR-M4** Merchant detail: KPIs, timeline with baseline band (normal range), anomaly markers, hourly heatmap, channel mix.

#### Anomaly detection
- **FR-A1** AI engine inside backend scores every merchant-day with a continuous `anomaly_score ∈ [0,1]` and a binary `is_anomaly`.
- **FR-A2** Must surface signals **S1** drop, **S2** surge (volume or amounts), **S3** rejection-rate rise, **S4** interruption, **S5** atypical vs own history; taxonomy (B1) extends with **S6** cancellation spike, **S7** channel-specific outage, **S8** multi-merchant (systemic) incident, **S9** new-merchant ramp anomaly.
- **FR-A3** Each anomaly has a **criticality level** (Critical / High / Medium / Low) derived from the B1 impact matrix.
- **FR-A4** Generate `y_pred_anomalies.csv` (`merchant_id, date, is_anomaly, anomaly_score`) exactly matching the 711 template rows, by code.
- **FR-A5** Validation report on train labels: Precision, Recall, F1, FPR, PR-AUC, PR curve, **episode precision**, with ≥ 1 rejected alternative and honest blind spots.
- **FR-A6** Handle unseen situations: public holidays, newly onboarded merchants, multi-merchant outages, gradual drift.

#### Explanation
- **FR-E1** Each anomaly shows merchant, period, indicator affected, **observed vs historical reference**, top contributing factors, plain-language explanation.
- **FR-E2** Explanations are generated from stored evidence (numbers) and link to the underlying transactions ("show me the data").
- **FR-E3** Explanation wording follows the B4 Explanation Standard (approved vocabulary, forbidden terms).
- **FR-E4** No banned vocabulary anywhere (UI, API, CSV, assistant), enforced by automated test.

#### Navigation
- **FR-N1** Flow: Overview → Incident/Anomaly → Merchant detail → Transactions → Explanation, and back, preserving filters.
- **FR-N2** Every chart/KPI is clickable to drill down.

#### Extensions
- **FR-X1 (E3 Triage, MVP-extension)** Group simultaneous anomalies sharing a root cause (same day/window + same channel or category, ≥ N merchants) into incidents; rank strictly 1, 2, 3… by business impact, urgency, confidence, actionability; assign *who acts* and *first action*; recompute status (ongoing / recovering / resolved) from newer data without mutating raw data; operator can acknowledge.
- **FR-X2 (E1 Forecast, MVP-extension)** 7-day forecast per merchant and network-wide with 80%/95% intervals; rolling-origin backtest vs seasonal-naive baseline; alert on expected drops/peaks.
- **FR-X3 (E2 Assistant, stretch)** Read-only NL Q&A (FR/EN; Darija best-effort) grounded in computed metrics via whitelisted tools; answers cite evidence; honest refusal for out-of-scope and accusation-intent questions; fully local (Ollama); deterministic fallback when LLM unavailable.
- **FR-X4 (E4, stretch)** Merchant-health brief for acquiring banks (templated, grounded, downloadable Markdown/print view); cross-merchant root-cause view reuses FR-X1.

#### Platform / operations
- **FR-P1** One-command pipeline (`make pipeline`) and one-command app start (`docker compose up` or `make dev`).
- **FR-P2** Pipeline run registry (run id, input file hashes, parameters, metrics, duration).
- **FR-P3** Model Report page showing validation metrics and the rejected alternative (live from backend).

### 2.3 Non-functional requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-1 | Reproducibility | Same inputs → byte-identical `y_pred_anomalies.csv` (fixed seeds, pinned deps, deterministic sorting). |
| NFR-2 | Performance | Full pipeline ≤ 5 min on a laptop; API p95 ≤ 300 ms for dashboard endpoints; landing page interactive ≤ 2 s. |
| NFR-3 | Privacy | No `masked_pan` in DB, API, logs, CSV exports, or LLM prompts (enforced by test). |
| NFR-4 | Wording | Zero occurrences of banned vocabulary (EN/FR) in UI bundle and API responses (enforced by test). |
| NFR-5 | Portability | Runs on macOS/Linux/Windows via Docker; also natively with Python 3.11 + Node 20. |
| NFR-6 | Reliability | Pipeline failure never corrupts the served DB (atomic swap); LLM failure never breaks the UI. |
| NFR-7 | Usability | Primary question answered in ≤ 10 s on landing screen (tested with a hallway test on 2 non-team people). |
| NFR-8 | Maintainability | Modular packages, typed APIs (Pydantic / TS types generated from OpenAPI), ≥ 70% backend test coverage on `pipeline/`. |
| NFR-9 | Observability | Structured logs with run id / request id; `/health` and pipeline run status visible. |
| NFR-10 | Security | Localhost binding by default, restricted CORS, parameterised SQL only, read-only DB access from API. |

### 2.4 Main use cases

| UC | Actor | Flow (happy path) |
|---|---|---|
| UC-1 Morning check | Operator | Opens landing → sees 3 open incidents, #1 Critical "POS rejections spike, 6 merchants" → clicks → incident page with explanation + action → acknowledges. |
| UC-2 Merchant investigation | Analyst | Searches merchant → timeline with normal band → clicks red marker → anomaly explanation → "show transactions" → filtered table. |
| UC-3 Filtered monitoring | Operator | Filters channel = e-commerce, category = fuel, last 7 days → all KPIs, charts and anomaly lists update consistently. |
| UC-4 Look ahead | Supervisor | Forecast page → network forecast shows expected drop on a holiday; capacity peak alert for merchant X. |
| UC-5 Ask | Operator | "Which merchants had the highest rejection rate last week?" → answer + table + evidence links. "Is merchant M07 doing something illegal?" → polite refusal, redirect to operational view. |
| UC-6 Audit | IT evaluator | Clones repo → follows README → `make pipeline` → identical CSV + same dashboard metrics. |
| UC-7 Bank brief | Analyst | Merchant page → "Generate health brief" → grounded 1-page summary. |

### 2.5 Edge cases to design for

- Merchant with **zero transactions** on a day (row missing entirely) → must still produce a merchant-day row (S4 interruption).
- **New merchant** with < 7 days history → peer (category) baseline + low-confidence flag.
- **Holiday** network-wide shift → network-relative features; behaviour decided by Client Question #1.
- **Multi-merchant** outage on one channel → incident grouping; avoid N duplicate alerts.
- Very **low-volume** merchants → rates are noisy; use statistical tests (binomial) not raw rate deltas.
- **Negative amounts** (refunds/reversals) and **duplicates** → explicit rules.
- **Timestamp** anomalies (dates outside window, future dates) → quarantine.
- **Template rows** for which no transactions exist → still scored.
- **Last test day** may be partial → flag if hours are truncated.
- Assistant asked about **card numbers** or **specific cardholders** → refusal.

### 2.6 Success criteria

- Validation F1 ≥ 0.70 and episode precision ≥ 0.60 on time-forward validation (safety margin above the 0.40 cap). **[R target]**
- Pipeline reproduces the submitted CSV byte-for-byte on a clean machine.
- Two non-team testers can state "what is wrong and what to do first" within 10 s of opening the landing page.
- Each of B1–B4 points to at least one concrete screen/rule/parameter (traceability table in docs).
- Zero wording / PAN guard violations.
