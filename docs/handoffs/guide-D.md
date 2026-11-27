# Guide for D: business, wording and presentation

From: B. Date: 2026-11-27.

**You do not need to code or install anything.** Write in Google Docs or Word and send your documents to
B. B puts them into the project and makes any change in the software.

## 1. What we are building
SATIM processes card payments for merchants (shops, online stores and others). Our application watches
each merchant's daily payments, from 1 September to 13 November 2026, and points out days that are not
normal **for that merchant**. It then says why, who should act, and what to do first.

| Screen or feature | What it answers |
|---|---|
| Command Center (home screen) | What is wrong now, and what do I handle first? |
| Anomalies | Which days were flagged, and why? |
| Merchant Detail | How is this merchant doing? |
| Payments | Which individual payments are behind a flagged day? |
| Network Explorer | How do payment channels and business categories compare? |
| Governance | Can we trust the results? Is the data clean? |
| Ask SATIM | A question box: type a question in English or French and get an answer from our data |
| 7-day outlook and merchant report | Expected activity for next week, and a printable summary (their screens are still being built) |

Ask B for a 20-minute walkthrough before you start writing.

### Words you will meet
| Word | Meaning |
|---|---|
| Anomaly | A merchant's day that is clearly different from its usual behaviour |
| Signal | The kind of problem seen (see the table in B1) |
| Criticality | How serious: Critical, High, Medium or Low |
| Incident | One or several related anomalies shown as a single case to handle |
| False alarm | A day flagged although nothing was wrong |
| Miss | A real problem that was not flagged |
| Extension | A feature added beyond the minimum requirements |

## 2. Rules for everything you write
- Our subject is **unusual activity in operations**. Never suggest wrongdoing or crime by anyone. Say
  "unusual activity" and "declined payments". B will send you the list of banned words and will check each
  document.
- Never write a card number, even an invented one.
- Mark every figure as **measured** (given by B or seen in the app) or **assumption** (your estimate,
  with one line explaining it).
- Keep sentences short. The reader is an operator or a jury member, not an engineer.
- Each of B1 to B4 must end with a box: **"What this changes in the product"**. The jury checks this.

## 3. Your tasks, in order

| Order | Document | Length | Who waits for it |
|---|---|---|---|
| 1 | B1: problem types and their impact | 1–2 pages | A and B |
| 2 | B2: users and their decisions | 1–2 pages | C |
| 3 | B4: how we explain things | 1 page | B |
| 4 | B3: value for SATIM | 1–2 pages | your slides |
| 5 | Why our extensions matter | 1 page | slides |
| 6 | Review of the app's sentences | comments | B |
| 7 | Demo script, slides, honest limits, questions and answers | see below | the whole team |

Send each one as soon as it is ready. Do not wait to finish them all.

### Task 1: B1, problem types and their impact
Fill in this table. The first three columns describe what the application does today. Change an owner or an
action if you think another is better.

| Problem type | Responsible team today | First action today | Typical business cause | Cost if missed | Cost of a false alarm | Seriousness (Critical / High / Medium / Low) and why |
|---|---|---|---|---|---|---|
| Fewer payments than usual (one day) | Merchant Relations | Call the merchant to confirm the shop is operating | | | | |
| Fewer payments for several days | Merchant Relations | Call the merchant | | | | |
| Many more payments than usual | Merchant Relations | Ask about a promotion or event | | | | |
| Unusually large payment amounts | Acquiring Risk Review | Review the largest payments with the bank | | | | |
| Many more declined payments | Gateway Operations | Check the reasons for the declines | | | | |
| No payments at all | Terminal & Network Support | Ask the bank's terminal support to check the connection | | | | |
| Many more cancellations and refunds | Merchant Relations | Ask the merchant why | | | | |

Then answer in a few lines:
1. When should each level apply? The application can use the **problem type** and **how unusual** the day
   is (very far from normal, or only moderately). Today: "no payments at all" is always Critical, other
   types depend only on how unusual the day is.
2. Incidents are ranked by money at risk × seriousness × certainty × urgency × how clear the next action
   is. Today seriousness counts as Critical 1, High 0.75, Medium 0.5, Low 0.25. Keep or change these
   numbers, and say why.

### Task 2: B2, users and their decisions
- Describe 3 or 4 users, for example the monitoring operator, the merchant relationship analyst, the
  supervisor and technical support.
- For each: the decision they take, what they need to see, and which screen gives it.
- State what the operator must understand **within 10 seconds** of opening the home screen, in order.
- Test it: show the home screen to two people outside the team for 10 seconds, ask "what is wrong?", and
  write down their answers. B will open the screen for you.

### Task 3: B4, how we explain things
- The structure of an explanation, for example: what happened → compared with what is usual → likely cause
  → who acts and first action.
- Words to use and words to avoid.
- How to write numbers (amounts in DZD, percentages, dates).
- Three good examples and three bad examples, in French and English. B will give you real explanations from
  the app to work from.

### Task 4: B3, value for SATIM
Estimate, and explain each estimate:
- minutes an employee spends checking one false alarm;
- hours saved when a stopped payment terminal is detected early;
- average payment value a merchant handles per hour (ask B for the real figure from the data);
- the resulting benefit per month.

Measured results you may quote (on the 54-day period where the correct answers were known):
- All 7 known problem periods were found.
- The application raised 10 alert periods; 7 matched a real problem.
- Of 100 flagged days, about 88 were real problems.
- Of 100 real problem days, about 94 were flagged.
- 4 false alarms among 1,859 normal merchant-days.
- Limit: a one-day fall of 60% for a typical small merchant is usually not detected that same day.

In the later period, where correct answers are not given, 37 of 711 merchant-days were flagged. We cannot
say how many of those are correct.

### Task 5: why our extensions matter
One short paragraph each, from the user's point of view: ranked incidents, 7-day outlook, Ask SATIM,
merchant report. Give the problem solved, who benefits, and one example.

### Task 6: review the app's sentences
B sends you a document with every sentence a user can read from Ask SATIM, the merchant report and the
explanations, in English and French. Comment where a sentence is unclear, too long, too technical or in
unnatural French. B makes the changes.

### Task 7: the presentation (about 7 minutes)
- **Demo script.** What is said and shown, minute by minute:
  1. The problem and the user.
  2. Home screen: what is wrong now.
  3. The first incident and why it is first.
  4. One flagged day, its explanation and its payments.
  5. One merchant, next week's outlook and the report.
  6. Ask SATIM: one question answered and one refused.
  7. Why the results can be trusted (A or B explains).
  8. Value for SATIM and honest limits.
- **Slides** based on B2, B3 and the extensions page.
- **Honest limits:** one page in plain language. B gives you the technical list.
- **Questions and answers:** list likely jury questions. Write the business answers; A, B and C write the
  technical ones. Each question needs two people able to answer it.
- **Rehearse twice** with the team. You lead the timing; B operates the laptop.

## 4. Client questions
Question 1 is answered: a drop across the whole network on a public holiday is normal. If still allowed,
these help your documents most:
1. Who uses such a tool every day, and what do they decide first? (B2)
2. Which costs more: missing a real problem, or raising a false alarm? (B1, B3)

Tell B the answers, because they may change the application.

## 5. How to send your work
Send each document (Word or Google Docs link) to B, named `B1`, `B2`, `B3`, `B4`, `Extensions`, `Demo`,
`Limits`, `Questions`. Write what you are unsure about at the top.
