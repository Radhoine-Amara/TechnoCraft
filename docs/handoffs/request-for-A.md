# Requests for A (anomaly engine)

From: B (backend). Date: 2026-11-27.
These changes touch files A owns (`baselines.py`, `detector.py`, `model.py`, `scoring.py`,
`experiments.py`, `privacy.py`, `config/detection.yaml`). B has not edited them. The API exposes only what
the engine writes to DuckDB.

## 1. Cold start: peer-group benchmark (spec #9). Priority: high
Today a merchant with fewer than 7 own days is blended with a **network-wide** prior
(`baseline_source = 'network'`). Spec #9 asks for a peer group.
- Peers = merchants with the same `category` **and** the same dominant `channel`.
- If there are fewer than N peers (N goes in `config/detection.yaml`), fall back to category-only peers,
  then to the network prior.
- Write the level used to `baseline_source`: `peer_category_channel` | `peer_category` | `network` |
  `own`. The API passes it through as `benchmark`.
- Lower the confidence when a fallback level is used, and flag it (see item 3).
- Please keep `y_pred_anomalies.csv` reproducible, and report whether the test flag set changes.

## 2. Random Forest as a rejected alternative. Priority: high (the jury spec requires RF or LightGBM)
Add RF to the rejected-alternative experiments, alongside E6 (logistic regression) and E7 (Isolation Forest).
- Use the same features and the same folds for all three models: **time-forward** and
  **leave-merchants-out**.
- Report PR-AUC, precision, recall, F1, FPR and episode precision (overlap and strict).
- Make no assumption that RF wins. If it does better on some metric, report that and explain why we still
  keep the statistical engine.
- Write the rows to `model_metrics` (`model_name = 'random_forest'`), so `GET /model/report` shows them
  without any API change.

## 3. Publish a `confidence` column. Priority: medium
Incident ranking uses `impact × severity × confidence × urgency × actionability`. There is no separate
confidence column today, so B uses `anomaly_score` as the stand-in. A `confidence` column in [0, 1] on
`anomaly_scores` would let the ranking reflect cold-start uncertainty. One idea: reduce it for
`network`/peer fallbacks and for the early-days factor.

## 4. Holiday policy as a config key (Client Question #1). Priority: medium
1 Nov 2026 (Revolution Day) is not flagged. Checked by B:
- No date is hard-coded. The label "Revolution Day" comes from `config/holidays_dz_2026.csv`.
- The suppression comes from the **network ratio** (`network.holiday_ratio_threshold: 0.8` in
  `detection.yaml`), not from the holiday file. The file header says so too.
- So the behaviour today is "a network-wide drop is expected", which is one possible answer to Client
  Question #1.

**Client answer (2026-11-27): a network-wide holiday drop is normal.** Today's behaviour is therefore
correct, and `y_pred_anomalies.csv` does not need to change.

Request (lower priority now): add `systemic.holiday_policy: suppress | flag` to `config/detection.yaml`,
wired into the detector.
- Default `suppress`, which matches the client's answer.
- This makes the rule visible in config, and the decision log can cite the client's answer as evidence.

## 5. Tighten the card-number pattern. Priority: low
`privacy.PAN_PATTERN` also matches any run of 13–19 digits, which includes the decimals of a float such as
`0.9367293964957819`.
- Suggested fix: require that the run is not preceded by `.` or a digit, and not followed by a digit,
  e.g. `(?<![\d.])\d{13,19}(?!\d)`. Keep the masked-format pattern as it is.
- The API already rounds every number, and the compliance check (`GET /meta/compliance`) will use this
  tighter rule.
- Nothing changes in the submission CSV (`%.6f`).

## 6. For information
- The test period flags 5.2% of days, against 1.7% in training. Worth one sentence in the model notes
  (drift, or real incidents in the test weeks?).
- `S5_mix` is disabled. The jury spec lists S1–S5, so please say why in the decision log.
