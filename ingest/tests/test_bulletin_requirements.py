import gzip
from pathlib import Path

import psycopg
import pytest

from ingest import bulletin_contacts
from ingest.bulletin_requirements import Group, load, parse_requirements

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "bulletin" / "2026-2027"
CS = "computer-science--bachelor-of-science"


def groups(slug: str) -> list[Group]:
    page = gzip.decompress((FIXTURE_DIR / f"{slug}.html.gz").read_bytes()).decode()
    return parse_requirements(page)


def test_sections_and_subplans_are_labeled() -> None:
    cs = groups(CS)
    assert [g.name for g in cs if g.section == "requirements"] == [
        "School Requirements",
        "Core Program Requirements",
        "Electives",
        "Writing in the Major (WIM)",
        "Capstone",
    ]
    subplans = {g.subplan_code: g.name for g in cs if g.section == "subplans"}
    assert len(subplans) == 10
    assert subplans["CSBS6"] == "Systems Subplan"
    assert all(g.required for g in cs if g.section in ("requirements", "subplans"))
    honors = [g for g in cs if g.section == "honors"]
    assert [(g.name, g.required, g.subplan_code) for g in honors] == [("Honors", False, None)]


def test_a_rule_lists_its_course_options() -> None:
    core = next(g for g in groups(CS) if g.name == "Core Program Requirements").rules[0]
    assert core.condition == "completedAllOf"
    assert core.wording == "Complete all of the following course(s):"
    assert [o.courses for o in core.options] == [["CS 107", "CS 107E"], ["CS 111"], ["CS 161"]]
    assert all(len(o.course_ids) == len(o.courses) for o in core.options)
    assert core.notes == "Courses must be taken for 5 units."


def test_nested_rules_and_counts() -> None:
    school = next(g for g in groups(CS) if g.name == "School Requirements")
    math = school.rules[0]
    assert (math.name, math.condition) == ("Mathematics (26 units minimum)", "allOf")
    nested = [rule for option in math.options for rule in option.rules]
    electives = next(r for r in nested if r.name == "Math Electives")
    assert (electives.condition, electives.min_count) == ("completedAtLeastXOf", 2)
    assert "Computational Bio" in electives.notes


def test_a_major_without_subplans() -> None:
    psych = groups("psychology--bachelor-of-arts")
    assert {g.section for g in psych} == {"requirements", "honors"}
    free_text = [r for g in psych for r in g.rules if r.condition == "freeformText"]
    assert free_text and all(not r.options for r in free_text)


def test_a_changed_page_format_is_an_error() -> None:
    with pytest.raises(ValueError):
        parse_requirements(
            '<script>self.__next_f.push([1,"0:[[\\"$\\",\\"h2\\",null,{\\"id\\":\\"other\\"}],'
            '{\\"requisites\\":[]}]\\n"])</script>'
        )


def test_load_replaces_each_majors_rules(migrated_db_url: str) -> None:
    with psycopg.connect(migrated_db_url) as conn:
        bulletin_contacts.load(conn, FIXTURE_DIR)  # the majors the rules belong to
        first = load(conn, FIXTURE_DIR)
        assert first[0] == 3
        assert load(conn, FIXTURE_DIR) == first  # loading again replaces, not duplicates
        systems = conn.execute(
            "SELECT name, required FROM requirement_groups WHERE major = %s AND subplan_code = %s",
            (CS, "CSBS6"),
        ).fetchall()
        assert systems == [("Systems Subplan", True)]
        counts_toward = conn.execute(
            "SELECT DISTINCT g.name FROM rule_options o"
            " JOIN requirement_rules r ON r.id = o.rule_id"
            " JOIN requirement_groups g ON g.id = r.group_id"
            " WHERE g.major = %s AND 'CS 161' = ANY (o.courses)",
            (CS,),
        ).fetchall()
        assert ("Core Program Requirements",) in counts_toward
        nested = conn.execute(
            "SELECT count(*) FROM requirement_rules WHERE parent_option_id IS NOT NULL"
        ).fetchone()
        assert nested is not None and nested[0] > 0
