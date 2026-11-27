# Guide for C: dashboard

From: B (backend). Date: 2026-11-27. Checked against `main` at `83c41fe`.
This adds to `notes-for-C.md`.

## Where things stand
Command Center, Anomalies, Merchant Detail, Payments, Network Explorer, Governance and Ask SATIM work
against the real API. **Five backend features are finished but have no screen**, so the jury cannot see
them. Extensions are worth 17% and dashboard clarity 10%. All APIs below are live and tested.

## Setup
1. `git checkout main && git pull` (B changed several of your files; see `notes-for-C.md`).
2. Start the backend: `docker compose up --build -d` (API on `http://localhost:8000`).
3. `cd frontend && npm ci && npm run dev` → `http://localhost:5173`.
4. Before a pull request: `npm run lint`, `npm run build`, and click through every screen.
5. To see your change in the Docker version: `docker compose up --build -d web`.

Contract: `frontend/openapi.json`. Explanations of each field: `docs/api-changelog.md`.
API errors are `{type, title, status, detail, request_id}`.

## Rules
- Work on a branch and open a pull request. Do not push to `main`.
- Never use any word listed in `config/wording.yaml` in screen text.
- Never display or log a card number. Show `card_ref` only.
- Numbers come from the API. Do not hard-code results.
- Every new panel needs loading, error and empty states.

---

## Task 1: 7-day outlook (priority 1)
`GET /api/v1/forecasts?merchant_id=&history_days=` (no `merchant_id` = whole network)
```
{ merchant_id, model, fallback_reason, interval_level: 0.9,
  history:  [{day, value, is_anomaly, is_holiday}],
  forecast: [{day, yhat, lo, hi, is_holiday, holiday_name}] }   // 7 rows
```
- Chart: history line, dashed forecast line, shaded band from `lo` to `hi` labelled "90% range". Mark
  flagged days and holidays.
- Put it on Command Center (network) and Merchant Detail (that merchant).
- If `model` is `seasonal_naive`, show `fallback_reason`.
- `GET /api/v1/forecasts/backtest` returns `{network, all_merchants, rows[]}` with `mape, wape, coverage,
  baseline_mape, baseline_wape`. Show it on Governance: "average error X%, simple baseline Y%".
  `mape` and `wape` are already percentages; `coverage` is 0–1.

**Done when** both charts show real data and match the API values.

## Task 2: merchant report as PDF (priority 1)
`GET /api/v1/reports/merchant-brief/{merchant_id}`
```
{ merchant_id, category, generated_at, window: {start, end},
  sections: [{id: overview|anomalies|incidents|outlook|notes, title, items: [string]}],
  kpis, incidents, evidence, outlook }
```
- Button "Merchant report" on Merchant Detail → a printable view that renders `sections` in order, then
  `window.print()` ("Save as PDF"). No new library is needed.
- Add a print stylesheet: light background, no header or buttons, no cut-off text.

**Done when** the saved PDF is readable on A4 for two different merchants.

## Task 3: compliance badge (priority 1)
The header badge "Card Numbers Tokenized • Local-Only" is fixed text (`components/Header.jsx`).
`GET /api/v1/meta/compliance`
```
{ timestamp, checks: [{name, passed, endpoints_scanned, hits_count}], limitations: [string] }
```
- Green only if every check passed; red otherwise; grey while loading or if the call fails.
- Click opens the checks, the time of the scan and the `limitations`.
- The first call takes a few seconds; the result is cached for 5 minutes.
- The badge is hidden below the `xl` width; keep a small version visible.

## Task 4: historical replay (priority 2)
- Add a "View as of" date picker (between `date_min` and `date_max` from `GET /meta/filters`).
- Send `as_of=YYYY-MM-DD` to `/overview/*`, `/incidents`, `/incidents/{id}`, `/anomalies`,
  `/anomalies/{id}`, `/merchants*` and `/transactions`.
- Show a clear banner "Replaying as of …" with a "Back to latest" button.
- The period filter must be computed back from `as_of`; `from` later than `as_of` returns 422.
- Forecasts, the merchant report and operator actions are **not** replayed: hide them or label them
  "latest run".

**Demo idea:** pick a date when an incident was Active, then return to latest to show it Recovered.

## Task 5: traceability view (priority 2)
`GET /api/v1/meta/traceability` →
`{run_id, submission_sha256, submission_file_sha256, submission_matches_run,
requirements: [{id, title, endpoints[], tests[]}]}`
- On Governance: a "submission matches this run" indicator and a requirement table.

## Task 6: filters in the URL (priority 2)
Filters and the current screen live only in React state, so a reload returns to Command Center. The
requirements say filters persist in the URL. Put `view`, `merchant_id`, `anomaly_id` and the filters in
the query string, and restore them on load and on the browser Back button.

## Task 7: polish (priority 3)
- Anomaly scores show `1.00` on many rows. Show the criticality and the observed-against-usual text first.
- `src/lib/guardrail.js` answers some Ask SATIM questions in the browser and still has Arabic/Darija
  patterns. The API already refuses these, and the assistant is now English and French only, so remove the
  file and its use, then test the refusals.
- `package.json` uses `^` ranges; the project rule is fixed versions (use the versions in
  `package-lock.json`).
- Bundle over 500 kB: a warning only.
- Later, if A adds peer groups: `benchmark` gains `peer_category_channel` and `peer_category`.

## Ask SATIM
It is connected (`AskSatimDrawer.jsx`). Restyle freely, but keep the 2-minute timeout and the
"model not running" message (503).

## Be ready to explain in Q&A
What an operator sees in the first 10 seconds and why it is ordered that way (D's B2 document), the path
from an incident to its payments, and what the compliance badge does and does not check.
