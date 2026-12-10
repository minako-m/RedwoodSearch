"""Each major's requirements, from its Stanford Bulletin page (saved by `ingest.bulletin_fetch`).

The pages are built with Next.js, which sends the page's data as "rows" inside
`self.__next_f.push(...)` scripts. The requirements are JSON blocks in those rows
(`{"requisites": [...]}`): one per section of the Requirements part, per subplan, and for honors.
Some rows are only referenced from others (`"$L8d"`), so the rows are walked in page order,
following references, to know which heading (Requirements / Subplans / Honors) each block is under.

Loads `requirement_groups`, `requirement_rules`, and `rule_options` for majors already in the
`majors` table (`ingest.bulletin_contacts` fills it), replacing each major's previous rules.

Usage: uv run python -m ingest.bulletin_requirements [--source data/raw/bulletin/2026-2027]
"""

import argparse
import gzip
import html
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg

from db.settings import db_settings

SECTIONS = ("requirements", "subplans", "honors")
PUSH = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
REFERENCE = re.compile(r"\$L?([0-9a-f]+)")


@dataclass
class Option:
    kind: str  # courses, courseSets, programs, subRules
    logic: str  # and, or
    label: str | None = None
    courses: list[str] = field(default_factory=list)  # "CS 106B"
    course_ids: list[int] = field(default_factory=list)
    programs: list[str] = field(default_factory=list)
    rules: list["Rule"] = field(default_factory=list)  # for subRules


@dataclass
class Rule:
    name: str
    condition: str
    wording: str
    notes: str = ""
    min_count: int | None = None
    max_count: int | None = None
    min_units: int | None = None
    max_units: int | None = None
    min_grade: str | None = None
    options: list[Option] = field(default_factory=list)


@dataclass
class Group:
    section: str
    name: str
    subplan_code: str | None
    required: bool
    rules: list[Rule] = field(default_factory=list)


def _rows(page: str) -> dict[str, Any]:
    """The page's Next.js rows by id. A row is `id:JSON\\n`, or `id:T<hex length>,<text>` with no
    line break after the text; the length counts UTF-8 bytes."""
    payload = "".join(json.loads(s) for s in PUSH.findall(page)).encode()
    rows: dict[str, Any] = {}
    i = 0
    while i < len(payload):
        colon = payload.index(b":", i)
        row_id = payload[i:colon].decode()
        i = colon + 1
        if payload[i : i + 1] == b"T":
            comma = payload.index(b",", i)
            length = int(payload[i + 1 : comma], 16)
            rows[row_id] = payload[comma + 1 : comma + 1 + length].decode()
            i = comma + 1 + length
        else:
            end = payload.index(b"\n", i)
            body = payload[i:end].decode()
            i = end + 1
            if body[:1] in "[{":
                rows[row_id] = json.loads(body)
    return rows


def _events(rows: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    """("heading", id), ("label", "Required"/"Optional") and ("block", requisites) in page order."""
    visited: set[str] = set()

    def walk(node: Any) -> Iterator[tuple[str, Any]]:
        if isinstance(node, str):
            ref = REFERENCE.fullmatch(node)
            if ref and ref[1] in rows and ref[1] not in visited:
                visited.add(ref[1])
                yield from walk(rows[ref[1]])
        elif isinstance(node, list):
            # A rendered element: ["$", tag, key, props]
            if len(node) == 4 and node[:2] == ["$", "h2"] and isinstance(node[3], dict):
                yield ("heading", node[3].get("id"))
            for child in node:
                yield from walk(child)
        elif isinstance(node, dict):
            if "requisites" in node:
                yield ("block", node["requisites"])
                return
            if node.keys() == {"label"} and node["label"] in ("Required", "Optional"):
                yield ("label", node["label"])
            for child in node.values():
                yield from walk(child)

    for row_id in rows:
        if row_id not in visited:
            visited.add(row_id)
            yield from walk(rows[row_id])


def _plain(text: str | None) -> str:
    """HTML from the Bulletin as plain text, one line per paragraph or list item."""
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>|</(p|li|div|h\d)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def _option(raw: dict[str, Any]) -> Option:
    option = Option(kind=raw["optionType"], logic=raw.get("logic", "and"))
    option.label = raw.get("optionDescr")
    for course in raw.get("courses", []):
        option.courses.append(f"{course['subject']} {course['catalogNbr']}")
        option.course_ids.append(course["courseId"])
    option.programs = [p["program"] for p in raw.get("programs", [])]
    option.rules = [_rule(r) for r in raw.get("rules", [])]
    return option


def _rule(raw: dict[str, Any]) -> Rule:
    param = raw.get("conditionParam") or {}
    notes = [_plain(raw.get("description")), _plain(raw.get("notes")), _plain(param.get("text"))]
    return Rule(
        name=(raw.get("name") or "").strip(),
        condition=raw["condition"],
        wording=(raw.get("conditionDescr") or "").strip(),
        notes="\n".join(n for n in notes if n),
        min_count=param.get("restriction") or param.get("number") or param.get("minCourses"),
        max_count=param.get("maxCourses"),
        min_units=param.get("credits") or param.get("minCredits"),
        max_units=param.get("maxCredits"),
        min_grade=param.get("grade"),
        options=[_option(o) for o in raw.get("options", [])],
    )


def parse_requirements(page: str) -> list[Group]:
    """The major's requirement groups in page order. Raises ValueError if a block isn't under a
    known heading, or if some blocks couldn't be reached (the page format changed)."""
    groups: list[Group] = []
    heading: str | None = None
    label: str | None = None
    for kind, value in _events(_rows(page)):
        if kind == "heading":
            heading, label = value, None
        elif kind == "label":
            label = value
        else:
            if heading not in SECTIONS:
                raise ValueError(f"requirements under an unknown heading: {heading!r}")
            required = {"requirements": True, "honors": False}.get(heading, label == "Required")
            for requisite in value:
                code = requisite.get("sisId") or None
                groups.append(
                    Group(
                        section=heading,
                        name=requisite["name"].strip(),
                        subplan_code=code if heading == "subplans" else None,
                        required=required,
                        rules=[_rule(r) for r in requisite["rules"]],
                    )
                )
    expected = "".join(json.loads(s) for s in PUSH.findall(page)).count('"requisites":')
    if len(groups) != expected:
        raise ValueError(f"found {len(groups)} requirement groups, the page has {expected}")
    return groups


def _insert_rules(
    conn: psycopg.Connection, group_id: int, rules: list[Rule], parent_option_id: int | None
) -> int:
    count = 0
    for position, rule in enumerate(rules, 1):
        row = conn.execute(
            "INSERT INTO requirement_rules (group_id, parent_option_id, position, name, condition,"
            " min_count, max_count, min_units, max_units, min_grade, wording, notes)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                group_id,
                parent_option_id,
                position,
                rule.name,
                rule.condition,
                rule.min_count,
                rule.max_count,
                rule.min_units,
                rule.max_units,
                rule.min_grade,
                rule.wording,
                rule.notes,
            ),
        ).fetchone()
        assert row is not None
        count += 1
        for option_position, option in enumerate(rule.options, 1):
            option_row = conn.execute(
                "INSERT INTO rule_options (rule_id, position, kind, logic, label, courses,"
                " course_ids, programs) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    row[0],
                    option_position,
                    option.kind,
                    option.logic,
                    option.label,
                    option.courses,
                    option.course_ids,
                    option.programs,
                ),
            ).fetchone()
            assert option_row is not None
            count += _insert_rules(conn, group_id, option.rules, option_row[0])
    return count


def load(conn: psycopg.Connection, source: Path) -> tuple[int, int]:
    """Replace the requirements of every major in the `majors` table whose page is saved in
    `source`, in one transaction. Returns (majors, rules) loaded."""
    slugs = [row[0] for row in conn.execute("SELECT slug FROM majors ORDER BY slug")]
    majors = rules = 0
    for slug in slugs:
        path = source / f"{slug}.html.gz"
        if not path.exists():
            continue
        groups = parse_requirements(gzip.decompress(path.read_bytes()).decode())
        conn.execute("DELETE FROM requirement_groups WHERE major = %s", (slug,))
        for position, group in enumerate(groups, 1):
            row = conn.execute(
                "INSERT INTO requirement_groups (major, position, section, name, subplan_code,"
                " required) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (slug, position, group.section, group.name, group.subplan_code, group.required),
            ).fetchone()
            assert row is not None
            rules += _insert_rules(conn, row[0], group.rules, None)
        majors += 1
    conn.commit()
    return majors, rules


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=Path("data/raw/bulletin/2026-2027"))
    args = parser.parse_args()
    with psycopg.connect(db_settings.database_url) as conn:
        majors, rules = load(conn, args.source)
    print(f"loaded {rules} requirement rules for {majors} majors")


if __name__ == "__main__":
    main()
