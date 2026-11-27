# SATIM – Payment Anomaly Intelligence
## Anomaly engine — architecture & model card

> **Status:** implemented on branch `feat/anomaly-engine` (2026-11-26). Implements `docs/design/modeling-plan.pdf`
> (§P1–P12), which **supersedes** the LightGBM-led hybrid of `docs/design/02-architecture.md` §6.1 (see MD-01).
> All numbers below come from `make pipeline`, `make experiments` and `make stress` on the official files.

---

## 1. What the engine does

For every merchant-day it answers one question: **how unlikely is today if this merchant behaved
normally?** Each signal turns a tail probability *p* into a *surprise* `s = −log10(p)`
(s = 3 → a 1-in-1,000 day). All signals share that scale, so

```
S             = max_k s_k                       (strongest signal also drives the explanation)
is_anomaly    = S ≥ S*        (or S ≥ 0.7·S* when the previous day was flagged — hysteresis)
anomaly_score = 1 / (1 + exp(−(S_eff − S*) / 0.5))   ⇒  score ≥ 0.5  ⇔  is_anomaly
```

`S*` is the smallest threshold with **FPR ≤ 0.3 % on the 1,859 normal training days** — set from
plentiful negatives, not from the 7 positive episodes, so it is stable. Frozen value: **S\* = 3.25**.

Why statistics first, ML second: the training labels hold **31 positive days in only 7 episodes**,
all on 17–24 Oct. A supervised model would memorise 7 events. The labels are used to *validate*, and
to calibrate the false-alarm rate on normal days — not to learn the detector.

## 2. Pipeline

```mermaid
flowchart LR
    RAW[("data/raw/*.csv")] --> ING[ingest<br/>schema + SHA-256]
    ING --> CLN[clean<br/>§P2 rules, issues table]
    CLN --> PRV[privacy<br/>masked_pan → card_ref HMAC]
    PRV --> FEA[features<br/>full merchant×day grid,<br/>daily aggregates, calendar]
    FEA --> DET[detector<br/>past-only reference,<br/>surprise signals]
    DET --> SCO[scoring<br/>S*, hysteresis, score]
    SCO --> EXP[explain<br/>grounded templates]
    SCO --> EVA[evaluate<br/>episodes, FPR, PR-AUC]
    SCO --> OUT[export<br/>y_pred_anomalies.csv + .sha256]
    EXP & EVA --> STO[(store<br/>satim.duckdb, atomic swap)]
    DET -.-> XP[experiments / challengers / stress<br/>offline, same protocol]
```

| Module (`backend/satim/pipeline/`) | Responsibility |
|---|---|
| `ingest.py` | Read the 4 CSVs as text, validate columns, hash inputs. `SchemaError` → exit 2. |
| `clean.py` | Rules in order: date → window → merchant → exact duplicates → amount → status → channel → category → key duplicates. Invariant `rows_in = kept + dropped`. |
| `privacy.py` | `card_ref = HMAC-SHA256(secret, masked_pan)[:12]`; PAN never reaches features, DB, CSV or logs. |
| `features.py` | Merchant table, complete grid (first-seen → 13 Nov ∪ template keys), daily aggregates, holidays. |
| `detector.py` | Chronological walk; reference + 8 signals (7 enabled). Independent of `S*`. |
| `scoring.py` | Threshold, hysteresis, score mapping, FPR-controlled calibration. |
| `explain.py` | Evidence dict + 4-sentence plain-language explanation, wording guard. |
| `evaluate.py` | Point metrics, episode precision (overlap/strict), episode recall, merchant-bootstrap FPR CI, per-type recall. |
| `challengers.py` | B0 naive rule, E6 logistic LOEO, E7 IsolationForest, E9 LightGBM LOEO. |
| `experiments.py`, `stress.py` | §P7 experiment table and `run_challengers` (shared by the pipeline), §P8.5 stress tests. |
| `export.py`, `store.py`, `run.py`, `cli.py` | Submission, DuckDB atomic swap, orchestration, CLI. |

All parameters live in `config/detection.yaml`, `config/cleaning.yaml`, `config/triage.yaml` and
`config/wording.yaml` (ADR-013).

## 3. The reference ("normal") — the most important design choice

For merchant *m* on day *d*, using **only past days of *m* that are not contaminated**
(a day with raw `S ≥ 3.0` is kept out of later references, so an 8-day outage never becomes normal):

| Quantity | Definition |
|---|---|
| Weekday factor `w_dow` | Network mean count on that weekday / overall mean, over past clean days, shrunk toward 1 (k = 2 weeks). Fri/Sat ≈ 1.10. |
| Expected count `λ` | `mean_past(n / w_dow(past)) × w_dow(d)` — expanding window. |
| Cold start (< 7 own days) | `λ = (n_own·λ_own + 5·λ_prior) / (n_own + 5)`. `λ_prior` = median level of **established peers** (≥ 7 clean own days, past data only): same category and same dominant channel (`peer_category_channel`), else same category (`peer_category`), each needing ≥ `cold_start.min_peers` (3) peers, else the network median (`network`). A merchant with no past day has no dominant channel yet and starts at `peer_category`. Surprise ×0.8 on days 1–3. The level used is written to `baseline_source` (MD-08). |
| Network ratio | `median_m(n/λ)` over merchants with own history. If < 0.8 (holiday-like), `λ' = λ·ratio` for drop signals. |
| Decline / reversal base rate | `r0 = (k_past + 50·r_net) / (n_past + 50)` — shrunk toward the network rate. |
| Amount reference | centre = median of past daily log-medians; σ = pooled within-day log-amount SD. |

## 4. Signals

| Signal | Test | Notes |
|---|---|---|
| `S1_drop` | Poisson `P(N ≤ n \| λ')` | Single day. |
| `S1_sustained_drop` | Poisson `P(ΣN ≤ Σn \| Σλ')` over 3 days | Only if today alone has p ≤ 0.1, so recovery days do not echo. Catches −60 % drops that are noise day by day. |
| `S4_interruption` | `P(N = 0) = e^{−λ'}` when λ' ≥ 5 | Zero-activity day. |
| `S2_volume` | Poisson `P(N ≥ n \| λ)` | Surge. |
| `S2_amount` | `z = (log median_d − centre) / √((1.2533σ)²/m + 0.05²)`, one-sided normal | The median's **sampling error** term is essential: without it, all false alarms came from low-count days. |
| `S3_decline` | Binomial `P(K ≥ k \| n, r0)` | |
| `S6_reversal` | Binomial on cancelled + refunded | Catches ATYPICAL_SURGE (cancellations 18–33 %). |
| `S5_mix` | χ² of channel mix vs past mix | **Implemented, disabled** (E8: adds false alarms, no recall). |

### Requirement signals (FR-A2) → engine signals

| Requirement | Engine signal(s) | How it is covered |
|---|---|---|
| S1 drop | `S1_drop`, `S1_sustained_drop` | One day, and the sum of 3 days for gradual drops (MD-04). |
| S2 surge (volume or amounts) | `S2_volume`, `S2_amount` | Count upper tail; median amount with its sampling error (MD-03). |
| S3 rejection-rate rise | `S3_decline` | Binomial tail against the merchant's own decline rate. |
| S4 interruption | `S4_interruption` | Zero payments when λ ≥ 5. Zero days are explicit grid rows. |
| S5 atypical vs own history | every signal above, and `S6_reversal` | Each signal compares today with **this merchant's own clean past** (expected count, decline and reversal rates, amount level), so "atypical against its own history" is the detector's core test, not one extra signal. `S5_mix` (channel mix) is one more reading of it; it is disabled because it added false alarms and found nothing extra (MD-05, E8). |
| S6 cancellation spike (extension) | `S6_reversal` | Cancelled + refunded share. Catches ATYPICAL_SURGE. |
| S7 channel-specific outage (extension) | not covered | Seen only if total volume drops (blind spot 4). |
| S8 multi-merchant incident (extension) | incident layer | Groups flagged episodes across merchants (DL-010; blind spot 2). |
| S9 new-merchant ramp (extension) | cold start | Peer/network prior for < 7 own days, surprise ×0.8 on days 1–3. |

Optional Negative Binomial (`count_model.family: auto`) exists; EDA showed dispersion var/mean = 1.02
(max 1.43), so Poisson is adequate and E2 had no effect.

## 5. Validation (§P8 protocol, training labels)

The detector never trains on labels and every reference is past-only, so scoring all 1,890 labelled
days is already out-of-sample. The only label use is the FPR calibration of `S*` on normal days.

**Selected configuration (B1):** S\* = 3.25

| Metric | Value |
|---|---|
| Episodes found | **7 of 7** |
| Episode precision (overlap / strict) | **0.70 / 0.70** (10 predicted episodes) — target ≥ 0.60 |
| Day precision / recall / F1 | 0.88 / 0.94 / 0.91 |
| FPR on normal days | 0.22 % (4 of 1,859) |
| PR-AUC | 0.944 |
| Recall by type | DROP_VOLUME 9/11 days · INTERRUPTION 6/6 · SPIKE_DECLINED 6/6 · SPIKE_AMOUNT 4/4 · ATYPICAL_SURGE 4/4 |

### Experiments (`make experiments`) — every row recalibrates S* with the same FPR rule

| ID | Change | S* | Ep. precision | Episodes | Day recall | FP days | PR-AUC | Decision |
|---|---|---|---|---|---|---|---|---|
| **B1** | selected | 3.25 | **0.70** | 7/7 | **0.94** | **4** | **0.944** | ✅ selected |
| E2 | Negative Binomial where overdispersed | 3.25 | 0.70 | 7/7 | 0.94 | 4 | 0.944 | no effect → keep Poisson (simpler) |
| E3 | trailing 28-day window | 3.00 | 0.64 | 7/7 | 0.94 | 5 | 0.949 | rejected (more false episodes) |
| E4 | no contamination exclusion | 3.00 | 0.67 | 7/7 | 0.90 | 5 | 0.914 | rejected |
| E5 | no hysteresis | 3.00 | 0.67 | 7/7 | 0.90 | 4 | 0.930 | rejected |
| E5b | no sustained-drop window | 2.75 | 0.62 | 7/7 | 0.74 | 5 | 0.798 | rejected (DROP recall collapses) |
| E8 | channel-mix χ² on | 3.35 | 0.62 | 7/7 | 0.90 | 5 | 0.914 | rejected → S5 disabled |
| B0 | naive ratio rule | — | 0.12 | 6/7 | 0.81 | 53 | 0.720 | the bar — beaten on every metric |
| E6 | logistic regression, LOEO | — | 0.70 | 4/7 | 0.52 | 5 | 0.621 | rejected: misses SPIKE_AMOUNT, SURGE |
| E7 | IsolationForest (unsupervised) | — | 0.55 | 5/7 | 0.58 | 5 | 0.723 | rejected (the D2 "tried alternative") |
| E9 | LightGBM on surprises + relative features, LOEO | — | 0.56 | 3/7 | 0.42 | 5 | 0.625 | rejected: misses SPIKE_AMOUNT, SURGE (MD-07) |

Every pipeline run also stores B0, E6, E7 and E9 in `model_metrics` (stage `challengers`, about 0.5 s),
so `GET /api/v1/model/report` and the Governance page show them next to B1. `split_name` says what each
row is measured on: `train_loeo` = out-of-fold scores from leave-one-episode-merchant-out training,
`train_labelled` = all labelled days, for methods that never see labels. `flag_rate_train/test` on every
row are B1's. If LightGBM's native library is missing, E9 is skipped with a warning; the supervised
challengers are skipped when no labelled anomaly exists. The submission never depends on them.

Per-type recall of the challengers and the per-episode hit table are in
`notebooks/01-anomaly-model-report.ipynb` (`make notebook`).

### Stress tests (`make stress`) — synthetic injections into normal training days, validation only

| Test | Expectation | Result |
|---|---|---|
| Surge ×3 (one day) | detect | 92 % |
| Zero-transaction day | detect | 75 % (misses merchants with λ < ~7.5) |
| Decline rate 40 % (one day) | detect | 67 % |
| Drop −60 % (one day) | detect | **0 %** — see blind spots |
| Systemic drop, 3 merchants −60 %, one day | detect | **0 %** — see blind spots |
| Holiday (all merchants −40 %) | no flags | 0 % ✅ |
| Drift +15 % over 14 days | no flags | 7 % (1 of 14 days) |
| New merchant, first 11 days | FPR ≤ 1 % | 0 % ✅ |

### Test-period sanity check

37 of 711 test merchant-days flagged (5.2 %) vs 1.7 % on train — **outside** the plan's 0.5×–2× band.
Inspection shows coherent multi-day episodes (e.g. MER-7175 interruption 25–29 Oct, MER-3470 declines
25–28 Oct, MER-7916 surge with cancellations 26–29 Oct, MER-8410's training drop continuing) and a
same-day decline rise at 4 merchants on 5 Nov (a probable systemic event). The test period appears
to contain more scenarios than training; we report this rather than raise S* to hit the band.

## 6. Blind spots (honest limits)

1. **Single-day moderate drops on low-volume merchants.** At ~12 tx/day, a one-day −60 % drop
   (≈5 vs 12, p ≈ 0.02) is indistinguishable from noise at a 0.3 % FPR. Detected from day 2–3 via
   the sustained window.
2. **Systemic one-day events** are detected per merchant, so the same limit applies. The incident
   layer is built (`pipeline/incidents.py`, DL-010): flagged episodes of merchants that share a
   category or channel on the same dates become one incident. It groups only days that are already
   flagged, so 3 weak same-day drops that each stay below S* are still missed (stress test: 0 %).
3. **Zero days for very small merchants** (λ < 7.5) cannot reach S*.
4. **Amount drops** and **channel-specific outages** that do not change totals are not tested
   (S5 disabled); a channel outage shows only if total volume drops.
5. **Holidays** are handled by the network ratio, not the calendar. A holiday affecting only one
   category is not modelled. `systemic.holiday_policy` (`suppress`, the default, or `flag`) decides
   whether a network-wide drop is expected; the client confirmed it is (MD-10).
6. **New merchants**: peer-group prior for < 7 days (category + dominant channel, then category, then
   network; MD-08); the dominant channel is weak in this data (top channel 29–48 % of payments).
   The amount signal needs 7 days of own history.
7. Episode precision definition unconfirmed — both overlap and strict variants reported (equal here).

## 7. Reproducibility

`make reproduce` = `init → data → pipeline → verify`. The detector has no randomness; the CSV is
written in template order with `%.6f` floats and LF endings; `outputs/y_pred_anomalies.sha256` is
written next to it, and `make verify` re-runs into a temp dir and compares
(current: `69c7873df23ab40e…`, DL-017). The PAN secret does not affect predictions.
