"""The schedule conflict checker. Pure Python: no database, network, or LLM.

This module is the only place that decides whether a schedule is valid and how many units it is.

Rules:
- Two meetings conflict when they share a day, their times overlap (back-to-back is fine), and their
  date ranges overlap. A meeting without dates runs the whole quarter.
- A meeting conflicts with a busy time (weekly, e.g. "Gym, Mon Wed 5-6 PM") when they share a day
  and their times overlap; busy times repeat all quarter, so dates don't matter.
- By-arrangement and time-TBA sections never conflict. TBA sections are reported as unchecked.
- The same course twice (two cross-listed names, or two sections of the same kind) is a warning,
  not a conflict.
- Units are counted once per course (discussion sections repeat the lecture's units), as a range
  because many courses let students choose their units.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import combinations
from typing import Literal

Timing = Literal["scheduled", "arranged", "tba"]


@dataclass(frozen=True)
class Meeting:
    days: int  # bitmask: Monday = 1, Tuesday = 2, ... Sunday = 64
    start: int  # minutes since midnight
    end: int
    start_date: date | None = None
    end_date: date | None = None


@dataclass(frozen=True)
class Section:
    id: str  # unique per section, e.g. "2026-2027 Autumn:1234"
    term: str  # all sections in one check must share a term
    course_id: int  # shared by cross-listed listings
    course: str  # the listing's name, e.g. "CS 106B"
    component: str  # LEC, DIS, ...
    units_min: int
    units_max: int
    timing: Timing
    meetings: tuple[Meeting, ...] = ()  # only timed meetings


@dataclass(frozen=True)
class BusyTime:
    id: str
    label: str  # e.g. "Gym"
    days: int
    start: int
    end: int


@dataclass(frozen=True)
class Conflict:
    section: str  # section id
    other: str  # section id or busy time id
    other_is_busy: bool
    days: int  # the days they clash on
    start: int  # the overlapping window
    end: int


@dataclass(frozen=True)
class Warning:
    kind: Literal["same_course", "same_component"]
    sections: tuple[str, ...]


@dataclass(frozen=True)
class CheckResult:
    valid: bool
    conflicts: tuple[Conflict, ...] = ()
    warnings: tuple[Warning, ...] = ()
    unchecked: tuple[str, ...] = ()  # sections with no published time yet
    units_min: int = 0
    units_max: int = 0


def dates_overlap(a: Meeting, b: Meeting) -> bool:
    if a.start_date is None or a.end_date is None or b.start_date is None or b.end_date is None:
        return True  # undated meetings run the whole quarter
    return a.start_date <= b.end_date and b.start_date <= a.end_date


Window = tuple[int, int, int]  # (shared days bitmask, start minute, end minute)


def _clash(a: tuple[int, int, int], b: tuple[int, int, int]) -> Window | None:
    """Shared days and overlapping time of two (days, start, end) slots, or None.

    Back-to-back slots (one ends when the other starts) don't clash.
    """
    days = a[0] & b[0]
    start, end = max(a[1], b[1]), min(a[2], b[2])
    return (days, start, end) if days and start < end else None


def meeting_clash(a: Meeting, b: Meeting) -> Window | None:
    if not dates_overlap(a, b):
        return None
    return _clash((a.days, a.start, a.end), (b.days, b.start, b.end))


def _checkable(section: Section) -> bool:
    return section.timing == "scheduled"


def check(sections: list[Section], busy: list[BusyTime] | None = None) -> CheckResult:
    unique = sorted({s.id: s for s in sections}.values(), key=lambda s: s.id)
    if len({s.term for s in unique}) > 1:
        raise ValueError("sections from different terms can't be checked together")
    busy = sorted(busy or [], key=lambda b: b.id)

    conflicts: set[Conflict] = set()
    timed = [s for s in unique if _checkable(s)]
    for a, b in combinations(timed, 2):
        for ma in a.meetings:
            for mb in b.meetings:
                if window := meeting_clash(ma, mb):
                    conflicts.add(Conflict(a.id, b.id, False, *window))
    for section in timed:
        for meeting in section.meetings:
            for block in busy:
                slot = (meeting.days, meeting.start, meeting.end)
                if window := _clash(slot, (block.days, block.start, block.end)):
                    conflicts.add(Conflict(section.id, block.id, True, *window))

    by_course: dict[int, list[Section]] = defaultdict(list)
    for section in unique:
        by_course[section.course_id].append(section)

    warnings = []
    for group in by_course.values():
        names = {s.course for s in group}
        if len(names) > 1:
            warnings.append(Warning("same_course", tuple(s.id for s in group)))
            continue
        by_component: dict[str, list[str]] = defaultdict(list)
        for section in group:
            if section.timing != "arranged":
                by_component[section.component].append(section.id)
        warnings += [
            Warning("same_component", tuple(ids)) for ids in by_component.values() if len(ids) > 1
        ]

    ordered = tuple(sorted(conflicts, key=lambda c: (c.section, c.other, c.days, c.start)))
    return CheckResult(
        valid=not ordered,
        conflicts=ordered,
        warnings=tuple(sorted(warnings, key=lambda w: w.sections)),
        unchecked=tuple(s.id for s in unique if s.timing == "tba"),
        units_min=sum(max(s.units_min for s in group) for group in by_course.values()),
        units_max=sum(max(s.units_max for s in group) for group in by_course.values()),
    )
