# Notes for C (frontend)

From: B (backend). Date: 2026-11-27.
Found by running the dashboard against the API in a browser. The project owner asked for all fixes, so B
changed a few frontend files. Please pull branch `fix/dashboard-e2e` (or `main` once merged) before your
next change.

## Changed in `frontend/src`
| File | Change | Why |
|---|---|---|
| `pages/TransactionsPage.jsx` | Payment times use `fmtTimestamp`; drill-down banner shows a date range | Times were shown one hour early and labelled UTC |
| `lib/format.js` | `EVIDENCE_LABELS`; comment on when to use `fmtIsoDateTime` | Payment times have no timezone. Only run and action times do. |
| `pages/AnomaliesPage.jsx` | Evidence panel shows labelled, relevant fields only | It showed internal names such as "dow name" |
| `components/IncidentQueue.jsx`, `IncidentDetailDrawer.jsx` | Show `group_label` | Showed codes such as `pos` |
| `components/ui.jsx`, `IncidentQueue.jsx` | `min-w-0`; action text wraps on small screens | Command Center and Anomalies scrolled sideways on a phone |
| `pages/CommandCenter.jsx`, `NetworkExplorer.jsx` | Note under merchant lists when channel or status is filtered | Explains which figures the filter affects |

## API changes
See `docs/api-changelog.md`, "Fixes after the first dashboard run".

## Still open (yours to decide)
- **Header badge** "Card Numbers Tokenized • Local-Only" is fixed text. `GET /meta/compliance` (coming) can
  drive it from real checks.
- **Scores** show `1.00` for many rows, so sorting by score says little. Consider showing the rarity text
  from the evidence instead.
- **Ask SATIM** is now connected (B changed `AskSatimDrawer.jsx` and added `askSatim` in `api/client.js`):
  - it shows a busy indicator, the answer and its evidence;
  - it uses a 2-minute timeout;
  - a 503 shows "model not running".
  Restyle it freely, but keep the timeout.
- `package.json` uses `^` version ranges; the project rule is fixed versions.
- The bundle is over 500 kB (a build warning only).
