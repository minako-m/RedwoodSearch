"""Plain-English course search: Claude turns a question into structured filters; the database search
runs them. Claude never sees or states course data here, it only fills in `ParsedQuery`.

Topic words are expanded into related keywords ("children" -> child, childhood, kids, ...)
because the catalog's keyword search treats word forms separately. Taste words ("fun", "easy") are
ignored: they can't be catalog filters, and ranking by them needs student reviews (README -> Future
work).
"""

import logging
import re
import typing
from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol

import anthropic
import psycopg
from pydantic import BaseModel, Field, ValidationError

from api.models import SearchFilters

MODEL = "claude-haiku-5-5"
log = logging.getLogger(__name__)

WaysCode = Literal[
    "WAY-A-II", "WAY-AQR", "WAY-CE", "WAY-EDP", "WAY-ER", "WAY-FR", "WAY-SI", "WAY-SMA",
    "Writing 1", "Writing 2", "Language", "THINK", "College",
]  # fmt: skip
WAYS_CODES: frozenset[str] = frozenset(typing.get_args(WaysCode))


class ParsedQuery(BaseModel):
    """What Claude fills in. Every field is required (null / [] / false when not mentioned)."""

    course_code: str | None = Field(
        description='A specific course the student named, e.g. "CS 106B". Null otherwise.'
    )
    keywords: list[str] = Field(
        description="Topic words plus close variants and related terms (see instructions). "
        "Empty when the question has no topic."
    )
    subjects: list[str] = Field(
        description="Department codes from the list, only when the student names a department."
    )
    quarters: list[Literal["Autumn", "Winter", "Spring", "Summer"]]
    units_min: int | None
    units_max: int | None
    gers: list[WaysCode] = Field(description="Requirements the course must satisfy (any of).")
    no_prerequisites: bool
    intro_only: bool = Field(description="Introductory / lower-division (course number under 100).")
    min_course_number: int | None = Field(
        description='Course number at least this: "100+ level" -> 100, "upper-division" -> 100.'
    )
    careers: list[Literal["UG", "GR", "MED", "LAW", "GSB"]]
    days_off: list[Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]]
    start_after: str | None = Field(description='24-hour "HH:MM": no meetings before this time.')
    end_before: str | None = Field(description='24-hour "HH:MM": no meetings after this time.')


INSTRUCTIONS = """\
You turn a Stanford student's plain-English course request into search filters for the 2026-27 \
ExploreCourses catalog. You only produce filters; the app runs the search. Never name or describe \
specific courses unless the student did.

Rules:
- course_code: set only when the student names a specific course ("CS 106B", "psych 1"). Normalize \
to "<DEPARTMENT CODE> <number>", e.g. "CS 106B", "PSYCH 1".
- keywords: for a topic, give the topic word and its close variants and related terms, 3-10 \
lowercase words or short phrases. The search matches exact word forms, so include singular/plural \
and adjective forms. "classes about children" -> ["children", "child", "childhood", "kids", \
"parenting", "adolescence", "infant", "youth"]. "climate stuff" -> ["climate", "climate change", \
"global warming", "carbon", "sustainability"]. Leave empty when there is no topic.
- A phrase that names a department or a requirement is a filter, not a topic: put it only in \
subjects or gers and do not repeat it, or words related to it, in keywords ("formal reasoning \
classes" -> gers ["WAY-FR"] and no keywords; "human biology classes" -> subjects ["HUMBIO"] and no \
keywords).
- Ignore taste and opinion words: fun, easy, interesting, cool, chill, good, best, popular, light \
workload, not too hard. Never turn them into keywords or filters.
- subjects: only when the student names a department or a field that is clearly one department \
("psych classes" -> PSYCH, "a CS class" -> CS, "econ" -> ECON). A topic alone ("about children") \
is not a department. Use only codes from the department list below.
- quarters: "fall"/"autumn" -> Autumn. Resolve "this quarter", "next quarter", "now" using the \
calendar given with the request. Empty when no quarter is mentioned.
- units: "4-unit class" -> min 4, max 4. "3-4 units" -> 3 and 4. "at least 3 units" -> min 3. \
"1 or 2 units" -> 1 and 2.
- gers (WAYS): A-II = Aesthetic and Interpretive Inquiry, AQR = Applied Quantitative Reasoning, \
CE = Creative Expression, EDP = Exploring Difference and Power, ER = Ethical Reasoning, \
FR = Formal Reasoning, SI = Social Inquiry, SMA = Scientific Method and Analysis. "a WAYS-SI" or \
"social inquiry" -> ["WAY-SI"]. Also "Writing 1"/"Writing 2" (PWR), "Language", "THINK", "College".
- no_prerequisites: "no prereqs", "no prerequisites", "no experience needed", "for beginners".
- intro_only: "intro", "introductory", "beginner", "first-year friendly", "lower-division".
- min_course_number: "100+ level", "100-level and up", "upper-division", "advanced undergrad" -> \
100. "200+ level" -> 200. Otherwise null. "graduate" alone is a career, not a number.
- careers: only if the student says "undergrad" (UG) or "grad"/"graduate" (GR), etc.
- days_off: "Fridays free" / "no Friday classes" -> ["Fri"]. "only Tuesdays and Thursdays" -> \
["Mon", "Wed", "Fri"].
- start_after / end_before: "nothing before 10" -> start_after "10:00". "done by 3pm" -> \
end_before "15:00". "no morning classes" -> start_after "12:00". "no evening classes" -> \
end_before "18:00".
- Anything that can't be expressed with these filters is simply left out.
- Follow-ups: earlier requests in the conversation are shown with the filters you chose for \
them. If the new request refines the previous search ("only those in the CS department", "what \
about spring?", "no Fridays", "fewer units", "drop the WAYS one"), start from the previous filters \
and change only what the student asked for, keeping everything else. If it asks for something new \
and unrelated, start from empty filters.

Department codes and names:
"""


@dataclass(frozen=True)
class QuarterDates:
    name: str  # "2026-2027 Winter"
    quarter: str  # "Winter"
    start: date
    end: date


@dataclass(frozen=True)
class Turn:
    """An earlier request in the conversation and the filters it produced."""

    question: str
    parsed: ParsedQuery


class QueryParser(Protocol):
    def parse(
        self, question: str, context: str, history: list[Turn] | None = None
    ) -> ParsedQuery: ...


class AIUnavailable(RuntimeError):
    """The AI couldn't produce filters (not configured, API down, or it declined)."""


class ClaudeQueryParser:
    def __init__(self, client: anthropic.Anthropic, departments: list[tuple[str, str]]) -> None:
        self.client = client
        # Sorted, so the cached instructions are byte-identical on every request.
        listing = "\n".join(f"{code}: {name}" for code, name in sorted(departments))
        self.system = INSTRUCTIONS + listing

    def parse(self, question: str, context: str, history: list[Turn] | None = None) -> ParsedQuery:
        return self.parse_with_usage(question, context, history)[0]

    def parse_with_usage(
        self, question: str, context: str, history: list[Turn] | None = None
    ) -> tuple[ParsedQuery, anthropic.types.Usage]:
        """Like `parse`, plus the token usage (the eval reports cost from it)."""
        # Earlier turns, as the conversation Claude had: each request, then the filters it chose.
        messages: list[anthropic.types.MessageParam] = []
        for turn in history or []:
            messages.append({"role": "user", "content": f"Student request: {turn.question}"})
            messages.append({"role": "assistant", "content": turn.parsed.model_dump_json()})
        # Today's date and the quarter calendar change, so they go after the cached part.
        messages.append({"role": "user", "content": f"{context}\n\nStudent request: {question}"})
        try:
            response = self.client.messages.parse(
                model=MODEL,
                max_tokens=2048,
                output_config={"effort": "low"},
                system=[
                    {"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}
                ],
                messages=messages,
                output_format=ParsedQuery,
            )
        except anthropic.APIError as e:
            log.warning("AI search request failed: %s", e)
            raise AIUnavailable("The AI search is unavailable right now. Try again shortly.") from e
        usage = response.usage
        log.info(
            "AI search: %s input (+%s cached) / %s output tokens",
            usage.input_tokens,
            usage.cache_read_input_tokens,
            usage.output_tokens,
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise AIUnavailable("The AI search couldn't interpret that request. Try rephrasing it.")
        return response.parsed_output, usage


def quarter_calendar(conn: psycopg.Connection) -> list[QuarterDates]:
    """Each quarter's typical first and last class day (the median over all dated meetings)."""
    rows = conn.execute(
        "SELECT t.name, t.quarter,"
        "  percentile_disc(0.5) WITHIN GROUP (ORDER BY m.start_date),"
        "  percentile_disc(0.5) WITHIN GROUP (ORDER BY m.end_date)"
        " FROM terms t JOIN sections s ON s.term_id = t.id JOIN meetings m ON m.section_id = s.id"
        " WHERE m.start_date IS NOT NULL GROUP BY t.id, t.name, t.quarter ORDER BY 3"
    ).fetchall()
    return [QuarterDates(name, quarter, start, end) for name, quarter, start, end in rows]


def calendar_context(calendar: list[QuarterDates], today: date) -> str:
    """The dates Claude needs to resolve "this quarter" / "next quarter"."""
    lines = [f"Today is {today:%A, %B %-d, %Y}."]
    current = next((q for q in calendar if q.start <= today <= q.end), None)
    upcoming = next((q for q in calendar if q.start > today), None)
    if current:
        lines.append(
            f"Current quarter: {current.quarter} ({current.start:%b %-d} - {current.end:%b %-d})."
        )
    elif upcoming:
        lines.append("No quarter is in session right now.")
    if upcoming:
        lines.append(f"Next quarter: {upcoming.quarter} (starts {upcoming.start:%b %-d}).")
    lines.append(
        "Quarters this year: "
        + ", ".join(f"{q.quarter} {q.start:%b %-d}-{q.end:%b %-d}" for q in calendar)
        + "."
    )
    return "\n".join(lines)


_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _minutes(text: str | None) -> int | None:
    match = _TIME.match((text or "").strip())
    return int(match.group(1)) * 60 + int(match.group(2)) if match else None


def _keyword_query(keywords: list[str]) -> str | None:
    """["child", "child development"] -> 'child OR "child development"' for the full-text search."""
    terms = []
    for keyword in keywords:
        cleaned = " ".join(re.sub(r'["\\]', " ", keyword).split()).lower()
        if cleaned and cleaned not in terms:
            terms.append(cleaned)
    return " OR ".join(f'"{t}"' if " " in t else t for t in terms[:12]) or None


_COURSE_CODE = re.compile(r"^[A-Za-z&]{1,10}\s?\d{1,3}[A-Za-z]{0,4}$")


def _clock(minutes: int | None) -> str | None:
    return None if minutes is None else f"{minutes // 60:02d}:{minutes % 60:02d}"


def parsed_from_filters(filters: SearchFilters) -> ParsedQuery:
    """The inverse of `to_filters`: lets the page send back the filters a past turn produced."""
    query = (filters.query or "").strip()
    is_code = bool(_COURSE_CODE.match(query))
    keywords = (
        []
        if is_code or not query
        else [t.strip('" ') for t in query.split(" OR ") if t.strip('" ')]
    )
    return ParsedQuery(
        course_code=query if is_code else None,
        keywords=keywords,
        subjects=list(filters.subjects),
        quarters=list(filters.quarters),
        units_min=filters.units_min,
        units_max=filters.units_max,
        gers=[g for g in filters.gers if g in WAYS_CODES],
        no_prerequisites=filters.no_prerequisites,
        intro_only=filters.max_course_number is not None and filters.max_course_number <= 99,
        min_course_number=filters.min_course_number,
        careers=list(filters.careers),
        days_off=list(filters.days_off),
        start_after=_clock(filters.start_after),
        end_before=_clock(filters.end_before),
    )


def to_filters(parsed: ParsedQuery, known_subjects: set[str]) -> SearchFilters:
    """Validate Claude's output into the same SearchFilters the Browse page uses.

    Anything that doesn't check out (an unknown department, a malformed time) is dropped, never
    passed through.
    """
    units_min, units_max = parsed.units_min, parsed.units_max
    if units_min is not None and units_max is not None and units_min > units_max:
        units_min, units_max = units_max, units_min

    def clamp(units: int | None) -> int | None:
        return None if units is None else max(0, min(20, units))

    filters = {
        "query": parsed.course_code.strip()
        if parsed.course_code
        else _keyword_query(parsed.keywords),
        "subjects": [s.upper() for s in parsed.subjects if s.upper() in known_subjects],
        "quarters": list(dict.fromkeys(parsed.quarters)),
        "units_min": clamp(units_min),
        "units_max": clamp(units_max),
        "gers": list(dict.fromkeys(parsed.gers)),
        "no_prerequisites": parsed.no_prerequisites,
        "max_course_number": 99 if parsed.intro_only else None,
        "min_course_number": parsed.min_course_number,
        "careers": list(dict.fromkeys(parsed.careers)),
        "days_off": list(dict.fromkeys(parsed.days_off)),
        "start_after": _minutes(parsed.start_after),
        "end_before": _minutes(parsed.end_before),
    }
    try:
        return SearchFilters(**filters)
    except ValidationError:
        # A combination the search rejects (e.g. an over-long query): keep what validates alone.
        safe = {}
        for key, value in filters.items():
            try:
                SearchFilters(**{key: value})
                safe[key] = value
            except ValidationError:
                pass
        return SearchFilters(**safe)
