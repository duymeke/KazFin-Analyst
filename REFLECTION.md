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

**What I delegated.** I asked Claude Code to write the agent layer: the LLM client, the calculator tools, the tool-calling loop, the prompts and their tests, and later to connect the real retriever. I ran the live checks with a real model myself and sent the output back to the agent.

**Where the agent failed, and how I noticed.** First, it recommended a `nemotron` model from its description, without testing it. `ask.py` printed an empty line. A raw API call showed that even "Say hello" returned no text. We changed the model and fixed our code, which had shown an empty reply as an answer. Second, on the real index the prompt rules were not enough: for Kcell the model answered without any search and gave figures about 3x too high. The `-v` log had no tool call and the answer had no sources. We moved the rules into code checks and added `difference` and `total` tools, because the model had no tool for subtraction.

**What I would do differently.** I would test a model on a few real questions before choosing it, and try the agent on real reports earlier, not only on stub data. The code checks have a cost: in the final run they rejected 3 KEGOC questions where the model skipped the search. I would try running the first search in code.

## Zangar: Streamlit UI, evaluation, README

**What I delegated.** I gave Claude Code the planning and architecture work for my part: the preparation plan, the task plan, and then the implementation of the features.

**Where the agent failed, and how I noticed.** It made mistakes where its output had to be checked against real data. In q002 the first gold value for total assets was the figure for the "Kazakhstan" segment, not the consolidated total; it had to be checked against the report. Errors caused by the rate limit (HTTP 429) were also scored as wrong answers; after that we made the script stop on 429 and added `--resume`. One thing worked well: when asked to fill the gold values, the agent refused to invent figures and built `eval.fill`, where I type them in.

**What I would do differently.** I would check the figures against the PDF earlier.

## Common: what we think of the tools

TODO (all, 1 short paragraph each or one joint paragraph). Questions to answer:
- Where did the agent save the most time, and where did checking its work take longer than
  doing it ourselves?
- Which rules in `AGENTS.md` actually helped (plan before code, no arithmetic in the LLM,
  never invent figures or pages, tests without network)?
- What would we change in how we used it: smaller tasks, tests first, checking every claim
  against the PDF, testing a model before choosing it?

**Zangar.** The agent saved me time by telling me how many answers were still left to fill in.
