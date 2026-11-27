# Guide for D: business documents, wording and demo

From: B (backend). Date: 2026-11-27. Checked against `main` at `83c41fe`.
This adds to `notes-for-D.md`.

## Where things stand
The product runs. Ask SATIM and the merchant report are built (B built them), so you review their wording.
**The business documents and the demo pack are not in the repository yet.** The work plan weights the
business pack at 10% and the final demo at 8%, and says each document must change a screen, rule or
setting in the product. If you have drafts elsewhere, add them.

## Setup
1. `git checkout main && git pull`
2. Put the 4 official files in `data/raw/` and create `.env` (README, "Run everything with Docker").
3. `docker compose up --build -d` → dashboard `http://localhost:8080`.
4. For Ask SATIM: install Ollama, then `ollama pull qwen2.5:7b-instruct`.

## Rules
- Work on a branch and open a pull request. Do not push to `main`.
- Follow the vocabulary list in `config/wording.yaml` in every document and screen.
- Never include a card number, even as an example.
- Mark every figure as **measured** (from the app or `docs/model-architecture.md`) or **assumption**.
- Commit each document separately.

---

## Task 1: B1 to B4, in `docs/business/` (priority 1, 1–2 pages each)
| File | Content | What it must change |
|---|---|---|
| `B2-users-decisions-map.md` | Users, the decision each takes, what they must see in the first 10 s | Command Center layout (C) |
| `B1-anomaly-taxonomy-impact-matrix.md` | Each signal: meaning, typical cause, owner, cost of a miss and of a false alarm, criticality rule | `criticality:` in `config/detection.yaml` (A applies it); owners, actions and severity weights in `config/triage.yaml` (B applies them) |
| `B4-explanation-standard.md` | Sentence structure, approved and forbidden words, how numbers are shown, good and bad examples | `config/wording.yaml`, explanation texts, assistant refusals |
| `B3-value-case.md` | Analyst minutes per false alarm, hours saved per detected interruption, merchant value per hour | Pitch slides and model report discussion |

Do **B1 first**: A is waiting for it. Today's criticality rule is marked as a placeholder
(interruptions are always Critical, then two score thresholds). Current owners and actions per signal are
in `config/triage.yaml`.

Measured numbers you can use for B3 (training period):
- 7 of 7 labelled episodes found; day precision 0.88, recall 0.94; episode precision 0.70.
- 4 false-alarm days out of 1,859 normal merchant-days.
- Test period: 37 of 711 merchant-days flagged.
- Stated limit: one-day −60% drops are not detected.

## Task 2: traceability table and extension justification (priority 1)
- `docs/traceability.md`: a table `Deliverable | Decision | Where in product | Config key`, with at least
  one row for each of B1–B4. Only list changes that really exist.
- `docs/business/extensions-justification.md`: why triage (ranked incidents), the 7-day outlook, Ask SATIM
  and the merchant report matter to an operator. Check which have a screen: the outlook and the report
  need C's work.

## Task 3: wording review (priority 2)
| What | Where |
|---|---|
| Instructions given to the model | `backend/satim/api/assistant/engine.py` → `SYSTEM_PROMPT` |
| Refusal messages (EN, FR) | same file → `REFUSALS` |
| Words refused before the model runs | `config/assistant.yaml` → `refuse` |
| Sample questions | `frontend/src/components/AskSatimDrawer.jsx` → `SAMPLE_PROMPTS` |
| Merchant report sentences | `backend/satim/api/repositories/reports.py` |
| Likely cause and first action per signal | `config/triage.yaml` → `actions` |

Check clarity for a non-technical operator, natural French, and short sentences. Change text only, and tell
B: some tests check these sentences. `SYSTEM_PROMPT` changes can lower answer quality, so ask B to re-run
the benchmark.

## Task 4: demo pack (priority 1 on the last day)
- `docs/demo-script.md`, about 7 minutes:
  1. Command Center: what is wrong now.
  2. Incident #1 and why it is ranked first.
  3. One anomaly explanation, then its payments.
  4. Merchant detail, outlook and PDF report (after C's work).
  5. Ask SATIM: one answered question and one refusal.
  6. Governance: validation, rejected alternative (after A's work), data quality, compliance badge.
  7. Value case and honest limits.
- `docs/limits.md`: start from `model-architecture.md` §6, and add: the assistant needs a local model and
  can refuse a valid question; it speaks English and French; forecasts and the report are not replayed.
- `docs/qa-matrix.md`: one row per entry in `docs/decision-log.md` and per B3 assumption, with two
  teammates able to answer each.
- Pitch slides.
- A screen recording of the full demo as a backup.

## Task 5: rehearsal on the demo laptop (priority 1)
- Run the whole script twice, from `docker compose up --build -d`.
- Ask one throwaway question first: the first answer after 30 minutes idle takes 30–60 s. Later ones take
  about 1–8 s.
- Rehearse the exact demo questions, for example "What should I handle first today?" and "Quels
  commerçants ont une activité inhabituelle cette semaine ?". For a refusal, ask for a card number.
- Ask two people outside the team what is wrong on the first screen after 10 seconds, and note the result
  in B2.

## Client questions
Question 1 is answered: a network-wide holiday drop is normal. The plan lists others still open if you
have not asked them: whether every merchant in a multi-merchant outage counts as anomalous, how new
merchants are treated in their first days, whether a few silent hours make an anomalous day, who the daily
user is, and the cost of a missed outage against a false alarm. The last two feed B2 and B3.
