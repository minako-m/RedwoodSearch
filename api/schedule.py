"""Bridges the API and core/: loads sections from the database, runs the conflict checker."""

from collections import defaultdict
from collections.abc import Iterable

import psycopg
from psycopg.rows import dict_row

from api.models import (
    BusyTimeIn,
    ConflictOut,
    ScheduleCheckRequest,
    ScheduleCheckResponse,
    SectionRef,
    WarningOut,
)
from api.queries import DAY_NAMES, day_names
from core.schedule import BusyTime, Meeting, Section, check


class UnknownSections(LookupError):
    def __init__(self, missing: list[str]) -> None:
        super().__init__(f"unknown sections: {', '.join(missing)}")
        self.missing = missing


def section_key(term: str, class_id: int) -> str:
    """Matches the page's plan keys: "2026-2027 Autumn:1234"."""
    return f"{term}:{class_id}"


def load_sections(conn: psycopg.Connection, refs: list[SectionRef]) -> list[Section]:
    """The referenced sections with their timed meetings, straight from the catalog."""
    if not refs:
        return []
    cur = conn.cursor(row_factory=dict_row)
    rows = cur.execute(
        "SELECT s.id, t.name AS term, s.class_id, l.course_id,"
        "  l.subject || ' ' || l.code AS course, s.component, s.units_min, s.units_max, s.timing"
        " FROM sections s JOIN terms t ON t.id = s.term_id"
        " JOIN course_listings l ON l.id = s.listing_id"
        " WHERE (t.name, s.class_id) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
        ([r.term for r in refs], [r.class_id for r in refs]),
    ).fetchall()

    found = {section_key(r["term"], r["class_id"]) for r in rows}
    missing = [
        k for k in dict.fromkeys(section_key(r.term, r.class_id) for r in refs) if k not in found
    ]
    if missing:
        raise UnknownSections(missing)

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
