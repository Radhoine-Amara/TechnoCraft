# Frontend guide for C

From: B (backend). Date: 2026-11-27. Replaces all earlier handoff notes.

**You own everything in `frontend/`. B owns the backend** and will not change your files without asking.

## 1. Where things stand
Your last work is merged: forecasts, merchant report, compliance badge, replay, traceability and URL
state work against the real API. All six screens were checked at desktop and phone width. B also added
readable labels for peer-group references (`BASELINE_LABELS`, `benchmarkBadge`, `benchmarkNote` in
`lib/format.js`).

Your next work has two parts: **small fixes** (section 4) and **screens for the new features**
(section 5).

## 2. Setup
1. `git checkout main && git pull`
2. Backend: `docker compose up --build -d` → API on `http://localhost:8000`, dashboard on
   `http://localhost:8080`.
3. Development: `cd frontend && npm ci && npm run dev` → `http://localhost:5173`.
4. Before every pull request: `npm run lint`, `npm run build`, click through the screens you touched on a
   wide and a phone-sized window.
5. Docker version of your change: `docker compose up --build -d web`.

## 3. Rules
- One branch and one small pull request per task. Never push to `main`.
- Screen text follows the vocabulary list in `config/wording.yaml`.
- Never display or log a card number. Show `card_ref` only.
- Numbers come from the API. Nothing hard-coded.
- Every panel has loading, empty and error states. API errors are
  `{type, title, status, detail, request_id}`; show `detail`.
- Fixed package versions, no new library without telling B why.

## 4. Fixes on existing screens
| # | Problem | Done when |
|---|---|---|
| F1 | "Show me the payments" is lost on reload: the address keeps `anomaly_id` but not the filter, so all payments appear | Reload shows the same filtered payments |
| F2 | Merchant Detail (period, channel, status) and Anomalies filters are not kept in the address | Reload and the Back button restore them |
| F3 | A hand-typed `?as_of=abc` shows several "Unprocessable Entity" errors; a date outside the data still says "Replaying as of …" | An invalid or out-of-range date is removed from the address and the latest data is shown |
| F4 | Optional: the bundle is over 500 kB (warning only) | |

## 5. New screens

The API below is the **agreed shape**. B builds it in the order listed; until an endpoint is merged,
build against a local mock with these examples. When it is merged it appears in `frontend/openapi.json`
and `docs/api-changelog.md`. Any change to a shape will be told to you first.

| Order | Feature | Your screen | Rough hours |
|---|---|---|---|
| N1 | Login and roles | Sign-in box, user menu, hidden admin controls | 2–3 |
| N2 | Live data and alerts | Live screen and pop-ups | 4–5 |
| N3 | CSV upload | Upload panel on the Live screen | 1 |
| N4 | Calendar | Calendar screen and "Explained by event" badge | 3–4 |
| N5 | Report page | Report builder | 3 |
| N6 | Email and SMS | Contacts and message log | 2 |

If time runs short, N1–N3 come first and N6 is dropped first.

### N1. Login and roles — **backend live**
| Role | Who | Can do |
|---|---|---|
| operator | nobody signed in | Read everything, mark alerts as seen, Ask SATIM |
| manager | one per merchant category | Also acknowledge and annotate incidents, and manage events and contacts, of **their category** |
| supervisor | one | Everything, including upload, live controls, holidays and Re-run Pipeline |

```
POST /api/v1/auth/login     {username, password}
  200 {token, expires_at, user: {username, role: "supervisor"|"manager", category: string|null}}
  401 wrong username or password        429 too many attempts, wait one minute
GET  /api/v1/auth/me        200 user          401 not signed in or expired
POST /api/v1/auth/logout    204
```
- Send `Authorization: Bearer <token>` on protected calls.
- Keep the token in `sessionStorage`. On any 401, sign out and show the sign-in box.
- Hide or disable what the role cannot do. The server refuses it anyway (403).
- **`POST /pipeline/runs` now requires the supervisor.** The "Re-run Pipeline" button fails with 401
  until you send the token, so do this first.
- Usernames: `supervisor`, and `manager.telecom`, `manager.electronics`, `manager.food`,
  `manager.groceries`, `manager.health`, `manager.retail`, `manager.travel`. Demo passwords: `supervisor`
  for the supervisor; each manager's is the word after the dot (`manager.food` → `food`). Do not write
  them into the frontend code.

**Done when** each role sees only its own controls and an expired session signs out cleanly.

### N2. Live data and alerts — **backend live**
A new **Live** tab, clearly labelled "Live". Official screens do not change.

```
GET /api/v1/live/status
  {current_day: "2026-10-25"|null, last_received_at, payments_today, payments_total, closed_through,
   open_alerts}
GET /api/v1/live/anomalies        (live now: results of the days that have ended)
  {closed_through, items: [{anomaly_id, merchant_id, day, signal_type, signal_label, criticality,
                            anomaly_score, explanation, recommended_action, owner_team}]}
GET /api/v1/live/merchants        (latest live day; expected_today is for the whole day)
  {day, items: [{merchant_id, category, payments_today, expected_today, declined_rate,
            state: "normal"|"warning"|"confirmed"}]}
GET /api/v1/live/transactions?page=&page_size=
  {items: [{ts, merchant_id, card_ref, amount, amount_valid, channel, status, category}], total, page,
   page_size}
GET /api/v1/alerts?since_id=0&status=open|all&page_size=50
  {items: [{alert_id, seq, created_at, updated_at, merchant_id, category, day, signal_type,
            signal_label, level: "confirmed"|"early_warning"|"day_result"|"cleared", criticality,
            message, explanation, recommended_action, owner_team, acked}], last_id}
  One alert per merchant-day, updated in place: pop up again when the same alert_id comes back with a
  new level. Do not pop up `cleared`; show it as "back to normal".
POST /api/v1/alerts/{alert_id}/ack        201 {alert_id, at}          (no sign-in needed)
POST /api/v1/live/days/close              supervisor: ends the current day
POST /api/v1/live/reset                   supervisor: empties the live data
```
| `level` | Show as | Meaning |
|---|---|---|
| `confirmed` | red | Surge in payment numbers: the day will be flagged |
| `early_warning` | amber | Declines, cancellations or amounts: may return to normal |
| `day_result` | by criticality | Final result when the day ends, including drops and silence |
| `cleared` | grey | A warning whose day ended without a flag |

- Live screen: status strip, current alerts, merchants of today (observed against expected), latest
  payments. Poll every 3 seconds, and stop when the tab is hidden.
- Pop-ups, on every screen: poll `/alerts?since_id=<last_id>`. One pop-up per new alert, never repeated,
  at most 3 at once then "and N more". Clicking opens the alert with explanation and action. Do not show
  old alerts on first load.
- Supervisor controls: "Close day" and "Reset live data" (ask for confirmation).
- Empty state: "No live data received yet."

**Done when** a new alert pops up within a few seconds and reloading does not show it again.

### N3. CSV upload (supervisor) — **backend live**
```
POST /api/v1/live/upload      Content-Type: text/csv      body = the file text
  202 {accepted: n, rejected: [{row, reason}], current_day, new_alerts: n}
  401 not signed in   403 not the supervisor   413 file too large   422 not UTF-8, empty or wrong columns
  `row` is the data line number from 0 (header excluded). Send the file text as the request body.
```
Columns: `merchant_id, masked_pan, transaction_date, amount, payment_channel, transaction_status,
merchant_category` (same as the official files). Maximum 5 MB.
- File picker, progress, summary, and the first 20 rejected rows with reasons.
- **Never preview the file contents on screen**: it contains card values.

### N4. Calendar — **backend live**
```
GET    /api/v1/calendar?from=&to=
  {items: [{event_id, name, kind: "fixed_holiday"|"holiday"|"event", start_day, end_day,
            scope: "network"|"category"|"merchant", scope_value: string|null,
            expected_effect: "higher"|"lower"|"none", created_by, created_at, editable: bool}]}
POST   /api/v1/calendar        {name, kind: "holiday"|"event", start_day, end_day, scope, scope_value,
                                expected_effect}                                   201 item
PUT    /api/v1/calendar/{event_id}      same body
DELETE /api/v1/calendar/{event_id}      204
```
- Month view; click a day or a range to add. Fixed holidays are shown and cannot be edited.
- Managers can only choose their category or a merchant in it. Moving holidays (Eid and others) are added
  by the supervisor. Show who created each entry.
- Anomalies and incidents will gain `explained_by: [{event_id, name}]` and `original_criticality`.
  Show the badge "Explained by event: <name>" and, when different, "was High". Never hide the item.

### N5. Report page (new tab next to Governance) — **backend live**
```
GET /api/v1/reports/summary?scope=network|category|merchant&value=&from=&to=&detail=summary|detailed
  {scope, value, window: {start, end}, generated_at, detail, kpis,
   sections: [{id: overview|merchants|anomalies|incidents|outlook|notes, title, items: [string]}],
   incidents: [...], anomalies: [...]}            // anomalies only when detail=detailed
GET /api/v1/reports/summary.csv?scope=&value=&from=&to=     file download (one row per flagged day)
  Default period: the last 30 data days. 422 / 404 errors carry a readable `detail`.
```
- Choose scope, value, period and detail → preview → "Save as PDF" (reuse the print view of
  `MerchantReportModal`) and "Download CSV". Open to everyone; a manager's category is preselected.

### N6. Email and SMS (signed in) — **backend live**
```
GET    /api/v1/contacts
  {items: [{contact_id, name, email_masked, phone_masked, category: string|null,
            channels: ["email","sms"], min_criticality: "Critical"|"High"}]}
POST   /api/v1/contacts   {name, email, phone, category, channels, min_criticality}     201
DELETE /api/v1/contacts/{contact_id}      204
GET    /api/v1/notifications?page=
  {mode: "dry_run"|"smtp", items: [{id, created_at, channel, to_name, to_masked, category, alert_id,
            merchant_id, day, subject, body, status: "simulated"|"sent"|"failed"}], total, page,
   page_size}
POST   /api/v1/contacts/{contact_id}/test      a "Send test" button; returns the messages written
```
- A manager sees and edits only their category; the supervisor sees all.
- Show a clear note when `mode` is `dry_run`: "Test mode: messages are listed, not sent." SMS is always
  simulated.
- Never show a full email address or phone number after saving.

## 6. Demo and questions
To feed the Live screen while you build it, run the replay (README, "Live demo"): it sends test days hour by
hour through the API, so alerts appear as in the demo.

Rehearse: sign in as supervisor → Live → payments arrive → pop-up → open it → add an event → the badge
appears → create a report. Be ready to explain why live results are separate from the official ones, and
why a drop is only confirmed at the end of a day.
