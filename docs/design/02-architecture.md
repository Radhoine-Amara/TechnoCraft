# SATIM – Payment Anomaly Intelligence
## Part 2 — System Architecture

> **Status:** DRAFT for approval. Implements requirements in *Part 1* (IDs FR-*, NFR-*).
> **Legend:** **[F]** fact · **[A]** assumption · **[R]** recommendation.

---

## 1. System overview

The platform is a **modular monolith** with two runtime processes and one embedded data store:

1. **Pipeline** (Python package `satim.pipeline`) — batch job that ingests the official CSVs, cleans and tokenises them, builds merchant-day / merchant-hour features, computes baselines, scores anomalies, writes explanations, groups incidents, produces forecasts, evaluates the model, and exports `y_pred_anomalies.csv`. Everything is written to a single **DuckDB** file.
2. **API** (FastAPI, `satim.api`) — read-mostly REST service over the DuckDB file plus the assistant endpoint (Ollama) and a small SQLite store for operator actions (acknowledgements, notes) so the analytical data is **never mutated**.
3. **Web UI** (React + TypeScript SPA) — operator dashboard served by Nginx (Docker) or Vite (dev).

Optional: **Ollama** container/process serving a local instruction-tuned model for the E2 assistant.

Why this shape: the data volume is small (35 merchants, 74 days) **[F]**, evaluation re-runs the pipeline offline **[F]**, and the team has 48 hours **[F]**. Pre-computing everything in a deterministic batch makes predictions reproducible, keeps API endpoints trivially fast, and means the UI shows *exactly* what the CSV contains (one source of truth).

---

## 2. Diagrams

### 2.1 System context

```mermaid
flowchart LR
    OP["Monitoring Operator<br/>(primary user)"]
    AN["Merchant / Acquiring Analyst"]
    SUP["Ops Supervisor"]
    IT["IT Evaluation Team<br/>(reproducibility audit)"]
    SYS["SATIM Payment Anomaly Intelligence<br/>(local platform)"]
    DATA[("Official dataset<br/>X_train / y_train / X_test / template")]
    HOL[("Public reference data<br/>Algerian holiday calendar (cited)")]
    LLM["Local LLM runtime<br/>(Ollama, on-prem)"]
    BANK["Acquiring banks<br/>(receive health briefs, offline)"]

    OP -->|monitors, triages, acknowledges| SYS
    AN -->|investigates merchants, generates briefs| SYS
    SUP -->|reviews trends, forecasts, model report| SYS
    IT -->|runs README, re-runs pipeline, compares CSV| SYS
    DATA -->|CSV files| SYS
    HOL -->|static file in repo| SYS
    SYS -->|tool-grounded prompts, aggregates only| LLM
    SYS -.->|exported brief, no PAN| BANK
```

### 2.2 Container architecture

```mermaid
flowchart TB
    subgraph Browser
        SPA["Web UI<br/>React 18 + TS + Vite<br/>TanStack Query, Recharts, Tailwind"]
    end

    subgraph Host["Local machine / Docker Compose"]
        NGINX["web (nginx)<br/>serves SPA, proxies /api"]
        API["api (FastAPI + Uvicorn)<br/>REST /api/v1, OpenAPI"]
        PIPE["pipeline (same image as api)<br/>python -m satim.pipeline run"]
        DUCK[("satim.duckdb<br/>analytical store<br/>(read-only for API)")]
        SQL[("app_state.sqlite<br/>operator actions")]
        RAW[("data/raw/*.csv<br/>official files")]
        OUT[("outputs/y_pred_anomalies.csv<br/>outputs/reports/*")]
        OLL["ollama (optional profile)<br/>qwen2.5:7b-instruct"]
    end

    SPA -->|HTTPS/HTTP JSON| NGINX
    NGINX -->|/api/*| API
    API -->|read-only SQL| DUCK
    API -->|read/write| SQL
    API -->|POST /api/chat| OLL
    API -->|spawns background run| PIPE
    PIPE -->|reads| RAW
    PIPE -->|writes temp file, atomic swap| DUCK
    PIPE -->|writes| OUT
```

### 2.3 Component diagram (backend)

```mermaid
flowchart LR
    subgraph pipeline["satim.pipeline"]
        ING[ingest] --> CLN[clean] --> PRV[privacy<br/>tokenise PAN]
        PRV --> FEA[features<br/>daily + hourly]
        CAL[calendar<br/>holidays, weekend] --> FEA
        FEA --> BAS[baselines<br/>robust, weekday-aware,<br/>peer fallback]
        BAS --> SIG[signals<br/>S1–S9 rule scores]
        BAS --> MOD[model<br/>LightGBM on relative features]
        SIG --> SCO[scoring<br/>ensemble, threshold,<br/>criticality]
        MOD --> SCO
        SCO --> EXP[explain<br/>evidence + template text]
        SCO --> INC[incidents<br/>group + rank E3]
        FEA --> FC[forecast<br/>E1 ETS + backtest]
        SCO --> EVA[evaluate<br/>CV, metrics, episodes]
        SCO --> EXPT[export<br/>y_pred csv]
        EXP & INC & FC & EVA & EXPT --> STO[store<br/>DuckDB writer, atomic swap]
        RUN[run<br/>orchestrator + run registry] -.-> ING
    end

    subgraph api["satim.api"]
        R1[routers: meta, overview,<br/>merchants, transactions,<br/>anomalies, incidents,<br/>forecasts, model, pipeline, assistant, reports]
        REPO[repositories<br/>parameterised SQL]
        SCH[schemas<br/>Pydantic models]
        ERR[errors<br/>problem+json]
        R1 --> REPO --> DB[(DuckDB ro)]
        R1 --> SCH
    end

    subgraph assistant["satim.assistant"]
        GRD[guardrails<br/>scope + wording + PAN] --> SVC[service]
        SVC --> TOOLS[tools<br/>whitelisted read-only] --> REPO
        SVC --> LLMC[llm client<br/>Ollama HTTP]
        SVC --> FALL[intent fallback<br/>deterministic]
    end

    WORD[satim.wording<br/>forbidden-term guard] --- EXP
    WORD --- GRD
    R1 --> SVC
```

### 2.4 Main data flows

**DF-1 Batch pipeline (offline, `make pipeline`)**

```mermaid
sequenceDiagram
    autonumber
    participant CLI as make pipeline
    participant RUN as run.py
    participant DQ as ingest/clean/privacy
    participant FE as features+baselines
    participant DET as signals+model+scoring
    participant POST as explain+incidents+forecast+evaluate
    participant ST as store (DuckDB tmp)
    CLI->>RUN: run_pipeline(config)
    RUN->>DQ: load 4 CSVs, validate schema, hash inputs
    DQ-->>RUN: clean transactions, quality issues, card_ref
    RUN->>FE: merchant-day grid (incl. zero-activity days), hourly, baselines (past-only)
    RUN->>DET: rule scores S1–S9, LightGBM proba (trained on train split), ensemble, threshold τ
    RUN->>POST: explanations, incidents ranked, 7-day forecasts, CV metrics
    RUN->>ST: write all tables + pipeline_runs row
    ST-->>RUN: atomic rename satim.duckdb.tmp → satim.duckdb
    RUN-->>CLI: outputs/y_pred_anomalies.csv (711 rows) + summary
```

**DF-2 Operator investigation (online)**

```mermaid
sequenceDiagram
    autonumber
    actor O as Operator
    participant UI as Web UI
    participant API as FastAPI
    participant DB as DuckDB (ro)
    participant AS as app_state.sqlite
    O->>UI: open landing (filters from URL)
    UI->>API: GET /overview/kpis, /incidents?status=open, /overview/timeseries
    API->>DB: aggregate queries (parameterised)
    API-->>UI: KPIs + ranked incidents + trend
    O->>UI: click incident #1
    UI->>API: GET /incidents/{id} → member anomalies
    O->>UI: click anomaly
    UI->>API: GET /anomalies/{id} (evidence, factors, text)
    O->>UI: "Show transactions"
    UI->>API: GET /transactions?merchant_id&from&to (card_ref only)
    O->>UI: Acknowledge
    UI->>API: POST /incidents/{id}/actions {type: ack}
    API->>AS: insert action (raw data untouched)
```

**DF-3 Assistant question (E2)**

```mermaid
sequenceDiagram
    autonumber
    actor O as Operator
    participant API as /assistant/ask
    participant G as guardrails
    participant L as Ollama (local)
    participant T as tools (read-only)
    O->>API: question + lang
    API->>G: pre-check (scope, fraud-intent, PAN pattern)
    alt out of scope / fraud-intent
        G-->>O: refusal (approved wording) + suggested operational view
    else in scope
        API->>L: system prompt + tool schemas + question
        L-->>API: tool_call(name, args)
        API->>T: execute whitelisted tool (validated args)
        T-->>API: rows + evidence ids
        API->>L: tool results
        L-->>API: draft answer
        API->>G: post-check (forbidden terms, PAN, numbers ⊆ evidence)
        G-->>O: answer + evidence table + links
    end
    Note over API,L: On timeout/unavailable → deterministic intent fallback
```

### 2.5 Database ER diagram (DuckDB analytical store + SQLite app state)

```mermaid
erDiagram
    PIPELINE_RUNS ||--o{ ANOMALY_SCORES : produces
    PIPELINE_RUNS ||--o{ MODEL_METRICS : records
    PIPELINE_RUNS ||--o{ FORECASTS : produces
    MERCHANTS ||--o{ TRANSACTIONS : has
    MERCHANTS ||--o{ MERCHANT_DAILY : has
    MERCHANTS ||--o{ MERCHANT_HOURLY : has
    MERCHANT_DAILY ||--|| ANOMALY_SCORES : "scored as"
    ANOMALY_SCORES ||--o{ ANOMALY_FACTORS : "explained by"
    INCIDENTS ||--o{ INCIDENT_MEMBERS : groups
    ANOMALY_SCORES ||--o| INCIDENT_MEMBERS : "belongs to"
    MERCHANTS ||--o{ FORECASTS : "forecast for"
    MERCHANTS ||--o{ LABELS : "labelled (train)"
    INCIDENTS ||--o{ OPERATOR_ACTIONS : "acted on (sqlite)"

    PIPELINE_RUNS {
        varchar run_id PK
        timestamp started_at
        timestamp finished_at
        varchar status
        json input_hashes
        json params
        varchar model_version
    }
    MERCHANTS {
        varchar merchant_id PK
        varchar category
        date first_seen
        date last_seen
        int history_days_at_test_start
        bool is_new_in_test
        varchar value_tier
    }
    TRANSACTIONS {
        bigint tx_id PK
        varchar merchant_id FK
        varchar card_ref "HMAC token, never PAN"
        timestamp ts
        date day
        smallint hour
        double amount
        varchar channel
        varchar status
        varchar status_group
        varchar category
        varchar split "train|test"
    }
    DATA_QUALITY_ISSUES {
        bigint source_row
        varchar source_file
        varchar issue_type
        varchar action "dropped|fixed|flagged"
        varchar detail
    }
    MERCHANT_DAILY {
        varchar merchant_id PK
        date day PK
        varchar split
        int tx_count
        double amount_sum
        double avg_ticket
        double reject_rate
        double cancel_rate
        int unique_cards
        int active_hours
        int max_gap_hours
        json channel_mix
        bool is_holiday
        bool is_weekend
        double base_tx_count
        double base_amount_sum
        double base_reject_rate
        double z_tx_count
        double z_amount
        double network_ratio
        double peer_ratio
        varchar baseline_source "own|peer"
    }
    MERCHANT_HOURLY {
        varchar merchant_id PK
        date day PK
        smallint hour PK
        int tx_count
        int rejected
        double amount_sum
    }
    LABELS {
        varchar merchant_id PK
        date day PK
        bool is_anomaly
        varchar anomaly_type
    }
    ANOMALY_SCORES {
        varchar anomaly_id PK
        varchar run_id FK
        varchar merchant_id
        date day
        double anomaly_score
        double rule_score
        double model_score
        bool is_anomaly
        varchar signal_type "S1..S9"
        varchar criticality
        varchar primary_indicator
        double observed
        double reference
        double deviation_pct
        double confidence
        text explanation
        json evidence
    }
    ANOMALY_FACTORS {
        varchar anomaly_id FK
        smallint rank
        varchar factor
        double observed
        double reference
        double contribution
        text phrase
    }
    INCIDENTS {
        varchar incident_id PK
        date start_day
        date end_day
        varchar scope_type "merchant|channel|category|network"
        varchar scope_value
        int n_merchants
        int priority_rank
        double impact_value
        double urgency
        double confidence
        double actionability
        varchar status "ongoing|recovering|resolved"
        varchar owner_team
        text first_action
        text summary
    }
    INCIDENT_MEMBERS {
        varchar incident_id FK
        varchar anomaly_id FK
    }
    FORECASTS {
        varchar run_id FK
        varchar merchant_id "or __NETWORK__"
        date target_day
        varchar metric
        double yhat
        double lo80
        double hi80
        double lo95
        double hi95
        varchar alert
    }
    MODEL_METRICS {
        varchar run_id FK
        varchar model_name
        varchar split_name
        double precision
        double recall
        double f1
        double fpr
        double pr_auc
        double episode_precision
        double threshold
    }
    OPERATOR_ACTIONS {
        int id PK
        varchar incident_id
        varchar action "ack|note|resolve"
        text note
        timestamp at
    }
```

---

## 3. Recommended architecture & justification

**Recommendation [R]: modular monolith + batch-precompute + embedded analytics DB.**

| Alternative | Pros | Cons | Verdict |
|---|---|---|---|
| **Modular monolith, batch precompute (chosen)** | One language for ML + API, deterministic, simplest audit, fastest to build | Not real-time; re-run needed for new data | ✅ Fits 48 h, offline evaluation, and reproducibility audit |
| Microservices (ingest / model / API / LLM) | Independent scaling | Network contracts, orchestration, debugging cost — no benefit at 35 merchants | ❌ Over-engineering |
| Streaming (Kafka + incremental features) | Real-time realism | Massive setup; dataset is static files | ❌ Post-hackathon roadmap only |
| Notebook + Streamlit | Very fast | Fails "integrated platform" spirit, weak UX/navigation scoring | ❌ |
| Compute on request (API calls model live) | Always fresh | Slow endpoints, inconsistency risk between CSV and UI | ❌ (only the assistant computes on request) |

Challenge we accept: batch is not "monitoring in real time". We mitigate by (a) a `POST /pipeline/runs` endpoint that re-runs the whole chain in < 5 min, and (b) a documented path to incremental/streaming in §13.

---

## 4. Technology stack (with alternatives & trade-offs)

| Layer | Choice | Why | Alternatives considered | Why not |
|---|---|---|---|---|
| Language (data/ML/API) | **Python 3.11** | Team fluency; pandas/sklearn/LightGBM ecosystem | — | — |
| Dataframes | **pandas 2.x** | Universal, team-known | Polars | Faster but team less fluent; volume doesn't need it |
| Analytical store | **DuckDB 1.x (file)** | Embedded, zero-ops, columnar SQL, reads pandas directly, single file to hand over | PostgreSQL; SQLite; Parquet only | Postgres adds a server & migrations; SQLite slow on aggregates; Parquet-only lacks ad-hoc SQL for API |
| Operator state | **SQLite (stdlib)** | Tiny concurrent writes; keeps analytics immutable | Same DuckDB file | DuckDB single-writer lock conflicts with read-only API connections |
| ML (detector) | **LightGBM 4.x** + **scikit-learn** | Strong on tabular, small data, fast, gives feature contributions (`pred_contrib`) | XGBoost; RandomForest | Equivalent; LightGBM faster and native SHAP-style contributions |
| Unsupervised component | scikit-learn **IsolationForest** (S5 + rejected-alt baseline) | Standard, fast | Autoencoder/LSTM | Too little data (~1.9k merchant-days) |
| Forecasting (E1) | **statsmodels ETS (Holt-Winters, weekly seasonality)** | Prediction intervals, works on 54–74 points | Prophet; LightGBM quantile | Prophet heavy deps/slow install; quantile GBM needs more data |
| API | **FastAPI + Uvicorn + Pydantic v2** | Typed contracts, auto OpenAPI → generated TS types | Flask; Django | Flask lacks typing/OpenAPI; Django too heavy |
| Frontend | **React 18 + TypeScript + Vite** | Team fluency, component ecosystem, fast dev | Vue; Streamlit | Team prefers React; Streamlit weak navigation |
| Data fetching | **TanStack Query 5** | Caching, loading/error states for free | Redux Toolkit Query | More boilerplate |
| Routing | **React Router 6** | URL-persisted filters & deep links | — | — |
| Charts | **Recharts 2** | Declarative, React-native, enough for ≤ 2k points | Apache ECharts | ECharts better for huge series — not needed |
| Tables | **TanStack Table 8** | Headless, server pagination | AG Grid | Licence/weight |
| Styling | **Tailwind CSS 3** | Fast consistent UI without a design system | MUI | Heavier, opinionated |
| Types bridge | **openapi-typescript** | TS types generated from FastAPI OpenAPI — no drift | Hand-written types | Drift risk |
| LLM runtime (E2) | **Ollama** + `qwen2.5:7b-instruct` (fallback `llama3.1:8b`) | Local = data residency; tool-calling support; FR/EN capable | Cloud APIs; llama.cpp direct | Cloud breaks residency story; llama.cpp lower-level |
| Packaging | **Docker Compose** (+ native `make` path) | Guarantees the reproducibility audit on any OS | Native only | "Works on my machine" risk |
| Tests | **pytest**, **Vitest + Testing Library**, **Playwright** (1 smoke) | Standard | — | — |
| Lint/format | **ruff**, **eslint + prettier** | Fast, single-config | black+flake8 | ruff replaces both |

Deliberately **not** used: Kafka, Redis, Celery, Kubernetes, PostgreSQL, a vector DB, LangChain (the assistant uses ~150 lines of explicit tool-calling — easier to defend in Q&A).

---

## 5. Frontend architecture

**Structure (feature-oriented):**

```
frontend/src/
  api/            client.ts (fetch wrapper, problem+json), types.gen.ts (openapi-typescript), queries.ts (TanStack hooks)
  state/          filters.ts (URL <-> FilterState), format.ts (numbers, %, DZD, dates)
  components/     KpiCard, TrendChart, BaselineBandChart, HourlyHeatmap, FilterBar, CriticalityBadge,
                  ExplanationCard, EvidenceTable, DataTable, EmptyState, ErrorState, Skeleton
  pages/          OverviewPage, IncidentsPage (Triage), IncidentDetailPage, AnomaliesPage, AnomalyDetailPage,
                  MerchantsPage, MerchantDetailPage, TransactionsPage, ForecastPage, AssistantPage,
                  ModelReportPage, DataQualityPage, AboutPage (decision log + traceability)
  copy/           strings.ts (all UI copy; validated by wording test)
  App.tsx, routes.tsx, main.tsx
```

**Key decisions**
- **Filters live in the URL** (`?from=&to=&merchant=&category=&channel=`) → shareable deep links, back button works, every page reads the same `useFilters()` hook (FR-D5, FR-N1).
- **Server state only** via TanStack Query; no global client store needed.
- **Landing screen (from B2):** top row = 4 KPIs vs normal (tx count, value, rejection rate, active merchants) with colour-coded delta; left = *What first* ranked incident list (E3); right = network trend with anomaly markers; bottom = criticality distribution & channel breakdown. **One question answered: "What is wrong and what do I do first?"**
- **Criticality colours** consistent everywhere (Critical red, High orange, Medium amber, Low grey) with text labels (colour-blind safe).
- **Explanation card** standard layout: headline sentence → observed vs normal (big numbers) → top 3 factors → "What to do" → "Show the data" link.
- All user-facing copy centralised in `copy/strings.ts` to make the wording guard trivial.

## 6. Backend architecture

```
backend/satim/
  config.py              Settings (pydantic-settings, env-driven) + YAML loader for config/*.yaml
  wording.py             FORBIDDEN_TERMS, assert_clean(text), scrub(obj)
  pipeline/              (see component diagram) — pure functions on DataFrames, I/O only in ingest/store/export
  api/
    main.py              app factory, CORS, middleware (request id, timing), routers
    deps.py              get_db() read-only DuckDB connection per request, get_state_db()
    errors.py            ProblemDetail exception handlers
    schemas.py           Pydantic response/request models (contract source of truth)
    filters.py           FilterParams dependency → SQL WHERE builder (parameterised)
    repositories/*.py    one module per aggregate; SQL lives here only
    routers/*.py         thin HTTP layer
  assistant/             guardrails.py, tools.py, llm.py, fallback.py, service.py
config/
  cleaning.yaml          status/channel/category normalisation maps, amount rules
  detection.yaml         baseline windows, signal thresholds, ensemble weight, τ, criticality matrix (from B1)
  triage.yaml            grouping rules, ranking weights, owner/action matrix
  wording.yaml           forbidden & preferred vocabulary (from B4)
  holidays_dz_2026.csv   cited public holidays
```

Principles: pipeline stages are **pure** `DataFrame → DataFrame` functions (easy unit tests on fixtures); **all thresholds live in YAML** so business documents (B1, B4) change parameters, not code — this *is* the traceability mechanism.

### 6.1 AI engine design (the 25%)

**Unit of analysis:** merchant-day (fixed by labels) with hourly sub-features. A complete merchant × day **grid** is built from each merchant's first-seen day, so zero-activity days exist as rows (S4).

**Baseline ("normal reference") — past-only, robust, weekday-aware:**
- For each merchant-day, reference = median of the same metric over the previous 28 days, adjusted by the merchant's weekday factor (median ratio of weekday to overall, Algerian weekend Fri–Sat); spread = MAD × 1.4826.
- Days previously flagged with high rule scores are excluded from the reference window (prevents an outage from becoming "normal").
- **Cold start:** < 7 days own history → peer baseline (median of same-category merchants, scaled by the new merchant's observed level) and `confidence` reduced.
- **Network & peer ratios:** merchant ratio-to-baseline divided by network median ratio that day → separates merchant-specific issues from calendar-driven shifts (holidays).

**Detector = ensemble of two complementary scorers:**
1. **Rule/statistical signals S1–S9** (interpretable, generalise to unseen patterns), each scaled to [0,1]: robust z-scores of count/amount, binomial test on rejections, max silent gap vs usual active hours, cancellation spike, channel-level zero activity, multivariate profile distance (IsolationForest per-category, S5).
2. **LightGBM classifier** on *relative* features only (ratios, z-scores, deltas, gaps, rule scores, weekday, holiday, history length, network/peer ratios) — **no merchant id, no absolute volumes** → transfers to new merchants.

`anomaly_score = w · p_model + (1 − w) · max_k(signal_k)`, `w` tuned on validation (default 0.6). `is_anomaly = anomaly_score ≥ τ`, where τ maximises F1 **subject to episode precision ≥ 0.60** on validation (margin over the 0.40 cap). `signal_type` = argmax contributing signal; criticality from B1 matrix (signal × magnitude × merchant value tier).

**Validation protocol:** (a) time-forward split (train ≤ 10 Oct, validate 11–24 Oct); (b) rolling-origin 3 folds; (c) leave-merchants-out GroupKFold (simulates new merchants). Metrics: P, R, F1, FPR, PR-AUC, episode precision. **Rejected alternatives reported:** IsolationForest-only (unsupervised) and LightGBM-only (no rules); rules-only reported as the floor.

**Honest blind spots (documented in D2):** labels in train don't include holidays/new merchants/systemic outages; gradual drift is partially absorbed by a 28-day baseline; very low-volume merchants have wide intervals.

### 6.2 Explanation engine

Every anomaly stores an `evidence` JSON (metric, observed, reference, window, n days, hours affected, top channels) and up to 3 `anomaly_factors` (ranked by LightGBM contribution, falling back to rule magnitude). Text is generated by **templates per signal type**, filled only from evidence fields, e.g.:

> *"On Tue 3 Nov, M012 (Fuel) processed **14** transactions — usually about **210** on a Tuesday (**−93 %**). No transactions were recorded between **10:00 and 16:00**. Rejected payments rose to **38 %** (usually **4 %**), mostly on **POS**. Likely a terminal or connectivity interruption. **First action:** contact the acquiring bank's terminal support."*

**Proof of grounding:** (1) every number in the text is an evidence field (unit-tested: regex-extract numbers ⊆ evidence values); (2) "Show the data" opens the exact transaction filter that reproduces the observed value; (3) wording guard applies B4.

## 7. API architecture & endpoint contracts

REST, JSON, versioned under `/api/v1`, OpenAPI at `/api/v1/openapi.json`. Common filter params on list/aggregate endpoints: `from`, `to` (ISO dates), `merchant_id` (repeatable), `category`, `channel`, `status`. Pagination: `page` (1-based), `page_size` (≤ 200) → `{items, total, page, page_size}`. Errors: RFC 7807 `application/problem+json`.

| Method & path | Purpose | Response (abridged) |
|---|---|---|
| `GET /health` | liveness + DB/LLM status | `{status, db_run_id, llm: "up|down|disabled"}` |
| `GET /meta/filters` | filter options | `{merchants[], categories[], channels[], statuses[], date_min, date_max}` |
| `GET /overview/kpis` | KPI cards vs reference | `{tx_count, amount_sum, reject_rate, cancel_rate, active_merchants, deltas{...}, open_incidents{critical,high,medium,low}}` |
| `GET /overview/timeseries?metric=&granularity=day\|hour` | trend | `{points:[{t, value, baseline, lo, hi, anomaly_count}]}` |
| `GET /overview/breakdown?by=channel\|category\|merchant` | breakdown | `{rows:[{key, tx_count, amount_sum, reject_rate, anomalies}]}` |
| `GET /merchants?search=&sort=` | merchant list with health | page of `{merchant_id, category, health, last_anomaly_day, tx_7d, delta_7d}` |
| `GET /merchants/{id}` | profile | `{merchant_id, category, first_seen, is_new, value_tier, kpis, channel_mix}` |
| `GET /merchants/{id}/timeseries?metric=` | timeline with baseline band | as overview timeseries |
| `GET /merchants/{id}/hourly?from=&to=` | heatmap | `{cells:[{day, hour, tx_count, rejected}]}` |
| `GET /transactions` | paginated records | page of `{tx_id, ts, merchant_id, card_ref, amount, channel, status, category}` — **never PAN** |
| `GET /anomalies?criticality=&signal=&min_score=` | anomaly list | page of `AnomalySummary` |
| `GET /anomalies/{id}` | full explanation | `AnomalyDetail{..., explanation, evidence, factors[], incident_id, drilldown{transactions_query}}` |
| `GET /incidents?status=` | **ranked** triage queue | `[{incident_id, priority_rank, title, scope, n_merchants, impact_value, criticality, status, owner_team, first_action, acked}]` |
| `GET /incidents/{id}` | incident detail | `{..., members: AnomalySummary[], timeline[]}` |
| `POST /incidents/{id}/actions` | ack / note | body `{action: "ack"\|"note"\|"resolve", note?}` → `201 {id, at}` |
| `GET /forecasts?merchant_id=` | 7-day forecast | `{history[], forecast:[{day, yhat, lo80, hi80, lo95, hi95, alert}]}` |
| `GET /forecasts/backtest` | backtest metrics | `{rows:[{merchant_id, mase, mae, coverage80}]}` |
| `GET /model/report` | validation metrics, PR curve, rejected alts | `{models:[{name, precision, recall, f1, fpr, pr_auc, episode_precision}], pr_curve[], threshold, blind_spots[]}` |
| `GET /data-quality` | cleaning summary | `{rows_in, rows_out, issues:[{issue_type, action, count}]}` |
| `GET /pipeline/runs` / `POST /pipeline/runs` | run registry / trigger | `{run_id, status, started_at, ...}` / `202 {run_id}` |
| `GET /export/predictions` | download CSV | `text/csv` |
| `POST /assistant/ask` | E2 | body `{question, lang}` → `{answer, refused, reason?, evidence:[{label, value, link}], tools_used[], engine: "llm"\|"fallback"}` |
| `GET /reports/merchant-brief/{id}` | E4 brief | `{markdown, generated_at, evidence[]}` |

**Example contract — `AnomalyDetail`:**

```json
{
  "anomaly_id": "M012-2026-11-03",
  "merchant_id": "M012", "category": "Fuel", "day": "2026-11-03",
  "anomaly_score": 0.94, "is_anomaly": true,
  "signal_type": "S4", "signal_label": "Activity interruption",
  "criticality": "Critical", "confidence": 0.88,
  "primary_indicator": "tx_count", "observed": 14, "reference": 210, "deviation_pct": -93.3,
  "factors": [
    {"rank": 1, "factor": "max_gap_hours", "observed": 6, "reference": 1, "phrase": "No transactions from 10:00 to 16:00"},
    {"rank": 2, "factor": "reject_rate", "observed": 0.38, "reference": 0.04, "phrase": "Rejected payments 38% vs usual 4%"}
  ],
  "explanation": "On Tue 3 Nov, M012 (Fuel) processed 14 transactions — usually about 210 on a Tuesday (−93%). ...",
  "recommended_action": "Contact the acquiring bank's terminal support.",
  "owner_team": "Terminal & Network Support",
  "incident_id": "INC-2026-11-03-POS",
  "drilldown": {"merchant_id": "M012", "from": "2026-11-03", "to": "2026-11-03"}
}
```

## 8. Authentication & authorisation

**Decision [R]:** no login for MVP; the platform binds to `127.0.0.1` and is a local evaluation tool. Protection of sensitive data is **by construction**: `masked_pan` is replaced at ingestion by `card_ref = HMAC-SHA256(secret, masked_pan)[:12]`; the raw value is never stored, so no endpoint can leak it.
**Post-MVP:** `X-Role` demo toggle (operator/admin) enforced by a FastAPI dependency on `POST /pipeline/runs`; for production, SATIM SSO (OIDC) with RBAC (operator, analyst, supervisor, admin) and per-bank data scoping.

## 9. External services & integrations

| Integration | Mode | Failure behaviour |
|---|---|---|
| Ollama (local LLM) | HTTP `localhost:11434`, optional compose profile `llm` | Health shows `llm: down`; assistant uses deterministic fallback; UI shows "Basic mode" badge |
| Algerian holiday calendar | static CSV in repo, source cited (official journal / public calendar) | none (static) |
| None else | No cloud calls at runtime | — |

## 10. Security architecture

- **Data minimisation:** PAN tokenised at ingestion; HMAC secret from `.env` (`SATIM_PAN_SECRET`, generated by `make init`); `.env` git-ignored.
- **No PAN anywhere test:** regex for PAN-like patterns (`\d{4,}[\*Xx]{2,}\d{2,}` and 13–19 digit runs) scanned over DB string columns, API responses, CSV outputs, logs.
- **Wording guard:** `wording.yaml` forbidden terms (EN/FR/Darija transliterations: fraud, fraudulent, fraude, frauduleux, scam, theft, suspicious, suspect, criminal, …); enforced in explanation generation, assistant output, and a CI test over the built frontend bundle and API snapshot.
- **SQL safety:** repositories use parameter binding only; sort/group fields mapped through whitelists.
- **Read-only analytics:** API opens DuckDB with `read_only=True`.
- **LLM safety:** no text-to-SQL; only whitelisted tools with Pydantic-validated args; tool results contain aggregates and `card_ref` is excluded; prompt-injection resistance by treating data as data (merchant names etc. quoted), max tool calls = 3, timeout 20 s; post-check rejects answers containing numbers not present in tool evidence.
- **Network:** bind `127.0.0.1`; CORS restricted to the UI origin; security headers via nginx (CSP default-src 'self').
- **Supply chain:** pinned versions (`requirements.txt` with hashes optional, `package-lock.json`), no runtime downloads except optional Ollama model pull documented in README.

## 11. Error handling & failure recovery

| Failure | Handling |
|---|---|
| Missing/renamed input CSV or bad schema | Pipeline fails fast with clear message listing expected columns; exit code 2; served DB untouched |
| Dirty rows | Never crash: quarantined into `data_quality_issues` with reason |
| Stage exception mid-run | Run marked `failed` with stage name; temp DB deleted; previous `satim.duckdb` keeps serving |
| Template row with no data | Scored from zero-activity grid row; never missing in CSV (assert 711 rows, same order as template) |
| API query error | ProblemDetail `{type, title, status, detail, request_id}`; logged with request id |
| DB missing at API start | `/health` reports `db: missing`; UI shows "Run `make pipeline` first" screen |
| LLM down/slow | Fallback engine; never 5xx to user |
| Frontend | Error boundary per page; Query retries (1) for GET; skeleton & empty states |

## 12. Deployment architecture

```mermaid
flowchart LR
    DEV["Developer laptop"] -->|git clone| REPO["Repository"]
    REPO -->|make init| ENV[".env with PAN secret"]
    REPO -->|docker compose run pipeline| PIPE["pipeline container"]
    PIPE --> VOL[("volume ./data/processed")]
    REPO -->|docker compose up| API["api :8000"] & WEB["web :8080"]
    API --> VOL
    WEB --> API
    REPO -.->|docker compose --profile llm up| OLL["ollama :11434"]
```

- **One image** for api + pipeline (`backend/Dockerfile`, python:3.11-slim); **web** image multi-stage (node:20 build → nginx:alpine).
- `make reproduce` = `init → pipeline → verify` where *verify* recomputes SHA-256 of `outputs/y_pred_anomalies.csv` and compares to `outputs/y_pred_anomalies.sha256` committed at submission.
- Native path (no Docker): `make dev` runs `uvicorn` + `vite` (documented for the team; Docker path is the audit path).

## 13. Scalability & performance

**Now:** ~1.9k merchant-days; all endpoints are aggregate SQL over DuckDB — sub-50 ms. Pre-aggregated `merchant_daily`/`merchant_hourly` tables serve all charts; raw `transactions` hit only by the paginated table (indexed by merchant_id, day via sorted write).
**SATIM scale path (documented, not built):** thousands of merchants, millions tx/day → (1) swap DuckDB for ClickHouse or PostgreSQL+TimescaleDB behind the same repository interface; (2) incremental daily feature job (hourly micro-batch) instead of full recompute; (3) streaming ingestion (Kafka) feeding hourly features for intraday S4 detection; (4) model retraining weekly with drift monitoring. The merchant-day feature contract and API contracts stay unchanged.

## 14. Logging & monitoring

- Python `logging` with a JSON formatter; fields: `ts, level, logger, msg, run_id | request_id, stage, duration_ms`.
- Pipeline: per-stage timing and row counts persisted to `pipeline_runs.params/metrics`; visible on the Model Report / Data Quality pages.
- API: request-id middleware, access log with latency; `/health` used by Docker healthcheck.
- Model monitoring (in-product): score distribution per day, % flagged per day, network-level alert rate — shown on Model Report as a sanity check for drift and alert storms.
- No Prometheus/Grafana (unnecessary for local evaluation); listed post-MVP.

---

## 15. Architecture Decision Records (ADRs)

Each ADR doubles as a Decision Log seed (D4). Format: Context · Options · Decision · Consequences · What would change our mind.

**ADR-001 — Modular monolith with batch precompute**
Context: 48 h, static files, offline reproducibility audit. Options: microservices; streaming; on-request compute; monolith batch. Decision: monolith (pipeline + API in one Python package) with batch precompute. Consequences: simple, deterministic; not real-time. Change our mind if: organisers require live ingestion of new files during judging.

**ADR-002 — Python/FastAPI backend**
Context: ML in Python; need typed API. Options: Flask, Django, Node. Decision: FastAPI + Pydantic v2. Consequences: OpenAPI drives TS types. Change if: team lacks async familiarity (sync endpoints are fine too).

**ADR-003 — DuckDB as analytical store, SQLite for operator state**
Context: analytical queries, single machine, immutability of computed data. Options: PostgreSQL, SQLite only, Parquet. Decision: DuckDB file (read-only from API) + SQLite for acks/notes. Consequences: zero ops; single-writer handled via atomic swap. Change if: concurrent multi-user writes to analytics needed.

**ADR-004 — Merchant-day unit with hourly sub-features**
Context: labels and submission are merchant-day; interruptions are intraday. Decision: score merchant-day; derive `max_gap_hours`, `active_hours`, hourly profile distance. Change if: Client says partial-day interruptions are *not* anomalies (then S4 thresholds rise).

**ADR-005 — Hybrid detector (rules + LightGBM on relative features)**
Context: unseen test patterns; small labelled set. Options: supervised only; unsupervised only (IsolationForest); deep AE/LSTM; hybrid. Decision: hybrid ensemble; LightGBM sees only merchant-relative features. Consequences: interpretable, robust to new merchants; must tune `w`. Rejected alternatives evaluated and reported: IsolationForest-only, LightGBM-only. Change if: validation shows LightGBM-only dominates on leave-merchants-out folds too.

**ADR-006 — Precision-constrained threshold**
Context: episode precision < 0.40 caps the score; misses cost more than false alarms per B1 (to validate). Decision: τ maximising F1 s.t. validation episode precision ≥ 0.60. Change if: Client cost ratio indicates recall must dominate.

**ADR-007 — Robust weekday-aware past-only baseline with peer fallback**
Context: "normal reference" must be defensible; new merchants exist. Decision: 28-day trailing median × weekday factor, MAD spread, exclude flagged days, peer-category fallback < 7 days. Change if: EDA shows strong intra-month seasonality (e.g., salary days) → add day-of-month factor.

**ADR-008 — Template-based grounded explanations (no LLM)**
Context: explanations must be provably grounded. Options: LLM-generated, SHAP plots, templates. Decision: templates filled from evidence; factors from LightGBM contributions mapped to plain-language phrases. Change if: jury feedback prefers richer narrative → LLM may *rephrase* with a numbers-subset check.

**ADR-009 — React + TypeScript SPA (not Streamlit)**
Context: UX/navigation is 10% jury score. Decision: React SPA with URL-state filters. Consequence: more frontend work → dedicated frontend owner. Change if: team drops to ≤ 2 people.

**ADR-010 — Local LLM (Ollama) with whitelisted tools, no text-to-SQL**
Context: data residency & banking secrecy; reliability. Decision: Ollama + tool calling + deterministic fallback; refusals by guardrail. Change if: hardware can't run a 7B model at acceptable latency → use 3B model or fallback-only.

**ADR-011 — PAN tokenisation at ingestion instead of access control**
Context: never expose `masked_pan`; auth costs time. Decision: HMAC token `card_ref`; raw dropped. Consequence: distinct-card metrics preserved, nothing to leak. Change if: a use case needs PAN lookup (none identified).

**ADR-012 — Docker Compose as the audit path**
Context: auditors boot the platform from README. Decision: compose with `pipeline`, `api`, `web`, optional `ollama` profile; native path for dev. Change if: venue machines lack Docker → native path documented and tested too.

**ADR-013 — Thresholds and business rules in YAML config**
Context: B1–B4 must change product parameters (traceability). Decision: `config/detection.yaml`, `triage.yaml`, `wording.yaml` are the single place business documents act on; About page renders the traceability table from them. Change if: none — this is a scoring requirement.
