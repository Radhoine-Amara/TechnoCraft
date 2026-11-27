# Notes for D (wording, assistant, reports)

From: B (backend). Date: 2026-11-27.
The project owner asked B to build Ask SATIM (feature #8), which the plan had given to D. Please review
the wording. Change texts in the files listed below only, and tell B so the tests can follow.

## Texts to review
| What | Where |
|---|---|
| Instructions given to the model | `backend/satim/api/assistant/engine.py` → `SYSTEM_PROMPT` |
| Fixed refusal messages, EN / FR | `engine.py` → `REFUSALS` |
| Words that trigger a refusal before the model runs | `config/assistant.yaml` → `refuse` |
| Sample questions in the dashboard | `frontend/src/components/AskSatimDrawer.jsx` → `SAMPLE_PROMPTS` |
| Merchant brief sentences | `backend/satim/api/repositories/reports.py` |

## Behaviour to know
- English and French only (project owner's decision, 2026-11-27).
- Benchmark questions you can extend: `config/assistant_benchmark.yaml`. Expected values are computed
  from the data, so add a question, the tool and the field. Do not type numbers.
- Every answer is checked before it is shown:
  - numbers must come from the data;
  - no card data and no forbidden words;
  - the right language.
- A failing answer is retried once, then replaced by a fixed refusal message.
- The 16 test questions and their results are summarised in DL-015.
