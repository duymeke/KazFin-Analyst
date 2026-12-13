# Reflection: working with the coding agent

Team: Suleimenov Dinmukhamed (ingestion, retrieval), Duisalip Berikzhan (agent, tools, prompts),
Boranbai Zangar (UI, evaluation, README).
Tool: Claude Code in VS Code (mostly Claude Opus 5.5, one session on Sonnet 5.5). Every member
used it from their own account; key sessions are in `agent-logs/`, decisions and agent mistakes
in `DECISIONS.md`.

<!--
HOW TO FILL THIS IN (delete this comment before the tag):
- Course requirement: 1 to 2 pages in total. What you delegated, where the agent failed, what you
  would do differently, what you think of the tools. So about 1/3 page per person + a short
  common part.
- Write your own part yourself, in your own words. The "Material" lists are reminders taken from
  DECISIONS.md and the logs: pick 1-2 examples, write how you noticed, then DELETE the list.
- Before tagging v1.0: `grep -n "TODO" REFLECTION.md` must print nothing.
-->

## Dinmukhamed: PDF ingestion and retrieval

**What I delegated.** TODO (Dinmukhamed)

**Where the agent failed, and how I noticed.** TODO (Dinmukhamed)

**What I would do differently.** TODO (Dinmukhamed)

> Material (delete after writing):
> - Wrong file `kegoc_2022.pdf` (was the 2024 report): noticed by identical page count and text.
> - Statement pages were image-only in every file → OCR step; OCR misread 4 figures on the
>   KEGOC 2024 balance sheet → file of hand-checked fixes.
> - Rotated and skewed pages garbled in the index (bug in our parser).
> - Retrieval test set fixed in git *before* the hybrid search code (dev / heldout split).
> - Eval session (log 08): the agent claimed p. 14 did not hold 693,436 (it did), filled
>   `also_on` by hand while `retrieval_cases.json` already had the pages, wrote "no conflicts
>   expected" without checking, and a claim about the baseline without evidence.
> - Last day: the free model was removed; switched to its paid version, full runs for $0.08.

## Berikzhan: agent loop, calculator tools, prompts

**What I delegated.** TODO (Berikzhan)

**Where the agent failed, and how I noticed.** TODO (Berikzhan)

**What I would do differently.** TODO (Berikzhan)

> Material (delete after writing):
> - The agent recommended `nemotron` by its description, untested: empty replies (`ask.py -v`).
> - Empty model replies were shown as an empty answer (bug in our code).
> - API key pasted into the agent chat (our mistake): the key was deleted and replaced.
> - First run on the real index: wrong in 2 of 4; second run: the model subtracted by itself
>   despite the "no arithmetic" rule → guards in code instead of prompt rules only.
> - Final eval: those guards rejected 3 KEGOC answers where the model skipped the search
>   (`eval/results.md`, type 1): the cost of the safety checks.

## Zangar: Streamlit UI, evaluation, README

**What I delegated.** TODO (Zangar)

**Where the agent failed, and how I noticed.** TODO (Zangar)

**What I would do differently.** TODO (Zangar)

> Material (delete after writing):
> - The agent was asked to fill the gold values and refused (never invent figures) →
>   `eval.fill` helper that asks and never suggests a figure.
> - Wrong tests: "year must match" and the breakdown test (log 07).
> - q002 first gold value was the "Kazakhstan" segment, not consolidated total assets.
> - Errors were scored as wrong answers under the rate limit → stop on 429, `--resume`.
> - Restated figures (IFRS 17): q005 is the one stable agent "error" in the final run.

## Common: what we think of the tools

TODO (all, 1 short paragraph each or one joint paragraph). Questions to answer:
- Where did the agent save the most time, and where did checking its work take longer than
  doing it ourselves?
- Which rules in `AGENTS.md` actually helped (plan before code, no arithmetic in the LLM,
  never invent figures or pages, tests without network)?
- What would we change in how we used it: smaller tasks, tests first, checking every claim
  against the PDF, testing a model before choosing it?
