# Guide for B: technical work taken over from D, and integration

Date: 2026-11-27. D now does business writing, wording review and presentation only
([guide-D.md](guide-D.md)). All computer work from D's role is listed here.

## Start now (D and C depend on these)
| # | Task | Detail | Done when |
|---|---|---|---|
| 1 | Walkthrough for D | 20 minutes on the running dashboard | D can start B1 and B2 |
| 2 | Banned-word list for D | Send `forbidden` from `config/wording.yaml` as a message | Sent |
| 3 | Review document for D | Every user-readable sentence, EN and FR: `REFUSALS` (`api/assistant/engine.py`), merchant report (`api/repositories/reports.py`), `config/triage.yaml` actions and causes, sample questions (`AskSatimDrawer.jsx`), 3–5 real explanations | D has one document |
| 4 | Real figures for B3 | Average accepted value per merchant per hour, from the database | Sent to D |

## As D's documents arrive
| # | Task | Detail |
|---|---|---|
| 5 | Add B1–B4 | `docs/business/`, one commit each; run the wording check on each |
| 6 | Apply B1 | `config/triage.yaml` owners, actions, severity weights; send the criticality rule to A for `config/detection.yaml` |
| 7 | Apply B2 | Send the 10-second layout order to C |
| 8 | Apply B4 | `config/wording.yaml`, refusals, report sentences. Explanation templates are in A's `explain.py`: agree with A first |
| 9 | Apply the wording review | Update tests; re-run the assistant benchmark if `SYSTEM_PROMPT` changes |
| 10 | Review `SYSTEM_PROMPT` | Technical review, formerly D's |
| 11 | Traceability | `docs/traceability.md` (Deliverable, Decision, Where in product, Config key) with a test that each config key exists |
| 12 | Extensions page | `docs/business/extensions-justification.md` from D's text |
| 13 | Decision log | One entry per business decision applied, each its own commit |

## Integration with A and C
- Add `peer_category_channel` and `peer_category` to the API `benchmark` values before A's branch merges.
- Adjust `backend/Dockerfile` if A moves LightGBM into runtime requirements.
- Use A's `confidence` column in incident ranking when it exists.
- Help C connect the outlook, report, compliance, replay and traceability endpoints.
- Update the API changelog for every contract change.

## Demo and release
- Technical limits list for D; technical answers for the questions sheet (with A and C).
- Prepare the demo laptop: Docker, Ollama, model, one warm-up question; operate it in rehearsals.
- Record the backup video.
- Final checks: `make lint`, `make test`, `docker compose run --rm verify` (`MATCH`), clean-folder rebuild.
- Tag `v1.0-submission` (only with approval).

## Order
1–4 first, then 5–8 as B1 and B2 arrive, integration as A and C open pull requests, and the release checks
last.
