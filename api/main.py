from collections.abc import Iterator
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException

from api import queries
from api.models import CourseDetail, CourseSummary, ScheduleCheckRequest, ScheduleCheckResponse
from api.schedule import UnknownSections, check_schedule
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


@app.get("/api/courses")
def list_courses(conn: Conn) -> list[CourseSummary]:
    return queries.list_courses(conn)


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
