"""Fill `also_on` of eval questions from the retrieval test cases.

    python -m eval.also_on           # show what would be added
    python -m eval.also_on --write   # write it to eval/questions.json

data/retrieval_cases.json lists, for a figure read on the page of a main statement,
every page of the same report where that figure occurs (`pages`). A question or a
ratio input gets those pages in `also_on` when it was read from the same file, the
same page and has the same value. Pages already in `also_on` are kept; no page is
ever removed or guessed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from eval.check_questions import MANIFEST_PATH, QUESTIONS_PATH, load_manifest

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "data" / "retrieval_cases.json"

Key = tuple[str, int, float]


def parse_value(text: str) -> float | None:
    """A figure as written in a case: "693,436" -> 693436.0, "(4,569)" -> -4569.0."""
    s = text.strip().replace(",", "")
    negative = s.startswith("(") and s.endswith(")")
    try:
        value = float(s.strip("()"))
    except ValueError:
        return None
    return -value if negative else value


def case_pages(cases: list[dict[str, Any]], manifest: dict[str, dict[str, Any]]) -> dict[Key, set[int]]:
    """{(source_file, statement_page, value): pages} for every case whose report is in the manifest."""
    file_of = {(r["company"], r["year"]): name for name, r in manifest.items()}
    result: dict[Key, set[int]] = {}
    for case in cases:
        file = file_of.get((case.get("company"), case.get("year")))
        value = parse_value(str(case.get("value", "")))
        if file is None or value is None:
            continue
        key = (file, case["statement_page"], value)
        result.setdefault(key, set()).update(case.get("pages") or [])
    return result


def _places(item: dict[str, Any]) -> list[tuple[str, dict[str, Any], Any]]:
    """(label, place, value) for the item itself (single figure) and each ratio input."""
    if "formula" in item:
        return [(f"input {i.get('name')!r}", i, i.get("value")) for i in item.get("inputs") or []]
    return [("", item, item.get("gold_value"))]


def _insert_after(d: dict[str, Any], after: str, key: str, value: Any) -> None:
    """Put `key` right after `after`, so the JSON reads source_file, source_page, also_on."""
    items = list(d.items())
    d.clear()
    for k, v in items:
        d[k] = v
        if k == after:
            d[key] = value
    d.setdefault(key, value)


def add_also_on(questions: list[dict[str, Any]], pages: dict[Key, set[int]]) -> list[str]:
    """Add the extra pages to `also_on` in place; return one line per change."""
    changes = []
    for item in questions:
        for label, place, value in _places(item):
            file, page = place.get("source_file"), place.get("source_page")
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not isinstance(page, int):
                continue
            found = pages.get((file, page, float(value)))
            if not found:
                continue
            also_on = place.get("also_on") or []
            known = {(a.get("source_file"), a.get("source_page")) for a in also_on if isinstance(a, dict)}
            new = sorted(p for p in found if p != page and (file, p) not in known)
            if not new:
                continue
            if "also_on" not in place:
                _insert_after(place, "source_page", "also_on", also_on)
            also_on.extend({"source_file": file, "source_page": p} for p in new)
            also_on.sort(key=lambda a: (str(a.get("source_file")), a.get("source_page") or 0))
            where = f" {label}" if label else ""
            changes.append(f"{item.get('id')}{where}: {file} p. {page} -> also_on + {new}")
    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="save the result to the questions file")
    parser.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    parser.add_argument("--cases", type=Path, default=CASES_PATH)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    args = parser.parse_args(argv)

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    cases = json.loads(args.cases.read_text(encoding="utf-8"))["cases"]
    changes = add_also_on(questions, case_pages(cases, load_manifest(args.manifest)))
    print("\n".join(changes) if changes else "Nothing to add.")
    if changes and args.write:
        args.questions.write_text(json.dumps(questions, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Saved: {args.questions}")
    elif changes:
        print("Dry run: add --write to save.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
