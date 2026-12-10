"""The AI assistant's chat: search the catalog and propose calendar changes, with tools.

Claude never decides whether a schedule is valid and never states course facts on its own:
- It can only act through the tools below (a fixed whitelist). Every tool reads the database.
- A calendar change is only a *proposal*; nothing changes until the student clicks Apply.
- Conflicts are checked only when the student asks for things to fit ("that fits my schedule", "no
  conflicts", "around my gym"); a student who's shopping may not mind overlaps. When checked, only
  conflicts the change *introduces* count (with the student's other classes, busy times, or each
  other), never overlaps the plan already had. A failed check goes back to Claude as a tool error
  so it can try again, up to MAX_PROPOSAL_ATTEMPTS. The conflict checker (core/) decides that.
- Times, units and instructors reach the student as cards built from database rows, not from
  Claude's text; course codes in Claude's reply that aren't in the catalog are removed, except
  ones the major-requirements tool showed it (from the database, maybe not offered this year).
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, Protocol

import anthropic
import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from api.models import (
    BusyTimeIn,
    NLSearchResponse,
    ProposedSection,
    Quarter,
    SearchFilters,
    SearchRequest,
    SectionRef,
)
from api.nl_search import AIUnavailable, QueryParser, calendar_context, quarter_calendar, to_filters
from api.queries import build_sections
from api.requirements import RequirementsError, find_major, requirement_name, requirements_text
from api.schedule import _busy, load_course_sections, load_sections, section_key
from api.search import list_subjects, search_courses
from core.schedule import check
from core.suggest import new_conflicts, suggest

CHAT_MODEL = "claude-haiku-5-5"
MAX_STEPS = 8  # model calls per message
MAX_PROPOSAL_ATTEMPTS = 3
log = logging.getLogger(__name__)


# --- request / response --------------------------------------------------------------------------


class ChatTurn(BaseModel):
    role: Literal["student", "assistant"]
    text: str = Field(max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    quarter: Quarter  # the quarter the calendar is showing
    plan: list[SectionRef] = Field(default=[], max_length=60)  # every planned section, all quarters
    busy_times: list[BusyTimeIn] = Field(default=[], max_length=20)
    history: list[ChatTurn] = Field(default=[], max_length=10)  # earlier messages, oldest first


class Proposal(BaseModel):
    term: str
    quarter: Quarter
    add: list[ProposedSection]
    remove: list[ProposedSection]
    units_min: int  # the quarter's unit total after the change, from the conflict checker
    units_max: int
    checked: bool  # True when the student asked for it to fit and it adds no new conflicts
    notes: list[str]  # e.g. "Time TBA: can't be checked yet"


class ChatResponse(BaseModel):
    reply: str
    search: NLSearchResponse | None = None  # the last search Claude ran, shown as course cards
    proposal: Proposal | None = None  # the last proposal that passed the checker


# --- Claude's side -------------------------------------------------------------------------------

INSTRUCTIONS = """\
You are the RedwoodSearch assistant. You help a Stanford student find 2026-27 courses and change \
their weekly calendar. You can only act through your tools, and every fact you mention about a \
course must come from a tool result in this conversation.

How to help:
- Finding courses: call search_courses with the student's request rewritten to stand alone, \
including anything from earlier messages it depends on ("only CS ones" after "ML classes in \
winter" -> "machine learning classes in winter in the CS department"). The app shows the results \
as course cards, so don't name courses from the results in your reply: say how many matched \
and offer to narrow.
- A follow-up that narrows or changes an earlier search ("which ones are in winter?", "only 4 \
units", "any without prereqs?") always needs a new search_courses call. Never answer it from your \
earlier replies: they named only a few of the matches, and only a new search shows cards.
- Fitting is opt-in. Only when the student asks for things to fit their schedule ("that fits", \
"no conflicts", "around my gym", "when I'm free", "doesn't clash") do you check for conflicts. \
Otherwise they may still be shopping and not mind overlaps: don't check, don't mention conflicts.
- Adding a course: if the student wants it to fit, call find_sections_that_fit, take the first \
option unless they asked for something else, and call propose_changes with check_conflicts true. \
Otherwise call get_course_sections, pick one section of each kind (the ones the student named, \
else the first listed of each kind), and call propose_changes with check_conflicts false.
- Switching a section ("a different discussion"): call get_course_sections, pick another section \
of that kind (the first listed that isn't on the calendar, unless the student said which), and \
propose removing the old one and adding it. Don't ask first; they can ask for another.
- Removing a course: use the class ids from the student's calendar below.
- The student's profile (major, track, honors, graduation quarter) and their major department's \
contacts are below the calendar. Use them when the student says "my major", "before I graduate", \
or asks who to contact about registration; give contact details \
exactly as written there and say where they came from. If the profile isn't filled in, suggest the \
Profile tab.
- Major requirements ("what do I need for my major?", "what counts as a Systems elective?"): \
call get_major_requirements. Never describe requirements from memory. It uses the student's \
profile major unless they name another; if their track matches a subplan it lists, ask again \
with that subplan code. You can't tell which requirements the student has already done.
- Classes for a requirement ("a class for my Writing in the Major", "Systems electives on \
Tuesdays"): call search_courses with requirement set to that rule's number (from [R123], pass \
123) and the rest of the request as usual.
- Do both in one propose_changes call when the student asks for both ("remove X and add Y").
- With check_conflicts true, only conflicts your change adds count; overlaps already on the \
calendar are the student's business. If it reports a problem, fix it (another option, or another \
quarter if the student agrees) and try again. If nothing fits, say so plainly.
- The student must click Apply to change the calendar. Never say a change was made; say what you \
proposed.

Style: 1-3 short sentences. Refer to courses by code (e.g. CS 121). The app shows course cards \
only for search results and proposals, with times and units on them, so don't repeat those. When \
the student asks a factual question ("when does CS 106B meet?"), answer it from your tool results. \
Don't mention conflicts, overlaps, or the conflict check unless the student asked for things to \
fit. Ignore taste words like "fun" or \
"easy". If a request isn't about Stanford courses or the student's schedule, say briefly that you \
can only help with courses and scheduling.
"""

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_courses",
        "description": "Search the 2026-27 catalog. Returns how many match and the top ones.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "request": {
                    "type": "string",
                    "description": "The search in plain English, standing alone.",
                },
                "requirement": {
                    "type": ["integer", "null"],
                    "description": "Only courses that count toward this major requirement: the "
                    "number of a rule from get_major_requirements ([R123] -> 123). Else null.",
                },
            },
            "required": ["request", "requirement"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_major_requirements",
        "description": "A major's requirements from the Stanford Bulletin: each rule with its id "
        "and courses. Lists the subplans (tracks) unless one is asked for.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "major": {
                    "type": ["string", "null"],
                    "description": 'null for the student\'s profile major, else e.g. "Psychology" '
                    'or "Computer Science BS".',
                },
                "subplan": {
                    "type": ["string", "null"],
                    "description": 'A subplan code from an earlier result (e.g. "CSBS6"), '
                    '"honors", or null.',
                },
            },
            "required": ["major", "subplan"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_course_sections",
        "description": "A course's title and its sections in a quarter, with class ids and times.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "course": {"type": "string", "description": 'Course code, e.g. "CS 121".'},
                "quarter": {"type": "string", "enum": ["Autumn", "Winter", "Spring", "Summer"]},
            },
            "required": ["course", "quarter"],
            "additionalProperties": False,
        },
    },
    {
        "name": "find_sections_that_fit",
        "description": "Ways to take a course in a quarter (one section of each kind) that don't "
        "clash with the student's other classes or busy times, best first.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "course": {"type": "string", "description": 'Course code, e.g. "CS 121".'},
                "quarter": {"type": "string", "enum": ["Autumn", "Winter", "Spring", "Summer"]},
            },
            "required": ["course", "quarter"],
            "additionalProperties": False,
        },
    },
    {
        "name": "propose_changes",
        "description": "Propose adding and/or removing sections in one quarter. With "
        "check_conflicts, the conflict checker rejects it if it adds a clash. The student then "
        "sees the proposal and decides whether to apply it.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "quarter": {"type": "string", "enum": ["Autumn", "Winter", "Spring", "Summer"]},
                "add_class_ids": {"type": "array", "items": {"type": "integer"}},
                "remove_class_ids": {"type": "array", "items": {"type": "integer"}},
                "check_conflicts": {
                    "type": "boolean",
                    "description": "true only if the student asked for this to fit their schedule.",
                },
            },
            "required": ["quarter", "add_class_ids", "remove_class_ids", "check_conflicts"],
            "additionalProperties": False,
        },
    },
]


class ChatModel(Protocol):
    """One call to Claude. The real one wraps the SDK; tests use a scripted fake."""

    def step(self, system: list[dict[str, Any]], messages: list[dict[str, Any]]) -> Any: ...


class ClaudeChatModel:
    def __init__(self, client: anthropic.Anthropic) -> None:
        self.client = client

    def step(self, system: list[dict[str, Any]], messages: list[dict[str, Any]]) -> Any:
        try:
            response = self.client.messages.create(
                model=CHAT_MODEL,
                max_tokens=4096,
                system=system,  # type: ignore[arg-type]
                tools=TOOLS,  # type: ignore[arg-type]
                messages=messages,  # type: ignore[arg-type]
            )
        except anthropic.APIError as e:
            log.warning("AI chat request failed: %s", e)
            raise AIUnavailable(
                "The AI assistant is unavailable right now. Try again shortly."
            ) from e
        usage = response.usage
        log.info(
            "AI chat step: %s input (+%s cached) / %s output tokens",
            usage.input_tokens,
            usage.cache_read_input_tokens,
            usage.output_tokens,
        )
        return response


# --- the conversation, one message at a time -----------------------------------------------------

_CODE = re.compile(r"^\s*([A-Za-z&]{1,10})\s*(\d{1,3}[A-Za-z]{0,4})\s*$")


@dataclass
class Session:
    """What one chat message can see and change."""

    conn: psycopg.Connection
    request: ChatRequest
    parser: QueryParser
    today: date
    terms: dict[str, str]  # quarter -> term name
    major: str | None = None  # the student's profile major (a majors.slug), from the database
    search: NLSearchResponse | None = None
    proposal: Proposal | None = None
    failed_proposals: int = 0
    tool_log: list[str] = field(default_factory=list)
    requirement_courses: set[str] = field(default_factory=set)  # shown by get_major_requirements

    def plan_in(self, quarter: str) -> list[SectionRef]:
        term = self.terms.get(quarter)
        return [ref for ref in self.request.plan if ref.term == term]

    def busy(self) -> list[Any]:
        return [_busy(b) for b in self.request.busy_times]


def _parse_code(text: str) -> tuple[str, str] | None:
    match = _CODE.match(text)
    return (match.group(1).upper(), match.group(2).upper()) if match else None


_BY_REFS = """
SELECT s.*, t.name AS term, t.quarter, l.subject, l.code, l.title
FROM sections s JOIN terms t ON t.id = s.term_id JOIN course_listings l ON l.id = s.listing_id
WHERE (t.name, s.class_id) IN (SELECT * FROM unnest(%s::text[], %s::int[]))
ORDER BY l.subject, l.code, s.component, s.section_number
"""
_BY_COURSE = """
SELECT s.*, t.name AS term, t.quarter, l.subject, l.code, l.title
FROM sections s JOIN terms t ON t.id = s.term_id JOIN course_listings l ON l.id = s.listing_id
WHERE l.subject = %s AND l.code = %s
ORDER BY l.subject, l.code, s.component, s.section_number
"""


def _rows_by_refs(conn: psycopg.Connection, refs: list[SectionRef]) -> list[dict[str, Any]]:
    cur = conn.cursor(row_factory=dict_row)
    params = ([r.term for r in refs], [r.class_id for r in refs])
    return cur.execute(_BY_REFS, params).fetchall()


def _rows_by_course(conn: psycopg.Connection, subject: str, code: str) -> list[dict[str, Any]]:
    return conn.cursor(row_factory=dict_row).execute(_BY_COURSE, (subject, code)).fetchall()


def proposed_sections(conn: psycopg.Connection, refs: list[SectionRef]) -> list[ProposedSection]:
    """Full, database-backed details for sections, for proposal cards."""
    if not refs:
        return []
    rows = _rows_by_refs(conn, refs)
    built = build_sections(conn.cursor(row_factory=dict_row), rows)
    return [
        ProposedSection(
            key=section_key(r["term"], r["class_id"]),
            subject=r["subject"],
            code=r["code"],
            title=r["title"],
            term=r["term"],
            quarter=r["quarter"],
            section=built[r["id"]],
        )
        for r in rows
    ]


def _describe(item: ProposedSection) -> str:
    s = item.section
    times = [
        f"{' '.join(m.days)} {_clock(m.start_minute)}-{_clock(m.end_minute)}"
        for m in s.meetings
        if m.start_minute is not None and m.end_minute is not None
    ]
    when = ", ".join(times) or ("by arrangement" if s.timing == "arranged" else "time TBA")
    units = f"{s.units_min}" if s.units_min == s.units_max else f"{s.units_min}-{s.units_max}"
    return (
        f"class {s.class_id}: {item.subject} {item.code} {s.component} {s.section_number}, "
        f"{when}, {units} units"
    )


def _clock(minute: int | None) -> str:
    if minute is None:
        return "?"
    hour, mins = divmod(minute, 60)
    suffix = "AM" if hour < 12 else "PM"
    return f"{(hour % 12) or 12}:{mins:02d} {suffix}"


def plan_summary(session: Session) -> str:
    """The student's calendar and busy times, as Claude sees them (from the database)."""
    lines = [f"The student's calendar is showing {session.request.quarter}."]
    items = proposed_sections(session.conn, session.request.plan)
    for quarter in ("Autumn", "Winter", "Spring", "Summer"):
        mine = [i for i in items if i.quarter == quarter]
        if mine:
            lines.append(f"{quarter} calendar:")
            lines += [f"- {_describe(i)}" for i in mine]
    if not items:
        lines.append("The calendar is empty.")
    for busy in session.request.busy_times:
        lines.append(
            f"Busy (every week): {busy.label}, {' '.join(busy.days)} "
            f"{_clock(busy.start_minute)}-{_clock(busy.end_minute)}"
        )
    return "\n".join(lines)


# --- the tools -----------------------------------------------------------------------------------


def tool_search_courses(session: Session, args: dict[str, Any]) -> str:
    request = str(args.get("request", "")).strip()[:500]
    if not request:
        raise ToolError("Give a search request.")
    requirement = args.get("requirement")
    counts_toward = None
    if requirement is not None:
        counts_toward = requirement_name(session.conn, int(requirement))
        if counts_toward is None:
            raise ToolError(
                f"No requirement {requirement}; use a number from get_major_requirements."
            )
    context = calendar_context(quarter_calendar(session.conn), session.today)
    filters = to_filters(session.parser.parse(request, context), set(list_subjects(session.conn)))
    if requirement is not None:
        filters = filters.model_copy(update={"requirement": int(requirement)})
    results = search_courses(session.conn, SearchRequest(filters=filters, page=1, page_size=10))
    session.search = NLSearchResponse(question=request, filters=filters, results=results)
    applied = _describe_filters(filters)
    if counts_toward:
        applied += f"; counts toward {counts_toward}"
    if results.total == 0:
        return f"Searched with: {applied}. No courses match."
    top = "\n".join(
        f"- {c.subject} {c.code}: {c.title} ({', '.join(c.terms) or 'no sections'})"
        for c in results.courses
    )
    return (
        f"Searched with: {applied}. {results.total} courses match "
        f"(the app is showing them to the student). Top:\n{top}"
    )


def _describe_filters(filters: SearchFilters) -> str:
    """The filters a search ran with, in words, so Claude can tell the student what it applied."""
    parts = []
    if filters.query:
        parts.append(f"keywords {filters.query}")
    for label, values in (
        ("departments", filters.subjects),
        ("quarters", filters.quarters),
        ("requirements", filters.gers),
        ("levels", filters.careers),
        ("days off", filters.days_off),
    ):
        if values:
            parts.append(f"{label} {', '.join(values)}")
    if filters.units_min is not None or filters.units_max is not None:
        parts.append(f"units {filters.units_min or 0}-{filters.units_max or 'any'}")
    if filters.no_prerequisites:
        parts.append("no hard prerequisites")
    if filters.max_course_number is not None:
        parts.append(f"course number under {filters.max_course_number + 1} (intro)")
    if filters.min_course_number is not None:
        parts.append(f"course number {filters.min_course_number} or higher")
    if filters.start_after is not None:
        parts.append(f"starts after {_clock(filters.start_after)}")
    if filters.end_before is not None:
        parts.append(f"ends by {_clock(filters.end_before)}")
    return "; ".join(parts) or "no filters (the whole catalog)"


def _course_in(session: Session, args: dict[str, Any]) -> tuple[str, str, str, str]:
    code = _parse_code(str(args.get("course", "")))
    quarter = str(args.get("quarter", ""))
    if code is None:
        raise ToolError('Give a course code like "CS 121".')
    term = session.terms.get(quarter)
    if term is None:
        raise ToolError(f"Unknown quarter {quarter!r}.")
    return code[0], code[1], quarter, term


def tool_get_course_sections(session: Session, args: dict[str, Any]) -> str:
    subject, code, quarter, term = _course_in(session, args)
    rows = _rows_by_course(session.conn, subject, code)
    if not rows:
        raise ToolError(f"{subject} {code} isn't in the 2026-27 catalog.")
    offered = sorted(
        {r["quarter"] for r in rows}, key=["Autumn", "Winter", "Spring", "Summer"].index
    )
    here = [r for r in rows if r["term"] == term]
    title = rows[0]["title"]
    if not here:
        return (
            f"{subject} {code}: {title}. Not offered in {quarter}; offered in {', '.join(offered)}."
        )
    built = build_sections(session.conn.cursor(row_factory=dict_row), here)
    lines: list[str] = []
    per_kind: dict[str, int] = {}
    for r in here:
        per_kind[r["component"]] = per_kind.get(r["component"], 0) + 1
        if per_kind[r["component"]] <= 12:
            item = ProposedSection(
                key=section_key(term, r["class_id"]), subject=subject, code=code, title=title,
                term=term, quarter=r["quarter"], section=built[r["id"]],
            )  # fmt: skip
            lines.append(f"- {_describe(item)}")
    more = [f"{n - 12} more {kind} sections" for kind, n in per_kind.items() if n > 12]
    return (
        f"{subject} {code}: {title}. Offered in {', '.join(offered)}. {quarter} sections:\n"
        + "\n".join(lines)
        + (f"\n({'; '.join(more)})" if more else "")
    )


def tool_find_sections_that_fit(session: Session, args: dict[str, Any]) -> str:
    subject, code, quarter, term = _course_in(session, args)
    course = load_course_sections(session.conn, subject, code, term)
    if not course:
        raise ToolError(f"{subject} {code} isn't offered in {quarter}.")
    plan = load_sections(session.conn, session.plan_in(quarter))
    options = suggest(course, plan, session.busy(), k=3)
    if not options:
        return (
            f"Nothing fits: every way to take {subject} {code} in {quarter} clashes with the "
            "student's other classes or busy times."
        )
    details = {
        i.key: i
        for i in proposed_sections(
            session.conn,
            [
                SectionRef(term=term, class_id=int(k.rsplit(":", 1)[1]))
                for o in options
                for k in o.sections
            ],
        )
    }
    lines = []
    for n, option in enumerate(options, 1):
        parts = "; ".join(_describe(details[k]) for k in option.sections if k in details)
        note = " (part of it is time TBA, so it can't be checked)" if option.unchecked else ""
        lines.append(f"Option {n}: {parts}{note}")
    return "\n".join(lines)


def tool_propose_changes(session: Session, args: dict[str, Any]) -> str:
    if session.failed_proposals >= MAX_PROPOSAL_ATTEMPTS:
        raise ToolError("Too many attempts. Stop and tell the student it didn't fit.")
    quarter = str(args.get("quarter", ""))
    term = session.terms.get(quarter)
    if term is None:
        raise ToolError(f"Unknown quarter {quarter!r}.")
    add_ids = list(dict.fromkeys(int(i) for i in args.get("add_class_ids", [])))
    remove_ids = list(dict.fromkeys(int(i) for i in args.get("remove_class_ids", [])))
    if not add_ids and not remove_ids:
        raise ToolError("Nothing to change.")

    current = {ref.class_id for ref in session.plan_in(quarter)}
    not_planned = [i for i in remove_ids if i not in current]
    if not_planned:
        raise ToolError(f"Not on the {quarter} calendar: classes {not_planned}.")
    adds = proposed_sections(session.conn, [SectionRef(term=term, class_id=i) for i in add_ids])
    missing = sorted(set(add_ids) - {a.section.class_id for a in adds})
    if missing:
        raise ToolError(f"No {quarter} sections with class ids {missing}.")

    after = [ref for ref in session.plan_in(quarter) if ref.class_id not in remove_ids] + [
        SectionRef(term=term, class_id=i) for i in add_ids if i not in current
    ]
    # The checker always runs (it also gives the unit total), but conflicts only matter when the
    # student asked for things to fit, and then only the ones this change introduces.
    result = check(load_sections(session.conn, after), session.busy())
    check_conflicts = bool(args.get("check_conflicts", False))
    added = {section_key(term, i) for i in add_ids if i not in current}
    introduced = new_conflicts(result.conflicts, added) if check_conflicts else []
    if introduced:
        session.failed_proposals += 1
        labels = {i.key: _describe(i) for i in proposed_sections(session.conn, after)}
        busy = {b.id: f"busy time {b.label}" for b in session.request.busy_times}
        problems = [
            f"{labels.get(c.section, c.section)} overlaps "
            f"{busy.get(c.other) or labels.get(c.other, c.other)}"
            for c in introduced
        ]
        raise ToolError("Conflict checker: " + "; ".join(problems))

    remove = proposed_sections(
        session.conn, [SectionRef(term=term, class_id=i) for i in remove_ids]
    )
    notes = []
    if check_conflicts and any(key in added for key in result.unchecked):
        notes.append(
            "Part of this has no published time yet, so it couldn't be checked for conflicts."
        )
    if result.warnings:
        notes.append("Heads up: this includes the same course more than once.")
    session.proposal = Proposal(
        term=term,
        quarter=quarter,
        add=[a for a in adds if a.section.class_id not in current],
        remove=remove,
        units_min=result.units_min,
        units_max=result.units_max,
        checked=check_conflicts,
        notes=notes,
    )
    if check_conflicts:
        return "Proposal ready: it adds no conflicts, and the student sees an Apply button."
    return "Proposal ready; the student sees an Apply button."


def tool_get_major_requirements(session: Session, args: dict[str, Any]) -> str:
    named = str(args.get("major") or "").strip()[:100]
    try:
        slug = find_major(session.conn, named) if named else session.major
        if slug is None:
            raise ToolError(
                "The student hasn't picked a major in the Profile tab; ask which major, or "
                "suggest the Profile tab."
            )
        text, courses = requirements_text(session.conn, slug, args.get("subplan"))
    except RequirementsError as e:
        raise ToolError(str(e)) from e
    session.requirement_courses |= courses
    return text


class ToolError(Exception):
    """Goes back to Claude as an error tool result, so it can fix the call."""


TOOL_HANDLERS: dict[str, Callable[[Session, dict[str, Any]], str]] = {
    "search_courses": tool_search_courses,
    "get_major_requirements": tool_get_major_requirements,
    "get_course_sections": tool_get_course_sections,
    "find_sections_that_fit": tool_find_sections_that_fit,
    "propose_changes": tool_propose_changes,
}


# --- grounding -----------------------------------------------------------------------------------

# Up to 4 digits: real numbers have at most 3, so a 4-digit "CS 9999" is caught as made up.
_MENTION = re.compile(r"\b([A-Z][A-Z&]{1,9}) ?(\d{1,4}[A-Z]{0,4})\b")


def strip_unknown_courses(
    conn: psycopg.Connection, text: str, student_said: str = "", allowed: set[str] | None = None
) -> str:
    """Remove course codes the catalog doesn't have, so made-up courses never reach the student.

    Codes the student typed themselves ("add CS 999") are left alone: echoing them back isn't the AI
    inventing a course, and "CS 999 isn't in the catalog" reads better than "(unknown course)".
    So are `allowed` codes ("CS 257"): ones a tool showed from the database's major requirements.
    """
    subjects = set(list_subjects(conn))
    typed = {(s.upper(), c.upper()) for s, c in _MENTION.findall(student_said.upper())}
    typed |= {(s, c) for s, _, c in (name.partition(" ") for name in allowed or set())}
    found = _MENTION.findall(text)
    mentioned = {(s, c) for s, c in found if s in subjects and (s, c) not in typed}
    if not mentioned:
        return text
    known = {
        (s, c)
        for s, c in conn.execute(
            "SELECT subject, code FROM course_listings"
            " WHERE (subject, code) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
            ([s for s, _ in mentioned], [c for _, c in mentioned]),
        )
    }

    def replace(match: re.Match[str]) -> str:
        pair = (match.group(1), match.group(2))
        return match.group(0) if pair not in mentioned or pair in known else "(unknown course)"

    return _MENTION.sub(replace, text)


# --- the loop ------------------------------------------------------------------------------------


def run_chat(
    conn: psycopg.Connection,
    request: ChatRequest,
    model: ChatModel,
    parser: QueryParser,
    today: date,
    profile: str = "",  # the student's profile summary (api.profile.profile_summary)
    major: str | None = None,  # the student's profile major (a majors.slug)
) -> ChatResponse:
    terms = {q: name for name, q in conn.execute("SELECT name, quarter FROM terms")}
    session = Session(
        conn=conn, request=request, parser=parser, today=today, terms=terms, major=major
    )
    system = [{"type": "text", "text": INSTRUCTIONS, "cache_control": {"type": "ephemeral"}}]

    messages: list[dict[str, Any]] = []
    for turn in request.history:
        role = "user" if turn.role == "student" else "assistant"
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += "\n\n" + turn.text
        elif messages or role == "user":
            messages.append({"role": role, "content": turn.text})
    context = calendar_context(quarter_calendar(conn), today) + "\n\n" + plan_summary(session)
    if profile:
        context += "\n\n" + profile
    latest = f"{context}\n\nStudent: {request.message.strip()}"
    if messages and messages[-1]["role"] == "user":
        messages[-1]["content"] += "\n\n" + latest
    else:
        messages.append({"role": "user", "content": latest})

    reply = ""
    for _ in range(MAX_STEPS):
        response = model.step(system, messages)
        texts = [b.text for b in response.content if b.type == "text"]
        if response.stop_reason != "tool_use":
            reply = "\n".join(t.strip() for t in texts if t.strip())
            if response.stop_reason == "refusal":
                reply = (
                    "Sorry, I can't help with that. I can help you find courses and plan your week."
                )
            break
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            handler = TOOL_HANDLERS.get(block.name)
            try:
                if handler is None:
                    raise ToolError(f"Unknown tool {block.name}.")
                output, is_error = handler(session, dict(block.input)), False
            except ToolError as e:
                output, is_error = f"Error: {e}", True
            session.tool_log.append(
                f"{block.name}({block.input}) -> {'ERROR ' if is_error else ''}{output[:120]}"
            )
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": output,
                    "is_error": is_error,
                }
            )
        messages.append({"role": "user", "content": results})
    else:
        reply = "Sorry, that took too many steps. Try asking for one thing at a time."

    if not reply:
        reply = (
            "Here's what I found."
            if session.search or session.proposal
            else "Sorry, I'm not sure how to help with that."
        )
    log.info("AI chat tools: %s", session.tool_log)
    return ChatResponse(
        reply=strip_unknown_courses(conn, reply, request.message, session.requirement_courses),
        search=session.search,
        proposal=session.proposal,
    )
