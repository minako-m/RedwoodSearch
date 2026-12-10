"""Major requirements from the Stanford Bulletin (tables from `0006_major_requirements.sql`).

The AI assistant reads them through its get_major_requirements tool, as text built here from
database rows. Each rule has an id ("R123") that `SearchFilters.requirement` takes, to search only
the courses that count toward it. Requirement courses match the catalog by ExploreCourses course_id,
which also finds a course listed under another department this year.
"""

from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg.rows import dict_row

MAX_OPTIONS_SHOWN = 12  # per rule; the rest are counted, and a search with the rule lists them all
MAX_NOTES = 240  # characters of a rule's notes


class RequirementsError(Exception):
    """A major or subplan that isn't there; the message says what is."""


@dataclass
class _Rule:
    id: int
    name: str
    wording: str
    notes: str
    options: list[dict[str, Any]] = field(default_factory=list)
    children: dict[int, list["_Rule"]] = field(default_factory=dict)  # option id -> nested rules


def find_major(conn: psycopg.Connection, text: str) -> str:
    """The slug of the major `text` names: a slug, "Psychology", "Computer Science BS", ..."""
    words = text.lower().replace("(", " ").replace(")", " ").split()
    degree = next((w.upper() for w in words if w in ("ba", "bs")), None)
    name = " ".join(w for w in words if w not in ("ba", "bs", "major", "in"))
    rows = conn.execute(
        "SELECT m.slug, d.name, m.degree FROM majors m"
        " JOIN major_departments d ON d.slug = m.department ORDER BY d.name, m.degree"
    ).fetchall()
    exact: list[str] = [slug for slug, _, _ in rows if slug == text.strip().lower()]
    named: list[str] = [slug for slug, n, d in rows if n.lower() == name and degree in (None, d)]
    found = exact or named
    if len(found) == 1:
        return found[0]
    if found:
        raise RequirementsError(f"{text!r} has more than one degree: say BA or BS.")
    raise RequirementsError(
        f"No major called {text!r}. Majors: " + ", ".join(f"{n} ({d})" for _, n, d in rows)
    )


def _load_rules(conn: psycopg.Connection, group_ids: list[int]) -> dict[int, list[_Rule]]:
    """Top-level rules per group, with their options and nested rules."""
    cur = conn.cursor(row_factory=dict_row)
    rules = {
        r["id"]: (r, _Rule(r["id"], r["name"], r["wording"], r["notes"]))
        for r in cur.execute(
            "SELECT id, group_id, parent_option_id, name, wording, notes FROM requirement_rules"
            " WHERE group_id = ANY(%s) ORDER BY position, id",
            (group_ids,),
        )
    }
    options = cur.execute(
        "SELECT o.id, o.rule_id, o.kind, o.logic, o.label, o.courses, o.course_ids, o.programs"
        " FROM rule_options o JOIN requirement_rules r ON r.id = o.rule_id"
        " WHERE r.group_id = ANY(%s) ORDER BY o.rule_id, o.position",
        (group_ids,),
    ).fetchall()
    option_rule = {o["id"]: o["rule_id"] for o in options}
    for option in options:
        rules[option["rule_id"]][1].options.append(option)
    top: dict[int, list[_Rule]] = {}
    for row, rule in rules.values():
        parent = row["parent_option_id"]
        if parent is None:
            top.setdefault(row["group_id"], []).append(rule)
        else:
            rules[option_rule[parent]][1].children.setdefault(parent, []).append(rule)
    return top


def _offered(conn: psycopg.Connection, course_ids: list[int]) -> set[int]:
    return {
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT course_id FROM course_listings WHERE course_id = ANY(%s)",
            (course_ids,),
        )
    }


def _all_course_ids(rules: list[_Rule]) -> list[int]:
    ids: list[int] = []
    for rule in rules:
        for option in rule.options:
            ids += option["course_ids"]
        for nested in rule.children.values():
            ids += _all_course_ids(nested)
    return ids


def _option_text(option: dict[str, Any]) -> str:
    if option["kind"] == "courseSets":
        return f"{option['label'] or 'a set of courses'} ({len(option['courses'])} courses)"
    if option["kind"] == "programs":
        return "completing program " + " or ".join(option["programs"])
    joiner = " or " if option["logic"] == "or" else " + "
    return joiner.join(option["courses"])


def _rule_lines(rule: _Rule, depth: int, offered: set[int], shown: set[str]) -> list[str]:
    indent = "  " * depth
    course_options = [o for o in rule.options if o["kind"] != "subRules"]
    listed = course_options[:MAX_OPTIONS_SHOWN]
    for option in listed:
        if option["kind"] == "courses":
            shown.update(option["courses"])
    head = f"{indent}- [R{rule.id}] " + ": ".join(t for t in (rule.name, rule.wording) if t)
    if listed:
        head += " " + "; ".join(_option_text(o) for o in listed)
    if len(course_options) > len(listed):
        head += f"; and {len(course_options) - len(listed)} more"
    ids = [i for o in course_options for i in o["course_ids"]]
    if ids:
        head += f" ({sum(i in offered for i in set(ids))} of {len(set(ids))} offered in 2026-27)"
    lines = [head]
    if rule.notes:
        notes = " ".join(rule.notes.split())
        lines.append(f"{indent}  Notes: {notes[:MAX_NOTES]}{'…' if len(notes) > MAX_NOTES else ''}")
    for option in rule.options:
        for nested in rule.children.get(option["id"], []):
            lines += _rule_lines(nested, depth + 1, offered, shown)
    return lines


def requirements_text(
    conn: psycopg.Connection, slug: str, subplan: str | None = None
) -> tuple[str, set[str]]:
    """A major's requirements as the AI assistant reads them, and the course names shown in it.

    Always the main Requirements; with `subplan` (a code like "CSBS6", or "honors") that part too,
    otherwise just the list of subplans to choose from."""
    major = conn.execute(
        "SELECT d.name, m.degree, m.url FROM majors m"
        " JOIN major_departments d ON d.slug = m.department WHERE m.slug = %s",
        (slug,),
    ).fetchone()
    if major is None:
        raise RequirementsError(f"Unknown major {slug!r}.")
    groups = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "SELECT id, section, name, subplan_code, required FROM requirement_groups"
            " WHERE major = %s ORDER BY position",
            (slug,),
        )
        .fetchall()
    )
    if not groups:
        raise RequirementsError(f"No requirements loaded for {major[0]} ({major[1]}).")
    wanted = (subplan or "").strip().upper()
    subplans = [g for g in groups if g["section"] == "subplans"]
    honors = [g for g in groups if g["section"] == "honors"]
    chosen = [g for g in subplans if (g["subplan_code"] or "").upper() == wanted]
    if wanted == "HONORS":
        chosen = honors
    if wanted and not chosen:
        codes = ", ".join(f"{g['subplan_code']} ({g['name']})" for g in subplans) or "none"
        raise RequirementsError(f'No subplan {subplan!r}. Subplans: {codes}; or "honors".')
    shown_groups = [g for g in groups if g["section"] == "requirements"] + chosen
    rules = _load_rules(conn, [g["id"] for g in shown_groups])
    offered = _offered(conn, _all_course_ids([r for rs in rules.values() for r in rs]))

    shown: set[str] = set()
    lines = [
        f"{major[0]} ({major[1]}) requirements, from the Stanford Bulletin ({major[2]}). "
        "Pass a rule id to search_courses as requirement to list the 2026-27 courses that count."
    ]
    for group in shown_groups:
        kind = {"requirements": "required", "subplans": "subplan", "honors": "optional honors"}
        lines.append(f"\n{group['name']} ({kind[group['section']]}):")
        for rule in rules.get(group["id"], []):
            lines += _rule_lines(rule, 0, offered, shown)
    if subplans and not chosen:
        must = "must pick one" if any(g["required"] for g in subplans) else "may pick one"
        lines.append(
            f"\nSubplans (the student {must}; ask again with a subplan code for its rules): "
            + "; ".join(f"{g['subplan_code']} {g['name']}" for g in subplans)
        )
    if honors and wanted != "HONORS":
        lines.append('\nHonors (optional): ask again with subplan "honors" for its rules.')
    return "\n".join(lines), shown


def requirement_name(conn: psycopg.Connection, rule_id: int) -> str | None:
    """'Computer Science (BS): Core Program Requirements' for a rule id, or None if there's none."""
    row = conn.execute(
        "SELECT d.name, m.degree, g.name, r.name FROM requirement_rules r"
        " JOIN requirement_groups g ON g.id = r.group_id JOIN majors m ON m.slug = g.major"
        " JOIN major_departments d ON d.slug = m.department WHERE r.id = %s",
        (rule_id,),
    ).fetchone()
    if row is None:
        return None
    department, degree, group, rule = row
    return f"{department} ({degree}): {group}" + (f", {rule}" if rule else "")
