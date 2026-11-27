# Guide for A: anomaly engine and validation

From: B (backend). Date: 2026-11-27. Checked against `main` at `83c41fe`.
This replaces `request-for-A.md`.

## Where things stand
Your engine is merged and works inside the app. A fresh copy rebuilds in Docker, and `verify` prints
`MATCH` for the submission CSV (SHA-256 `0f370b3d…`). 340 backend tests pass.
The items below are what is still open.

## Setup
1. `git checkout main && git pull`
2. Put the 4 official files in `data/raw/`.
3. `make venv`, then `make reproduce` (must end with `MATCH`).
4. `make test` and `make lint` must both pass before you open a pull request.

## Rules
- Work on a branch and open a pull request. Do not push to `main`.
- `y_pred_anomalies.csv` comes only from the code. No hand edits, no hard-coded dates or merchants.
- Thresholds go in `config/*.yaml`.
- Follow the vocabulary policy in `config/wording.yaml`, including in docs and notebooks.
- `masked_pan` is never stored, served or logged.
- If a change alters the CSV, **stop and tell the team** before committing it: say which rows changed
  and why, then commit the new CSV and SHA together.

---

## Task 1: show the rejected alternatives in the app (priority 1)
**Problem.** `GET /model/report` and the Governance page show only `B1_statistical`. Your E6 (logistic),
E7 (Isolation Forest) and E9 (LightGBM) results exist only in the docs and notebook. The rules say all
metrics must be computed by the backend pipeline, and the rejected alternative is part of the 25% engine
score.

**Do.** Have the pipeline write one `model_metrics` row for each challenger.
- Where: `pipeline/run.py` (the `metrics` table, which writes only B1 today). The functions already exist
  in `pipeline/challengers.py`, and `experiments.py` shows how to call and evaluate them.
- Columns: `run_id, model_name, split_name, precision, recall, f1, fpr, pr_auc,
  episode_precision_overlap, episode_precision_strict, episode_recall, n_pred_episodes, n_true_episodes,
  tp, fp, fn, tn, flag_rate_train, flag_rate_test`. Use NULL where a value is not defined.
- Give `flag_rate_train` and `flag_rate_test` the **same B1 values on every row**: the API reads them from
  the first row.
- Names such as `E6_logistic`, `E7_isolation_forest`, `E9_lightgbm`. Use an honest `split_name` (for
  example `train_loeo` for leave-one-episode-merchant-out).
- LightGBM is only in `requirements-dev.txt`. To run E9 inside the pipeline it must move to
  `requirements.txt`, and the Docker image may need a system library. `backend/Dockerfile` is B's file, so
  tell B. The alternative is to publish E6 and E7 only (scikit-learn is already a runtime dependency).
- Measure the extra run time and report it.

**Done when** `GET /api/v1/model/report` lists B1 and the challengers, `make verify` prints `MATCH`, and
tests cover the new rows.

**Random Forest:** the earlier note asked for it. The requirement is Random Forest **or** LightGBM, and
E9 (LightGBM) already covers it. Add Random Forest only if time is left.

## Task 2: peer-group benchmark for new merchants (priority 1)
**Problem.** A merchant with fewer than `reference.min_own_days` (7) own days is blended with a
network-wide prior only (`detector.py`). Requirement #9 asks for a peer group.

**Do.**
- Peers = same `category` **and** same dominant `channel`.
- If there are fewer than N peers (put N in `config/detection.yaml`), use category-only peers, then the
  network.
- Peers must use past data only (no look-ahead).
- Write the level used to `baseline_source`: `own`, `peer_category_channel`, `peer_category`, `network`.
- Tell B the final values: the API schema lists the allowed ones, so B must add the two new ones **before**
  your branch merges. C then shows a badge.

**Done when** each fallback level has a test, the no-look-ahead test still passes, and you have reported
whether any test-set flag changed. If it did and validation got worse, keep the old behaviour and record
why in the decision log.

## Task 3: apply D's criticality matrix (priority 2, after D delivers B1)
`config/detection.yaml` still says: "Placeholder until the B1 impact matrix is approved: interruptions are
always Critical." The jury checks that business documents change the product.
- Update `criticality:` (and `explain.py: criticality()` if the matrix needs more than two thresholds).
- `make verify` must still print `MATCH`: criticality should not change flags.
- B passes you D's rule when it arrives.
- Record it in the decision log (own commit), citing D's document.

## Task 4: confidence column (priority 2)
Incident ranking is `impact × severity × confidence × urgency × actionability`. B uses `anomaly_score` as
confidence for now.
- Add `confidence` in [0, 1] to `anomaly_scores`, lower for peer or network fallbacks and early days.
- Put its factors in config. Tell B the column name so `pipeline/incidents.py` can use it.

## Task 5: holiday policy in config (priority 3)
The client answered that a network-wide holiday drop is **normal**, so today's behaviour is correct.
- Add `systemic.holiday_policy: suppress | flag` to `config/detection.yaml`, default `suppress`, wired
  into the detector.
- The CSV must not change with `suppress`. Add a decision-log entry that cites the client answer.

## Task 6: small fixes and documents (priority 3)
- `privacy.PAN_PATTERN` matches any run of 13–19 digits, including float decimals. Suggested:
  `(?<![\d.])\d{13,19}(?!\d)`. Keep the masked-format part.
- `docs/model-architecture.md` §6 point 2 says incident grouping is "not built yet". It is built
  (`pipeline/incidents.py`, DL-010). Update it after Tasks 1 and 2.
- Add a short table mapping the requirement's signals S1–S5 to the engine's signals, especially how
  "atypical against its own history" is covered while `S5_mix` is disabled (MD-05).
- `docs/satim-modeling-report.pdf`: B patched one disallowed word directly in the PDF. Make the same
  change in your source file, or the next export brings it back.

## Be ready to explain in Q&A
- Why a statistical detector beats the supervised challengers here (MD-01, MD-07).
- Why the threshold comes from the false-positive rate (MD-02).
- Why 5.2% of test days are flagged against 1.7% in training (`model-architecture.md`, sanity check).
- The blind spots: stress tests detect 0% of one-day −60% drops.
