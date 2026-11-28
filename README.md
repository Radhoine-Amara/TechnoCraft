# TechnoCraft — SATIM Payment Anomaly Intelligence

Operational anomaly detection on merchant card-payment activity (TECHNOCRAFT 2026 · ENSIA × SATIM).
The repository contains:
- the **anomaly engine**: `backend/satim/pipeline` (detection, explanations, submission CSV);
- the **incident triage and 7-day outlook**: `pipeline/incidents.py`, `pipeline/forecast.py`;
- the **REST API**: `backend/satim/api`, read-only on the pipeline's DuckDB file;
- the **dashboard**: `frontend/` (React, Vite).

Design documents live in `docs/design/` (discovery and requirements, architecture, roadmap, the
modeling plan and the work plan). The engine's own documentation is **`docs/model-architecture.md`**
(formulas, validation results, rejected alternatives, blind spots) and the modeling report
`docs/satim-modeling-report.pdf`. Decisions are in `docs/decision-log.md`. API contract changes for the
dashboard are listed in `docs/api-changelog.md`; notes between team members are in `docs/handoffs/`.

## Reproduce the predictions

Requirements: Python ≥ 3.11 and `make`.

**Step 1 — put the official data in `data/raw/`.** The four files are not stored in git (licence
pending). Copy them there unchanged:

`X_train_transactions.csv`, `y_train_labels.csv`, `X_test_transactions.csv`, `y_pred_template.csv`

```bash
make venv        # backend/.venv with pinned dependencies
make reproduce   # init (.env + PAN secret) → data (checks data/raw/) → pipeline → verify
```

Output: `outputs/y_pred_anomalies.csv` (711 rows, template order) and `outputs/y_pred_anomalies.sha256`.
`make verify` re-runs the pipeline in a temp directory and must print `MATCH`.

## Run everything with Docker

Requirements: Docker with Compose v2, the four official files in `data/raw/`, and a `.env` file with a
secret (`make init`, or copy `.env.example` to `.env` and set `SATIM_PAN_SECRET` to a long random value).

Without `make` (for example on Windows), create `.env` in PowerShell:

```powershell
Copy-Item .env.example .env
$s = -join ((1..64) | ForEach-Object { '{0:x}' -f (Get-Random -Maximum 16) })
(Get-Content .env) -replace '^SATIM_PAN_SECRET=.*', "SATIM_PAN_SECRET=$s" | Set-Content .env
```

Then start everything:

```bash
docker compose up --build -d          # or: make up
```

- The first build takes about 1-2 minutes. The pipeline then runs once, and the API and dashboard are
  ready about 15 seconds later.

- Dashboard: http://localhost:8080 · API docs: http://localhost:8000/api/v1/docs
- The `pipeline` container runs once, then the API and the dashboard start.
- `docker compose run --rm verify` (or `make docker-verify`) re-runs the pipeline and must print `MATCH`.
- `docker compose down` stops everything; data volumes are kept (`down -v` removes them).

Ports are bound to 127.0.0.1 only. See `docs/architecture.md`.

## Ask SATIM (local assistant)

The assistant runs a local model with [Ollama](https://ollama.com). No data leaves the machine.

```bash
# once: install Ollama, then download the model (about 4.7 GB)
ollama pull qwen2.5:7b-instruct
```

- Ollama must be running: it starts with Windows or macOS, or run `ollama serve`.
- The API finds it at `http://127.0.0.1:11434`. In Docker it uses `host.docker.internal`.
- Override the address with `SATIM_LLM_URL`.
- Without the model, the rest of the dashboard works, and the assistant shows "not running".
- A GPU with 6 GB or more keeps answers at a few seconds.
- Score a model on the 51 benchmark questions (English, French, safety) with the stack running:
  `docker compose exec api python -m satim.api.assistant.benchmark --model qwen2.5:7b-instruct`.

## Accounts

Viewing the dashboard needs no account. Changing things does.

| Username | Password | Can do |
|---|---|---|
| `supervisor` | `supervisor` | Everything, including re-running the pipeline |
| `manager.telecom` | `telecom` | Changes limited to Digital Services & Telecom |
| `manager.electronics` | `electronics` | Changes limited to Electronics & Tech |
| `manager.food` | `food` | Changes limited to Food & Dining |
| `manager.groceries` | `groceries` | Changes limited to Groceries & Supermarkets |
| `manager.health` | `health` | Changes limited to Healthcare & Pharmacy |
| `manager.retail` | `retail` | Changes limited to Retail & Apparel |
| `manager.travel` | `travel` | Changes limited to Travel & Hospitality |

These are public demo passwords. The ports are bound to 127.0.0.1; before opening them to a network,
replace them in `.env` and restart:

```
SATIM_PASSWORDS={"supervisor": "a-long-password", "manager.food": "another-one"}
```

Accounts that are not listed keep their demo password. A restart signs everyone out. Users and session
length are in `config/users.yaml`.

## Live payments

Besides the official files, payments can arrive through the API. They are checked with the same
cleaning rules, card values are replaced on arrival, and they are stored in their own file
(`data/processed/live.sqlite`), so the official results never change.

```bash
curl -X POST http://localhost:8000/api/v1/live/transactions   -H "X-API-Key: live-demo-key" -H "Content-Type: application/json"   -d '{"transactions": [{"merchant_id": "MER-1000", "masked_pan": "5054 35** **** 1666",
       "transaction_date": "2026-10-25 09:15:00", "amount": "1500.00",
       "payment_channel": "TPE / POS Terminal", "transaction_status": "Accepted",
       "merchant_category": "Electronics & Tech"}]}'
```

The supervisor can also upload a CSV with the same columns (`POST /api/v1/live/upload`, at most 5 MB);
it goes through the same checks into the same live file. Live days start after the official training
period (25 Oct 2026) and must arrive in order. The key is a
demo value; set `SATIM_LIVE_API_KEY` in `.env` to replace it. Settings: `config/live.yaml`.

### Merchant contacts

Signed-in users see who to call at each merchant (Merchant Detail, anomaly and incident details). To load
the invented demo contacts (`config/demo/merchant_contacts.csv`) as the supervisor:

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login -H "Content-Type: application/json"   -d '{"username": "supervisor", "password": "supervisor"}' | python -c "import json,sys;print(json.load(sys.stdin)['token'])")
curl -X POST http://localhost:8000/api/v1/merchant-contacts/upload -H "Authorization: Bearer $TOKEN"   -H "Content-Type: text/csv" --data-binary @config/demo/merchant_contacts.csv
```

### Live demo

Play official test days through the live API, one simulated hour at a time, as a payment system would:

```bash
docker compose run --rm --no-deps api python -m satim.live.replay --url http://api:8000   --file /data/raw/X_test_transactions.csv --from 2026-10-25 --to 2026-10-27 --speed 720
# without Docker: make demo-live FROM=2026-10-25 TO=2026-10-27 SPEED=720
```

At `--speed 720` one hour lasts 5 seconds, so a day takes about 2 minutes. Each batch is judged on arrival
(about 0.8 s), which sets the fastest pace. Surges are confirmed and declines or cancellations raise early
warnings while the day is open; the full result of a day appears when the next day starts (or the
supervisor closes it). Start again from empty with `POST /api/v1/live/reset` (supervisor). On Git Bash,
prefix the Docker command with `MSYS_NO_PATHCONV=1`.

## Run the dashboard without Docker

```bash
make pipeline    # once, and after every update: builds data/processed/satim.duckdb
make api         # API on http://127.0.0.1:8000/api/v1 (docs: /api/v1/docs)
cd frontend && npm ci && npm run dev    # dashboard on http://localhost:5173
```

`npm ci` installs the exact versions in `package-lock.json`.

## Other commands

| Command | What it does |
|---|---|
| `make pipeline` | Full run: clean → features → detector → threshold → explanations → CSV → `data/processed/satim.duckdb` |
| `make calibrate` | Recomputes the FPR-controlled threshold S* (prints; never edits config) |
| `make experiments` | Experiment table E2–E8 + challengers B0, E6, E7, E9 (LightGBM) → `outputs/reports/experiments.md` |
| `make stress` | Stress tests (holiday, new merchant, drift, injected drops/surges) → `outputs/reports/stress.md` |
| `make notebook` | Executes `notebooks/01-anomaly-model-report.ipynb` (EDA → detection → model comparison) into `outputs/reports/` |
| `make api` | REST API on `http://127.0.0.1:8000/api/v1` (interactive docs: `/api/v1/docs`); needs `make pipeline` first |
| `make openapi` | Regenerates `frontend/openapi.json` (a test fails if it is stale) |
| `make test` / `make lint` | pytest (synthetic fixtures only) / ruff |

## Layout

```
config/            cleaning.yaml, detection.yaml (all thresholds), triage.yaml (owners, actions,
                   causes, health score, incident priority), forecast.yaml, wording.yaml
                   (forbidden vocabulary), holidays_dz_2026.csv (cited)
backend/           pyproject.toml, requirements.txt (runtime, pinned), requirements-dev.txt
backend/satim/     config.py, wording.py, pipeline/{ingest,clean,privacy,features,detector,scoring,
                   explain,evaluate,challengers,experiments,stress,export,store,run,cli,
                   incidents,forecast}.py
backend/satim/api/ FastAPI app: routers/, repositories/, schemas.py, actions.py (SQLite)
frontend/          React dashboard; openapi.json is generated by `make openapi`
backend/tests/     unit + end-to-end tests on a synthetic fixture (tests/fixtures/synth.py)
data/raw/          official inputs (git-ignored, see above)
data/processed/    generated DuckDB file and operator actions SQLite file (git-ignored)
notebooks/         model report; imports satim.pipeline only, committed without outputs, read-only
docs/              architecture.md, model-architecture.md, decision-log.md, api-changelog.md,
                   satim-modeling-report.pdf, handoffs/
docs/design/       design documents and the modeling / work plans
outputs/           y_pred_anomalies.csv + .sha256 (committed), generated reports (git-ignored)
docker-compose.yml pipeline, api, web (nginx) and verify services; Dockerfiles in backend/ and frontend/
```

## Data and privacy rules

- `masked_pan` is replaced by an HMAC token (`card_ref`) right after cleaning. It never reaches
  the database, CSV or logs, and a test scans every stored text column for PAN-like strings.
- `.env` (holding `SATIM_PAN_SECRET`) is git-ignored. The secret does not affect predictions.
- No vocabulary from the forbidden list (`config/wording.yaml`) in any generated text or API
  response. Enforced by `satim.wording` and tests that scan every endpoint.
- The API binds to 127.0.0.1 and opens DuckDB read-only. Operator acknowledgements and notes go to a
  separate SQLite file; notes containing card numbers or forbidden wording are refused.
