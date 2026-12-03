"""Run the evaluation on eval/questions.json and save the results.

    python -m eval.run_eval              # real agent: answer() from src/agent/agent.py
    python -m eval.run_eval --baseline   # same LLM, plain chat(): no retrieval, no tools
    python -m eval.run_eval --fake       # fake_answer(), tests the pipeline offline

    python -m eval.run_eval --company KEGOC          # only some questions
    python -m eval.run_eval --id q001 q005
    python -m eval.run_eval --resume eval/results/agent-20261202-101500.json

Questions whose gold fields still contain "TODO" are skipped, except in
--fake mode, where they are kept so the pipeline can be tested before the
gold answers are filled in.

Rate limits: when the provider answers 429 (e.g. the free OpenRouter limit of
about 50 requests a day), the run STOPS and saves what it has. Unanswered
questions are not scored, so they cannot lower the accuracy. Continue later
with --resume <file>: it runs only the questions without an answer (and the
ones that failed with an error) and writes the merged result to the same file.
Saved answers are scored again against the current gold values, so a corrected
gold value does not need a new LLM call. For the baseline the figures are also
read again from the saved text, with the current numbers_in_text(). A run is final only when it says
"Complete" (every selected question answered, no errors).

Prints a summary table and saves eval/results/<mode>-<YYYYMMDD-HHMMSS>.json.
Exit code: 0 complete, 2 incomplete (stopped or errors), 1 setup error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

from eval.metrics import METRICS, is_ready, score_item, summarize
from src.models import Answer, Citation

EVAL_DIR = Path(__file__).resolve().parent
QUESTIONS_PATH = EVAL_DIR / "questions.json"
RESULTS_DIR = EVAL_DIR / "results"

NOT_FOUND = "Not found in the reports"
BASELINE_PROMPT = f"""You are a financial analyst. Answer the question about the annual report of a company listed on the Kazakhstan Stock Exchange (KASE) from your own knowledge.
Give the figure with its unit. If you do not know the answer, reply exactly: "{NOT_FOUND}."
"""

_NUMBER_RE = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")
_SCALES = {
    "thousand": 1e3, "million": 1e6, "mln": 1e6, "mn": 1e6,
    "billion": 1e9, "bn": 1e9, "trillion": 1e12, "tn": 1e12, "trn": 1e12,
}
_SCALE_RE = re.compile(r"\s*(" + "|".join(sorted(_SCALES, key=len, reverse=True)) + r")s?\b", re.IGNORECASE)

AnswerFn = Callable[[str], Answer]


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict[str, Any]]:
    """Read the test set (a JSON list of question objects)."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def numbers_in_text(text: str) -> list[float]:
    """Figures written in a plain-text answer; bare years (2000-2100) are skipped.

    A figure with a scale word ("0.69 trillion", "693.4 bn") is also given in thousands
    and in millions of KZT, the units of our gold values, so the baseline is not scored
    wrong only for writing a figure in another unit. The figure as written stays first.
    """
    numbers = []
    for match in _NUMBER_RE.finditer(text):
        token = match.group()
        value = float(token.replace(",", ""))
        if "." not in token and "," not in token and 2000 <= value <= 2100:
            continue
        numbers.append(value)
        scale = _SCALE_RE.match(text, match.end())
        if scale:
            in_tenge = value * _SCALES[scale.group(1).lower()]
            for unit in (1e3, 1e6):  # thousand KZT (KEGOC), million KZT (Halyk Bank, Kcell)
                converted = round(in_tenge / unit, 6)
                if converted != value and converted not in numbers:
                    numbers.append(converted)
    return numbers


def baseline_answer(question: str) -> Answer:
    """The same LLM without retrieval and tools. It has no sources, so no citations."""
    from src.agent.llm import chat

    reply = chat(
        [
            {"role": "system", "content": BASELINE_PROMPT},
            {"role": "user", "content": question},
        ]
    )
    text = (reply.content or "").strip()
    if not text or NOT_FOUND.lower() in text.lower():
        return Answer(text=text or NOT_FOUND, found=False)
    return Answer(text=text, numbers=numbers_in_text(text))


def get_answer_fn(mode: str) -> AnswerFn:
    """Answer function for a mode: "agent", "baseline" or "fake"."""
    if mode == "fake":
        from src.app.fake_answer import fake_answer

        return fake_answer
    if mode == "baseline":
        return baseline_answer
    from src.agent.agent import answer

    return answer


class ResumeError(ValueError):
    """The result file cannot be continued with the current settings."""


def is_rate_limit(exc: BaseException) -> bool:
    """True for HTTP 429 from the provider (openai.RateLimitError or any error with status 429)."""
    return type(exc).__name__ == "RateLimitError" or getattr(exc, "status_code", None) == 429


def current_model(mode: str) -> str:
    """Model id the run uses ("" for the fake mode)."""
    return "" if mode == "fake" else os.getenv("LLM_MODEL", "").strip()


def select_questions(
    questions: list[dict[str, Any]],
    mode: str,
    ids: list[str] | None = None,
    company: str | None = None,
) -> list[dict[str, Any]]:
    """Ready questions (all of them in fake mode), optionally only some ids or one company."""
    selected = [q for q in questions if mode == "fake" or is_ready(q)]
    if company:
        selected = [q for q in selected if str(q.get("company", "")).casefold() == company.casefold()]
    if ids:
        wanted = set(ids)
        selected = [q for q in selected if q.get("id") in wanted]
    return selected


def _answer_from_dict(data: dict[str, Any]) -> Answer:
    return Answer(
        text=data.get("text", ""),
        citations=[Citation(**c) for c in data.get("citations", [])],
        numbers=list(data.get("numbers", [])),
        found=data.get("found", True),
    )


def _row(q: dict[str, Any], ans: Answer | None, error: str, seconds: float) -> dict[str, Any]:
    return {
        "id": q.get("id"),
        "question": q["question"],
        "company": q.get("company"),
        "type": q.get("type"),
        "group": question_group(q),
        "answer": asdict(ans) if ans is not None else None,
        "scores": score_item(ans, q) if ans is not None else None,
        "error": error,
        "seconds": seconds,
    }


def evaluate(
    mode: str,
    questions: list[dict[str, Any]],
    answer_fn: AnswerFn,
    selected: list[dict[str, Any]] | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Answer the selected questions, score them and return the full result (not saved).

    `previous` is a saved result to continue: its answered questions are kept
    (and scored again against the current gold values), the rest are asked.
    Stops at the first rate-limit error; other errors are recorded per question
    and are not scored.
    """
    if selected is None:
        selected = select_questions(questions, mode)
    old_rows = {r["id"]: r for r in (previous or {}).get("items", []) if not r.get("error") and r.get("answer")}
    rows: list[dict[str, Any]] = []
    stopped = ""
    for q in selected:
        old = old_rows.get(q.get("id"))
        if old is not None and old.get("question") == q["question"]:
            ans = _answer_from_dict(old["answer"])
            if mode == "baseline" and ans.found:
                ans.numbers = numbers_in_text(ans.text)  # the parsing rules may have changed since
            rows.append(_row(q, ans, "", old.get("seconds", 0)))
            continue
        if stopped:
            continue
        started = time.perf_counter()
        try:
            ans = answer_fn(q["question"])
        except Exception as exc:
            if type(exc).__name__ == "LLMConfigError" or isinstance(exc, FileNotFoundError):
                raise  # missing key or index: same for every question, stop the run
            if is_rate_limit(exc):
                stopped = "rate_limit"
                continue
            rows.append(_row(q, None, f"{type(exc).__name__}: {exc}"[:300], round(time.perf_counter() - started, 2)))
            continue
        rows.append(_row(q, ans, "", round(time.perf_counter() - started, 2)))

    answered = [r for r in rows if not r["error"]]
    answered_ids = {r["id"] for r in answered}
    pending = [q.get("id") for q in selected if q.get("id") not in answered_ids]
    return {
        "mode": mode,
        "model": current_model(mode),
        "started": (previous or {}).get("started") or datetime.now().isoformat(timespec="seconds"),
        "updated": datetime.now().isoformat(timespec="seconds"),
        "selected_ids": [q.get("id") for q in selected],
        "n_questions": len(selected),
        "n_answered": len(answered),
        "n_errors": len(rows) - len(answered),
        "pending_ids": pending,
        "stopped": stopped,
        "complete": not pending,
        "skipped_todo": len(questions) - len(select_questions(questions, mode)),
        "summary": summarize([r["scores"] for r in answered]),
        "by_company": breakdown(answered, "company"),
        "by_type": breakdown(answered, "group"),
        "items": rows,
    }


def load_previous(path: Path, mode: str) -> dict[str, Any]:
    """A saved result to continue; refuses another mode or another model."""
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResumeError(f"cannot read {path}: {exc}") from exc
    if previous.get("mode") != mode:
        raise ResumeError(f"{path.name} is a {previous.get('mode')!r} run, this is {mode!r}")
    model = current_model(mode)
    if previous.get("model", "") != model:
        raise ResumeError(
            f"{path.name} was run with model {previous.get('model')!r}, LLM_MODEL is now {model!r}. "
            "Use the same model, or start a new run."
        )
    return previous


def question_group(item: dict[str, Any]) -> str:
    """Type used in the breakdown: ratio questions are counted apart from single figures."""
    return "ratio" if "formula" in item else str(item.get("type"))


def breakdown(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    """summarize() per value of `key` (e.g. per company), in first-seen order."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(str(r.get(key)), []).append(r["scores"])
    return {name: summarize(scores) for name, scores in groups.items()}


def save_result(result: dict[str, Any], out_dir: Path = RESULTS_DIR, path: Path | None = None) -> Path:
    """Write the result to `path`, or to <out_dir>/<mode>-<YYYYMMDD-HHMMSS>.json; return the path."""
    if path is None:
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = out_dir / f"{result['mode']}-{stamp}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def format_summary(result: dict[str, Any]) -> str:
    """Plain-text summary table."""
    labels = {
        "numeric": "Numeric accuracy",
        "citation": "Citation accuracy",
        "text": "Text accuracy",
        "not_found": "Not-found accuracy",
    }
    lines = [
        f"Mode: {result['mode']}   Model: {result.get('model') or '-'}   "
        f"Answered: {result['n_answered']} of {result['n_questions']}   "
        f"Skipped (TODO): {result['skipped_todo']}",
        "",
        f"{'Metric':<20}{'Correct':>8}{'Total':>7}{'Accuracy':>10}",
        "-" * 45,
    ]
    for key, label in labels.items():
        m = result["summary"][key]
        acc = "-" if m["accuracy"] is None else f"{m['accuracy'] * 100:.1f}%"
        lines.append(f"{label:<20}{m['correct']:>8}{m['total']:>7}{acc:>10}")
    for title, key in (("By company", "by_company"), ("By type", "by_type")):
        if result.get(key):
            lines += ["", format_breakdown(title, result[key])]
    lines.append("")
    if result.get("stopped") == "rate_limit":
        lines.append("STOPPED: the provider's rate limit (HTTP 429) was reached.")
    if result["n_errors"]:
        lines.append(
            f"Errors: {result['n_errors']} question(s) failed (not scored, retried with --resume): "
            + ", ".join(r["id"] for r in result["items"] if r["error"])
        )
    if result["complete"]:
        lines.append(f"Complete: all {result['n_questions']} questions answered.")
    else:
        lines.append(
            f"INCOMPLETE: {len(result['pending_ids'])} question(s) without an answer. "
            "These numbers are not final."
        )
    return "\n".join(lines)


def resume_command(result: dict[str, Any], path: Path) -> str:
    """The command that continues this run."""
    flag = {"baseline": " --baseline", "fake": " --fake"}.get(result["mode"], "")
    return f"python -m eval.run_eval{flag} --resume {path}"


def format_breakdown(title: str, groups: dict[str, dict[str, Any]]) -> str:
    """One row per group, "correct/total" per metric ("-" where it does not apply)."""
    lines = [f"{title:<14}" + "".join(f"{m:>11}" for m in METRICS), "-" * (14 + 11 * len(METRICS))]
    for name, summary in groups.items():
        cells = []
        for m in METRICS:
            s = summary[m]
            cells.append("-" if not s["total"] else f"{s['correct']}/{s['total']}")
        lines.append(f"{name:<14}" + "".join(f"{c:>11}" for c in cells))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate KazFin Analyst on eval/questions.json")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--baseline", action="store_true", help="plain LLM, no retrieval and no tools")
    group.add_argument("--fake", action="store_true", help="fake answers, no LLM (offline)")
    parser.add_argument("--questions", type=Path, default=QUESTIONS_PATH, help="test set JSON")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR, help="folder for result files")
    parser.add_argument("--id", nargs="+", dest="ids", help="only these question ids, e.g. q001 q005")
    parser.add_argument("--company", help='only questions about this company, e.g. "KEGOC"')
    parser.add_argument("--resume", type=Path, help="continue this saved result file")
    args = parser.parse_args(argv)

    mode = "fake" if args.fake else "baseline" if args.baseline else "agent"
    if args.resume and (args.ids or args.company):
        print("--resume continues the same questions as the saved run; do not combine it with --id or --company.")
        return 1
    load_dotenv()  # so the model id is known before the first LLM call
    questions = load_questions(args.questions)
    previous = None
    if args.resume:
        try:
            previous = load_previous(args.resume, mode)
        except ResumeError as exc:
            print(f"Cannot resume: {exc}")
            return 1
        wanted = set(previous.get("selected_ids", []))
        selected = [q for q in select_questions(questions, mode) if q.get("id") in wanted]
    else:
        selected = select_questions(questions, mode, args.ids, args.company)
    try:
        result = evaluate(mode, questions, get_answer_fn(mode), selected, previous)
    except FileNotFoundError as exc:
        print(f"Setup error: {exc}")
        print("Build the index first: python -m scripts.build_index")
        return 1
    except Exception as exc:
        if type(exc).__name__ != "LLMConfigError":
            raise
        print(f"Configuration error: {exc}")
        return 1

    if result["n_questions"] == 0:
        if result["skipped_todo"]:
            print(f"No questions to run: {result['skipped_todo']} still have TODO gold fields.")
        else:
            print("No questions match --id / --company.")
        return 0
    print(format_summary(result))
    if result["n_answered"] == 0 and previous is None:
        print("\nNothing answered, nothing saved. Try again later.")
        return 2
    path = save_result(result, args.out, args.resume)
    print(f"\nSaved: {path}")
    if not result["complete"]:
        print(f"Continue later with:\n  {resume_command(result, path)}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
