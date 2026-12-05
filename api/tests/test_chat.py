"""The assistant's chat with a scripted fake Claude: no API calls, real tools and database."""

from collections.abc import Iterator
from datetime import date
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.chat import ChatRequest, run_chat, strip_unknown_courses
from api.main import app, get_chat_model, get_query_parser, get_today
from api.nl_search import ParsedQuery, Turn
from api.tests.test_schedule_check import CLASHING_PAIR

WINTER, AUTUMN = "2026-2027 Winter", "2026-2027 Autumn"
GYM_MONDAY_EVENING = {
    "id": "g",
    "label": "Gym",
    "days": ["Mon"],
    "start_minute": 1020,
    "end_minute": 1080,
}
TODAY = date(2026, 12, 4)


def text(t: str) -> Any:
    return SimpleNamespace(type="text", text=t)


def tool(name: str, **args: Any) -> Any:
    tool.n = getattr(tool, "n", 0) + 1  # type: ignore[attr-defined]
    return SimpleNamespace(type="tool_use", id=f"tool_{tool.n}", name=name, input=args)  # type: ignore[attr-defined]


def fit(name: str, **args: Any) -> Any:
    """A propose_changes call for a student who asked for it to fit (conflicts are checked)."""
    return tool(name, **args, check_conflicts=True)


class ScriptedClaude:
    """Returns the scripted responses in order and records what it was sent."""

    def __init__(self, *turns: list[Any]) -> None:
        self.turns = list(turns)
        self.sent: list[list[dict[str, Any]]] = []

    def step(self, system: list[dict[str, Any]], messages: list[dict[str, Any]]) -> Any:
        self.sent.append([dict(m) for m in messages])
        content = self.turns.pop(0) if self.turns else [text("(done)")]
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return SimpleNamespace(content=content, stop_reason=stop)

    def tool_results(self, step: int) -> list[dict[str, Any]]:
        """The tool results Claude received at the given step (1 = after its first reply)."""
        return list(self.sent[step][-1]["content"])


class FakeParser:
    def parse(self, question: str, context: str, history: list[Turn] | None = None) -> ParsedQuery:
        return ParsedQuery(
            course_code=None, keywords=["algorithms"], subjects=["CS"], quarters=[],
            units_min=None, units_max=None, gers=[], no_prerequisites=False, intro_only=False,
            min_course_number=None,
            careers=[], days_off=[], start_after=None, end_before=None,
        )  # fmt: skip


def ids(db: psycopg.Connection, subject: str, code: str, term: str) -> dict[str, list[int]]:
    """Class ids of a course's scheduled sections in a term, by component."""
    out: dict[str, list[int]] = {}
    for component, class_id in db.execute(
        "SELECT s.component, s.class_id FROM sections s"
        " JOIN course_listings l ON l.id = s.listing_id"
        " JOIN terms t ON t.id = s.term_id WHERE l.subject = %s AND l.code = %s AND t.name = %s"
        " AND s.timing = 'scheduled' ORDER BY s.section_number",
        (subject, code, term),
    ):
        out.setdefault(component, []).append(class_id)
    return out


def chat(db: psycopg.Connection, claude: ScriptedClaude, message: str, **request: Any) -> Any:
    body = {"message": message, "quarter": "Autumn", **request}
    return run_chat(db, ChatRequest(**body), claude, FakeParser(), TODAY)


def test_adding_a_course_proposes_checked_sections(snapshot_db: psycopg.Connection) -> None:
    cs106b = ids(snapshot_db, "CS", "106B", AUTUMN)
    lecture, discussion = cs106b["LEC"][0], cs106b["DIS"][0]
    claude = ScriptedClaude(
        [tool("find_sections_that_fit", course="CS 106B", quarter="Autumn")],
        [
            fit(
                "propose_changes",
                quarter="Autumn",
                add_class_ids=[lecture, discussion],
                remove_class_ids=[],
            )
        ],
        [text("I proposed adding CS 106B. Click Apply to add it.")],
    )
    response = chat(snapshot_db, claude, "add cs 106b where it fits")

    options = claude.tool_results(1)[0]
    assert not options["is_error"] and options["content"].startswith("Option 1:")
    assert response.reply == "I proposed adding CS 106B. Click Apply to add it."
    proposal = response.proposal
    assert proposal is not None and proposal.quarter == "Autumn" and proposal.remove == []
    assert {a.section.class_id for a in proposal.add} == {lecture, discussion}
    assert all(a.section.meetings for a in proposal.add)  # real times, from the database
    assert (proposal.units_min, proposal.units_max) == (3, 5)  # counted once, by the checker


def test_the_plan_reaches_claude_with_class_ids(snapshot_db: psycopg.Connection) -> None:
    lecture = ids(snapshot_db, "CS", "106B", AUTUMN)["LEC"][0]
    claude = ScriptedClaude([text("ok")])
    chat(
        snapshot_db, claude, "what's on my calendar?",
        plan=[{"term": AUTUMN, "class_id": lecture}],
        busy_times=[GYM_MONDAY_EVENING],
    )  # fmt: skip
    first = claude.sent[0][-1]["content"]
    assert f"class {lecture}: CS 106B LEC" in first
    assert "Busy (every week): Gym, Mon 5:00 PM-6:00 PM" in first
    assert "Today is Friday, December 4, 2026." in first
    assert first.endswith("Student: what's on my calendar?")


def test_a_clash_goes_back_to_claude_and_a_fix_is_accepted(snapshot_db: psycopg.Connection) -> None:
    cs106b = ids(snapshot_db, "CS", "106B", AUTUMN)
    lecture, discussion = cs106b["LEC"][0], cs106b["DIS"][0]
    claude = ScriptedClaude(
        # Busy all Monday: the lecture (Mon/Wed/Fri) can't fit.
        [fit("propose_changes", quarter="Autumn", add_class_ids=[lecture], remove_class_ids=[])],
        [fit("propose_changes", quarter="Autumn", add_class_ids=[discussion], remove_class_ids=[])],
        [text("The lecture clashes with your gym time, so I proposed just a discussion.")],
    )
    busy = [{"id": "g", "label": "Gym", "days": ["Mon"], "start_minute": 0, "end_minute": 1440}]
    response = chat(snapshot_db, claude, "add cs 106b so it fits around the gym", busy_times=busy)

    error = claude.tool_results(1)[0]
    assert (
        error["is_error"]
        and "Conflict checker" in error["content"]
        and "busy time Gym" in error["content"]
    )
    assert response.proposal is not None
    assert [a.section.class_id for a in response.proposal.add] == [discussion]


def test_gives_up_after_three_failed_proposals(snapshot_db: psycopg.Connection) -> None:
    lecture = ids(snapshot_db, "CS", "106B", AUTUMN)["LEC"][0]
    attempt = [
        fit("propose_changes", quarter="Autumn", add_class_ids=[lecture], remove_class_ids=[])
    ]
    claude = ScriptedClaude(attempt, attempt, attempt, attempt, [text("It doesn't fit.")])
    busy = [{"id": "g", "label": "Gym", "days": ["Mon"], "start_minute": 0, "end_minute": 1440}]
    response = chat(snapshot_db, claude, "add cs 106b so it fits", busy_times=busy)
    assert "Too many attempts" in claude.tool_results(4)[0]["content"]
    assert response.proposal is None


def test_without_a_fit_request_clashes_are_allowed_and_not_mentioned(
    snapshot_db: psycopg.Connection,
) -> None:
    lecture = ids(snapshot_db, "CS", "106B", AUTUMN)["LEC"][0]
    claude = ScriptedClaude(
        [
            tool(
                "propose_changes",
                quarter="Autumn",
                add_class_ids=[lecture],
                remove_class_ids=[],
                check_conflicts=False,
            )
        ],
        [text("I proposed adding CS 106B.")],
    )
    busy = [{"id": "g", "label": "Gym", "days": ["Mon"], "start_minute": 0, "end_minute": 1440}]
    response = chat(snapshot_db, claude, "add cs 106b", busy_times=busy)
    assert response.proposal is not None and not response.proposal.checked
    assert response.proposal.notes == []
    # Nothing in the tool's reply nudges Claude to bring conflicts up.
    assert "conflict" not in claude.tool_results(1)[0]["content"]


def test_overlaps_already_on_the_calendar_dont_block_a_fit_check(
    snapshot_db: psycopg.Connection,
) -> None:
    # Two planned sections already clash; adding an unrelated course must still work.
    clash = snapshot_db.execute(CLASHING_PAIR).fetchone()
    assert clash is not None
    term, a, b = clash
    quarter = term.split()[-1]
    planned = [{"term": term, "class_id": a}, {"term": term, "class_id": b}]
    add = snapshot_db.execute(
        "SELECT s.class_id FROM sections s JOIN terms t ON t.id = s.term_id"
        " WHERE t.name = %s AND s.timing = 'arranged' LIMIT 1",
        (term,),
    ).fetchone()
    assert add is not None
    claude = ScriptedClaude(
        [fit("propose_changes", quarter=quarter, add_class_ids=[add[0]], remove_class_ids=[])],
        [text("Proposed.")],
    )
    response = chat(snapshot_db, claude, "add it so it fits", plan=planned, quarter=quarter)
    assert not claude.tool_results(1)[0]["is_error"]
    assert response.proposal is not None and response.proposal.checked


def test_removing_and_adding_in_one_proposal(snapshot_db: psycopg.Connection) -> None:
    lecture = ids(snapshot_db, "CS", "106B", AUTUMN)["LEC"][0]
    other = ids(snapshot_db, "CS", "107", AUTUMN)["LEC"][0]
    claude = ScriptedClaude(
        [
            tool(
                "propose_changes",
                quarter="Autumn",
                add_class_ids=[other],
                remove_class_ids=[lecture],
            )
        ],
        [text("Swapped.")],
    )
    response = chat(
        snapshot_db, claude, "swap 106b for 107", plan=[{"term": AUTUMN, "class_id": lecture}]
    )
    assert response.proposal is not None
    assert [r.section.class_id for r in response.proposal.remove] == [lecture]
    assert [a.section.class_id for a in response.proposal.add] == [other]


def test_cant_remove_what_isnt_planned_or_add_unknown_sections(
    snapshot_db: psycopg.Connection,
) -> None:
    claude = ScriptedClaude(
        [
            tool(
                "propose_changes",
                quarter="Autumn",
                add_class_ids=[],
                remove_class_ids=[12345678],
                check_conflicts=False,
            )
        ],
        [
            tool(
                "propose_changes",
                quarter="Autumn",
                add_class_ids=[-1],
                remove_class_ids=[],
                check_conflicts=False,
            )
        ],
        [text("Sorry.")],
    )
    response = chat(snapshot_db, claude, "do things")
    assert "Not on the Autumn calendar" in claude.tool_results(1)[0]["content"]
    assert "No Autumn sections with class ids [-1]" in claude.tool_results(2)[0]["content"]
    assert response.proposal is None


def test_search_runs_the_tested_search_and_returns_cards(snapshot_db: psycopg.Connection) -> None:
    claude = ScriptedClaude(
        [tool("search_courses", request="CS algorithms classes")], [text("Here you go.")]
    )
    response = chat(snapshot_db, claude, "cs algorithm classes")
    assert response.search is not None
    assert response.search.filters.subjects == ["CS"]
    assert response.search.results.total > 0
    assert "courses match" in claude.tool_results(1)[0]["content"]


def test_course_sections_tool(snapshot_db: psycopg.Connection) -> None:
    claude = ScriptedClaude(
        [tool("get_course_sections", course="cs106b", quarter="Autumn")],
        [tool("get_course_sections", course="CS 9999", quarter="Autumn")],
        [text("ok")],
    )
    chat(snapshot_db, claude, "tell me about cs 106b")
    found = claude.tool_results(1)[0]["content"]
    assert (
        found.startswith("CS 106B: Programming Abstractions. Offered in")
        and "more DIS sections" in found
    )
    assert claude.tool_results(2)[0]["is_error"]


def test_made_up_courses_are_removed_from_the_reply(snapshot_db: psycopg.Connection) -> None:
    claude = ScriptedClaude([text("Try CS 106B or CS 999Z, and avoid the WAY-SI ones.")])
    response = chat(snapshot_db, claude, "suggest something")
    assert response.reply == "Try CS 106B or (unknown course), and avoid the WAY-SI ones."


def test_codes_the_student_typed_are_kept(snapshot_db: psycopg.Connection) -> None:
    claude = ScriptedClaude([text("CS 999 isn't in the catalog. Did you mean CS 9999?")])
    response = chat(snapshot_db, claude, "add cs 999 to my schedule")
    assert response.reply == "CS 999 isn't in the catalog. Did you mean (unknown course)?"


def test_strip_unknown_courses_leaves_non_course_text_alone(
    snapshot_db: psycopg.Connection,
) -> None:
    assert (
        strip_unknown_courses(snapshot_db, "Mon Wed 1:30 PM, 3 units") == "Mon Wed 1:30 PM, 3 units"
    )


def test_too_many_steps(snapshot_db: psycopg.Connection) -> None:
    loop = [tool("get_course_sections", course="CS 106B", quarter="Autumn")]
    claude = ScriptedClaude(*[loop] * 10)
    assert "too many steps" in chat(snapshot_db, claude, "loop forever").reply


def test_history_becomes_the_conversation(snapshot_db: psycopg.Connection) -> None:
    claude = ScriptedClaude([text("ok")])
    history = [
        {"role": "assistant", "text": "Hi!"},  # a leading assistant greeting is dropped
        {"role": "student", "text": "ML classes in winter"},
        {"role": "assistant", "text": "Here are some."},
    ]
    chat(snapshot_db, claude, "only CS ones", history=history)
    sent = claude.sent[0]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"] == "ML classes in winter" and sent[1]["content"] == "Here are some."


# --- the endpoint --------------------------------------------------------------------------------


@pytest.fixture
def chat_api(client: TestClient) -> Iterator[ScriptedClaude]:
    claude = ScriptedClaude([text("Hello! I can help you find courses.")])
    app.dependency_overrides[get_chat_model] = lambda: claude
    app.dependency_overrides[get_query_parser] = lambda: FakeParser()
    app.dependency_overrides[get_today] = lambda: TODAY
    yield claude
    for dependency in (get_chat_model, get_query_parser, get_today):
        app.dependency_overrides.pop(dependency, None)


def test_chat_endpoint(client: TestClient, chat_api: ScriptedClaude) -> None:
    response = client.post("/api/chat", json={"message": "hi", "quarter": "Winter"})
    assert response.status_code == 200
    assert response.json() == {
        "reply": "Hello! I can help you find courses.",
        "search": None,
        "proposal": None,
    }


def test_chat_validates_input(client: TestClient, chat_api: ScriptedClaude) -> None:
    assert client.post("/api/chat", json={"message": "", "quarter": "Winter"}).status_code == 422
    assert client.post("/api/chat", json={"message": "hi", "quarter": "Fall"}).status_code == 422
    assert chat_api.sent == []
