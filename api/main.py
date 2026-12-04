from collections.abc import Iterator
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException

from api import queries
from api.models import (
    CourseDetail,
    ScheduleCheckRequest,
    ScheduleCheckResponse,
    SearchRequest,
    SearchResponse,
    SuggestRequest,
    SuggestResponse,
)
from api.schedule import UnknownCourse, UnknownSections, check_schedule, suggest_sections
from api.search import list_subjects, search_courses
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
