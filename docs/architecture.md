# Architecture

SATIM Payment Anomaly Intelligence, as built. The original design is in
`docs/design/02-architecture.md`, and the decisions behind this version are in `docs/decision-log.md`
(DL-001, DL-002, DL-010, DL-011, DL-014 to DL-022 and the engine's MD-01 to MD-10).

## Overview

```mermaid
flowchart TB
    raw["data/raw/*.csv<br/>(official files, read-only)"] --> pipe
    subgraph pipe["Pipeline: make pipeline / pipeline container"]
        direction TB
        ingest["ingest + clean"] --> privacy["privacy:<br/>card number → card_ref token"]
        privacy --> features["merchant-day grid + calendar"]
        features --> detect["detector + scoring<br/>(threshold S*)"]
        detect --> explain["explanations"]
        detect --> export["submission CSV<br/>+ SHA-256"]
        detect --> outlook["7-day outlook<br/>+ backtest"]
    end
    pipe -- "atomic swap" --> duck[("DuckDB<br/>satim.duckdb")]
    export --> csv["outputs/<br/>y_pred_anomalies.csv"]
    duck -- "read-only,<br/>per request" --> api
    subgraph api["API: FastAPI /api/v1"]
        direction TB
        repos["repositories<br/>(parameterised SQL)"] --> triage["incidents + ranking<br/>(computed on read, as_of)"]
        routers["routers + Pydantic schemas"]
    end
    api <--> sqlite[("SQLite<br/>operator state: actions, calendar,<br/>contacts, messages, schedules")]
    sender["Payment system<br/>(X-API-Key)"] -- "POST /live/transactions" --> api
    api <--> live[("SQLite<br/>live payments + alerts")]
    api -. "email (SMTP) or dry run" .-> mail["Contacts"]
    web["Dashboard: React<br/>(nginx in Docker)"] -- "/api" --> api
```

The official files go through the batch pipeline only. Live payments arrive through the API, are
cleaned with the same rules and checked by the same engine against DuckDB history, and are kept in
their own SQLite file, so they never change the submission.

## Components

| Part | Where | Role |
|---|---|---|
| Pipeline | `backend/satim/pipeline` | Cleans the official files, replaces card numbers with a keyed token, builds the merchant-day grid, scores every merchant-day, writes explanations, the submission CSV, the 7-day outlook and every table to DuckDB |
| Incidents | `pipeline/incidents.py` | Pure functions: groups flagged days into incidents, tracks recovery, ranks them (DL-010). Called by the API on read |
| Outlook | `pipeline/forecast.py` | Holt-Winters with a 90% interval, seasonal-naive fallback, rolling-origin backtest (DL-011) |
| Store | `pipeline/store.py` | Writes a new DuckDB file and swaps it in; refuses any `masked_pan` column |
| Criticality | `pipeline/impact.py` | Money at risk against the usual same weekdays → Critical / High / Medium / Low (DL-021) |
| API | `backend/satim/api` | REST API under `/api/v1`, read-only on DuckDB; OpenAPI at `/api/v1/openapi.json` |
| Accounts | `api/accounts.py`, `api/security.py` | Supervisor and one manager per category; bearer tokens (8 h), lockout after 5 failures. Reading needs no sign-in; changes do |
| Operator store | `api/actions.py` and the stores below | SQLite file for acknowledgements and notes (with who did them), plus calendar entries, contacts, messages and report schedules. DuckDB is never written by the API |
| Live data | `backend/satim/live` | `POST /live/transactions` (API key) or CSV upload; same cleaning and engine; early warnings during the day, confirmed or cleared at day end; replay tool |
| Calendar | `api/calendar.py` | Holidays and events; an expected rise or fall lowers criticality one level and is shown as the reason |
| Notifications | `api/notifications.py` | Alert contacts and a message log; email via SMTP or dry run, SMS simulated |
| Merchant contacts | `api/merchant_contacts.py` | Who to call at each merchant; managers edit their own category; CSV upload |
| Report page and schedules | `api/repositories/summary.py`, `api/report_schedules.py` | Network, category or merchant report (screen, CSV, print); emailed every N days |
| Dashboard | `frontend/` | React app; its API types come from `frontend/openapi.json` |
| Configuration | `config/*.yaml` | Every threshold, weight, label and requirement map; no business rule is hard-coded |

## Data flow and guarantees

| Guarantee | How | Checked by |
|---|---|---|
| Card numbers never stored or served | Tokenised right after cleaning; store refuses the column; responses rounded and scanned | `test_no_pan_anywhere`, `test_store_refuses_pan_column`, `GET /meta/compliance` |
| No forbidden vocabulary | Wording guard on generated text; every response scanned | `test_api_responses_have_no_pan_or_forbidden_words`, `GET /meta/compliance` |
| Reproducible submission | Fixed seed, sorted output, `%.6f`, LF line endings | `make verify`, `make docker-verify` |
| The API never changes analytics data | DuckDB opened `read_only=True` per request; actions go to SQLite | `test_api_never_writes_duckdb`, `test_ack_persists_and_does_not_touch_duckdb` |
| A failed run never breaks the dashboard | New file + atomic swap; one pipeline run at a time (409) | `test_atomic_swap_keeps_old_db_on_failure`, `test_second_pipeline_run_conflict_409` |
| Replay without look-ahead | `as_of` caps every query; the detector only uses earlier days | `test_deleting_data_after_as_of_changes_nothing`, `test_no_look_ahead` |
| Requirements traced to tests | `config/traceability.yaml`, checked for existence | `GET /meta/traceability`, `test_every_traced_endpoint_and_test_exists` |

## API surface

| Area | Endpoints |
|---|---|
| Meta | `/health`, `/meta/filters`, `/meta/compliance`, `/meta/traceability` |
| Overview | `/overview/kpis`, `/overview/timeseries`, `/overview/breakdown` |
| Merchants | `/merchants`, `/merchants/{id}`, `/merchants/{id}/timeseries`, `/merchants/{id}/hourly` |
| Records | `/transactions`, `/anomalies`, `/anomalies/{id}` |
| Triage | `/incidents`, `/incidents/{id}`, `POST /incidents/{id}/actions` (signed in) |
| Outlook and reports | `/forecasts`, `/forecasts/backtest`, `/reports/merchant-brief/{id}`, `/reports/summary`, `/reports/summary.csv` |
| Evaluation | `/model/report`, `/data-quality`, `/export/predictions` |
| Runs | `GET /pipeline/runs`, `POST /pipeline/runs` (supervisor) |
| Assistant | `POST /assistant/ask` (local model, read-only tools, checked answers) |
| Accounts | `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` |
| Live data | `GET, POST /live/transactions`, `POST /live/upload`, `POST /live/days/close`, `POST /live/reset`, `/live/status`, `/live/merchants`, `/live/anomalies` |
| Alerts | `/alerts` (polled with `since_id`), `POST /alerts/{id}/ack` |
| Calendar | `GET, POST /calendar`, `PUT, DELETE /calendar/{id}` |
| Contacts and messages | `GET, POST /contacts`, `DELETE /contacts/{id}`, `POST /contacts/{id}/test`, `/notifications` |
| Merchant contacts | `GET, PUT, DELETE /merchants/{id}/contact`, `POST /merchant-contacts/upload` |
| Scheduled reports | `GET, POST /report-schedules`, `DELETE /report-schedules/{id}`, `POST /report-schedules/{id}/send` |

Contract changes for the dashboard are listed in `docs/api-changelog.md`.

## Deployment

```mermaid
flowchart LR
    user["Browser"] -- "127.0.0.1:8080" --> web["web<br/>nginx 1.27.5"]
    web -- "/api" --> api["api<br/>uvicorn, uid 10001"]
    user -. "127.0.0.1:8000<br/>(API docs)" .-> api
    pipeline["pipeline<br/>(runs once)"] --> vol[("volumes:<br/>processed, outputs,<br/>actions (operator state + live)")]
    api --> vol
    raw["./data/raw (read-only)"] --> pipeline
    raw --> api
```

- `docker compose up --build` builds the images, runs the pipeline once, starts the API when the pipeline
  has succeeded, and starts nginx when the API is healthy.
- `docker compose run --rm verify` re-runs the pipeline in a temporary folder and compares the CSV
  SHA-256 with the committed one.
- The native path (`make venv`, `make reproduce`, `make api`, `npm run dev`) gives the same results
  without Docker.

## Limits

- The official files are batch only: new files need a pipeline run (a few seconds, or
  `POST /pipeline/runs`). Live payments are checked as they arrive, but only for days after the history.
- Single machine and localhost only. Sign-in uses demo passwords (replaceable with `SATIM_PASSWORDS`)
  and tokens kept in memory, with no TLS, so it must not be exposed on a network as it is.
- SMS is simulated; email is a dry run unless SMTP settings are given.
- Forecasts and the merchant brief always reflect the latest run, not `as_of`.
- Ask SATIM needs Ollama with `qwen2.5:7b-instruct` on the same machine. Its answers are checked
  for numbers, card data, wording and language, but not for every possible reasoning error
  (DL-015).
