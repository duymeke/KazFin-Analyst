"""Data for the Evaluation tab, without Streamlit, so it can be tested with pytest.

Reads the result files written by `python -m eval.run_eval` (eval/results/):
- find_latest_run(): newest `baseline-*.json` or `agent-*.json`
- metric_rows(): baseline vs agent for the four metrics
- breakdown_rows(): the same by company or by question type
- question_rows(): one row per question with the outcome of each run

Nothing here calls an LLM or recomputes scores; it only shows what the
evaluation script saved.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RESULTS_DIR = ROOT / "eval" / "results"
RESULTS_DIR_ENV = "KAZFIN_RESULTS_DIR"

# (key in the result file, label for the UI)
METRICS = [
    ("numeric", "Numeric accuracy"),
    ("citation", "Citation accuracy"),
    ("text", "Text answers"),
    ("not_found", "Correct refusals"),
]

# Which metric decides whether a question counts as answered correctly.
PRIMARY_METRIC = {"numeric": "numeric", "ratio": "numeric", "text": "text", "not_found": "not_found"}

OK, WRONG, NONE = "correct", "wrong", "-"


def results_dir() -> Path:
    """Folder with result files: $KAZFIN_RESULTS_DIR or eval/results/."""
    override = os.getenv(RESULTS_DIR_ENV, "").strip()
    return Path(override) if override else DEFAULT_RESULTS_DIR


def load_run(path: Path) -> dict[str, Any] | None:
    """Read one result file; None if it is missing or not a valid result."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None
    return data


def find_latest_run(mode: str, directory: Path | None = None) -> dict[str, Any] | None:
    """Newest result file of this mode ("baseline" or "agent"), or None.

    File names carry the start time (baseline-YYYYMMDD-HHMMSS.json), so the
    last name in sorted order is the newest. "fake-*" files are never used.
    """
    folder = directory if directory is not None else results_dir()
    try:
        paths = sorted(folder.glob(f"{mode}-*.json"), reverse=True)
    except OSError:
        return None
    for path in paths:
        run = load_run(path)
        if run is not None and run.get("mode") == mode:
            run["_file"] = path.name
            return run
    return None


def run_info(run: dict[str, Any] | None) -> dict[str, Any]:
    """Short facts about a run for the header: model, date, progress."""
    if run is None:
        return {"present": False}
    return {
        "present": True,
        "file": run.get("_file", ""),
        "model": run.get("model", ""),
        "updated": str(run.get("updated", ""))[:16].replace("T", " "),
        "answered": run.get("n_answered", 0),
        "total": run.get("n_questions", 0),
        "complete": bool(run.get("complete")),
        "stopped": run.get("stopped", ""),
    }


def same_model(baseline: dict[str, Any] | None, agent: dict[str, Any] | None) -> bool:
    """True if both runs used the same LLM; the comparison is only fair then."""
    return bool(baseline and agent and baseline.get("model") == agent.get("model"))


def comparable(baseline: dict[str, Any] | None, agent: dict[str, Any] | None) -> bool:
    """True if the agent run answered every question the baseline covers, on the same model.

    A trial run on 3 questions must not be shown as a result against 36.
    """
    if not (baseline and agent) or not same_model(baseline, agent):
        return False
    return bool(agent.get("complete")) and agent.get("n_questions") == baseline.get("n_questions")


def _accuracy(cell: dict[str, Any] | None) -> tuple[float | None, int]:
    """(percent, number of questions) from {"correct", "total", "accuracy"}."""
    if not cell or not cell.get("total"):
        return None, 0
    return round(100.0 * cell["correct"] / cell["total"], 1), int(cell["total"])


def metric_rows(baseline: dict[str, Any] | None, agent: dict[str, Any] | None) -> list[dict[str, Any]]:
    """One row per metric: accuracy in percent for each run (None = no data)."""
    rows = []
    for key, label in METRICS:
        b_acc, b_n = _accuracy((baseline or {}).get("summary", {}).get(key))
        a_acc, a_n = _accuracy((agent or {}).get("summary", {}).get(key))
        rows.append(
            {
                "metric": key,
                "label": label,
                "baseline": b_acc,
                "baseline_n": b_n,
                "agent": a_acc,
                "agent_n": a_n,
            }
        )
    return rows


def breakdown_rows(
    baseline: dict[str, Any] | None, agent: dict[str, Any] | None, by: str
) -> list[dict[str, Any]]:
    """Accuracy by company (by="by_company") or question type (by="by_type").

    One row per group and metric that has questions in at least one run.
    """
    groups: list[str] = []
    for run in (baseline, agent):
        for name in (run or {}).get(by, {}):
            if name not in groups:
                groups.append(name)
    rows = []
    for group in groups:
        for key, label in METRICS:
            b_acc, b_n = _accuracy(((baseline or {}).get(by, {}).get(group) or {}).get(key))
            a_acc, a_n = _accuracy(((agent or {}).get(by, {}).get(group) or {}).get(key))
            if b_n == 0 and a_n == 0:
                continue
            rows.append(
                {"group": group, "label": label, "baseline": b_acc, "baseline_n": b_n, "agent": a_acc, "agent_n": a_n}
            )
    return rows


def outcome(item: dict[str, Any] | None) -> str:
    """OK / WRONG / NONE for one saved question, by its primary metric."""
    if item is None:
        return NONE
    metric = PRIMARY_METRIC.get(item.get("type", ""), "")
    value = (item.get("scores") or {}).get(metric)
    if value is None:
        return NONE
    return OK if value else WRONG


def question_rows(baseline: dict[str, Any] | None, agent: dict[str, Any] | None) -> list[dict[str, Any]]:
    """One row per question id seen in either run, in the order of the test set."""
    b_items = {i["id"]: i for i in (baseline or {}).get("items", [])}
    a_items = {i["id"]: i for i in (agent or {}).get("items", [])}
    ids = list(dict.fromkeys([*b_items, *a_items]))
    ids.sort()
    rows = []
    for qid in ids:
        base = b_items.get(qid)
        ag = a_items.get(qid)
        first = base or ag or {}
        rows.append(
            {
                "id": qid,
                "company": first.get("company", ""),
                "type": first.get("type", ""),
                "question": first.get("question", ""),
                "baseline": outcome(base),
                "agent": outcome(ag),
                "baseline_answer": ((base or {}).get("answer") or {}).get("text", ""),
                "agent_answer": ((ag or {}).get("answer") or {}).get("text", ""),
            }
        )
    return rows


def filter_rows(
    rows: list[dict[str, Any]],
    company: str = "All",
    qtype: str = "All",
    only_wrong: bool = False,
) -> list[dict[str, Any]]:
    """Apply the filters of the question table. only_wrong keeps rows where any run is wrong."""
    out = []
    for row in rows:
        if company != "All" and row["company"] != company:
            continue
        if qtype != "All" and row["type"] != qtype:
            continue
        if only_wrong and WRONG not in (row["baseline"], row["agent"]):
            continue
        out.append(row)
    return out
