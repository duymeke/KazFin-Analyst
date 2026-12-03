"""Tests for eval/also_on.py. Arbitrary test numbers and pages, not report data."""

import json

import pytest

from eval import also_on

MANIFEST = {
    "halyk_2023.pdf": {"file": "halyk_2023.pdf", "company": "Halyk Bank", "year": 2023},
    "kegoc_2024.pdf": {"file": "kegoc_2024.pdf", "company": "KEGOC", "year": 2024},
}
CASES = [
    {"company": "Halyk Bank", "year": 2023, "value": "1,000", "statement_page": 12, "pages": [12, 13, 40]},
    {"company": "KEGOC", "year": 2024, "value": "(2,500)", "statement_page": 9, "pages": [9, 58]},
    {"company": "Kcell", "year": 2023, "value": "1,000", "statement_page": 12, "pages": [12, 99]},  # not in manifest
]


def pages():
    return also_on.case_pages(CASES, MANIFEST)


def single(**overrides):
    base = {"id": "q1", "company": "Halyk Bank", "type": "numeric", "gold_value": 1000,
            "source_file": "halyk_2023.pdf", "source_page": 12, "note": "n"}
    base.update(overrides)
    return base


@pytest.mark.parametrize("text,value", [("693,436", 693436.0), ("(4,569)", -4569.0), ("50.84", 50.84), ("n/a", None)])
def test_parse_value(text, value):
    assert also_on.parse_value(text) == value


def test_case_pages_keys_by_file_page_value():
    assert pages() == {
        ("halyk_2023.pdf", 12, 1000.0): {12, 13, 40},
        ("kegoc_2024.pdf", 9, -2500.0): {9, 58},
    }


def test_adds_pages_after_source_page():
    q = [single()]
    changes = also_on.add_also_on(q, pages())
    assert q[0]["also_on"] == [
        {"source_file": "halyk_2023.pdf", "source_page": 13},
        {"source_file": "halyk_2023.pdf", "source_page": 40},
    ]
    keys = list(q[0])
    assert keys.index("also_on") == keys.index("source_page") + 1
    assert changes == ["q1: halyk_2023.pdf p. 12 -> also_on + [13, 40]"]


def test_keeps_existing_and_does_not_repeat():
    q = [single(also_on=[{"source_file": "halyk_2023.pdf", "source_page": 40}])]
    also_on.add_also_on(q, pages())
    assert [a["source_page"] for a in q[0]["also_on"]] == [13, 40]
    assert also_on.add_also_on(q, pages()) == []  # second run adds nothing


@pytest.mark.parametrize(
    "overrides",
    [{"gold_value": 1001}, {"source_page": 13}, {"source_file": "halyk_2022.pdf"}, {"source_page": "TODO"}],
)
def test_no_match_no_field(overrides):
    q = [single(**overrides)]
    assert also_on.add_also_on(q, pages()) == []
    assert "also_on" not in q[0]


def test_ratio_inputs_negative_value():
    item = {
        "id": "q2", "company": "KEGOC", "type": "numeric", "formula": "percent_change", "gold_value": 1.0,
        "source_file": "halyk_2023.pdf", "source_page": 12,  # ignored for a ratio question
        "inputs": [
            {"name": "old", "value": -2500, "source_file": "kegoc_2024.pdf", "source_page": 9},
            {"name": "new", "value": 7, "source_file": "kegoc_2024.pdf", "source_page": 9},
        ],
    }
    changes = also_on.add_also_on([item], pages())
    assert item["inputs"][0]["also_on"] == [{"source_file": "kegoc_2024.pdf", "source_page": 58}]
    assert "also_on" not in item["inputs"][1] and "also_on" not in item
    assert changes == ["q2 input 'old': kegoc_2024.pdf p. 9 -> also_on + [58]"]


def test_main_dry_run_and_write(tmp_path, capsys):
    questions = tmp_path / "q.json"
    cases = tmp_path / "cases.json"
    manifest = tmp_path / "reports.json"
    questions.write_text(json.dumps([single()]), encoding="utf-8")
    cases.write_text(json.dumps({"cases": CASES}), encoding="utf-8")
    manifest.write_text(json.dumps({"reports": list(MANIFEST.values())}), encoding="utf-8")
    common = ["--questions", str(questions), "--cases", str(cases), "--manifest", str(manifest)]

    assert also_on.main(common) == 0
    assert "Dry run" in capsys.readouterr().out
    assert "also_on" not in json.loads(questions.read_text(encoding="utf-8"))[0]

    assert also_on.main([*common, "--write"]) == 0
    assert len(json.loads(questions.read_text(encoding="utf-8"))[0]["also_on"]) == 2
