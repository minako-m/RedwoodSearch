"""Major requirements for the AI assistant (`api/requirements.py`), their chat tool, and searching
for the courses that count toward one. Uses the snapshot catalog and three real Bulletin pages."""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.chat import ChatRequest, ChatResponse, run_chat
from api.models import SearchFilters, SearchRequest
from api.requirements import RequirementsError, find_major, requirement_name, requirements_text
from api.search import search_courses
from api.tests.test_chat import TODAY, FakeParser, ScriptedClaude, text, tool
from ingest import bulletin_contacts, bulletin_requirements

BULLETIN_DIR = Path(__file__).parents[2] / "ingest" / "fixtures" / "bulletin" / "2026-2027"
CS = "computer-science--bachelor-of-science"


@pytest.fixture(scope="module")
def db(snapshot_db: psycopg.Connection) -> Iterator[psycopg.Connection]:
    bulletin_contacts.load(snapshot_db, BULLETIN_DIR)
    bulletin_requirements.load(snapshot_db, BULLETIN_DIR)
    yield snapshot_db


def rule_id(listing: str, label: str) -> int:
    """The id of the rule whose line in a requirements listing contains `label`."""
    match = re.search(r"\[R(\d+)\] [^\n]*" + re.escape(label), listing)
    assert match, label
    return int(match.group(1))


def found(db: psycopg.Connection, **filters: Any) -> list[str]:
    request = SearchRequest(filters=SearchFilters.model_validate(filters), page_size=50)
    results = search_courses(db, request)
    return [f"{c.subject} {c.code}" for c in results.courses]


def chat(
    db: psycopg.Connection, claude: ScriptedClaude, message: str, major: str | None = None
) -> ChatResponse:
    request = ChatRequest(message=message, quarter="Autumn")
    return run_chat(db, request, claude, FakeParser(), TODAY, major=major)


def test_find_major(db: psycopg.Connection) -> None:
    assert find_major(db, "Computer Science BS") == CS
    assert find_major(db, "psychology") == "psychology--bachelor-of-arts"
    assert find_major(db, CS) == CS
    with pytest.raises(RequirementsError, match="Majors: Aeronautics"):
        find_major(db, "Basket Weaving")


def test_requirements_list_rules_with_ids_and_subplans(db: psycopg.Connection) -> None:
    listing, shown = requirements_text(db, CS)
    assert listing.startswith("Computer Science (BS) requirements, from the Stanford Bulletin")
    assert "Complete all of the following course(s): CS 107 or CS 107E; CS 111; CS 161" in listing
    assert "CSBS6 Systems Subplan" in listing and "Track C Requirement" not in listing
    assert 'subplan "honors"' in listing
    assert {"CS 107", "CS 161", "MATH 19"} <= shown

    systems, _ = requirements_text(db, CS, "csbs6")
    assert "Systems Subplan (subplan):" in systems and "Track C Requirement" in systems
    honors, _ = requirements_text(db, CS, "honors")
    assert "Honors (optional honors):" in honors
    with pytest.raises(RequirementsError, match="CSBS6 \\(Systems Subplan\\)"):
        requirements_text(db, CS, "CSBS99")


def test_search_by_requirement_matches_course_ids_and_nested_rules(db: psycopg.Connection) -> None:
    listing, _ = requirements_text(db, CS)
    core = rule_id(listing, "CS 107 or CS 107E")
    assert found(db, requirement=core) == ["CS 107", "CS 161"]  # the snapshot's core courses
    math = rule_id(
        listing, "Mathematics (26 units minimum)"
    )  # all of its courses are in nested rules
    assert {"CS 109", "MATH 19", "MATH 51"} <= set(found(db, requirement=math))
    assert found(db, requirement=core, query="algorithms") == ["CS 161"]
    assert requirement_name(db, core) == "Computer Science (BS): Core Program Requirements"
    assert requirement_name(db, 10**8) is None


def test_the_chat_reads_the_profile_major_and_searches_a_requirement(
    db: psycopg.Connection,
) -> None:
    claude = ScriptedClaude(
        [tool("get_major_requirements", major=None, subplan=None)],
        [text("Your core is CS 107, CS 111 and CS 161; CS 257 shows up in a track.")],
    )
    response = chat(db, claude, "what do I need for my major?", major=CS)
    listing = claude.tool_results(1)[0]["content"]
    assert listing.startswith("Computer Science (BS) requirements")
    # Shown by the tool from the requirements tables, so kept; CS 257 wasn't shown, so removed.
    assert (
        response.reply
        == "Your core is CS 107, CS 111 and CS 161; (unknown course) shows up in a track."
    )

    core = rule_id(listing, "CS 107 or CS 107E")
    claude = ScriptedClaude(
        [tool("search_courses", request="algorithms", requirement=core)], [text("Here you go.")]
    )
    response = chat(db, claude, "core classes about algorithms")
    assert response.search is not None and response.search.filters.requirement == core
    assert (
        "counts toward Computer Science (BS): Core Program Requirements"
        in claude.tool_results(1)[0]["content"]
    )


def test_the_chat_tool_errors_go_back_to_claude(db: psycopg.Connection) -> None:
    claude = ScriptedClaude(
        [tool("get_major_requirements", major=None, subplan=None)],
        [tool("get_major_requirements", major="Basket Weaving", subplan=None)],
        [tool("search_courses", request="anything", requirement=10**8)],
        [text("ok")],
    )
    chat(db, claude, "what do I need?")  # no profile major
    assert "hasn't picked a major" in claude.tool_results(1)[0]["content"]
    assert "No major called 'Basket Weaving'" in claude.tool_results(2)[0]["content"]
    assert claude.tool_results(3)[0]["is_error"]


def test_search_endpoint_takes_a_requirement(client: TestClient, db: psycopg.Connection) -> None:
    core = rule_id(requirements_text(db, CS)[0], "CS 107 or CS 107E")
    response = client.post("/api/courses/search", json={"filters": {"requirement": core}})
    assert response.status_code == 200
    assert [c["code"] for c in response.json()["courses"]] == ["107", "161"]
