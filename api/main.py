from collections.abc import Iterator
from datetime import date
from functools import cache
from typing import Annotated

import anthropic
import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api import auth, plans, profile, queries
from api.chat import ChatModel, ChatRequest, ChatResponse, ClaudeChatModel, run_chat
from api.contact_finder import ClaudeContactFinder, ContactFinder, fetch_stanford_page
from api.models import (
    CourseDetail,
    GoogleSignIn,
    Major,
    Me,
    NLSearchRequest,
    NLSearchResponse,
    PlanIn,
    Profile,
    ProfileIn,
    SavedPlan,
    ScheduleCheckRequest,
    ScheduleCheckResponse,
    SearchRequest,
    SearchResponse,
    SignInResponse,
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
from api.website import WEB_DIST, Website
from db.settings import db_settings

app = FastAPI(title="RedwoodSearch API")
if settings.allowed_origin_list:
    # The deployed website lives on another site; it sends the session key in a header, not a
    # cookie, so no credentials mode is needed.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origin_list,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type"],
    )


def get_conn() -> Iterator[psycopg.Connection]:
    # One short-lived connection per request; plenty at pilot scale.
    with psycopg.connect(db_settings.database_url) as conn:
        yield conn


Conn = Annotated[psycopg.Connection, Depends(get_conn)]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# --- signing in ----------------------------------------------------------------------------------

_bearer = HTTPBearer(auto_error=False)
BearerKey = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


@cache
def get_token_verifier() -> auth.TokenVerifier:
    if not settings.google_client_id:
        raise HTTPException(status_code=503, detail="Sign-in isn't set up on this server.")
    return auth.GoogleTokenVerifier(settings.google_client_id)


def current_user(conn: Conn, key: BearerKey) -> auth.User:
    user = auth.user_for_token(conn, key.credentials) if key else None
    if user is None:
        raise HTTPException(
            status_code=401, detail="Not signed in.", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


CurrentUser = Annotated[auth.User, Depends(current_user)]


def _me(user: auth.User) -> Me:
    return Me(email=user.email, name=user.name, picture_url=user.picture_url)


@app.get("/api/auth/config")
def auth_config() -> dict[str, str]:
    """What the website needs to draw Google's sign-in button. The client id isn't secret."""
    return {"google_client_id": settings.google_client_id}


@app.post("/api/auth/google")
def sign_in_with_google(
    body: GoogleSignIn,
    conn: Conn,
    verifier: Annotated[auth.TokenVerifier, Depends(get_token_verifier)],
) -> SignInResponse:
    """Trade the ID token from Google's sign-in button for a RedwoodSearch session key."""
    try:
        claims = verifier.verify(body.credential)
        token, user = auth.sign_in(conn, claims, settings.session_days)
    except auth.InvalidToken as e:
        raise HTTPException(status_code=401, detail="Google sign-in didn't work. Try again.") from e
    except auth.SignInRefused as e:
        raise HTTPException(
            status_code=403,
            detail="RedwoodSearch is for Stanford students: use your stanford.edu account.",
        ) from e
    return SignInResponse(token=token, user=_me(user))


# Everything below needs a signed-in student.
signed_in = APIRouter(dependencies=[Depends(current_user)])


@signed_in.get("/api/me")
def me(user: CurrentUser) -> Me:
    return _me(user)


@signed_in.post("/api/auth/signout", status_code=204)
def sign_out(conn: Conn, key: BearerKey) -> Response:
    assert key is not None  # current_user already checked it
    auth.sign_out(conn, key.credentials)
    return Response(status_code=204)


@signed_in.get("/api/plan")
def get_plan(conn: Conn, user: CurrentUser) -> SavedPlan:
    """The student's saved calendar, with every section's details fresh from the catalog."""
    return plans.load_plan(conn, user.id)


@signed_in.put("/api/plan")
def put_plan(plan: PlanIn, conn: Conn, user: CurrentUser) -> SavedPlan:
    try:
        return plans.save_plan(conn, user.id, plan)
    except (UnknownCourse, UnknownSections) as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


# --- the catalog and schedules -------------------------------------------------------------------


@signed_in.post("/api/courses/search")
def courses_search(request: SearchRequest, conn: Conn) -> SearchResponse:
    """One page of courses matching structured filters, plus the total match count."""
    return search_courses(conn, request)


@signed_in.get("/api/subjects")
def subjects(conn: Conn) -> list[str]:
    """Every department code that has courses, for the department picker."""
    return list_subjects(conn)


@signed_in.get("/api/courses/{subject}/{code}")
def get_course(subject: str, code: str, conn: Conn) -> CourseDetail:
    course = queries.get_course(conn, subject, code)
    if course is None:
        raise HTTPException(status_code=404, detail=f"No course {subject} {code}")
    return course


@signed_in.post("/api/schedule/check")
def schedule_check(request: ScheduleCheckRequest, conn: Conn) -> ScheduleCheckResponse:
    """Conflicts, warnings, and unit total for one quarter's sections plus busy times."""
    try:
        return check_schedule(conn, request)
    except UnknownSections as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:  # e.g. sections from different quarters
        raise HTTPException(status_code=422, detail=str(e)) from e


@signed_in.post("/api/schedule/suggest")
def schedule_suggest(request: SuggestRequest, conn: Conn) -> SuggestResponse:
    """Ranked ways to take one course that fit around the plan and busy times."""
    try:
        return suggest_sections(conn, request)
    except (UnknownCourse, UnknownSections) as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


# --- plain-English search ------------------------------------------------------------------------

ai_rate_limit = RateLimiter(max_requests=30, window_seconds=3600)  # per student


def limit_ai_requests(user: CurrentUser) -> None:
    if not ai_rate_limit.allow(str(user.id)):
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


@signed_in.post("/api/search", dependencies=[Depends(limit_ai_requests)])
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


@signed_in.post("/api/chat", dependencies=[Depends(limit_ai_requests)])
def chat(
    request: ChatRequest,
    conn: Conn,
    user: CurrentUser,
    model: Annotated[ChatModel, Depends(get_chat_model)],
    parser: Annotated[QueryParser, Depends(get_query_parser)],
    today: Annotated[date, Depends(get_today)],
) -> ChatResponse:
    """The assistant: searches, and proposes calendar changes the student can apply. It also sees
    the student's saved profile (looked up here, never taken from the request)."""
    saved = profile.load_profile(conn, user.id)
    about = profile.profile_summary(saved)
    major = saved.major.slug if saved.major else None
    try:
        return run_chat(conn, request, model, parser, today, profile=about, major=major)
    except AIUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


# --- the Profile tab -----------------------------------------------------------------------------


@signed_in.get("/api/majors")
def get_majors(conn: Conn) -> list[Major]:
    """Undergraduate majors, each with its department's contacts from the Stanford Bulletin."""
    return profile.list_majors(conn)


@signed_in.get("/api/profile")
def get_profile(conn: Conn, user: CurrentUser) -> Profile:
    return profile.load_profile(conn, user.id)


@signed_in.put("/api/profile")
def put_profile(body: ProfileIn, conn: Conn, user: CurrentUser) -> Profile:
    try:
        return profile.save_profile(conn, user.id, body)
    except profile.UnknownMajor as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


def get_contact_finder() -> ContactFinder:
    try:
        return ClaudeContactFinder(_claude_client(), fetch_stanford_page)
    except anthropic.AnthropicError as e:
        raise HTTPException(
            status_code=503, detail="The contact search isn't set up on this server."
        ) from e


@signed_in.post("/api/profile/find-contacts", dependencies=[Depends(limit_ai_requests)])
def find_contacts(
    conn: Conn, user: CurrentUser, finder: Annotated[ContactFinder, Depends(get_contact_finder)]
) -> Profile:
    """Search stanford.edu for named contacts in the student's major; keeps only verified ones."""
    current = profile.load_profile(conn, user.id)
    if current.major is None:
        raise HTTPException(status_code=409, detail="Pick your major first.")
    try:
        found = finder.find(current.major)
    except AIUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    profile.save_found_contacts(conn, user.id, current.major.slug, found)
    return profile.load_profile(conn, user.id)


app.include_router(signed_in)

# Last, so every /api route above takes precedence over the website's catch-all.
if WEB_DIST.is_dir():
    app.mount("/", Website(WEB_DIST), name="website")
