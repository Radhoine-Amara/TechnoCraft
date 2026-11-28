# SATIM – Payment Anomaly Intelligence
## Part 3 — Engineering Roadmap

> **Status:** DRAFT for approval. Built from Part 1 (requirements) and Part 2 (architecture).
> **Clock:** `H0` = hackathon kickoff (dataset released). Total window ≈ 48 h (26–28 Nov 2026). Hours are *elapsed* hours; the team plans 2 × 4 h sleep shifts (staggered) inside the window.

---

## 1. Team & ownership (4 people)

| Code | Role | Owns | Backup for |
|---|---|---|---|
| **A** | Data/ML lead | EDA, cleaning rules, features, baselines, detector, validation, `y_pred`, D2 | B (pipeline integration) |
| **B** | Backend lead | Repo skeleton, pipeline orchestration & store, FastAPI, Docker, README, E3 triage, E1 forecast plumbing | A |
| **C** | Frontend lead | React app, landing view, all pages, charts, URL filters, UX tests | D |
| **D** | Product & AI-UX lead | Client Questions, B1–B4, explanation templates & wording guard, E2 assistant, E4 brief, Decision Log hygiene, demo script, QA | C |

*3-person fallback:* D's work is split — B1/B4 and explanation templates → A; E2 → B (fallback-only mode), demo/QA → C. E2 LLM mode becomes post-MVP.

## 2. Milestones (go/no-go gates)

| Gate | Hour | Must be true | If missed |
|---|---|---|---|
| **M1 Data understood** | H8 | Cleaning rules decided & coded; EDA report; Client Q1–Q4 asked | Freeze cleaning scope to duplicates/dates/status only |
| **M2 Walking skeleton** | H16 | `make pipeline` → DuckDB → `/overview/kpis` → landing page shows **real** numbers | Stop all extension work until green |
| **M3 Detector v1 + CSV** | H24 | Valid 711-row `y_pred_anomalies.csv`; validation episode precision ≥ 0.6; model report endpoint | Ship rules-only detector (it is already the floor) |
| **M4 MVP complete** | H32 | All FR-D/M/A/E/N requirements demoable; wording & PAN guards green | Cut E1/E2; protect E3 |
| **M5 Extensions frozen** | H40 | E3 + E1 integrated; E2 working or in fallback mode; B1–B4 traceability table | Disable unfinished extension behind feature flag |
| **M6 Code freeze** | H44 | Clean-clone reproduction passes; README verified by a non-author; SHA of CSV committed | Only fixes; no features |
| **M7 Demo** | H48 | Rehearsed twice; Q&A matrix; every member can explain every ADR | — |

*Gantt below assumes H0 = Thu 26 Nov 09:00; shift all bars if kickoff differs.*

```mermaid
gantt
    title SATIM hackathon roadmap (H0 = 26 Nov 09:00)
    dateFormat  YYYY-MM-DD HH:mm
    axisFormat  %a %Hh
    todayMarker off
    section Foundations
    P0 Kickoff & repo skeleton          :p0, 2026-11-26 09:00, 3h
    section Data & AI (A)
    P1 EDA & cleaning                    :p1, 2026-11-26 10:00, 7h
    P2 Features & baselines              :p2, 2026-11-26 15:00, 8h
    P3 Detector & validation             :crit, p3, 2026-11-26 21:00, 12h
    section Backend (B)
    P4 Pipeline store & API              :p4, 2026-11-26 12:00, 17h
    P8a E3 Triage                        :p8a, 2026-11-27 05:00, 12h
    P7 Submission v1 & reproducibility   :crit, p7, 2026-11-27 07:00, 6h
    P8b E1 Forecast                      :p8b, 2026-11-27 11:00, 8h
    section Frontend (C)
    P5 Frontend core                     :p5, 2026-11-26 12:00, 25h
    P5b Extension screens & polish       :p5b, 2026-11-27 13:00, 14h
    section Product & AI-UX (D)
    P9 Business pack B1-B4               :p9, 2026-11-26 11:00, 36h
    P6 Explanation engine & wording      :p6, 2026-11-26 23:00, 12h
    P8c E2 Assistant (timeboxed)         :p8c, 2026-11-27 13:00, 12h
    P8d E4 Bank brief                    :p8d, 2026-11-27 21:00, 4h
    section Closing (all)
    P10 Hardening & audit rehearsal      :crit, p10, 2026-11-27 23:00, 6h
    P11 Demo preparation                 :p11, 2026-11-28 03:00, 6h
```

## 3. Dependency map

```mermaid
flowchart LR
    P0[P0 Foundations] --> P1[P1 Cleaning]
    P0 --> P4[P4 API skeleton]
    P0 --> P5[P5 Frontend skeleton]
    P1 --> P2[P2 Features & baselines]
    P2 --> P3[P3 Detector]
    P2 --> P8b[P8b Forecast E1]
    P3 --> P6[P6 Explanations]
    P3 --> P7[P7 Submission v1]
    P3 --> P8a[P8a Triage E3]
    P4 --> P7
    P6 --> P8a
    P4 --> P8c[P8c Assistant E2]
    P6 --> P8c
    P8a --> P8d[P8d Bank brief E4]
    P9[P9 Business pack] --> P3
    P9 --> P6
    P9 --> P8a
    P5 --> P10[P10 Hardening]
    P7 --> P10
    P8a --> P10
    P8b --> P10
    P8c --> P10
    P10 --> P11[P11 Demo]
    classDef crit fill:#fde2e2,stroke:#c0392b;
    class P1,P2,P3,P7,P10 crit;
```

**Critical path:** P0 → P1 → P2 → P3 → P7 → P10 → P11 (the 25% detection score + reproducibility). Any slip here takes priority over every other track.

**Parallelisable from H3:** P4 (API on a fixture DB), P5 (UI on mocked API from OpenAPI types), P9 (business pack), P6 template drafting. **Sequential by nature:** P1→P2→P3 (each needs the previous output), P3→P7, P7→P10.

**Interface contracts that unblock parallel work (frozen at H3):**
1. DuckDB table schemas (Part 2 §2.5) — B writes a fixture DB generator so C and B work before A's real data exists.
2. OpenAPI schema (Part 2 §7) — C generates TS types and mocks from it.
3. `config/*.yaml` keys — D fills business values; A/B read them.

---

## 4. Phases

### P0 — Kickoff & foundations (H0–H3) · *all*

1. **Objective:** A runnable empty platform and shared contracts so 4 people can work in parallel without blocking.
2. **Tasks:** create repo & folder structure; `Makefile` targets (`init, pipeline, api, web, dev, test, lint, reproduce`); backend package skeleton + `pytest`; frontend Vite skeleton + Vitest; `docker-compose.yml` (pipeline, api, web, ollama profile); `.env.example`; `docs/decision-log.md` with first 2 entries; download dataset into `data/raw/` (check licence on committing it — ask organisers, *rules question, free*); freeze contracts (DB schema, OpenAPI stub, YAML keys); test-fixture generator.
3. **Dependencies:** none.
4. **Deliverables:** green `make test` on empty skeleton; `docker compose up` serves "hello" UI and `/api/v1/health`.
5. **Tech:** git, Python 3.11, Node 20, Docker, ruff, eslint.
6. **Testing:** smoke tests for health endpoint and App render.
7. **Acceptance:** every member can run `make dev` locally.
8. **Risks:** Docker issues on someone's laptop → native path is enough for dev.
9. **DoD:** skeleton merged to `main`; contracts committed; Decision Log entries DL-001/002 committed.

### P1 — Data understanding & cleaning (H1–H8) · *A (+D for Client Questions)*

1. **Objective:** Know the data exactly; decide and code the validity rules (FR-D1, FR-D2, FR-D3, FR-D6).
2. **Tasks:** profile every column (types, uniques, nulls, ranges); list distinct `transaction_status`, `payment_channel`, `merchant_category` values and spellings; date formats & timezone; duplicate definition (exact row vs same pan+ts+amount); negative/zero amounts (refund? reversal? error?); label analysis (`anomaly_type` values, rate, episode lengths); per-merchant daily activity plots; identify new merchants in test & template row composition (711); verify holiday effect on 1 Nov; decide rules → `config/cleaning.yaml`; implement `ingest`, `clean`, `privacy`; write EDA summary (`docs/eda.md`); ask Client Q1–Q4 (D).
3. **Dependencies:** P0.
4. **Deliverables:** `transactions` + `data_quality_issues` tables; `docs/eda.md`; cleaning Decision Log entries.
5. **Tech:** pandas, DuckDB, Jupyter (exploration only — nothing served from notebooks).
6. **Testing:** unit tests per cleaning rule on fixtures; property: rows_in = rows_kept + rows_dropped; no column named `masked_pan` survives.
7. **Acceptance:** rerun gives identical row counts; each rule has a reason string; PAN guard passes.
8. **Risks:** ambiguous status semantics (e.g., "cancelled" vs "reversed") → decide, log, move on; never spend > 1 h on a single ambiguity.
9. **DoD:** merged, tests green, `docs/eda.md` committed, ≥ 2 Decision Log entries (validity rules, duplicates/negatives).

### P2 — Features & baselines (H6–H14) · *A*

1. **Objective:** Merchant-day and merchant-hour feature tables with past-only robust baselines (FR-M1–M4 data, FR-A6).
2. **Tasks:** complete merchant×day grid from first-seen day; daily aggregates; hourly aggregates; holiday & weekend calendar (cited CSV); weekday factor; trailing 28-day robust median/MAD baseline excluding flagged days; peer-category fallback for < 7 days; network & peer ratios; `max_gap_hours` within usual active window; channel mix & profile distance.
3. **Dependencies:** P1 clean transactions.
4. **Deliverables:** `merchant_daily`, `merchant_hourly`, `merchants` tables.
5. **Tech:** pandas, numpy, DuckDB.
6. **Testing:** no-look-ahead test (feature for day d unchanged when data after d is deleted); zero-activity day exists in grid; cold-start uses peer baseline; weekday factor on synthetic weekly pattern.
7. **Acceptance:** every template `(merchant_id, date)` has a feature row; no NaN in model features (explicit fill policy).
8. **Risks:** look-ahead leakage → dedicated test; baseline contaminated by outages → exclusion rule.
9. **DoD:** merged, tests green, Decision Log entry "normal reference definition".

### P3 — Detection engine & validation (H12–H24) · *A* · **critical**

1. **Objective:** Continuous score + binary flag + signal type + criticality per merchant-day; validated with honest metrics (FR-A1–A6).
2. **Tasks:** signal scorers S1–S9; LightGBM on relative features (fixed seed); IsolationForest S5 component; ensemble weight & threshold search under episode-precision constraint; criticality matrix from B1; evaluation module (time-forward, rolling-origin, leave-merchants-out); rejected alternatives (IF-only, LGBM-only, rules-only) metrics; write `model_metrics`, PR curve; model card `docs/model-card.md` (D2) with blind spots.
3. **Dependencies:** P2; B1 draft from P9 (criticality weights) — use defaults until available.
4. **Deliverables:** `anomaly_scores`, `anomaly_factors`, `model_metrics` tables; `docs/model-card.md`.
5. **Tech:** LightGBM, scikit-learn, numpy.
6. **Testing:** each signal fires on its synthetic fixture pattern and not on a normal series; episode-precision function unit-tested; determinism test (two runs identical scores); no merchant_id in feature matrix.
7. **Acceptance:** validation F1 ≥ 0.70 target, episode precision ≥ 0.60 hard; holiday & new-merchant scenarios behave per Client answers.
8. **Risks:** **highest-risk component.** Over-fit to train labels; threshold too low → precision cap. Mitigation: leave-merchants-out folds, precision-constrained τ, rules floor.
9. **DoD:** metrics visible via `/model/report`; Decision Log entries for model choice, rejected alternative, threshold.

### P4 — Pipeline store & API (H3–H20) · *B*

1. **Objective:** Orchestrated pipeline writing DuckDB atomically; full REST API per contract (FR-P1, FR-P2, all read endpoints).
2. **Tasks:** `run.py` orchestrator & `pipeline_runs`; `store.py` atomic swap; app factory, middleware, problem+json; filter dependency & SQL builder; repositories & routers for meta, overview, merchants, transactions, anomalies, model, data-quality, pipeline runs, export; OpenAPI export → frontend types; Dockerfile.
3. **Dependencies:** P0 contracts; fixture DB until P1–P3 land.
4. **Deliverables:** all non-extension endpoints live; `make api`.
5. **Tech:** FastAPI, Pydantic v2, DuckDB, Uvicorn.
6. **Testing:** endpoint tests on fixture DB (status, shape, filters applied, pagination bounds); SQL-injection attempt on sort param rejected; PAN scan over all responses; p95 latency smoke.
7. **Acceptance:** every endpoint in Part 2 §7 (non-extension) returns contract-shaped data from the real DB.
8. **Risks:** DuckDB file lock when pipeline runs while API serves → atomic swap + per-request read-only connections.
9. **DoD:** merged, tests green, OpenAPI committed, types regenerated.

### P5 — Frontend core (H3–H28) · *C*

1. **Objective:** The operator dashboard: landing, merchants, merchant detail, transactions, anomalies, anomaly detail, model report, data quality (FR-M*, FR-N*, FR-D4–D6).
2. **Tasks:** layout & nav; `useFilters` URL state & FilterBar; API client + generated types + query hooks; KPI cards; trend chart with baseline band & anomaly markers; breakdown charts; merchant list & detail (timeline, hourly heatmap, channel mix); transactions table (server pagination); anomaly list & detail (ExplanationCard, EvidenceTable, "Show the data"); model report; data quality; empty/error/loading states; copy centralised in `copy/strings.ts`.
3. **Dependencies:** P0; P4 endpoints (mock from OpenAPI until ready); B2 (landing layout) from P9 by H10.
4. **Deliverables:** full navigable UI on real data.
5. **Tech:** React, TS, Vite, TanStack Query/Table, Recharts, Tailwind.
6. **Testing:** Vitest component tests (filters ↔ URL, KPI delta colouring, criticality badge text); Playwright smoke: landing → incident → anomaly → transactions.
7. **Acceptance:** 10-second hallway test passes (2 non-team people); all four filters affect every view.
8. **Risks:** over-polishing; chart performance → limit hourly view to selected range.
9. **DoD:** merged, tests green, screenshots in docs, wording test green over `dist/`.

### P6 — Explanation engine & wording (H14–H26) · *D (+A)*

1. **Objective:** Grounded plain-language explanation for every anomaly (FR-E1–E4) following B4.
2. **Tasks:** evidence builder per signal; factor ranking (LightGBM contributions → plain-language phrase map); templates EN (+FR) per signal; recommended action & owner team from `triage.yaml`; `wording.py` guard with `wording.yaml`; grounding test (numbers in text ⊆ evidence).
3. **Dependencies:** P3 scores & contributions; B4 draft.
4. **Deliverables:** `explanation`, `evidence`, `anomaly_factors` populated for every flagged anomaly.
5. **Tech:** Python string templates (no extra libraries).
6. **Testing:** per-signal template snapshot tests; grounding test; forbidden-term test; readability check (sentences ≤ 25 words).
7. **Acceptance:** 2 non-technical testers can paraphrase cause and action for 3 random anomalies.
8. **Risks:** generic text → grounding test forbids number-free explanations.
9. **DoD:** merged, Decision Log "how explanations are proven grounded".

### P7 — Submission v1 & reproducibility (H22–H28) · *B (+A)* · **critical**

1. **Objective:** A valid, reproducible `y_pred_anomalies.csv` as early as possible (FR-A4, NFR-1).
2. **Tasks:** `export.py` aligned to template order; validators (711 rows, same keys, `is_anomaly ∈ {0,1}`, `anomaly_score ∈ [0,1]`, no NaN); `make reproduce` with SHA check; README "Reproduce predictions" section; clean-clone rehearsal on a second laptop.
3. **Dependencies:** P3, P4.
4. **Deliverables:** `outputs/y_pred_anomalies.csv` + `.sha256`; README section.
5. **Testing:** export validation test; determinism test (2 runs → same SHA).
6. **Acceptance:** second laptop reproduces SHA from README alone.
7. **Risks:** non-determinism (thread count in LightGBM, dict ordering, float formatting) → `num_threads=1`, `deterministic=True`, fixed float format `%.6f`, sorted outputs.
8. **DoD:** v1 CSV committed; re-generated at each detector change; final at M6.

### P8a — E3 Operational Triage & Priority Queue (H20–H32) · *B (+D)* · MVP-extension

1. **Objective:** Turn many alerts into a strict ranked list of incidents with owner & first action (FR-X1); also delivers E4's cross-merchant root-cause view.
2. **Tasks:** grouping (same day ±1, same channel or category, ≥ 3 merchants → systemic incident; else per-merchant episode); impact = Σ (baseline amount − observed amount)⁺ + rejected value; urgency (ongoing on last day, trend); confidence (mean score); actionability (owner known & action concrete); priority = weighted sum from `triage.yaml` with deterministic tie-break; status ongoing/recovering/resolved recomputed from later days; ack/notes in SQLite; `/incidents` endpoints; Triage page & landing "What first" panel.
3. **Dependencies:** P3, P6, B1 weights.
4. **Deliverables:** `incidents`, `incident_members`; endpoints; UI.
5. **Testing:** grouping on synthetic 5-merchant POS outage → 1 incident; ranks strictly 1..N without ties; recovery status transitions; ack does not alter `anomaly_scores`.
6. **Acceptance:** demo scenario "dozens of alerts → 3 incidents ranked with who/what".
7. **Risks:** over-grouping unrelated anomalies → require shared scope + time overlap.
8. **DoD:** merged, tests green, traceability to B1 weights.

### P8b — E1 Short-term forecasting (H26–H34) · *B (+A)* · MVP-extension

1. **Objective:** 7-day forecasts per merchant and network-wide with intervals and backtest (FR-X2).
2. **Tasks:** ETS (additive trend damped, weekly seasonality) on daily tx_count & amount; holiday adjustment for known upcoming holidays; seasonal-naive baseline; rolling-origin backtest (MASE, 80% coverage); alerts when forecast lower bound < 50% of baseline (expected drop) or upper > 150% (capacity peak); forecast endpoints; Forecast page.
3. **Dependencies:** P2.
4. **Deliverables:** `forecasts`, backtest metrics; UI.
5. **Testing:** forecast horizon = 7 rows per series; intervals ordered lo95 ≤ lo80 ≤ yhat ≤ hi80 ≤ hi95; backtest beats or reports vs seasonal-naive honestly.
6. **Acceptance:** Forecast page shows network + merchant forecasts with backtest table.
7. **Risks:** ETS convergence failures on short/new series → fallback to seasonal-naive with flag.
8. **DoD:** merged, Decision Log "forecast model choice".

### P8c — E2 Ask the Dashboard (H28–H40, time-boxed 12 h) · *D* · stretch

1. **Objective:** Read-only grounded NL Q&A, local LLM, honest refusals (FR-X3).
2. **Tasks:** tool registry (≤ 8 tools: kpis, top merchants by metric, anomalies list, anomaly detail, incident list, merchant profile, forecast, compare periods); guardrails (pre: scope/accusation-intent/PAN; post: forbidden terms, PAN, numbers ⊆ evidence); Ollama client with tool-calling, timeout; deterministic fallback (keyword/regex intents EN/FR); `/assistant/ask`; Assistant panel with evidence chips.
3. **Dependencies:** P4 repositories, P6 wording guard.
4. **Deliverables:** endpoint + UI; `docs/assistant-safety.md` (residency, secrecy).
5. **Testing:** golden set of 30 questions (EN/FR, 5 Darija) with expected tool & refusal; accusation-intent questions → refused 100%; post-check blocks injected numbers.
6. **Acceptance:** ≥ 80% golden-set correctness in LLM mode; 100% refusals correct; fallback answers the 10 most common intents.
7. **Risks:** latency/hardware → small model or fallback-only; hallucinated numbers → post-check.
8. **DoD:** merged behind `ASSISTANT_ENABLED` flag; demo questions rehearsed.

### P8d — E4 Merchant health brief (H36–H40) · *D* · stretch

1. **Objective:** One-click grounded brief for acquiring banks.
2. **Tasks:** template (period summary, KPIs vs normal, incidents, forecast, recommended follow-ups); endpoint `/reports/merchant-brief/{id}`; print-friendly view.
3. **Testing:** brief contains no PAN, no forbidden terms, numbers ⊆ evidence.
4. **DoD:** button on Merchant detail page.

### P9 — Business pack & traceability (H2–H40, continuous) · *D*

1. **Objective:** B1–B4 that change the product (D5).
2. **Tasks:** B1 taxonomy & impact matrix → `detection.yaml` criticality matrix & `triage.yaml` weights; B2 users & decisions map → landing layout spec by H10; B3 value case (analyst cost vs missed outage) → model report "cost view" + pitch; B4 explanation standard → `wording.yaml` + templates; extension business justification; traceability table rendered on About page.
3. **Dependencies:** Client answers Q5–Q6.
4. **Deliverables:** `docs/business/B1..B4.md` (1–2 pages each), traceability table.
5. **Testing:** traceability test: every B-doc parameter key referenced exists in config and is read by code.
6. **Acceptance:** each B-doc points to an exact screen/rule/parameter.
7. **Risks:** documents written last and disconnected → B1/B2/B4 drafts due by H10/H10/H14.
8. **DoD:** committed; About page shows table.

### P10 — Hardening & audit rehearsal (H38–H44) · *all* · **critical**

1. **Objective:** Platform runs from README on a clean machine; no guard violations.
2. **Tasks:** clean clone on a laptop that never ran the project; follow README literally; fix gaps; run full test suite; wording scan over bundle & API snapshot; PAN scan; performance check; Decision Log ≥ 8 entries reviewed; architecture doc (D4) finalised; final CSV + SHA.
3. **DoD:** M6 code freeze tag `v1.0-submission`.

### P11 — Demo preparation (H42–H48) · *all*

1. **Objective:** A 7-minute story + Q&A readiness (D6).
2. **Tasks:** demo script following UC-1 → UC-2 → UC-4 → UC-5 → model report → honest limits; backup screen recording; Q&A matrix (each ADR + each business assumption, two owners per row); pitch slides (value case).
3. **DoD:** two full rehearsals timed; every member answered 5 random Q&A questions.

---

## 5. MVP vs post-MVP

| MVP (must exist at M4/H32) | MVP-extensions (M5/H40) | Stretch (if time) | Post-hackathon |
|---|---|---|---|
| Cleaning + data quality page | E3 Triage & priority queue | E2 Assistant (LLM mode) | Streaming ingestion & intraday detection |
| Merchant-day features & baselines | E1 7-day forecast + backtest | E4 merchant brief | SSO/RBAC, per-bank scoping |
| Hybrid detector, score, criticality | Cross-merchant incident view | Darija in assistant | ClickHouse/Timescale store |
| `y_pred_anomalies.csv` reproducible | | Demo role toggle | Drift monitoring & retraining |
| Overview, merchants, transactions, anomalies, explanations | | | Alert routing (email/SMS) |
| Filters (merchant, period, category, channel) | | | Feedback loop: operator labels → retraining |
| Model report (metrics + rejected alt) | | | |
| Wording & PAN guards, README, Decision Log | | | |

## 6. Risk register

| # | Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| R1 | Episode precision < 0.40 on test | M | **Critical** | precision-constrained τ, leave-merchants-out CV, rules floor | A |
| R2 | Over-fitting to train label patterns | H | High | relative features only, rule ensemble, holiday/new-merchant handling | A |
| R3 | Non-reproducible CSV | M | High | determinism settings, SHA check, clean-clone rehearsal | B |
| R4 | Integration crunch at the end | H | High | walking skeleton at M2 (H16) is a hard gate | B |
| R5 | banned word leaks (e.g., LLM, labels' anomaly_type, copy) | M | High | wording guard in 3 places + bundle scan | D |
| R6 | PAN leak via transactions table/logs | L | High | tokenisation at ingestion + scans | A/B |
| R7 | LLM slow/unavailable on demo laptop | M | Med | fallback engine, small model, pre-pull model | D |
| R8 | Business pack disconnected from product | M | Med (10%) | YAML-driven traceability + About page | D |
| R9 | Team fatigue → mistakes after H30 | H | Med | staggered sleep, code freeze at H44, no features after M5 | all |
| R10 | Dataset licence forbids committing CSVs | M | Med | README step to place files in `data/raw/`; checksum verification | B |

## 7. Communication & cadence

- Stand-up every 4 h (5 min): done / next / blocked; gate checks at M1–M7.
- Branch per task, PR ≤ 300 lines, one reviewer, squash-merge to `main`; `main` always runs.
- Decision Log entry within 30 min of any decision that a judge could question.
