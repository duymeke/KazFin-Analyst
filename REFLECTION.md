# Reflection: working with the coding agent

Team: Suleimenov Dinmukhamed (ingestion, retrieval), Duisalip Berikzhan (agent, tools, prompts),
Boranbai Zangar (UI, evaluation, README).
Tool: Claude Code in VS Code (mostly Claude Opus 5.5, one session on Sonnet 5.5). Every member
used it from their own account; key sessions are in `agent-logs/`, decisions and agent mistakes
in `DECISIONS.md`.

## Dinmukhamed: PDF ingestion and retrieval

**What I delegated.** Almost all of the ingestion code: the PDF parser, chunking, the index, the
OCR step, the hybrid search (vector + BM25 + table rows) and their tests. In the last two weeks
also fixes in the evaluation (`also_on`, scale words in baseline answers) and the final runs.
What I kept for myself: choosing and downloading the reports, checking OCR figures against the
page images, and the retrieval test set, which I fixed in git before the search code was written,
so the agent could not tune the search on it.

**Where the agent failed, and how I noticed.** The parser it wrote grouped words of rotated
landscape scans into fake rows, so the Kcell 2024 statements were a list of single words in the
index. We noticed only when Berikzhan's agent invented Kcell's revenue and we looked at the
indexed text. In the evaluation work it made claims without checking them: it wrote in
DECISIONS that p. 14 of the Halyk 2023 report does not hold the gold figure (it read only the
first match on the page; the total column has it), filled pages by hand although
`retrieval_cases.json` already listed them, and wrote that the baseline "often" uses words like
"trillion" without having seen a single baseline answer. I caught these by asking it to assess
the whole project, and Zangar caught two more wrong numbers in `results.md` in his review.

**What I would do differently.** Check every statement the agent writes about the data against
the PDF before it goes into DECISIONS or a PR, not after. Ask it first what already exists in the
repository before it builds something new. And plan the evaluation runs earlier: we got the
final numbers on the last evening, after the free model had been removed that day.

## Berikzhan: agent loop, calculator tools, prompts

**What I delegated.** I asked Claude Code to write the agent layer: the LLM client, the calculator tools, the tool-calling loop, the prompts and their tests, and later to connect the real retriever. I ran the live checks with a real model myself and sent the output back to the agent.

**Where the agent failed, and how I noticed.** First, it recommended a `nemotron` model from its description, without testing it. `ask.py` printed an empty line. A raw API call showed that even "Say hello" returned no text. We changed the model and fixed our code, which had shown an empty reply as an answer. Second, on the real index the prompt rules were not enough: for Kcell the model answered without any search and gave figures about 3x too high. The `-v` log had no tool call and the answer had no sources. We moved the rules into code checks and added `difference` and `total` tools, because the model had no tool for subtraction.

**What I would do differently.** I would test a model on a few real questions before choosing it, and try the agent on real reports earlier, not only on stub data. The code checks have a cost: in the final run they rejected 3 KEGOC questions where the model skipped the search. I would try running the first search in code.

## Zangar: Streamlit UI, evaluation, README

**What I delegated.** I gave Claude Code the planning and architecture work for my part: the preparation plan, the task plan, and then the implementation of the features.

**Where the agent failed, and how I noticed.** It made mistakes where its output had to be checked against real data. For example, in the evaluation script errors caused by the rate limit (HTTP 429) were scored as wrong answers; after that we made the script stop on 429 and added `--resume`. One thing worked well: when asked to fill the gold values, the agent refused to invent figures and built `eval.fill`, where I type them in.

**What I would do differently.** I would check the figures against the PDF earlier. In q002 the first value I entered for total assets was the figure for the "Kazakhstan" segment, not the consolidated total.

## Common: what we think of the tools

Claude Code saved us the most time on code that is easy to check: parsers, the agent loop,
command-line scripts, tests and the UI. It cost us time where its output had to be checked
against real data: OCR figures, page numbers, gold values, and its own statements about them.
The rules in `AGENTS.md` that helped most were the ones we turned into code: the LLM never does
arithmetic (calculator tools), citations only from retrieved chunks, answer checks in the agent,
tests without network. Rules that stayed only in the prompt were broken by the model (it
subtracted by itself and answered without searching). The agent itself refused to invent gold
values, which is what we wanted. What we would change together: test a model on a few real
questions before choosing it, write the test set before the code that it measures, keep pull
requests small and check that a PR is still open before pushing to its branch (two of our
updates landed after a merge), and check every claim the agent makes about the reports.
