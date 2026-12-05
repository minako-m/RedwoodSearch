"""Suggest conflict-free ways to take a course. Pure Python: no database, network, or LLM.

A course is taken as one section of each kind it offers (one lecture + one discussion, ...). Every
combination is tried against the student's plan and busy times with the conflict checker, and the
combinations that fit are ranked. Only conflicts *involving the picked sections* count: overlaps the
plan already had (two other classes clashing with each other) don't rule anything out.

Ranking (lower penalty first): meetings before 9 AM or after 6 PM, extra days on campus beyond what
the plan already uses, and parts whose time isn't published yet (they can't be checked, so they go
last). Ties break by section id so results are stable.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import islice, product

from core.schedule import BusyTime, Conflict, Section, check

MAX_COMBINATIONS = 5000
EARLY = 9 * 60  # meetings starting before 9 AM
LATE = 18 * 60  # meetings ending after 6 PM


@dataclass(frozen=True)
class Option:
    sections: tuple[str, ...]  # section ids, one per kind of section
    penalty: int  # lower is better
    unchecked: bool  # some part has no published time, so it couldn't be checked
    early_meetings: int
    late_meetings: int
    new_days: int  # days on campus this option adds to the plan


def _days(sections: list[Section]) -> int:
    mask = 0
    for section in sections:
        for meeting in section.meetings:
            mask |= meeting.days
    return mask


def new_conflicts(conflicts: tuple[Conflict, ...], added: set[str]) -> list[Conflict]:
    """The conflicts that involve one of the `added` section ids (busy times aren't sections)."""
    return [
        c for c in conflicts if c.section in added or (not c.other_is_busy and c.other in added)
    ]


def suggest(
    course: list[Section],
    plan: list[Section],
    busy: list[BusyTime] | None = None,
    k: int = 5,
) -> list[Option]:
    """The best `k` ways to take `course` that fit around `plan` and `busy`.

    `course` is every section of the course in one term. Sections of the same course already in the
    plan are ignored, so the result can be used to swap them.
    """
    if not course:
        return []
    course_ids = {s.course_id for s in course}
    fixed = [s for s in plan if s.course_id not in course_ids]

    # One choice per kind of section. By-arrangement sections never affect times, so they're left
    # out; a kind with no published times at all can only be offered unchecked.
    by_kind: dict[str, list[Section]] = defaultdict(list)
    for section in sorted(course, key=lambda s: s.id):
        if section.timing != "arranged":
            by_kind[section.component].append(section)
    if not by_kind:
        return []
    choices = [
        [s for s in group if s.timing == "scheduled"] or group
        for _, group in sorted(by_kind.items())
    ]

    plan_days = _days(fixed)
    options = []
    for combo in islice(product(*choices), MAX_COMBINATIONS):
        picked = list(combo)
        if new_conflicts(check(fixed + picked, busy).conflicts, {s.id for s in picked}):
            continue
        meetings = [m for s in picked for m in s.meetings]
        early = sum(bin(m.days).count("1") for m in meetings if m.start < EARLY)
        late = sum(bin(m.days).count("1") for m in meetings if m.end > LATE)
        new_days = bin(_days(picked) & ~plan_days).count("1")
        unchecked = any(s.timing == "tba" for s in picked)
        options.append(
            Option(
                sections=tuple(s.id for s in picked),
                penalty=3 * early + 2 * late + 4 * new_days + (100 if unchecked else 0),
                unchecked=unchecked,
                early_meetings=early,
                late_meetings=late,
                new_days=new_days,
            )
        )
    options.sort(key=lambda o: (o.penalty, o.sections))
    return options[:k]
