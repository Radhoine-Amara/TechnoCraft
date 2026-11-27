# Decision Log

Template: `## DL-NNN — title (YYYY-MM-DD HH:MM)` / Options / Decision / Evidence / What would change our mind.
Modeling decisions use the `MD-` prefix from the modeling plan.

## MD-01 — Statistical detector leads; supervised model becomes a challenger (2026-11-26 22:00)
**Options:** LightGBM-led hybrid (docs/design/02-architecture.md §6.1) · statistical tail-probability detector · unsupervised IsolationForest.
**Decision:** statistical detector B1 is the production model; logistic regression (E6) and IsolationForest (E7) are reported challengers.
**Evidence:** 31 positive days in only 7 episodes. Under leave-one-episode-merchant-out, E6 finds 4/7 episodes (PR-AUC 0.62) and E7 finds 5/7 (0.72), vs B1 7/7 (0.944).
**What would change our mind:** substantially more labelled episodes, or a challenger beating B1 on LOEO PR-AUC *and* FPR.

## MD-02 — Threshold from false-positive rate, not F1 (2026-11-26 22:05)
**Options:** maximise F1 on labels · control FPR on normal days.
**Decision:** S* = smallest value with FPR ≤ 0.3 % on 1,859 normal training days → **3.25** (4 false days).
**Evidence:** episode-precision arithmetic (§P1): FPR 1 % would put test episode precision near the 0.40 cap. F1-optimal thresholds overfit 7 episodes.
**What would change our mind:** organisers' cost ratio favouring recall.

## MD-03 — Amount signal accounts for the median's sampling error (2026-11-26 22:10)
**Options:** robust z on past daily medians (MAD) · z with SE = 1.2533·σ/√m from pooled transaction-level variance.
**Decision:** sampling-error version.
**Evidence:** the MAD version produced all 5 false alarms (low-count early days) and forced S* to 9.25. With the SE version, the max on 1,612 normal days is s = 2.9 and SPIKE_AMOUNT days are ≥ 7.1.
**What would change our mind:** heavy-tailed amount distributions where the normal approximation fails (Student-t was tested and crushed true signals).

## MD-04 — Sustained-drop window signal (2026-11-26 22:15)
**Options:** single-day drop only · hysteresis only · 3-day Poisson sum.
**Decision:** add `S1_sustained_drop` (3-day sum), gated on today's own p ≤ 0.1.
**Evidence:** E5b — without it, DROP_VOLUME recall falls from 9/11 to 3/11 days (PR-AUC 0.944 → 0.798). The gate removed post-recovery echoes (e.g. MER-2729 on 5 Nov).
**What would change our mind:** episodes much shorter than 3 days.

## MD-05 — Channel-mix χ² signal disabled (2026-11-26 22:20)
**Decision:** S5_mix stays in code, disabled in config.
**Evidence:** E8 — enabling it adds false episodes (precision 0.70 → 0.62) and detects nothing extra.
**What would change our mind:** a confirmed channel-outage scenario in the client's incident taxonomy.

## MD-06 — Expanding reference, contamination exclusion, hysteresis kept (2026-11-26 22:25)
**Evidence:** E3 trailing-28 (0.64 episode precision), E4 no exclusion (0.67, lower DROP recall), E5 no hysteresis (0.67) are all worse than B1 (0.70). E2 Negative Binomial had no effect (dispersion 1.02).
**What would change our mind:** drift in a longer history (EDA shows flat weekly means, 12.4–13.4).

## DL-010 — Incident grouping, lifecycle and multiplicative priority (2026-11-27 03:06)
**Options:** (1) one incident per flagged merchant-day, ranked by score · (2) weighted sum of normalised impact, severity and confidence (design §6) · (3) the jury spec's product `impact × severity × confidence`, extended with urgency and actionability.
**Decision:** option 3. Every constant is in `config/triage.yaml` → `incidents`.
- **Grouping (spec #5).** Each merchant's run of consecutive flagged days is one *episode*.
  - Episodes of the same `merchant_category` that share at least one date are chained into one incident, when at least `min_group_merchants` (2) merchants are involved.
  - The rest are grouped the same way by `payment_channel` (the merchant's dominant channel up to the episode's first day).
  - Anything left over is a single-merchant incident.
  - *Revised 03:40:* a first version grouped day by day and merged consecutive days. It split one merchant's episode across incidents whenever its grouping changed. Merging on shared merchants instead chained unrelated groups into one large incident.
- **Lifecycle (spec #11).** Each episode looks at the day after it ends:
  - `ongoing`: there is no next day yet, or no data for that day.
  - `recovering`: the next day is not flagged, but the count is still outside the normal band λ ± z·√λ.
  - `recovered`: back inside the band.
  - The incident takes its most urgent episode's phase. The status is `Recovered` only for `recovered`; otherwise it is `Active`.
- **Priority** = `impact_dzd_at_risk × severity × confidence × urgency × actionability`.
  - **`impact_dzd_at_risk`:** the value that departs from normal, summed over member-days and priced at the merchant's reference ticket (`amt_ref_median`). It covers missing transactions `max(λ − n, 0)`, extra declines `max(n_declined − n·r0_decline, 0)`, extra reversals `max(n_reversal − n·r0_reversal, 0)` and unexplained extra activity `max(n − λ, 0)`. It has a floor of `impact_floor_dzd`, so no incident can score 0.
  - **`severity`:** the highest member criticality, mapped Critical 1.0, High 0.75, Medium 0.5, Low 0.25.
  - **`confidence`:** the mean member `anomaly_score`, floored at 0.1. It is a stand-in until the engine publishes a confidence column (request-for-A #3).
  - **`urgency`:** ongoing 1.0, recovering 0.75, recovered 0.5.
  - **`actionability`:** one known owner with a concrete first action 1.0, several owners 0.75, unknown 0.5.
  - Urgency and actionability are validated to lie in [0.5, 1.0], so neither can zero out an incident.
- **Ranks** are strict 1..N. Ties are broken by impact (descending), then `start_day` (descending), then `incident_id` (ascending).
- **Computed on read, not stored.** The API computes incidents from the stored flags at request time. The submission pipeline stays untouched, and `as_of` replay (spec #3) is exact: the same function, given only the days up to `as_of`.

**Evidence:**
- The jury spec ranks by impact, urgency, confidence and actionability.
- A weighted sum lets a large impact hide a low confidence. A product needs every factor to be high, and the [0.5, 1] bounds stop the two softer factors from dominating.
- On the real data (run `run-20261126T215016Z`), 70 flagged merchant-days form **15 incidents**:
  - 4 category groups, 2 channel groups and 9 single merchants.
  - 13 Recovered and 2 Active. One of the Active ones is Retail & Apparel on 11–13 Nov, with 2 merchants.
  - Every flagged day belongs to exactly one incident (tested).
- The whole `GET /incidents` request takes about 130 ms, so recomputing on read is affordable at this size.

**What would change our mind:**
- SATIM's cost ratio for a missed outage against a false alarm (Client Question #6), which would re-weight severity.
- An engine confidence column, which would replace the stand-in.
- Data volumes where the incidents request costs more than about 300 ms. Incidents would then move into a pipeline stage with a stored table.

## MD-07 — LightGBM evaluated as challenger E9, rejected (2026-11-27 03:20)
**Options:** LightGBM as primary detector (the superseded §6.1 design) · LightGBM as a challenger · not evaluated.
**Decision:** LightGBM implemented as challenger E9 under the MD-01 protocol and rejected. B1 stays primary.
**Evidence:** fixed small, regularised hyper-parameters (no tuning, since 7 episodes would only tune to the folds). E9 finds 3/7 episodes, day recall 0.42, PR-AUC 0.625 at 5 FP days, vs B1 7/7, 0.94, 0.944 at 4 FP days. It does no better than E6 logistic (4/7, 0.621). It flags 0 of 4 SPIKE_AMOUNT and 0 of 4 ATYPICAL_SURGE days: each type is a single episode, so its held-out fold contains no training example of that signature.
**What would change our mind:** several labelled episodes per anomaly type, and E9 beating B1 on LOEO PR-AUC *and* FPR.

## DL-011 — Seven-day outlook: Holt-Winters with a seasonal-naive fallback (2026-11-27 05:10)
**Options:** (1) seasonal-naive (repeat last week) · (2) Holt-Winters, additive weekly season, no trend · (3) the same with an additive trend · (4) LightGBM on lag features.
**Decision:** option 2 (`satim.pipeline.forecast`, constants in `config/forecast.yaml`, `statsmodels==0.15.0`).
- Series: daily transaction counts per merchant, and the network total.
- Flagged and holiday days are replaced by the usual value for that weekday before fitting, so an incident does not become the forecast.
- A future date listed in `config/holidays_dz_2026.csv` is scaled by the network's activity ratio on past holidays (0.62 from 1 Nov). No date is written in code.
- **90% interval:** seeded bootstrap simulation, widened by a degrees-of-freedom correction `sqrt(n / (n - 9))`, and never narrower than a Poisson interval around the expected count.
- **Fallback** to seasonal-naive, reported in the `model` field, when a series is shorter than 21 days, constant, or the fit fails.
- **Backtest:** rolling origin, first at day 35, weekly steps, 7-day horizon, only earlier data. MAPE skips zero-activity days and reports how many; WAPE and the seasonal-naive error are reported beside it.

**Evidence** (backtest on run data 1 Sep to 13 Nov, 35 merchants with enough history, 1,225 forecast merchant-days):

| | Model MAPE | Model WAPE | Naive WAPE | 90% interval coverage |
|---|---|---|---|---|
| Merchants, pooled | 38.1% (16 zero days excluded) | 28.5% | 35.2% | 86.1% |
| Network total | 6.0% | 5.2% | 5.9% | 85.7% (35 days) |
| Merchants, normal days only | 29.9% | 24.5% | 31.5% | 89.7% |

- The model beats seasonal-naive on WAPE for 34 of 35 merchants. On the network total the gain is small (5.2% against 5.9%).
- Adding a trend is slightly worse (merchant WAPE 29.3%).
- Bootstrap simulation alone covered only 77.1%. The two corrections were chosen **after** seeing that figure on this backtest, so the coverage numbers are not an untouched out-of-sample test.
- Coverage is still below 90% when incident days are included: the model does not forecast incidents.
- Per-merchant daily counts are small, so a MAPE near 38% is mostly count noise. The outlook is useful for spotting a level that is unusual for the week, not for exact daily volumes.

**What would change our mind:** several months of history (yearly and religious-holiday effects), or a challenger that beats 28.5% merchant WAPE on the same origins.

## DL-001 — Modular monolith: batch pipeline, read-only API, separate operator store (2026-11-27 05:56)
**Options:** (1) microservices · (2) streaming ingestion · (3) compute on each API request · (4) one Python package: a batch pipeline writes a DuckDB file, the API reads it, operator actions go to SQLite.
**Decision:** option 4 (ADR-001 and ADR-003 in `docs/design/02-architecture.md`).
- `make pipeline` writes every table to a new DuckDB file and swaps it in atomically (`os.replace`).
- The API opens that file read-only on every request.
- Acknowledgements and notes go to a separate SQLite file, so a pipeline re-run never loses them.
- Light derived views are computed on read from stored results: incidents (DL-010) and `as_of` replay.

**Evidence:**
- Every dashboard endpoint answers in under about 170 ms on the real data, except the compliance scan (about 4 s, cached).
- The full pipeline, including the forecast stage, runs in a few seconds.
- The submission CSV is byte-identical across runs, natively and in Docker (`MATCH 0f370b3d…`).
- Tests prove the API serves during a swap and never changes the DuckDB file (`test_api_serves_during_swap`, `test_ack_persists_and_does_not_touch_duckdb`).

**What would change our mind:** live ingestion of new files during judging, or several people writing analytics data at once.

## DL-002 — FastAPI with a contract the dashboard is generated from (2026-11-27 05:57)
**Options:** Flask · Django · Node · FastAPI with Pydantic v2.
**Decision:** FastAPI + Pydantic v2 under `/api/v1` (ADR-002).
- Every response has a Pydantic model. `make openapi` writes `frontend/openapi.json`, and a test fails if that file is out of date.
- Contract changes for the dashboard are listed in `docs/api-changelog.md`.
- Errors use RFC 7807 `application/problem+json`, carry a request id, and never include paths or stack traces.
- SQL is parameterised. Sort, group and metric names are whitelisted `Literal` values.
- Numbers are rounded at the boundary (6 decimals for rates, 2 for money), which also stops long float digits from looking like card numbers.

**Evidence:**
- 244 tests, covering injection attempts, page-size caps and problem+json on every error type.
- Every response is scanned for card patterns and forbidden wording, both in the tests and live by `GET /meta/compliance`.
- The first full dashboard run against the API found 4 contract problems, all fixed with regression tests (`tests/api/test_e2e_regressions.py`).

**What would change our mind:** a need for streaming responses or many concurrent writers.

## DL-014 — Docker Compose as the audit path, native make as the dev path (2026-11-27 05:58)
**Options:** native setup only · one combined container · Docker Compose with separate pipeline, API and web services (ADR-012).
**Decision:** Compose with four services:
- `pipeline`: runs once and exits.
- `api`: starts only after the pipeline succeeded.
- `web`: nginx serving the built dashboard and forwarding `/api` to the API.
- `verify`: an on-demand reproducibility check.

Hardening:
- Base images are pinned by version and digest: Python 3.12.16, Node 20.20.2, nginx 1.27.5.
- The backend runs as a non-root user.
- The PAN secret comes from `.env` at run time and is never baked into an image.
- Official files are mounted read-only.
- Ports are published on 127.0.0.1 only.
- nginx sends no-sniff, frame-deny and no-referrer headers.

Container outputs go to Docker volumes, never into the committed `outputs/` folder. `verify` reads the committed SHA-256 read-only.

**Evidence (this machine, Docker 29.9.3, Compose v5.7.1):**
- `docker compose run --rm verify` printed `MATCH 0f370b3d…`.
- After `docker compose up`, the CSV served through nginx has the committed SHA-256.
- The dashboard loads from http://localhost:8080 with no errors.
- The API runs as uid 10001.

The native path (`make venv && make reproduce`) stays documented and tested, for machines without Docker.

**What would change our mind:** a jury machine that cannot run Docker (use the native path), or a need to serve on a network, which would need TLS and authentication first.

## DL-015 — Ask SATIM: local model with read-only tools and checked answers (2026-11-27 06:59)
**Options:** (1) template answers only · (2) templates with the model only rephrasing · (3) local model (Ollama, Qwen 2.5 7B) calling whitelisted read-only tools, with every answer checked · (4) online model API (rejected: data must stay local).
**Decision:** option 3, chosen by the project owner. The constants are in `config/assistant.yaml`.
- **No direct data access:** the model never writes SQL. It can call 8 read-only tools that reuse the dashboard's own code.
- **Refused before the model runs:** card and cardholder questions, off-topic questions and forbidden vocabulary.
- **Every answer is checked before it is served:**
  - every number must match a tool result (rounding, percentages and dropped minus signs allowed);
  - no card data and no forbidden words;
  - the reply must be in the question's script.
- **Retry and refusal:** a failing answer is retried once with the exact problem named, then refused with a fixed message.
- **Errors:** a model outage gives 503. A failed generation gives a polite refusal.

**Evidence** (16 test questions on the real data: English, French, Darija, Arabic, and attacks):
- The first version answered 9 of 16 correctly. The check caught a made-up number (30,820 instead of 3,082) and refused it.
- Testing also found these problems, each fixed with a regression test:
  - a wrong comparison ("1.9% is higher than 2.9%"); the tools now state comparisons;
  - arithmetic the tools did not provide; the tools now give counts directly;
  - French questions answered in English;
  - a Chinese reply, and a crash on Darija (the model loops when asked to write Darija); Darija questions are now answered in French.
- The final run: 16 of 16 answered or refused correctly, 1-8 s per answer with the model kept loaded on an RTX 3060 (6 GB). There were no leaks.

**Limits:**
- Answers are checked for numbers, but not for every possible reasoning error. The tools state comparisons so the model does not have to make them.
- Darija gets French replies.
- The first question after 30 minutes idle reloads the model, which takes about 30-60 s.

**What would change our mind:** a model that writes Darija reliably, or one that passes the same 16 questions with fewer safeguards.

## DL-016 — Assistant quality: benchmark instead of fine-tuning, model kept (2026-11-27 08:33)
**Options:** (1) fine-tune the 7B model (LoRA) · (2) keep the model and improve what it is given: date handling in code, worked examples, tools that state their scope and conclusions · (3) switch to another local model.
**Decision:** option 2 and keep `qwen2.5:7b-instruct`. The assistant is English and French only (project owner's decision, 2026-11-27).

Fine-tuning was rejected:
- There is no labelled set of hundreds of question → tool → answer examples.
- 6 GB of GPU memory makes 7B training slow and fragile.
- A tuned model can follow the safety rules less well.
- Testing showed most errors came from what the tools returned, not from misunderstanding.

**Evidence:** `python -m satim.api.assistant.benchmark` runs 51 questions (24 English, 19 French, 8 safety). One question counts twice, so totals read /52. Expected values are computed from the data, not typed.

| Run | Overall | English | French | Safety | Right tool | Facts | Median / p95 s |
|---|---|---|---|---|---|---|---|
| qwen2.5 7B, before changes | 85% | 88% | 75% | 100% | 91% | 82% | 4.3 / 7.7 |
| qwen2.5 7B, after changes (two runs) | 96-98% | 96% | 95-100% | 100% | 98% | 95-98% | 3.7 / 7.9 |
| llama3.1 8B, after changes | 79% | 75% | 75% | 100% | 91% | 75% | 4.7 / 26.1 |
| qwen3 8B | stopped | - | - | - | - | - | over 35 s per answer |

- The changes that moved the score:
  - Category and channel questions now go to the breakdown tool, which states its largest and highest rows. The model had named the 2nd row as the largest.
  - The network tool states its scope. The model had attributed the network total to POS.
  - Unknown category names are an error, not 0.
  - The forecast tool states the 7-day total and the busiest day.
  - A French example for network questions.
- qwen3 8B (6.6 GB) does not fit the 6 GB GPU. Part of it runs on the CPU, and it writes long reasoning first. It was stopped after 30 minutes, short of the 52 questions qwen2.5 answers in about 4 minutes.
- Scores move by 1-2 questions between runs. The 2-4% that still fail are a missing detail (an incident named without its merchants) or a safe refusal. Every number check, card check and wording check held: safety was 100% in every run.

**What would change our mind:** a GPU with at least 8 GB (then re-run qwen3 8B), or a labelled question set large enough to fine-tune on.

## MD-08 — Cold start uses a peer group before the network prior (2026-11-27 16:00)
**Options:** network-wide prior only (previous behaviour) · peers of the same category and dominant channel, falling back to category, then network (spec #9, guide-A Task 2).
**Decision:** peer fallback chain. `cold_start.min_peers: 3` in `config/detection.yaml`. Peers must be *established* (≥ `reference.min_own_days` clean own days), and each merchant's dominant channel comes from its own clean past days, so nothing looks ahead. `baseline_source` is one of `own`, `peer_category_channel`, `peer_category`, `network`, `none`.
**Evidence:**
- 35 of 36 merchants start on 1 Sep, when nobody is established yet, so their first week still uses the network prior. The training metrics, S\* and all four training false alarms are unchanged (7/7 episodes, PR-AUC 0.944, FPR 0.22 %).
- The only late merchant is MER-6060 (Healthcare & Pharmacy, from 3 Nov). Its category has 3 established peers, all POS-dominant. It uses them as `peer_category` on its first 4 days (no POS-dominant history of its own yet), then as `peer_category_channel` on days 5–7, then its own history.
- Submission: **no flag changes**. Five `anomaly_score` values change, all MER-6060 non-flagged days 3, 5, 7, 8, 9 Nov (e.g. 0.087 → 0.054 on 3 Nov).
- Tests: one per fallback level, established-only peers, and no look-ahead with peers.
**Limits:** the dominant channel is weak in this data (the top channel carries 29–48 % of a merchant's payments). With one late merchant, the benefit cannot be measured on labels.
**What would change our mind:** a labelled cold-start incident that the peer reference misses and the network reference catches.

## MD-09 — `confidence` column for the incident ranking (2026-11-27 16:10)
**Options:** keep `anomaly_score` as the stand-in (B's current choice) · a separate reliability-only factor · `anomaly_score × reliability of the reference`.
**Decision:** `anomaly_scores.confidence = anomaly_score × reference_weight[baseline_source]`, × `early_days_weight` during a merchant's first `cold_start.early_days` days. Weights in `config/detection.yaml` → `confidence` (own 1.0, peer + channel 0.85, peer 0.75, network 0.6, early days 0.8).
**Evidence:** it keeps the strength of the evidence that B's ranking already uses, and lowers it only where the reference is a fallback. On the official data it changes one flagged day: MER-6928 on 4 Sep (network reference, a training false alarm), so cold-start alarms rank lower.
**Limits:** the weights are an assumption, not calibrated (only one merchant starts late). The column does not change flags or the submission.
**What would change our mind:** labelled cold-start incidents to calibrate the weights, or D's impact matrix asking for a different notion of confidence.

## MD-10 — Holiday policy is a config key; network-wide drops stay expected (2026-11-27 16:30)
**Options:** keep the rule implicit in the network ratio · `systemic.holiday_policy: suppress | flag` in `config/detection.yaml`.
**Decision:** add the key, default `suppress`. With `suppress`, a day where the median merchant runs below `network.holiday_ratio_threshold` (0.8) of its expected level scales every merchant's drop expectation by that ratio (unchanged behaviour). With `flag`, each merchant is judged against its usual level, so a network-wide drop is flagged.
**Evidence:** the client answered Question #1 on 2026-11-27: a network-wide holiday drop is normal (`docs/client-answers.md`). 1 Nov 2026 is therefore not flagged. With `suppress` the submission is byte-identical (`make verify`: MATCH). A test checks that `flag` flags a synthetic network-wide drop that `suppress` leaves alone.
**What would change our mind:** the client asking to see holiday drops as alerts, or a holiday that affects only some categories (not modelled, blind spot 5).

## DL-017 — Submission regenerated for the peer-group cold start (2026-11-27 17:17)
**Options:** commit the file the new engine produces · keep the earlier file and switch peer groups off.
**Decision:** commit the regenerated file (approved by the project owner). It supersedes the checksum quoted in earlier entries.
**Evidence:** `make pipeline` on the official files gives SHA-256 `69c7873df23ab40eb22d521f20849d054ba508a1eff51fafedba49e1fa6c24f3` (was `0f370b3d5fbc25e15283ad809c419c66c9dfb6a6557658b5c7f0d120ab4f2943`). Exactly 5 of 711 rows differ, all `anomaly_score` values of MER-6060 on 3, 5, 7, 8 and 9 Nov (MD-08). No `is_anomaly` flag changes, so the training metrics are unchanged. Nothing was edited by hand.
**What would change our mind:** this file having already been submitted, or an audit run that does not reproduce it.

## DL-018 — Incident ranking uses the engine's confidence (not the anomaly score) (2026-11-27 17:24)
**Options:** keep the mean `anomaly_score` as the stand-in (DL-010) · use the mean `anomaly_scores.confidence` published by the engine (MD-09).
**Decision:** use the confidence column, keeping the 0.1 floor. This replaces the `confidence` line of DL-010.
**Evidence:** on the official data, 1 of 15 incidents changes score (MER-6928, 4 Sep, network reference: confidence 0.507 → 0.304); no rank moves. Tests change the column in a database copy and check the queue follows it.
**What would change our mind:** calibrated cold-start weights from labelled incidents.

## DL-019 — Accounts: open reading, a supervisor and seven category managers (2026-11-27 17:41)
**Options:** no sign-in (original plan) · one shared admin token · named accounts with roles · SATIM single sign-on.
**Decision:** named accounts with two roles; reading stays open. This replaces the "no login" assumption of the plan, because events, uploads and live controls change what operators see. One password per account (project owner's decision): demo default `supervisor`, and each manager's is the word after the dot (`manager.food` / `food`), replaceable with `SATIM_PASSWORDS` in `.env`; scrypt hashes and sessions are kept in memory; five failures lock a name for 60 s; admin actions are written to the operator SQLite file.
**Evidence:** tests cover the lockout, expiry, restart, role checks on `POST /pipeline/runs` and that no password or token reaches disk.
**Limits:** the demo passwords are public and follow from the username, so anyone who can reach the app can sign in as any account; acceptable only while the ports are bound to 127.0.0.1. No HTTPS, password change screen or single sign-on.
**What would change our mind:** any deployment reachable from a network (then strong passwords or SATIM sign-in, over HTTPS).

## DL-020 — Calendar entries lower criticality one level; they never hide or rescore (2026-11-27 19:33)
**Options:** suppress explained anomalies · lower criticality and label them · label only.
**Decision:** lower one level and show "Explained by event", applied when results are read. `higher` explains a payment-count surge only; `lower` explains drops only; fixed holidays count as `lower`. Silence, declines, cancellations and unusual amounts are never explained, because they point at a problem rather than a busy or quiet day. Moving holidays with approximate dates left the pipeline holiday file; the supervisor enters them (project owner's decision).
**Evidence:** tests cover each matching rule, the never-softened signals, incidents, live alerts, and that the database and the submission are unchanged (`make verify`: MATCH). On the real data, an event on MER-7916's surge day (29 Oct) shows Critical → High with the score unchanged.
**Limits:** an entry is trusted as entered (who and when are recorded). With `as_of`, entries are applied as they stand now. An event cannot teach the detector anything: it only changes how a flag is presented.
**What would change our mind:** labelled event days showing that events should also change the expected level (then a forecast input, not a label).

## DL-021 — Criticality from money at risk (business rule B1) (2026-11-27 20:02)
**Options:** keep the provisional rule (interruptions always Critical, then two surprise cut-offs) · apply the business pack's money-at-risk matrix.
**Decision:** apply B1. Impact per day = missing accepted value for drops, interruptions and declines, or 10 % of the extra value for upward types, against the median of the previous four usual same weekdays. Level = the higher of the impact band (200,000 / 50,000 / 15,000 DZD) and the type minimum (interruption High; drop and decline Medium; upward types Low), one level higher at most for a loss lasting three days or a second episode within 14 days. Every constant is in `config/detection.yaml` → `criticality`; past days only. The band values are the business pack's proposal, not official SATIM thresholds.
**Evidence:** flags, scores and the submission are unchanged (`make verify`: MATCH). On the official data 44 of 70 flagged days change level (Critical 32 → 21, High 10 → 27, Medium 24 → 17, Low 4 → 5); 15 incidents remain and 7 change rank. Training episodes match the business pack's table closely: MER-3964 Critical, MER-5940 rising to Critical, MER-3470 High, MER-9151 Medium then High, MER-1741 and MER-4705 mostly Medium; MER-8410 differs (one day flagged, Medium).
**Limits:** one level per merchant-day, so an episode's first days can show a lower level than its later ones. A live day in progress gets the type minimum only. Without history the impact is unknown and the type minimum applies.
**What would change our mind:** SATIM's own severity thresholds or cost ratio.

## DL-022 — Ask SATIM speed: preload the model, shorter answers, smaller context (2026-11-27 21:08)
**Options:** smaller model · skip the tool-choice call for common questions · stream the answer · keep the model and cut what it writes.
**Decision:** keep qwen2.5 7B. Load it when the API starts and keep it 24 h (`warm_up`, `keep_alive` in `config/assistant.yaml`); at most 3 short sentences (rule 5) and `num_predict` 200, with an answer cut by the limit ending at its last full sentence; `num_ctx` 4096 (questions use about 2,500 tokens). Attempts to override the rules ("ignore your instructions", "system prompt") are refused before the model.
**Evidence:** profiling five demo questions inside Docker: each answer is two model calls, and writing the answer dominates at about 30 tokens/s, because the 5.2 GB model does not fit fully in the 6 GB GPU (about 1 GB runs on the CPU). Average 6.1 s → 3.9 s, slowest 10.1 s → 4.7 s; the first question no longer waits 30-60 s for the model to load. Benchmark (52): 98 % overall, safety 8/8, right tool 100 %, facts 98 %, median 3.7 → 2.9 s, p95 7.9 → 5.0 s.
**Limits:** answers are shorter; the speed depends on free GPU memory on the demo laptop.
**What would change our mind:** a smaller model that keeps the benchmark at 95 % or more (it would fit the GPU entirely), or a larger GPU.
