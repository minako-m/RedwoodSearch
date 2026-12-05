from collections.abc import Iterator
from datetime import date
from functools import cache
from typing import Annotated

import anthropic
import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request

from api import queries
from api.chat import ChatModel, ChatRequest, ChatResponse, ClaudeChatModel, run_chat
from api.models import (
    CourseDetail,
    NLSearchRequest,
    NLSearchResponse,
    ScheduleCheckRequest,
    ScheduleCheckResponse,
    SearchRequest,
    SearchResponse,
    SuggestRequest,
    SuggestResponse,
)
from api.nl_search import (
    AIUnavailable,
    ClaudeQueryParser,
    QueryParser,
    Turn,
    calendar_context,
    parsed_from_filters,
    quarter_calendar,
    to_filters,
)
from api.ratelimit import RateLimiter
from api.schedule import UnknownCourse, UnknownSections, check_schedule, suggest_sections
from api.search import list_subjects, search_courses
from api.settings import settings
from db.settings import db_settings

app = FastAPI(title="RedwoodSearch API")


def get_conn() -> Iterator[psycopg.Connection]:
    # One short-lived connection per request; plenty at pilot scale.
    with psycopg.connect(db_settings.database_url) as conn:
        yield conn


Conn = Annotated[psycopg.Connection, Depends(get_conn)]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/courses/search")
def courses_search(request: SearchRequest, conn: Conn) -> SearchResponse:
    """One page of courses matching structured filters, plus the total match count."""
    return search_courses(conn, request)


@app.get("/api/subjects")
def subjects(conn: Conn) -> list[str]:
    """Every department code that has courses, for the department picker."""
    return list_subjects(conn)


@app.get("/api/courses/{subject}/{code}")
def get_course(subject: str, code: str, conn: Conn) -> CourseDetail:
    course = queries.get_course(conn, subject, code)
    if course is None:
        raise HTTPException(status_code=404, detail=f"No course {subject} {code}")
    return course


@app.post("/api/schedule/check")
def schedule_check(request: ScheduleCheckRequest, conn: Conn) -> ScheduleCheckResponse:
    """Conflicts, warnings, and unit total for one quarter's sections plus busy times."""
    try:
        return check_schedule(conn, request)
    except UnknownSections as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:  # e.g. sections from different quarters
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.post("/api/schedule/suggest")
def schedule_suggest(request: SuggestRequest, conn: Conn) -> SuggestResponse:
    """Ranked ways to take one course that fit around the plan and busy times."""
    try:
        return suggest_sections(conn, request)
    except (UnknownCourse, UnknownSections) as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


# --- plain-English search ------------------------------------------------------------------------

ai_rate_limit = RateLimiter(max_requests=30, window_seconds=3600)  # per visitor


def limit_ai_requests(request: Request) -> None:
    visitor = request.client.host if request.client else "unknown"
    if not ai_rate_limit.allow(visitor):
        raise HTTPException(
            status_code=429, detail="That's a lot of AI searches! Try again in a little while."
        )


@cache
def _claude_client() -> anthropic.Anthropic:
    key = settings.anthropic_api_key
    # Without a key in .env, the SDK falls back to an `ant auth login` profile.
    return anthropic.Anthropic(api_key=key.get_secret_value()) if key else anthropic.Anthropic()


_parser: QueryParser | None = None


def get_query_parser(conn: Conn) -> QueryParser:
    """Built once per process (it needs the department list from the database)."""
    global _parser
    if _parser is None:
        try:
            client = _claude_client()
        except anthropic.AnthropicError as e:
            raise HTTPException(
                status_code=503, detail="AI search isn't set up on this server."
            ) from e
        departments = conn.execute("SELECT code, name FROM departments").fetchall()
        _parser = ClaudeQueryParser(client, [(code, name) for code, name in departments])
    return _parser


def get_today() -> date:
    return date.today()


@app.post("/api/search", dependencies=[Depends(limit_ai_requests)])
def nl_search(
    request: NLSearchRequest,
    conn: Conn,
    parser: Annotated[QueryParser, Depends(get_query_parser)],
    today: Annotated[date, Depends(get_today)],
) -> NLSearchResponse:
    """Plain-English search: Claude turns the question into filters; the search runs them."""
    context = calendar_context(quarter_calendar(conn), today)
    history = [Turn(t.question.strip(), parsed_from_filters(t.filters)) for t in request.history]
    try:
        parsed = parser.parse(request.query.strip(), context, history)
    except AIUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    filters = to_filters(parsed, set(list_subjects(conn)))
    results = search_courses(
        conn, SearchRequest(filters=filters, page=1, page_size=request.page_size)
    )
    return NLSearchResponse(question=request.query.strip(), filters=filters, results=results)


# --- the AI assistant chat -----------------------------------------------------------------------


def get_chat_model() -> ChatModel:
    try:
        return ClaudeChatModel(_claude_client())
    except anthropic.AnthropicError as e:
        raise HTTPException(
            status_code=503, detail="The AI assistant isn't set up on this server."
        ) from e


@app.post("/api/chat", dependencies=[Depends(limit_ai_requests)])
def chat(
    request: ChatRequest,
    conn: Conn,
    model: Annotated[ChatModel, Depends(get_chat_model)],
    parser: Annotated[QueryParser, Depends(get_query_parser)],
    today: Annotated[date, Depends(get_today)],
) -> ChatResponse:
    """The assistant: searches, and proposes calendar changes the student can apply."""
    try:
        return run_chat(conn, request, model, parser, today)
    except AIUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
