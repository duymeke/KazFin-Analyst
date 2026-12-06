"""Evaluation tab data tests: small made-up result files, no network, no API key."""

import json

from src.app import eval_view


def cell(correct, total):
    return {"correct": correct, "total": total, "accuracy": (correct / total) if total else None}


def make_run(mode, model="m1", numeric=(0, 2), items=None, complete=True):
    return {
        "mode": mode,
        "model": model,
        "updated": "2026-12-06T23:33:42",
        "n_questions": 2,
        "n_answered": 2,
        "complete": complete,
        "stopped": "",
        "summary": {
            "numeric": cell(*numeric),
            "citation": cell(0, 0),
            "text": cell(0, 0),
            "not_found": cell(0, 0),
        },
        "by_company": {"Kcell": {"numeric": cell(*numeric)}},
        "by_type": {},
        "items": items or [],
    }


def item(qid, qtype="numeric", company="Kcell", numeric=True, text="answer"):
    return {
        "id": qid,
        "question": f"Question {qid}?",
        "company": company,
        "type": qtype,
        "scores": {"numeric": numeric, "citation": None, "text": None, "not_found": None},
        "answer": {"text": text},
    }


def write(folder, name, data):
    (folder / name).write_text(json.dumps(data), encoding="utf-8")


def test_find_latest_run_takes_newest_and_ignores_fake(tmp_path):
    write(tmp_path, "baseline-20261201-000000.json", make_run("baseline", model="old"))
    write(tmp_path, "baseline-20261203-000000.json", make_run("baseline", model="new"))
    write(tmp_path, "fake-20261209-000000.json", make_run("fake"))
    run = eval_view.find_latest_run("baseline", tmp_path)
    assert run["model"] == "new"
    assert run["_file"] == "baseline-20261203-000000.json"


def test_find_latest_run_missing_folder_or_files(tmp_path):
    assert eval_view.find_latest_run("agent", tmp_path) is None
    assert eval_view.find_latest_run("agent", tmp_path / "nope") is None


def test_broken_file_is_skipped(tmp_path):
    write(tmp_path, "agent-20261203-000000.json", make_run("agent", model="good"))
    (tmp_path / "agent-20261204-000000.json").write_text("{not json", encoding="utf-8")
    assert eval_view.find_latest_run("agent", tmp_path)["model"] == "good"


def test_results_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(eval_view.RESULTS_DIR_ENV, str(tmp_path))
    assert eval_view.results_dir() == tmp_path
    monkeypatch.delenv(eval_view.RESULTS_DIR_ENV)
    assert eval_view.results_dir() == eval_view.DEFAULT_RESULTS_DIR


def test_metric_rows_percent_and_missing_agent():
    rows = eval_view.metric_rows(make_run("baseline", numeric=(1, 4)), None)
    numeric = rows[0]
    assert numeric["baseline"] == 25.0 and numeric["baseline_n"] == 4
    assert numeric["agent"] is None and numeric["agent_n"] == 0
    assert rows[1]["baseline"] is None  # no citation questions


def test_breakdown_skips_groups_without_questions():
    rows = eval_view.breakdown_rows(make_run("baseline", numeric=(1, 2)), None, "by_company")
    assert [(r["group"], r["label"], r["baseline"]) for r in rows] == [("Kcell", "Numeric accuracy", 50.0)]


def test_same_model():
    a, b = make_run("baseline", model="x"), make_run("agent", model="x")
    assert eval_view.same_model(a, b)
    assert not eval_view.same_model(a, make_run("agent", model="y"))
    assert not eval_view.same_model(a, None)


def test_run_info():
    assert eval_view.run_info(None) == {"present": False}
    info = eval_view.run_info(make_run("agent", complete=False))
    assert info["present"] and info["updated"] == "2026-12-06 23:33" and info["complete"] is False


def test_outcome_uses_primary_metric_by_type():
    assert eval_view.outcome(item("q1", numeric=True)) == eval_view.OK
    assert eval_view.outcome(item("q1", numeric=False)) == eval_view.WRONG
    text_item = {"id": "q2", "type": "text", "scores": {"numeric": None, "text": False}}
    assert eval_view.outcome(text_item) == eval_view.WRONG
    assert eval_view.outcome(None) == eval_view.NONE
    assert eval_view.outcome({"type": "not_found", "scores": {}}) == eval_view.NONE


def test_question_rows_merge_both_runs():
    baseline = make_run("baseline", items=[item("q001", numeric=False), item("q002", numeric=False)])
    agent = make_run("agent", items=[item("q001", numeric=True, text="agent says")])
    rows = {r["id"]: r for r in eval_view.question_rows(baseline, agent)}
    assert rows["q001"]["baseline"] == eval_view.WRONG and rows["q001"]["agent"] == eval_view.OK
    assert rows["q001"]["agent_answer"] == "agent says"
    assert rows["q002"]["agent"] == eval_view.NONE  # agent has not answered it yet


def test_filter_rows():
    baseline = make_run(
        "baseline",
        items=[
            item("q001", company="Kcell", numeric=False),
            item("q002", company="KEGOC", numeric=True),
            item("q003", qtype="text", company="Kcell", numeric=None),
        ],
    )
    rows = eval_view.question_rows(baseline, None)
    assert [r["id"] for r in eval_view.filter_rows(rows, company="KEGOC")] == ["q002"]
    assert [r["id"] for r in eval_view.filter_rows(rows, qtype="text")] == ["q003"]
    assert [r["id"] for r in eval_view.filter_rows(rows, only_wrong=True)] == ["q001"]
    assert len(eval_view.filter_rows(rows)) == 3


def test_comparable_needs_same_model_and_full_coverage():
    base = make_run("baseline")
    base["n_questions"] = 36
    full = make_run("agent")
    full["n_questions"] = 36
    assert eval_view.comparable(base, full)
    trial = make_run("agent")  # 2 questions, like a trial run
    assert not eval_view.comparable(base, trial)
    other_model = make_run("agent", model="other")
    other_model["n_questions"] = 36
    assert not eval_view.comparable(base, other_model)
    unfinished = make_run("agent", complete=False)
    unfinished["n_questions"] = 36
    assert not eval_view.comparable(base, unfinished)
    assert not eval_view.comparable(base, None)
