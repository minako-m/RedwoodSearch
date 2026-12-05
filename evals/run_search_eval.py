"""Accuracy test for plain-English search: does Claude produce the expected filters?

Calls the real Claude API (about 2 cents for the whole set), so it's run by hand, never by the
regular tests: `make eval`. Needs the local database (for the department list) and API credentials.

Scoring is strict: a question passes only if every filter matches what's expected AND nothing else
was set. Topic keywords are checked loosely: each expected group needs at least one of its words.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import anthropic
import psycopg

from api.main import _claude_client
from api.nl_search import (
    MODEL,
    ClaudeQueryParser,
    ParsedQuery,
    Turn,
    calendar_context,
    parsed_from_filters,
    quarter_calendar,
    to_filters,
)
from api.search import list_subjects
from db.settings import db_settings

QUERIES = Path(__file__).parent / "search_queries.jsonl"
RESULTS = Path(__file__).parent / "results"
TODAY = date(2026, 12, 4)  # fixed, so "this quarter" / "next quarter" have stable answers
PRICE_PER_MTOK = {"input": 0.10, "cached": 0.01, "cache_write": 0.125, "output": 0.50}  # Haiku 5.5
EXACT = ["subjects", "quarters", "units_min", "units_max", "gers", "no_prerequisites", "careers",
         "days_off", "start_after", "end_before"]  # fmt: skip
UNORDERED = {"subjects", "quarters", "gers", "careers", "days_off"}


@dataclass
class Outcome:
    question: str
    passed: bool
    problems: list[str]
    got: dict[str, Any]
    usage: anthropic.types.Usage | None


def check(case: dict[str, Any], parsed: ParsedQuery, known: set[str]) -> list[str]:
    expect = case["expect"]
    filters = to_filters(parsed, known).model_dump()
    problems = []
    for field in EXACT:
        default: Any = (
            [] if field in UNORDERED else (False if field == "no_prerequisites" else None)
        )
        want, got = expect.get(field, default), filters[field]
        if field in UNORDERED:
            want, got = sorted(want), sorted(got)
        if want != got:
            problems.append(f"{field}: expected {want}, got {got}")
    want_intro = expect.get("intro", False)
    if (filters["max_course_number"] == 99) != want_intro:
        problems.append(f"intro: expected {want_intro}, got {filters['max_course_number'] == 99}")
    if filters["min_course_number"] != expect.get("min_number"):
        problems.append(
            f"min course number: expected {expect.get('min_number')},"
            f" got {filters['min_course_number']}"
        )
    if "code" in expect:
        if (filters["query"] or "").upper() != expect["code"].upper():
            problems.append(f"course code: expected {expect['code']}, got {filters['query']}")
    else:
        words = {k.lower() for k in parsed.keywords}
        groups = expect.get("keywords", [])
        for group in groups:
            if not words & {w.lower() for w in group}:
                problems.append(f"keywords: expected one of {group}, got {sorted(words)}")
        if not groups and (words or parsed.course_code):
            problems.append(f"keywords: expected none, got {sorted(words) or parsed.course_code}")
        for banned in expect.get("no_keywords", []):
            if any(banned.lower() in w for w in words):
                problems.append(f"keywords: should ignore {banned!r}, got {sorted(words)}")
    return problems


def run_one(
    parser: ClaudeQueryParser, case: dict[str, Any], context: str, known: set[str]
) -> Outcome:
    """One question; for follow-ups, the earlier turns are played first, as the page would."""
    label = " → ".join([*case.get("history", []), case["q"]])
    history: list[Turn] = []
    try:
        for earlier in case.get("history", []):
            previous, _ = parser.parse_with_usage(earlier, context, history)
            history.append(Turn(earlier, parsed_from_filters(to_filters(previous, known))))
        parsed, usage = parser.parse_with_usage(case["q"], context, history)
    except Exception as e:  # report and keep going
        return Outcome(label, False, [f"error: {e}"], {}, None)
    problems = check(case, parsed, known)
    got = {k: v for k, v in parsed.model_dump().items() if v not in (None, [], False)}
    return Outcome(label, not problems, problems, got, usage)


def main() -> None:
    cases = [json.loads(line) for line in QUERIES.read_text().splitlines() if line.strip()]
    with psycopg.connect(db_settings.database_url) as conn:
        departments = conn.execute("SELECT code, name FROM departments").fetchall()
        known = set(list_subjects(conn))
        context = calendar_context(quarter_calendar(conn), TODAY)
    parser = ClaudeQueryParser(_claude_client(), [(c, n) for c, n in departments])

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(lambda c: run_one(parser, c, context, known), cases))

    passed = sum(o.passed for o in outcomes)
    for o in outcomes:
        if not o.passed:
            print(
                f"✗ {o.question}\n    " + "\n    ".join(o.problems) + f"\n    claude said: {o.got}"
            )
    tokens = {"input": 0, "cached": 0, "cache_write": 0, "output": 0}
    for o in outcomes:
        if o.usage:
            tokens["input"] += o.usage.input_tokens
            tokens["cached"] += o.usage.cache_read_input_tokens or 0
            tokens["cache_write"] += o.usage.cache_creation_input_tokens or 0
            tokens["output"] += o.usage.output_tokens
    cost = sum(tokens[k] * PRICE_PER_MTOK[k] / 1e6 for k in tokens)
    score = passed / len(outcomes)
    print(f"\n{MODEL}: {passed}/{len(outcomes)} passed ({score:.0%}); target 90%.")
    print(f"tokens: {tokens}; estimated cost ${cost:.4f}")

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "search_latest.json").write_text(json.dumps({
        "model": MODEL, "passed": passed, "total": len(outcomes), "score": score, "tokens": tokens,
        "estimated_cost_usd": round(cost, 4),
        "failures": [
            {"q": o.question, "problems": o.problems, "got": o.got}
            for o in outcomes
            if not o.passed
        ],
    }, indent=2) + "\n")  # fmt: skip
    sys.exit(0 if score >= 0.9 else 1)


if __name__ == "__main__":
    main()
