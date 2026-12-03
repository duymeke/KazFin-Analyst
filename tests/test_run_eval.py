"""Tests for eval/run_eval.py: no network, no API key (chat() is mocked)."""

import json
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from eval import run_eval
from src.models import Answer, Citation


def write_questions(tmp_path, items):
    path = tmp_path / "questions.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    return path


READY = {
    "id": "r1",
    "question": "What was X's net income in 2023?",
    "company": "X",
    "year": 2023,
    "type": "numeric",
    "gold_answer": "test",
    "gold_value": 100.0,
    "unit": "",
    "source_file": "x.pdf",
    "source_page": 5,
}
TODO_ITEM = {**READY, "id": "t1", "gold_value": "TODO", "source_page": "TODO"}
NOT_FOUND_ITEM = {**READY, "id": "n1", "type": "not_found", "gold_value": None, "source_page": None}


def good_answer(_q):
    return Answer("ok", citations=[Citation("X", 2023, "x.pdf", 5)], numbers=[100.4])


def test_fake_mode_end_to_end(tmp_path, capsys):
    qpath = write_questions(tmp_path, [READY, TODO_ITEM, NOT_FOUND_ITEM])
    code = run_eval.main(["--fake", "--questions", str(qpath), "--out", str(tmp_path / "res")])
    assert code == 0
    out = capsys.readouterr().out
    assert "Numeric accuracy" in out and "Mode: fake" in out
    files = list((tmp_path / "res").glob("fake-*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["n_questions"] == 3  # fake mode keeps TODO items


def test_agent_mode_skips_todo():
    result = run_eval.evaluate("agent", [READY, TODO_ITEM, NOT_FOUND_ITEM], good_answer)
    assert result["n_questions"] == 2 and result["skipped_todo"] == 1
    assert result["summary"]["numeric"] == {"correct": 1, "total": 1, "accuracy": 1.0}
    assert result["summary"]["citation"]["accuracy"] == 1.0
    assert result["summary"]["not_found"]["accuracy"] == 0.0


def test_error_in_one_question_does_not_stop_run():
    def flaky(q):
        raise TimeoutError("slow")

    result = run_eval.evaluate("agent", [READY], flaky)
    assert result["items"][0]["error"].startswith("TimeoutError")
    assert result["summary"]["numeric"]["correct"] == 0


def test_config_error_stops_run(tmp_path, monkeypatch, capsys):
    class LLMConfigError(RuntimeError):
        pass

    def no_key(_q):
        raise LLMConfigError("LLM_API_KEY is not set")

    monkeypatch.setattr(run_eval, "get_answer_fn", lambda mode: no_key)
    qpath = write_questions(tmp_path, [READY])
    code = run_eval.main(["--questions", str(qpath), "--out", str(tmp_path / "res")])
    assert code == 1
    assert "Configuration error" in capsys.readouterr().out
    assert not (tmp_path / "res").exists()


def test_all_todo_prints_message(tmp_path, capsys):
    qpath = write_questions(tmp_path, [TODO_ITEM])
    code = run_eval.main(["--questions", str(qpath), "--out", str(tmp_path / "res")])
    assert code == 0
    assert "No questions to run" in capsys.readouterr().out


def mock_chat(monkeypatch, content):
    from src.agent import llm

    sent = []

    def fake_chat(messages, tools=None):
        sent.append((messages, tools))
        return SimpleNamespace(content=content, tool_calls=None)

    monkeypatch.setattr(llm, "chat", fake_chat)
    return sent


def test_baseline_parses_numbers_without_tools(monkeypatch):
    sent = mock_chat(monkeypatch, "In 2023 net income was 1,234.5 million KZT.")
    ans = run_eval.baseline_answer("q")
    assert ans.found is True
    assert ans.numbers == [1234.5, 1234500.0]  # the year is skipped; "million" also gives thousands
    assert ans.citations == []
    assert sent[0][1] is None  # no tools


@pytest.mark.parametrize("content", ["Not found in the reports.", "", None])
def test_baseline_not_found(monkeypatch, content):
    mock_chat(monkeypatch, content)
    assert run_eval.baseline_answer("q").found is False


def test_numbers_in_text():
    assert run_eval.numbers_in_text("Up 17.31% from 520,000 in 2022") == [17.31, 520000.0]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("about KZT 0.69 trillion", [0.69, 690000000.0, 690000.0]),
        ("693.4 billion tenge", [693.4, 693400000.0, 693400.0]),
        ("KZT 252.1 bn", [252.1, 252100000.0, 252100.0]),
        ("1,500 Million KZT", [1500.0, 1500000.0]),  # already in millions: no duplicate
        ("250,000 thousand", [250000.0, 250.0]),
        ("12 mln and 3.5 trn", [12.0, 12000.0, 3.5, 3500000000.0, 3500000.0]),
        ("ROE was 17.31% in 2023", [17.31]),  # no scale word, nothing added
        ("2,000 millionaires", [2000.0]),  # a word that only starts like a scale
    ],
)
def test_numbers_in_text_scale_words(text, expected):
    assert run_eval.numbers_in_text(text) == expected


def test_baseline_scale_word_can_match_gold(monkeypatch):
    from eval.metrics import numeric_correct

    mock_chat(monkeypatch, "Net income was about KZT 0.5 trillion.")
    ans = run_eval.baseline_answer("q")
    assert numeric_correct(ans, 500000)  # gold in million KZT
    assert numeric_correct(ans, 500000000)  # gold in thousand KZT
    assert not numeric_correct(ans, 600000)


def test_breakdown_by_company_and_type():
    other = {**READY, "id": "r2", "company": "Y"}
    ratio = {**READY, "id": "r3", "formula": "roe", "inputs": []}
    result = run_eval.evaluate("agent", [READY, other, ratio, NOT_FOUND_ITEM], good_answer)
    assert list(result["by_company"]) == ["X", "Y"]
    assert result["by_company"]["X"]["numeric"]["total"] == 2
    assert result["by_company"]["Y"]["citation"]["correct"] == 0  # the citation is for company X
    assert set(result["by_type"]) == {"numeric", "ratio", "not_found"}
    text = run_eval.format_summary(result)
    assert "By company" in text and "By type" in text and "Text accuracy" in text


def test_missing_index_stops_run(tmp_path, monkeypatch, capsys):
    def no_index(_q):
        raise FileNotFoundError("Index not found. Run: python -m scripts.build_index")

    monkeypatch.setattr(run_eval, "get_answer_fn", lambda mode: no_index)
    qpath = write_questions(tmp_path, [READY, READY])
    code = run_eval.main(["--questions", str(qpath), "--out", str(tmp_path / "res")])
    out = capsys.readouterr().out
    assert code == 1
    assert "Setup error" in out and "scripts.build_index" in out
    assert not (tmp_path / "res").exists()


# --- rate limits, --resume, --id / --company --------------------------------

class RateLimitError(Exception):
    """Same name as openai.RateLimitError."""


class Status429(Exception):
    status_code = 429


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    """Never read the developer's real .env in tests."""
    monkeypatch.setattr(run_eval, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setenv("LLM_MODEL", "test-model")


def three_questions():
    return [{**READY, "id": f"r{i}", "question": f"question {i}"} for i in (1, 2, 3)]


class Scripted:
    """Answer function that raises at chosen call numbers and records the questions asked."""

    def __init__(self, fail_at=(), exc=RateLimitError("429 Too Many Requests")):
        self.fail_at, self.exc, self.asked = set(fail_at), exc, []

    def __call__(self, question):
        self.asked.append(question)
        if len(self.asked) in self.fail_at:
            raise self.exc
        return good_answer(question)


@pytest.mark.parametrize("exc", [RateLimitError("429"), Status429("too many")])
def test_rate_limit_stops_and_does_not_score_the_rest(exc):
    fn = Scripted(fail_at={2}, exc=exc)
    result = run_eval.evaluate("agent", three_questions(), fn)
    assert fn.asked == ["question 1", "question 2"]  # question 3 never asked
    assert result["stopped"] == "rate_limit" and result["complete"] is False
    assert result["n_answered"] == 1 and result["pending_ids"] == ["r2", "r3"]
    assert result["summary"]["numeric"] == {"correct": 1, "total": 1, "accuracy": 1.0}
    assert "STOPPED" in run_eval.format_summary(result)


def test_other_errors_are_not_scored_but_pending():
    result = run_eval.evaluate("agent", three_questions(), Scripted(fail_at={2}, exc=TimeoutError("x")))
    assert result["stopped"] == "" and result["n_errors"] == 1
    assert result["summary"]["numeric"]["total"] == 2
    assert result["pending_ids"] == ["r2"] and not result["complete"]
    assert "Errors: 1" in run_eval.format_summary(result)


def run_main(tmp_path, monkeypatch, fn, *args):
    monkeypatch.setattr(run_eval, "get_answer_fn", lambda mode: fn)
    qpath = write_questions(tmp_path, three_questions())
    return run_eval.main(["--questions", str(qpath), "--out", str(tmp_path / "res"), *args])


def test_main_stop_then_resume_merges_into_same_file(tmp_path, monkeypatch, capsys):
    assert run_main(tmp_path, monkeypatch, Scripted(fail_at={2})) == 2
    out = capsys.readouterr().out
    files = list((tmp_path / "res").glob("agent-*.json"))
    assert len(files) == 1 and "--resume" in out and "INCOMPLETE" in out

    second = Scripted()
    assert run_main(tmp_path, monkeypatch, second, "--resume", str(files[0])) == 0
    assert second.asked == ["question 2", "question 3"]  # question 1 is not asked again
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["complete"] and saved["n_answered"] == 3 and saved["n_errors"] == 0
    assert list((tmp_path / "res").glob("agent-*.json")) == files
    assert "Complete: all 3" in capsys.readouterr().out


def test_resume_retries_errors(tmp_path, monkeypatch):
    run_main(tmp_path, monkeypatch, Scripted(fail_at={1}, exc=TimeoutError("x")))
    path = next((tmp_path / "res").glob("agent-*.json"))
    second = Scripted()
    assert run_main(tmp_path, monkeypatch, second, "--resume", str(path)) == 0
    assert second.asked == ["question 1"]


def test_resume_rescores_saved_answers_with_current_gold(tmp_path, monkeypatch):
    run_main(tmp_path, monkeypatch, Scripted(fail_at={3}, exc=TimeoutError("x")))
    path = next((tmp_path / "res").glob("agent-*.json"))
    questions = three_questions()
    questions[0]["gold_value"] = 200.0  # gold corrected after the first run
    qpath = write_questions(tmp_path, questions)
    second = Scripted()
    monkeypatch.setattr(run_eval, "get_answer_fn", lambda mode: second)
    run_eval.main(["--questions", str(qpath), "--resume", str(path)])
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert second.asked == ["question 3"]
    assert saved["summary"]["numeric"]["correct"] == 2  # r1 now wrong, no new LLM call


def test_resume_baseline_reads_figures_again_from_saved_text(tmp_path, monkeypatch):
    def first(_q):
        return Answer(text="about KZT 0.0001 billion", numbers=[0.0001])  # saved by an older parser

    run_main(tmp_path, monkeypatch, Scripted(fail_at={3}, exc=TimeoutError("x")), "--baseline")
    path = next((tmp_path / "res").glob("baseline-*.json"))
    saved = json.loads(path.read_text(encoding="utf-8"))
    for row in saved["items"]:
        row.update(error="", answer=asdict(first(row["question"])))
    path.write_text(json.dumps(saved), encoding="utf-8")

    second = Scripted()
    assert run_main(tmp_path, monkeypatch, second, "--baseline", "--resume", str(path)) == 0
    assert second.asked == []  # nothing asked again
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["items"][0]["answer"]["numbers"] == [0.0001, 100.0, 0.1]
    assert saved["summary"]["numeric"]["correct"] == 3  # READY gold value is 100 in these tests


def test_resume_refuses_another_model(tmp_path, monkeypatch, capsys):
    run_main(tmp_path, monkeypatch, Scripted(fail_at={2}))
    path = next((tmp_path / "res").glob("agent-*.json"))
    monkeypatch.setenv("LLM_MODEL", "other-model")
    assert run_main(tmp_path, monkeypatch, Scripted(), "--resume", str(path)) == 1
    assert "Cannot resume" in capsys.readouterr().out


def test_resume_refuses_another_mode(tmp_path, monkeypatch, capsys):
    run_main(tmp_path, monkeypatch, Scripted(fail_at={2}))
    path = next((tmp_path / "res").glob("agent-*.json"))
    assert run_main(tmp_path, monkeypatch, Scripted(), "--baseline", "--resume", str(path)) == 1
    assert "'agent' run" in capsys.readouterr().out


def test_resume_with_filters_is_rejected(tmp_path, monkeypatch, capsys):
    assert run_main(tmp_path, monkeypatch, Scripted(), "--resume", "x.json", "--id", "r1") == 1


def test_immediate_rate_limit_saves_nothing(tmp_path, monkeypatch, capsys):
    assert run_main(tmp_path, monkeypatch, Scripted(fail_at={1})) == 2
    assert not (tmp_path / "res").exists()
    assert "nothing saved" in capsys.readouterr().out


@pytest.mark.parametrize("args,asked", [
    (["--id", "r3", "r1"], ["question 1", "question 3"]),
    (["--company", "x"], ["question 1", "question 2", "question 3"]),
    (["--company", "Nobody"], []),
])
def test_id_and_company_filters(tmp_path, monkeypatch, args, asked):
    fn = Scripted()
    run_main(tmp_path, monkeypatch, fn, *args)
    assert fn.asked == asked
