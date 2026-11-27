# Design: live data, roles, calendar, report page and alerts

Date: 2026-11-27. Status: **approved by the project owner** (passwords changed at approval, see Design 1).
API shapes: `docs/handoffs/guide-C.md` §5 (single source until each endpoint is live).

## Intent
SATIM mentors asked how data can arrive live, to be alerted on anomalies, to manage holidays and events,
and to get reports. Add these without changing the graded, reproducible results.

## Goals and non-goals
- Goals: a live path through an API (plus CSV upload), pop-up alerts, roles, an event calendar, a report
  page, email (real or simulated) and simulated SMS.
- Non-goals: hourly detection of drops, user management screens, sending real SMS, changing detection
  thresholds, the parked data questions (contactless limit, negative amounts).
- Anti-goals: anything that changes `y_pred_anomalies.csv`, the official database or the audit path.

## Constraints
No card number stored, logged or echoed in errors. Vocabulary policy on every message. Parameterised SQL.
Settings in `config/*.yaml`, secrets in `.env`. No new dependency unless justified.

## Approaches for live detection
| Option | Trade-off |
|---|---|
| Results only at day end | Smallest; nothing visible during the day |
| **Early warnings plus day end (chosen)** | Visibly live with today's detection rules; drops wait for day end |
| Hourly detection of drops too | New expected-by-hour logic, more false alarms |

## Design
1. **Accounts** (built first, because upload and live controls need it). Eight users from `config/users.yaml`
   (name, role, category). One password per account (owner's decision): demo default `supervisor`, and for
   each manager the word after the dot; replaceable with `SATIM_PASSWORDS` in `.env`; compared as `scrypt`
   hashes in memory. Random session tokens in
   memory, 8 hours, ended by a restart. Five failed logins lock the name for a minute.
   The server checks role and category on every write (401 / 403) and records who did what. CORS gains
   `PUT`, `DELETE`, `Authorization` and `X-API-Key`.
2. **Live store.** A separate writable database (`live.sqlite`). The official DuckDB stays read-only and is
   only read for the training history (days up to `live.history_end`, 24 Oct 2026). Live accepts later
   days only; days before the first live day are not counted as silent.
3. **Ingest.** `POST /live/transactions` with `X-API-Key`, at most 1,000 payments; CSV upload for the
   supervisor feeds the same function. The pipeline's own cleaning rules apply; the card value is replaced
   by `card_ref` before anything is written. Exact duplicates are ignored.
4. **Detection.** The unchanged detector and threshold run on history plus live days.
   - During a day: `confirmed` for a payment-count surge (the count can only rise, so the day's final
     score cannot fall below it); `early_warning` for declines, cancellations and amounts.
   - A day closes when a later day's payment arrives or the supervisor closes it: every signal is then
     judged (`day_result`). A late payment re-scores its day and updates its alerts.
5. **Alerts.** One per merchant-day (changed at build time from one per signal: an anomaly is a merchant-day), updated in place with a change number; read by polling `since_id`. Warnings of an ended day without a flag become `cleared`.
6. **Calendar.** Fixed holidays as month-day rules in config; other entries in SQLite. Applied when results
   are read: an event with a matching effect lowers criticality one level and adds "Explained by event".
   `higher` matches payment-count surges only (not amounts, decided at build time), `lower` matches drops
   only; silence, declines, cancellations and amounts are never softened. Scores, flags and ranking inputs in the official database are untouched.
7. **Report page.** The merchant report logic generalised to network, category or merchant and any period.
8. **Messages.** Outbox in SQLite; `dry_run` by default, SMTP optional; SMS always simulated. Critical and
   High only; managers receive their category; aggregates only.

## Acceptance
- `make verify` prints `MATCH` after every step; no new row appears in the official database.
- Streaming official test days through the API gives the same flags as the official file for those days.
  Any difference is reported, not hidden.
- No response, log or error contains a card value; a role cannot write outside its limits.

## Build order and rough backend hours
Accounts 3–5 · Live 9–11 · Calendar 3–4 · Report 2–3 · Messages 2–3. Total 19–26.

## Left to the builder
Table layouts, module names, polling limits.
