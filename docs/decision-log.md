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

## MD-07 — LightGBM evaluated as challenger E9, rejected (2026-11-27 03:20)
**Options:** LightGBM as primary detector (the superseded §6.1 design) · LightGBM as a challenger · not evaluated.
**Decision:** LightGBM implemented as challenger E9 under the MD-01 protocol and rejected. B1 stays primary.
**Evidence:** fixed small, regularised hyper-parameters (no tuning, since 7 episodes would only tune to the folds). E9 finds 3/7 episodes, day recall 0.42, PR-AUC 0.625 at 5 FP days, vs B1 7/7, 0.94, 0.944 at 4 FP days. It does no better than E6 logistic (4/7, 0.621). It flags 0 of 4 SPIKE_AMOUNT and 0 of 4 ATYPICAL_SURGE days: each type is a single episode, so its held-out fold contains no training example of that signature.
**What would change our mind:** several labelled episodes per anomaly type, and E9 beating B1 on LOEO PR-AUC *and* FPR.
