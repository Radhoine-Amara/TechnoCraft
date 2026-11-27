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
- **Grouping (spec #5).** For each day, flagged merchant-days of the same `merchant_category` form one incident when at least `min_group_merchants` (2) merchants are affected. The rest are grouped by `payment_channel` (the merchant's dominant channel up to that day), with the same minimum. Anything left over is a single-merchant incident. Incidents with the same group on consecutive days are merged.
- **Lifecycle (spec #11).** Each incident looks at the day after its last flagged day:
  - `ongoing`: there is no next day yet, or a member is flagged again.
  - `recovering`: no member is flagged, but a member's count is still outside the normal band λ ± z·√λ.
  - `recovered`: back inside the band.
  - The status is `Recovered` only for `recovered`; otherwise it is `Active`.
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
- On the real data, 70 flagged merchant-days collapse into fewer incidents. The largest is Food & Dining on 26–29 Oct, with 2 merchants on 4 consecutive days.
- 70 rows take well under 50 ms to compute, so recomputing on read costs nothing.

**What would change our mind:**
- SATIM's cost ratio for a missed outage against a false alarm (Client Question #6), which would re-weight severity.
- An engine confidence column, which would replace the stand-in.
- Data volumes where computing on read costs more than about 100 ms. Incidents would then move into a pipeline stage.
