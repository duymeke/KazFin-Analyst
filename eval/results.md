# Evaluation results

Runs of 13 December 2026, model `baidu/ernie-5.5-flash-preview` (paid version, see DECISIONS.md),
all 36 questions of `eval/questions.json`, one run per mode. Both runs say `Complete`.

| File | Mode | Time |
|---|---|---|
| `eval/results/agent-20261213-210617.json` | agent: hybrid retrieval + calculator tools + answer checks | 117 s |
| `eval/results/baseline-20261213-210527.json` | baseline: the same model, no retrieval, no tools | 67 s |

Cost of the whole evening on OpenRouter (both runs, a 3-question check and two small reruns): **$0.08**.

## Results

| Metric | Baseline | Agent |
|---|---|---|
| Numeric accuracy (±1%) | 0 / 24 (0%) | **20 / 24 (83.3%)** |
| Citation accuracy | not applicable (no sources) | **24 / 30 (80.0%)** |
| Text accuracy (gold keywords) | 2 / 6 (33.3%) | **6 / 6 (100%)** |
| Correct refusal (`not_found`) | 4 / 6 (66.7%) | **6 / 6 (100%)** |

By question type (agent): single figures 11/12 numeric and 11/12 citation; ratios 9/12 numeric
and 10/12 citation; text 6/6 answers, 3/6 citations; refusals 6/6.

By company (agent, numeric / citation): Halyk Bank 7/8 / 9/10, KEGOC 5/8 / 5/10, Kcell 8/8 / 10/10.
All KEGOC numeric errors are one failure type (below).

**What RAG + tools add.** Without the reports the model does not know the exact figures: it
refused 21 of 24 numeric questions and got the other 3 wrong: two were off by about 21%, the third
was a range (19–20% against 19.71%), which is not accepted. With retrieval and calculators it got
20 of 24 within 1%, with a citation of the right page for most of them, and it never gave a figure
for data that is not in the reports.

## Errors of the agent, by type

Each wrong question was read by hand.

### 1. The model answered without searching (3 questions: q014, q018, q019, all KEGOC)
The agent requires at least one search before an answer (`src/agent/agent.py`): when the model
answers without searching, the agent asks it once to search first. Here the model answered
without a search twice, so the agent returned "Not found in the reports: the model answered without searching the reports". The check
did its job (no unsupported figure was shown), but three answerable questions were lost.

This is not stable: in two extra runs of these questions (not counted above) q014 and q019 were
correct both times and q018 once. So the model is non-deterministic here. Possible fixes, not tried before the freeze: run the
first search in code before the model answers, or retry the whole question once.

### 2. Restated comparative figure (1 question: q005)
"By how many percent did Halyk Bank's net income change from 2022 to 2023?" The agent took both
figures from the 2023 report: 693,436 and the **restated** 2022 figure 569,478, and answered
21.77%. The gold value 25.23% uses 553,752 from the 2022 report itself. Both figures are in the
reports; the agent's answer is defensible and it says "restated comparative". The same answer
came in both extra runs. This case was expected (DECISIONS.md, gold values) and is an ambiguity
of the question, not a wrong reading.

### 3. Right answer, another page than the gold page (3 citations: q009, q021, q022)
- q009 (Halyk auditor) cites p. 8, q021 (KEGOC auditor) cites p. 7: the signature pages of the
  auditor's report, which name the firm. The gold pages (p. 4, p. 3) are the first pages of the
  same report. Both pages hold the answer.
- q022 (KEGOC principal activity) cites p. 29 (accounting policy: income from electricity
  transmission services) and p. 49 (revenue note) instead of Note 1 (p. 14). Weaker: these pages
  support the answer but are not where the activity is stated.

We did not add these pages to `also_on` after seeing the results, so the numbers above stay
strict. Counting q009 and q021 as correct would give 26 / 30 citations.

### Seen outside the counted run
In the 3-question check before the full run, q001 was rejected by the other answer check: the
model's text had a figure that is neither in the retrieved chunks nor a calculator result. In
the full run q001 was correct. Same lesson as type 1: the checks protect against invented
figures, and the price is an occasional lost answer.

## Baseline: what the model says without the reports

- **Refuses most numeric questions:** 21 of 24 "Not found". The three figures it gave were wrong:
  Halyk net income 2023 "about KZT 550 billion" (gold 693,436 million), Kcell revenue 2024
  "about 286 billion" (gold 235,467 million), Halyk total assets change "roughly 19–20%"
  (gold 19.71%; a range is not accepted).
- **Invents figures for data that is not in our reports:** Halyk net income 2019 "KZT 355.3
  billion" (q011) and Kaspi.kz net income 2023 "about KZT 617 billion" (q036). The agent refused
  both.
- **Wrong facts in text answers:** "KPMG" as the auditor of Halyk 2024 (Deloitte), KEGOC 2023
  (RSM Qazaqstan) and Kcell 2022 (Ernst & Young); Kcell statements "in US dollars" (tenge).
- **One lucky pass (q010):** it said Halyk reports "in thousands of KZT" (it is millions), but the
  gold keywords are only "KZT" and "Tenge", so it was counted correct. The keyword check is weak
  for this question.

## Limits of these numbers

- **One run per mode.** The extra runs show that the agent's answers vary between runs (type 1),
  so the numbers can move by a few questions. More runs would give a range.
- **One model.** The free version of the model we developed with was removed on 13 Dec; we used
  its paid version (DECISIONS.md). Other models were not compared.
- **Small set:** 36 questions, 3 companies. One question is about 3% of a metric.
- **Text accuracy** checks keywords only (see q010). **Citation accuracy** accepts the gold page
  and the pages in `also_on`; it would be more complete if it checked the cited page text.
