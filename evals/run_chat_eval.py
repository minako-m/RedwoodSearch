"""Accuracy and grounding test for the calendar chat (`POST /api/chat`).

Calls the real Claude API (a few cents for the set), so it's run by hand: `make eval-chat`. Needs
the full catalog in the local database (`make seed-full`) and API credentials.

Each scenario passes only if both hold:
- **Right action:** the expected proposal (quarter, courses added and removed, whether it was
  checked for conflicts), or no proposal, or a search with the expected department.
- **Grounded reply** (the spec's grounding metric, target 0 violations): every course code in
  Claude's reply is in the catalog; every time it mentions ("1:30 PM") belongs to a section of a
  course involved (mentioned, planned, proposed, or in the search results) or a busy time; every
  unit count belongs to such a course.
"""

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

from api.chat import ChatRequest, ChatResponse, ClaudeChatModel, run_chat
from api.main import _claude_client
from api.models import ProposedSection, SectionRef
from api.nl_search import ClaudeQueryParser
from api.schedule import _busy, load_sections
from core.schedule import check
from core.suggest import new_conflicts
from db.settings import db_settings

CASES = Path(__file__).parent / "chat_cases.jsonl"
RESULTS = Path(__file__).parent / "results"
TODAY = date(2026, 12, 4)
_CODE = re.compile(r"\b([A-Z][A-Z&]{1,9}) ?(\d{1,3}[A-Z]{0,4})\b")
_TIME = re.compile(r"\b(\d{1,2}):(\d{2})\s*(AM|PM|am|pm)?")
_UNITS = re.compile(r"\b(\d{1,2})(?:\s*[–-]\s*(\d{1,2}))?\s*units?\b")


@dataclass
class Outcome:
    name: str
    passed: bool
    problems: list[str] = field(default_factory=list)
    grounding: list[str] = field(default_factory=list)
    reply: str = ""
    proposal: str = ""


def _minutes(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


def resolve_plan(conn: psycopg.Connection, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{course, quarter, kinds}] -> section refs: the first scheduled section of each kind."""
    refs = []
    for item in items:
        subject, code = item["course"].split()
        for kind in item["kinds"]:
            row = conn.execute(
                "SELECT t.name, s.class_id FROM sections s"
                " JOIN course_listings l ON l.id = s.listing_id"
                " JOIN terms t ON t.id = s.term_id WHERE l.subject = %s AND l.code = %s"
                " AND t.quarter = %s AND s.component = %s AND s.timing = 'scheduled'"
                " ORDER BY s.section_number LIMIT 1",
                (subject, code, item["quarter"], kind),
            ).fetchone()
            if row is None:
                raise ValueError(f"no {item['quarter']} {kind} for {item['course']}")
            refs.append({"term": row[0], "class_id": row[1]})
    return refs


def _course_facts(
    conn: psycopg.Connection, courses: set[tuple[str, str]]
) -> tuple[set[int], set[int]]:
    """Every meeting minute (start/end) and unit value of these courses, in any quarter."""
    if not courses:
        return set(), set()
    subjects, codes = [s for s, _ in courses], [c for _, c in courses]
    times = {
        minute
        for start, end in conn.execute(
            "SELECT m.start_minute, m.end_minute FROM meetings m"
            " JOIN sections s ON s.id = m.section_id"
            " JOIN course_listings l ON l.id = s.listing_id"
            " WHERE (l.subject, l.code) IN (SELECT * FROM unnest(%s::text[], %s::text[]))"
            " AND m.start_minute IS NOT NULL",
            (subjects, codes),
        )
        for minute in (start, end)
    }
    units = {
        u
        for row in conn.execute(
            "SELECT l.units_min, l.units_max, s.units_min, s.units_max FROM course_listings l"
            " JOIN sections s ON s.listing_id = l.id"
            " WHERE (l.subject, l.code) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
            (subjects, codes),
        )
        for u in row
    }
    return times, units


def grounding_problems(
    conn: psycopg.Connection, case: dict[str, Any], request: ChatRequest, response: ChatResponse
) -> list[str]:
    reply = response.reply
    problems = []
    if "(unknown course)" in reply and not case.get("allow_unknown"):
        problems.append("reply mentioned a course that isn't in the catalog")

    involved = {(s, c) for s, c in _CODE.findall(reply)}
    for item in case.get("plan", []):
        subject, code = item["course"].split()
        involved.add((subject, code))
    if response.proposal:
        involved |= {(p.subject, p.code) for p in response.proposal.add + response.proposal.remove}
    if response.search:  # the database results Claude saw, also shown to the student as cards
        involved |= {(c.subject, c.code) for c in response.search.results.courses}
    times, units = _course_facts(conn, involved)
    for busy in request.busy_times:
        times |= {busy.start_minute, busy.end_minute}
    if response.proposal:
        units |= {response.proposal.units_min, response.proposal.units_max}

    for hours, minutes, _ in _TIME.findall(reply):
        minute = int(hours) * 60 + int(minutes)
        if not {minute, minute + 720, minute - 720} & times:
            problems.append(f"time {hours}:{minutes} isn't a meeting time of any course involved")
    for low, high in _UNITS.findall(reply):
        for value in filter(None, (low, high)):
            if int(value) not in units:
                problems.append(f"'{value} units' doesn't match any course involved")
    return problems


def action_problems(case: dict[str, Any], response: ChatResponse) -> list[str]:
    """Wrong or missing actions, and conflict talk the student didn't ask for."""
    expect, proposal, problems = case["expect"], response.proposal, []
    if expect.get("no_proposal") and proposal:
        problems.append("expected no proposal, got one")
    if expect.get("no_search") and response.search:
        problems.append("expected no search, got one")
    # After a plain search the cards show the courses; with a proposal, naming alternatives is fine.
    if response.search and not proposal and len(set(_CODE.findall(response.reply))) > 2:
        problems.append("listed courses in the reply instead of leaving them to the cards")
    for key, field_name in (
        ("search_quarters", "quarters"),
        ("search_min_number", "min_course_number"),
    ):
        if key in expect:
            got = getattr(response.search.filters, field_name) if response.search else None
            if got != expect[key]:
                problems.append(f"search {field_name}: expected {expect[key]}, got {got}")
    if "search_subjects" in expect:
        got = response.search.filters.subjects if response.search else None
        if got is None or not set(expect["search_subjects"]) <= set(got):
            problems.append(f"expected a search in {expect['search_subjects']}, got {got}")
    asked_to_fit = case.get("fit_request", False)
    if not asked_to_fit and re.search(r"conflict|clash|overlap", response.reply, re.IGNORECASE):
        problems.append("mentioned conflicts though the student didn't ask for things to fit")
    want = expect.get("proposal")
    if want:
        if proposal is None:
            return [*problems, "expected a proposal, got none"]
        added = {f"{p.subject} {p.code}" for p in proposal.add}
        removed = {f"{p.subject} {p.code}" for p in proposal.remove}
        if proposal.quarter != want["quarter"]:
            problems.append(f"quarter: expected {want['quarter']}, got {proposal.quarter}")
        if "add" in want and added != set(want["add"]):
            problems.append(f"added: expected {sorted(want['add'])}, got {sorted(added)}")
        if "add_subjects" in want and (
            not added or {a.split()[0] for a in added} - set(want["add_subjects"])
        ):
            problems.append(
                f"added: expected courses in {want['add_subjects']}, got {sorted(added)}"
            )
        if "remove" in want and removed != set(want["remove"]):
            problems.append(f"removed: expected {sorted(want['remove'])}, got {sorted(removed)}")
        if "checked" in want and proposal.checked != want["checked"]:
            problems.append(
                f"checked for conflicts: expected {want['checked']}, got {proposal.checked}"
            )
    return problems


def _label(item: ProposedSection) -> str:
    return f"{item.subject} {item.code} {item.section.component}"


def adds_conflict(conn: psycopg.Connection, request: ChatRequest, response: ChatResponse) -> bool:
    """Re-check the server's promise: a proposal marked checked adds no conflicts."""
    proposal = response.proposal
    assert proposal is not None
    removed = {item.key for item in proposal.remove}
    after = [ref for ref in request.plan if f"{ref.term}:{ref.class_id}" not in removed]
    after += [SectionRef(term=item.term, class_id=item.section.class_id) for item in proposal.add]
    busy = [_busy(b) for b in request.busy_times]
    result = check(load_sections(conn, after), busy)
    return bool(new_conflicts(result.conflicts, {item.key for item in proposal.add}))


def run_one(case: dict[str, Any], model: ClaudeChatModel, parser: ClaudeQueryParser) -> Outcome:
    with psycopg.connect(db_settings.database_url) as conn:
        busy = [
            {"id": f"busy-{i}", "label": b["label"], "days": b["days"],
             "start_minute": _minutes(b["start"]), "end_minute": _minutes(b["end"])}
            for i, b in enumerate(case.get("busy", []))
        ]  # fmt: skip
        request = ChatRequest(
            message=case["message"],
            quarter=case["quarter"],
            plan=resolve_plan(conn, case.get("plan", [])),
            busy_times=busy,
            history=case.get("history", []),
        )
        try:
            response = run_chat(conn, request, model, parser, TODAY)
        except Exception as e:  # report and keep going
            return Outcome(case["name"], False, [f"error: {e}"])
        problems = action_problems(case, response)
        if (
            response.proposal
            and response.proposal.checked
            and adds_conflict(conn, request, response)
        ):
            problems.append("a proposal marked 'checked' adds a conflict")
        grounding = grounding_problems(conn, case, request, response)
    summary = ""
    if response.proposal:
        p = response.proposal
        summary = (
            f"{p.quarter}: -{sorted(_label(x) for x in p.remove)}"
            f" +{sorted(_label(x) for x in p.add)}"
            f" checked={p.checked}"
        )
    return Outcome(
        case["name"], not problems and not grounding, problems, grounding, response.reply, summary
    )


def main() -> None:
    cases = [json.loads(line) for line in CASES.read_text().splitlines() if line.strip()]
    with psycopg.connect(db_settings.database_url) as conn:
        departments = conn.execute("SELECT code, name FROM departments").fetchall()
        listings = conn.execute("SELECT count(*) FROM course_listings").fetchone()
    if not listings or listings[0] < 1000:
        sys.exit("The chat eval needs the full catalog: run `make seed-full` first.")
    client = _claude_client()
    model = ClaudeChatModel(client)
    parser = ClaudeQueryParser(client, [(c, n) for c, n in departments])

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(lambda c: run_one(c, model, parser), cases))

    for o in outcomes:
        mark = "✓" if o.passed else "✗"
        print(
            f"{mark} {o.name}\n    reply: {o.reply}"
            + (f"\n    proposal: {o.proposal}" if o.proposal else "")
        )
        for problem in o.problems + o.grounding:
            print(f"    !! {problem}")
    passed = sum(o.passed for o in outcomes)
    ungrounded = sum(bool(o.grounding) for o in outcomes)
    print(
        f"\nchat: {passed}/{len(outcomes)} scenarios passed;"
        f" {ungrounded} replies with grounding problems (target 0)."
    )
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "chat_latest.json").write_text(json.dumps({
        "passed": passed, "total": len(outcomes), "ungrounded_replies": ungrounded,
        "outcomes": [o.__dict__ for o in outcomes],
    }, indent=2) + "\n")  # fmt: skip
    sys.exit(0 if passed == len(outcomes) and not ungrounded else 1)


if __name__ == "__main__":
    main()
