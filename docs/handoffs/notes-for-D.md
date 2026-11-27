# Notes for D (wording, assistant, reports)

From: B (backend). Date: 2026-11-27.
The project owner asked B to build Ask SATIM (feature #8), which the plan had given to D. Please review
the wording. Change texts in the files listed below only, and tell B so the tests can follow.

## Texts to review
| What | Where |
|---|---|
| Instructions given to the model | `backend/satim/api/assistant/engine.py` → `SYSTEM_PROMPT` |
| Fixed refusal messages, EN / FR / Arabic / Darija | `engine.py` → `REFUSALS` (please check the Darija) |
| Words that trigger a refusal before the model runs | `config/assistant.yaml` → `refuse` |
| Sample questions in the dashboard | `frontend/src/components/AskSatimDrawer.jsx` → `SAMPLE_PROMPTS` |
| Merchant brief sentences | `backend/satim/api/repositories/reports.py` |

## Behaviour to know
- Darija questions are understood, but answered in French. The model loops or switches to Chinese when
  asked to write Darija (DL-015).
- Every answer is checked before it is shown:
  - numbers must come from the data;
  - no card data and no forbidden words;
  - the right language.
- A failing answer is retried once, then replaced by a fixed refusal message.
- The 16 test questions and their results are summarised in DL-015.
