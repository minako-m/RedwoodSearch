"""Plain-English search without calling Claude: a fake parser stands in for it."""

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

import api.main
from api.main import app, get_query_parser, get_today
from api.nl_search import (
    AIUnavailable,
    ParsedQuery,
    QuarterDates,
    Turn,
    calendar_context,
    parsed_from_filters,
    to_filters,
)
from api.ratelimit import RateLimiter
from api.tests.conftest import sign_in_as

NOTHING: dict[str, Any] = {
    "course_code": None,
    "keywords": [],
    "subjects": [],
    "quarters": [],
    "units_min": None,
    "units_max": None,
    "gers": [],
    "no_prerequisites": False,
    "min_course_number": None,
    "intro_only": False,
    "careers": [],
    "days_off": [],
    "start_after": None,
    "end_before": None,
}


def parsed(**fields: Any) -> ParsedQuery:
    return ParsedQuery(**{**NOTHING, **fields})


# --- turning Claude's output into search filters -------------------------------------------------


def test_keywords_become_an_or_query_with_quoted_phrases() -> None:
    filters = to_filters(
        parsed(keywords=["Children", "child", "child development", "child"]), set()
    )
    assert filters.query == 'children OR child OR "child development"'


def test_a_course_code_wins_over_keywords() -> None:
    assert to_filters(parsed(course_code="CS 106B", keywords=["code"]), set()).query == "CS 106B"


def test_unknown_departments_are_dropped() -> None:
    filters = to_filters(parsed(subjects=["psych", "NOTADEPT"]), {"PSYCH", "CS"})
    assert filters.subjects == ["PSYCH"]


def test_times_units_and_intro() -> None:
    filters = to_filters(
        parsed(start_after="10:00", end_before="15:30", units_min=4, units_max=3, intro_only=True),
        set(),
    )
    assert (filters.start_after, filters.end_before) == (600, 930)
    assert (filters.units_min, filters.units_max) == (3, 4)  # swapped into order
    assert filters.max_course_number == 99


def test_malformed_times_are_ignored() -> None:
    filters = to_filters(parsed(start_after="10am", end_before="25:00"), set())
    assert filters.start_after is None and filters.end_before is None


def test_quotes_in_keywords_cant_break_the_query() -> None:
    assert (
        to_filters(parsed(keywords=['"climate"', "carbon\\"]), set()).query == "climate OR carbon"
    )


def test_no_topic_no_query() -> None:
    assert to_filters(parsed(gers=["WAY-SI"]), set()).query is None


def test_filters_round_trip_back_to_what_claude_said() -> None:
    original = parsed(
        keywords=["machine learning", "ml"],
        subjects=["CS"],
        quarters=["Winter"],
        units_min=3,
        units_max=4,
        gers=["WAY-SI"],
        no_prerequisites=True,
        intro_only=True,
        careers=["UG"],
        days_off=["Fri"],
        start_after="10:00",
        end_before="15:30",
    )
    assert parsed_from_filters(to_filters(original, {"CS"})) == original
    upper = parsed(subjects=["CS"], min_course_number=100)
    assert to_filters(upper, {"CS"}).min_course_number == 100
    assert parsed_from_filters(to_filters(upper, {"CS"})) == upper
    code = parsed(course_code="CS 106B")
    assert parsed_from_filters(to_filters(code, set())) == code


# --- "this quarter" / "next quarter" -------------------------------------------------------------

CALENDAR = [
    QuarterDates("2026-2027 Autumn", "Autumn", date(2026, 9, 22), date(2026, 12, 4)),
    QuarterDates("2026-2027 Winter", "Winter", date(2027, 1, 4), date(2027, 3, 12)),
]


def test_calendar_context_during_a_quarter() -> None:
    text = calendar_context(CALENDAR, date(2026, 12, 4))
    assert "Today is Friday, December 4, 2026." in text
    assert "Current quarter: Autumn" in text and "Next quarter: Winter" in text


def test_calendar_context_between_quarters() -> None:
    text = calendar_context(CALENDAR, date(2026, 12, 20))
    assert "No quarter is in session" in text and "Next quarter: Winter" in text


# --- the endpoint --------------------------------------------------------------------------------


class FakeParser:
    def __init__(self, result: ParsedQuery | Exception) -> None:
        self.result = result
        self.calls: list[tuple[str, str]] = []
        self.histories: list[list[Turn]] = []

    def parse(self, question: str, context: str, history: list[Turn] | None = None) -> ParsedQuery:
        self.calls.append((question, context))
        self.histories.append(history or [])
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def ai(client: TestClient) -> Iterator[FakeParser]:
    fake = FakeParser(parsed(subjects=["PSYCH"], intro_only=True, no_prerequisites=True))
    app.dependency_overrides[get_query_parser] = lambda: fake
    app.dependency_overrides[get_today] = lambda: date(2026, 12, 4)
    yield fake
    app.dependency_overrides.pop(get_query_parser, None)
    app.dependency_overrides.pop(get_today, None)


def test_search_returns_the_filters_and_real_results(client: TestClient, ai: FakeParser) -> None:
    response = client.post("/api/search", json={"query": "  intro psych, no prereqs  "})
    assert response.status_code == 200
    body = response.json()
    assert body["question"] == "intro psych, no prereqs"
    assert body["filters"]["subjects"] == ["PSYCH"]
    assert body["filters"]["max_course_number"] == 99 and body["filters"]["no_prerequisites"]
    names = [f"{c['subject']} {c['code']}" for c in body["results"]["courses"]]
    assert "PSYCH 1" in names  # from the database, not from the AI
    question, context = ai.calls[-1]
    assert question == "intro psych, no prereqs"
    assert "Today is Friday, December 4, 2026." in context


def test_the_same_filters_give_the_same_results_as_browse(
    client: TestClient, ai: FakeParser
) -> None:
    body = client.post("/api/search", json={"query": "intro psych", "page_size": 20}).json()
    browse = client.post(
        "/api/courses/search", json={"filters": body["filters"], "page_size": 20}
    ).json()
    assert body["results"] == browse


def test_ai_failure_is_a_503(client: TestClient, ai: FakeParser) -> None:
    ai.result = AIUnavailable("The AI search is unavailable right now. Try again shortly.")
    response = client.post("/api/search", json={"query": "anything"})
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"]


def test_empty_or_huge_questions_are_rejected(client: TestClient, ai: FakeParser) -> None:
    assert client.post("/api/search", json={"query": ""}).status_code == 422
    assert client.post("/api/search", json={"query": "x" * 501}).status_code == 422
    assert ai.calls == []  # never reached the AI


def test_rate_limit(client: TestClient, ai: FakeParser, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api.main, "ai_rate_limit", RateLimiter(max_requests=2, window_seconds=3600))
    statuses = [client.post("/api/search", json={"query": "psych"}).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]
    assert len(ai.calls) == 2  # the blocked request never reached the AI
    classmate = sign_in_as(client, "classmate")  # the limit is per student
    assert client.post("/api/search", json={"query": "psych"}, headers=classmate).status_code == 200


def test_rate_limiter_window() -> None:
    limiter = RateLimiter(max_requests=2, window_seconds=60)
    assert [limiter.allow("a", now=t) for t in (0, 1, 2)] == [True, True, False]
    assert limiter.allow("b", now=2)  # per student
    assert limiter.allow("a", now=61)  # the first request aged out


def test_follow_ups_send_the_earlier_searches_to_the_ai(client: TestClient, ai: FakeParser) -> None:
    first = client.post("/api/search", json={"query": "ML classes in winter"}).json()
    client.post(
        "/api/search",
        json={
            "query": "only those in the CS department",
            "history": [{"question": first["question"], "filters": first["filters"]}],
        },
    )
    assert ai.histories[0] == []  # the first search had no history
    [turn] = ai.histories[1]
    assert turn.question == "ML classes in winter"
    assert turn.parsed == parsed_from_filters(to_filters(ai.result, {"PSYCH"}))  # type: ignore[arg-type]


def test_history_is_capped(client: TestClient, ai: FakeParser) -> None:
    turn = {"question": "psych", "filters": {}}
    response = client.post("/api/search", json={"query": "more", "history": [turn] * 6})
    assert response.status_code == 422
