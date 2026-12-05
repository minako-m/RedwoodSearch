"""Each signed-in student's saved calendar.

Stored as section references (term + class id) plus busy times. On load, every section's details
come from the catalog again, so the page always shows current database rows. Sections that
disappeared in a catalog refresh are dropped.
"""

import psycopg
from psycopg.types.json import Jsonb

from api.chat import proposed_sections
from api.models import BusyTimeIn, PlanIn, SavedPlan, SectionRef
from api.schedule import UnknownSections, section_key


def load_plan(conn: psycopg.Connection, user_id: int) -> SavedPlan:
    row = conn.execute(
        "SELECT quarter, sections, busy_times FROM saved_plans WHERE user_id = %s", (user_id,)
    ).fetchone()
    if row is None:
        return SavedPlan(quarter="Autumn", sections=[], busy_times=[])
    quarter, sections, busy = row
    refs = [SectionRef.model_validate(s) for s in sections]
    return SavedPlan(
        quarter=quarter,
        sections=proposed_sections(conn, refs),
        busy_times=[BusyTimeIn.model_validate(b) for b in busy],
    )


def save_plan(conn: psycopg.Connection, user_id: int, plan: PlanIn) -> SavedPlan:
    """Replace the student's saved calendar. Every section must be in the catalog."""
    refs = list({section_key(r.term, r.class_id): r for r in plan.sections}.values())
    found = proposed_sections(conn, refs)
    missing = {section_key(r.term, r.class_id) for r in refs} - {s.key for s in found}
    if missing:
        raise UnknownSections(sorted(missing))
    conn.execute(
        "INSERT INTO saved_plans (user_id, quarter, sections, busy_times) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (user_id) DO UPDATE SET quarter = EXCLUDED.quarter,"
        "  sections = EXCLUDED.sections, busy_times = EXCLUDED.busy_times, updated_at = now()",
        (
            user_id,
            plan.quarter,
            Jsonb([r.model_dump() for r in refs]),
            Jsonb([b.model_dump() for b in plan.busy_times]),
        ),
    )
    conn.commit()
    return SavedPlan(quarter=plan.quarter, sections=found, busy_times=plan.busy_times)
