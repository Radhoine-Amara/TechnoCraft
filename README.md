# TechnoCraft — SATIM Payment Anomaly Intelligence

Operational anomaly detection on merchant card-payment activity (TECHNOCRAFT 2026 · ENSIA × SATIM).
This repository currently contains the **anomaly engine** (`backend/satim/pipeline`). The API and
web UI described in `02-architecture.md` are later phases.

Design documents: `01-discovery-and-requirements.md`, `02-architecture.md`, `03-roadmap.md`,
`modeling_plan.pdf`, and the engine's own doc, **`docs/model-architecture.md`** (formulas,
validation results, rejected alternatives, blind spots). Decisions: `docs/decision-log.md`.

## Reproduce the predictions

Requirements: Python ≥ 3.11 and `make`.

```bash
make venv        # backend/.venv with pinned dependencies
make reproduce   # init (.env + PAN secret) → data (copy CSVs to data/raw/) → pipeline → verify
```

Output: `outputs/y_pred_anomalies.csv` (711 rows, template order) and `outputs/y_pred_anomalies.sha256`.
`make verify` re-runs the pipeline in a temp directory and must print `MATCH`.

## Other commands

| Command | What it does |
|---|---|
| `make pipeline` | Full run: clean → features → detector → threshold → explanations → CSV → `data/processed/satim.duckdb` |
| `make calibrate` | Recomputes the FPR-controlled threshold S* (prints; never edits config) |
| `make experiments` | Experiment table E1–E8 + challengers → `outputs/reports/experiments.md` |
| `make stress` | Stress tests (holiday, new merchant, drift, injected drops/surges) → `outputs/reports/stress.md` |
| `make test` / `make lint` | pytest (synthetic fixtures only) / ruff |

## Layout

```
config/            cleaning.yaml, detection.yaml (all thresholds), triage.yaml (owners, actions,
                   causes), wording.yaml (forbidden vocabulary), holidays_dz_2026.csv (cited)
backend/satim/     config.py, wording.py, pipeline/{ingest,clean,privacy,features,detector,scoring,
                   explain,evaluate,challengers,experiments,stress,export,store,run,cli}.py
backend/tests/     unit + end-to-end tests on a synthetic fixture (tests/fixtures/synth.py)
docs/              model-architecture.md, decision-log.md
```

## Data and privacy rules

- `masked_pan` is replaced by an HMAC token (`card_ref`) right after cleaning. It never reaches
  the database, CSV or logs, and a test scans every stored text column for PAN-like strings.
- `.env` (holding `SATIM_PAN_SECRET`) is git-ignored. The secret does not affect predictions.
- No "fraud" vocabulary in any generated text. Enforced by `satim.wording` and tests.
