"""Bridges the API and core/: loads sections from the database, runs the checker and suggester."""

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

import psycopg
from psycopg.rows import dict_row

from api.models import (
    BusyTimeIn,
    ConflictOut,
    ScheduleCheckRequest,
    ScheduleCheckResponse,
    SectionRef,
    SuggestOption,
    SuggestRequest,
    SuggestResponse,
    WarningOut,
)
from api.queries import DAY_NAMES, day_names
from core.schedule import BusyTime, Meeting, Section, check
from core.suggest import suggest


class UnknownSections(LookupError):
    def __init__(self, missing: list[str]) -> None:
        super().__init__(f"unknown sections: {', '.join(missing)}")
        self.missing = missing


def section_key(term: str, class_id: int) -> str:
    """Matches the page's plan keys: "2026-2027 Autumn:1234"."""
    return f"{term}:{class_id}"


_SECTION_COLUMNS = (
    "SELECT s.id, t.name AS term, s.class_id, l.course_id,"
    "  l.subject || ' ' || l.code AS course, s.component, s.units_min, s.units_max, s.timing"
    " FROM sections s JOIN terms t ON t.id = s.term_id"
    " JOIN course_listings l ON l.id = s.listing_id"
)


def _with_meetings(
    cur: psycopg.Cursor[dict[str, Any]], rows: list[dict[str, Any]]
) -> list[Section]:
    """Turn section rows into checker Sections, attaching each one's timed meetings."""
    meetings: dict[int, list[Meeting]] = defaultdict(list)
    for m in cur.execute(
        "SELECT section_id, days, start_minute, end_minute, start_date, end_date FROM meetings"
        " WHERE section_id = ANY(%s) AND start_minute IS NOT NULL AND days <> 0",
        ([r["id"] for r in rows],),
    ):
        meetings[m["section_id"]].append(
            Meeting(m["days"], m["start_minute"], m["end_minute"], m["start_date"], m["end_date"])
        )
    return [
        Section(
            id=section_key(r["term"], r["class_id"]),
            term=r["term"],
            course_id=r["course_id"],
            course=r["course"],
            component=r["component"],
            units_min=r["units_min"],
            units_max=r["units_max"],
            timing=r["timing"],
            meetings=tuple(meetings[r["id"]]),
        )
        for r in rows
    ]


def load_sections(conn: psycopg.Connection, refs: list[SectionRef]) -> list[Section]:
    """The referenced sections with their timed meetings, straight from the catalog."""
    if not refs:
        return []
    cur = conn.cursor(row_factory=dict_row)
    rows = cur.execute(
        _SECTION_COLUMNS  # noqa: S608  # constant text; values are parameters
        + " WHERE (t.name, s.class_id) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
        ([r.term for r in refs], [r.class_id for r in refs]),
    ).fetchall()

    found = {section_key(r["term"], r["class_id"]) for r in rows}
    missing = [
        k for k in dict.fromkeys(section_key(r.term, r.class_id) for r in refs) if k not in found
    ]
    if missing:
        raise UnknownSections(missing)
    return _with_meetings(cur, rows)


def load_course_sections(
    conn: psycopg.Connection, subject: str, code: str, term: str
) -> list[Section]:
    """Every section of one course listing in one term (empty if it isn't offered then)."""
    cur = conn.cursor(row_factory=dict_row)
    rows = cur.execute(
        _SECTION_COLUMNS  # noqa: S608  # constant text; values are parameters
        + " WHERE l.subject = %s AND l.code = %s AND t.name = %s ORDER BY s.class_id",
        (subject, code, term),
    ).fetchall()
    return _with_meetings(cur, rows)


def _day_mask(days: Iterable[str]) -> int:
    return sum(1 << DAY_NAMES.index(day) for day in set(days))


def _busy(block: BusyTimeIn) -> BusyTime:
    return BusyTime(
        block.id, block.label, _day_mask(block.days), block.start_minute, block.end_minute
    )


def check_schedule(
    conn: psycopg.Connection, request: ScheduleCheckRequest
) -> ScheduleCheckResponse:
    result = check(load_sections(conn, request.sections), [_busy(b) for b in request.busy_times])
    return ScheduleCheckResponse(
        valid=result.valid,
        conflicts=[
            ConflictOut(
                section=c.section,
                other=c.other,
                other_is_busy=c.other_is_busy,
                days=day_names(c.days),
                start_minute=c.start,
                end_minute=c.end,
            )
            for c in result.conflicts
        ],
        warnings=[WarningOut(kind=w.kind, sections=list(w.sections)) for w in result.warnings],
        unchecked=list(result.unchecked),
        units_min=result.units_min,
        units_max=result.units_max,
    )


class UnknownCourse(LookupError):
    pass


def suggest_sections(conn: psycopg.Connection, request: SuggestRequest) -> SuggestResponse:
    if any(ref.term != request.term for ref in request.sections):
        raise ValueError("the plan's sections must all be in the requested term")
    course = load_course_sections(conn, request.subject, request.code, request.term)
    if not course:
        raise UnknownCourse(f"{request.subject} {request.code} isn't offered in {request.term}")
    options = suggest(
        course,
        load_sections(conn, request.sections),
        [_busy(b) for b in request.busy_times],
        k=request.k,
    )
    return SuggestResponse(
        options=[
            SuggestOption(
                sections=list(o.sections),
                unchecked=o.unchecked,
                early_meetings=o.early_meetings,
                late_meetings=o.late_meetings,
                new_days=o.new_days,
            )
            for o in options
        ]
    )
