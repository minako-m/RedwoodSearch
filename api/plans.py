"""Each signed-in student's saved calendar and shopping cart.

Stored as section references (term + class id), busy times, and the cart's course names. On load,
every section's and course's details come from the catalog again, so the page always shows current
database rows. Sections and courses that disappeared in a catalog refresh are dropped.
"""

import psycopg
from psycopg.types.json import Jsonb

from api.chat import proposed_sections
from api.models import BusyTimeIn, CourseRef, PlanIn, SavedPlan, SectionRef
from api.schedule import UnknownCourse, UnknownSections, section_key
from api.search import course_summaries


def load_plan(conn: psycopg.Connection, user_id: int) -> SavedPlan:
    row = conn.execute(
        "SELECT quarter, sections, busy_times, cart FROM saved_plans WHERE user_id = %s",
        (user_id,),
    ).fetchone()
    if row is None:
        return SavedPlan(quarter="Autumn", sections=[], busy_times=[], cart=[])
    quarter, sections, busy, cart = row
    refs = [SectionRef.model_validate(s) for s in sections]
    return SavedPlan(
        quarter=quarter,
        sections=proposed_sections(conn, refs),
        busy_times=[BusyTimeIn.model_validate(b) for b in busy],
        cart=course_summaries(conn, [CourseRef.model_validate(c) for c in cart]),
    )


def save_plan(conn: psycopg.Connection, user_id: int, plan: PlanIn) -> SavedPlan:
    """Replace the student's saved calendar and cart. Every section and course must exist."""
    refs = list({section_key(r.term, r.class_id): r for r in plan.sections}.values())
    found = proposed_sections(conn, refs)
    missing = {section_key(r.term, r.class_id) for r in refs} - {s.key for s in found}
    if missing:
        raise UnknownSections(sorted(missing))
    cart_refs = list({(c.subject, c.code): c for c in plan.cart}.values())
    cart = course_summaries(conn, cart_refs)
    if len(cart) < len(cart_refs):
        found_names = {(c.subject, c.code) for c in cart}
        unknown = [
            f"{c.subject} {c.code}" for c in cart_refs if (c.subject, c.code) not in found_names
        ]
        raise UnknownCourse(f"unknown courses: {', '.join(unknown)}")
    conn.execute(
        "INSERT INTO saved_plans (user_id, quarter, sections, busy_times, cart)"
        " VALUES (%s, %s, %s, %s, %s)"
        " ON CONFLICT (user_id) DO UPDATE SET quarter = EXCLUDED.quarter,"
        "  sections = EXCLUDED.sections, busy_times = EXCLUDED.busy_times, cart = EXCLUDED.cart,"
        "  updated_at = now()",
        (
            user_id,
            plan.quarter,
            Jsonb([r.model_dump() for r in refs]),
            Jsonb([b.model_dump() for b in plan.busy_times]),
            Jsonb([c.model_dump() for c in cart_refs]),
        ),
    )
    conn.commit()
    return SavedPlan(quarter=plan.quarter, sections=found, busy_times=plan.busy_times, cart=cart)
