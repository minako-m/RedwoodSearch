"""Structured course search.

The WHERE clause is assembled from fixed SQL fragments, one per filter in use; every value goes in
as a query parameter. Nothing from the request (or, later, from Claude) is ever pasted into SQL.
"""

import re

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from api.models import CourseRef, CourseSummary, SearchRequest, SearchResponse
from api.queries import DAY_NAMES

_QUARTERS_OFFERED = (
    "ARRAY(SELECT q FROM unnest(ARRAY['Autumn', 'Winter', 'Spring', 'Summer'])"
    " WITH ORDINALITY AS u(q, i)"
    " WHERE q IN (SELECT t.quarter FROM sections s JOIN terms t ON t.id = s.term_id"
    "             WHERE s.listing_id = b.id)"
    " ORDER BY i)"
)

# A course fits the time filters in a quarter if it has scheduled sections there and, for every kind
# of section it has (lecture, discussion, ...), at least one section of that kind avoids the days
# off and stays inside the time window. %(…)s placeholders are filled by parameters.
_FITS_TIMES = """
EXISTS (
  SELECT 1 FROM terms t
  WHERE (%(no_quarters)s OR t.quarter = ANY(%(quarters)s))
    AND EXISTS (SELECT 1 FROM sections s WHERE s.listing_id = l.id AND s.term_id = t.id
                AND s.timing = 'scheduled')
    AND NOT EXISTS (
      SELECT 1 FROM sections k
      WHERE k.listing_id = l.id AND k.term_id = t.id AND k.timing <> 'arranged'
        AND NOT EXISTS (
          SELECT 1 FROM sections s
          WHERE s.listing_id = l.id AND s.term_id = t.id AND s.component = k.component
            AND s.timing = 'scheduled'
            AND NOT EXISTS (
              SELECT 1 FROM meetings m
              WHERE m.section_id = s.id AND m.start_minute IS NOT NULL
                AND (m.days & %(days_off)s <> 0
                     OR m.start_minute < %(start_after)s OR m.end_minute > %(end_before)s)))))
"""

# Courses that count toward a major requirement: every course in the rule's options and in the
# options of rules nested inside it, matched by course_id (so other listings of a course count too).
_COUNTS_TOWARD = """
l.course_id IN (
  WITH RECURSIVE tree(rule_id) AS (
    SELECT %(requirement)s::int
    UNION
    SELECT r.id FROM requirement_rules r
    JOIN rule_options o ON o.id = r.parent_option_id JOIN tree ON tree.rule_id = o.rule_id
  )
  SELECT unnest(o.course_ids) FROM rule_options o JOIN tree ON tree.rule_id = o.rule_id)
"""

_CODE_LIKE = re.compile(r"^\s*([A-Za-z&]{1,10})\s*(\d{1,3}[A-Za-z]{0,4})?\s*$")


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_courses(conn: psycopg.Connection, request: SearchRequest) -> SearchResponse:
    f = request.filters
    where: list[sql.Composable] = []
    params: dict[str, object] = {}
    # With keywords, best matches first (exact course-code matches above everything); otherwise
    # every row ranks the same and catalog order decides.
    rank: sql.Composable = sql.SQL("0.0")

    if f.query and f.query.strip():
        query = f.query.strip()
        params["query"] = query
        params["title_like"] = f"%{_escape_like(query)}%"
        # "CS 106B", "cs106b", or "psych" also match by course code.
        code_match = _CODE_LIKE.match(query)
        code = (code_match.group(1) + (code_match.group(2) or "")).upper() if code_match else None
        params["code_exact"] = code
        params["code_like"] = _escape_like(code) + "%" if code else None
        matches_code = sql.SQL(
            "(%(code_like)s::text IS NOT NULL AND (l.subject || l.code) LIKE %(code_like)s)"
        )
        where.append(
            sql.SQL(
                "(l.search @@ websearch_to_tsquery('english', %(query)s)"
                " OR l.title ILIKE %(title_like)s OR {})"
            ).format(matches_code)
        )
        rank = sql.SQL(
            "(CASE WHEN (l.subject || l.code) = %(code_exact)s THEN 20 ELSE 0 END)"
            " + (CASE WHEN {} THEN 10 ELSE 0 END)"
            " + ts_rank(l.search, websearch_to_tsquery('english', %(query)s))"
        ).format(matches_code)
    if f.subjects:
        params["subjects"] = [s.upper() for s in f.subjects]
        where.append(sql.SQL("l.subject = ANY(%(subjects)s)"))
    if f.quarters:
        params["quarters"] = list(f.quarters)
        where.append(
            sql.SQL(
                "EXISTS (SELECT 1 FROM sections s JOIN terms t ON t.id = s.term_id"
                " WHERE s.listing_id = l.id AND t.quarter = ANY(%(quarters)s))"
            )
        )
    if f.units_min is not None:
        params["units_min"] = f.units_min
        where.append(sql.SQL("l.units_max >= %(units_min)s"))
    if f.units_max is not None:
        params["units_max"] = f.units_max
        where.append(sql.SQL("l.units_min <= %(units_max)s"))
    if f.gers:
        params["gers"] = list(f.gers)
        where.append(sql.SQL("l.gers && %(gers)s::text[]"))
    if f.no_prerequisites:
        where.append(sql.SQL("l.prereq_status IN ('none', 'recommended')"))
    if f.max_course_number is not None:
        params["max_number"] = f.max_course_number
        where.append(sql.SQL("substring(l.code from '^[0-9]+')::int <= %(max_number)s"))
    if f.min_course_number is not None:
        params["min_number"] = f.min_course_number
        where.append(sql.SQL("substring(l.code from '^[0-9]+')::int >= %(min_number)s"))
    if f.careers:
        params["careers"] = list(f.careers)
        where.append(sql.SQL("l.career = ANY(%(careers)s)"))
    if f.requirement is not None:
        params["requirement"] = f.requirement
        where.append(sql.SQL(_COUNTS_TOWARD))
    if f.has_time_filter:
        params.update(
            no_quarters=not f.quarters,
            quarters=list(f.quarters),
            days_off=sum(1 << DAY_NAMES.index(day) for day in set(f.days_off)),
            start_after=f.start_after if f.start_after is not None else 0,
            end_before=f.end_before if f.end_before is not None else 1440,
        )
        where.append(sql.SQL(_FITS_TIMES))

    condition = sql.SQL(" AND ").join(where) if where else sql.SQL("TRUE")
    cur = conn.cursor(row_factory=dict_row)
    # Cross-listed listings (CS 152 = COMM 122) share course_id: count and show each course once.
    count = cur.execute(
        sql.SQL("SELECT count(DISTINCT l.course_id) AS n FROM course_listings l WHERE {}").format(
            condition
        ),
        params,
    ).fetchone()

    params["limit"] = request.page_size
    params["offset"] = (request.page - 1) * request.page_size
    rows = cur.execute(
        sql.SQL(
            "WITH matched AS ("
            "  SELECT l.*, {rank} AS rank_value,"
            "    substring(l.code from '^[0-9]+')::int AS code_number,"
            "    substring(l.code from '^[0-9]*(.*)$') AS code_suffix"
            "  FROM course_listings l WHERE {condition}"
            "), best AS ("
            # Of a course's matching listings, show the best-ranked (then first in catalog order).
            "  SELECT *, row_number() OVER ("
            "    PARTITION BY course_id"
            "    ORDER BY rank_value DESC, subject, code_number NULLS FIRST, code_suffix"
            "  ) AS pick FROM matched"
            ")"
            " SELECT b.subject, b.code, b.title, b.units_min, b.units_max, b.gers, b.career,"
            "  {quarters} AS terms,"
            "  ARRAY(SELECT o.subject || ' ' || o.code FROM course_listings o"
            "        WHERE o.course_id = b.course_id AND o.id <> b.id"
            "        ORDER BY o.subject, o.code) AS also_listed_as"
            " FROM best b WHERE b.pick = 1"
            " ORDER BY b.rank_value DESC, b.subject, b.code_number NULLS FIRST, b.code_suffix"
            " LIMIT %(limit)s OFFSET %(offset)s"
        ).format(
            quarters=sql.SQL(_QUARTERS_OFFERED),
            condition=condition,
            rank=rank,
        ),
        params,
    ).fetchall()

    return SearchResponse(
        total=count["n"] if count else 0,
        page=request.page,
        page_size=request.page_size,
        courses=[CourseSummary(**row) for row in rows],
    )


def course_summaries(conn: psycopg.Connection, refs: list[CourseRef]) -> list[CourseSummary]:
    """The course-list rows for these courses, in the given order. Unknown courses are left out."""
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(
            sql.SQL(
                "SELECT b.subject, b.code, b.title, b.units_min, b.units_max, b.gers, b.career,"
                "  {quarters} AS terms,"
                "  ARRAY(SELECT o.subject || ' ' || o.code FROM course_listings o"
                "        WHERE o.course_id = b.course_id AND o.id <> b.id"
                "        ORDER BY o.subject, o.code) AS also_listed_as"
                " FROM unnest(%(subjects)s::text[], %(codes)s::text[]) WITH ORDINALITY"
                "   AS r(subject, code, i)"
                " JOIN course_listings b ON b.subject = r.subject AND b.code = r.code"
                " ORDER BY r.i"
            ).format(quarters=sql.SQL(_QUARTERS_OFFERED)),
            {"subjects": [r.subject for r in refs], "codes": [r.code for r in refs]},
        )
        .fetchall()
    )
    return [CourseSummary(**row) for row in rows]


def list_subjects(conn: psycopg.Connection) -> list[str]:
    return [
        row[0] for row in conn.execute("SELECT DISTINCT subject FROM course_listings ORDER BY 1")
    ]
