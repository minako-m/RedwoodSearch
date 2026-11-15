"""Structured course search.

The WHERE clause is assembled from fixed SQL fragments, one per filter in use; every value goes in
as a query parameter. Nothing from the request (or, later, from Claude) is ever pasted into SQL.
"""

import re

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from api.models import CourseSummary, SearchRequest, SearchResponse
from api.queries import DAY_NAMES

_QUARTERS_OFFERED = (
    "ARRAY(SELECT q FROM unnest(ARRAY['Autumn', 'Winter', 'Spring', 'Summer'])"
    " WITH ORDINALITY AS u(q, i)"
    " WHERE q IN (SELECT t.quarter FROM sections s JOIN terms t ON t.id = s.term_id"
    "             WHERE s.listing_id = l.id)"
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

_CODE_LIKE = re.compile(r"^\s*([A-Za-z&]{1,10})\s*(\d{1,3}[A-Za-z]{0,4})?\s*$")


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_courses(conn: psycopg.Connection, request: SearchRequest) -> SearchResponse:
    f = request.filters
    where: list[sql.Composable] = []
    params: dict[str, object] = {}
    # With keywords, best matches first (exact course-code matches above everything); otherwise
    # just catalog order. (A bare `0` here would mean "sort by column 0" to Postgres.)
    rank: sql.Composable = sql.SQL("")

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
            " + ts_rank(l.search, websearch_to_tsquery('english', %(query)s)) DESC,"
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
    if f.careers:
        params["careers"] = list(f.careers)
        where.append(sql.SQL("l.career = ANY(%(careers)s)"))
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
    count = cur.execute(
        sql.SQL("SELECT count(*) AS n FROM course_listings l WHERE {}").format(condition), params
    ).fetchone()

    params["limit"] = request.page_size
    params["offset"] = (request.page - 1) * request.page_size
    rows = cur.execute(
        sql.SQL(
            "SELECT l.subject, l.code, l.title, l.units_min, l.units_max, l.gers, l.career,"
            " {quarters} AS terms"
            " FROM course_listings l WHERE {condition}"
            " ORDER BY {rank} l.subject, substring(l.code from '^[0-9]+')::int,"
            "  substring(l.code from '^[0-9]*(.*)$')"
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


def list_subjects(conn: psycopg.Connection) -> list[str]:
    return [
        row[0] for row in conn.execute("SELECT DISTINCT subject FROM course_listings ORDER BY 1")
    ]
