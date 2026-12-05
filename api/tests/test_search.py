from typing import Any

from fastapi.testclient import TestClient


def search(
    client: TestClient, page: int = 1, page_size: int = 20, **filters: Any
) -> dict[str, Any]:
    response = client.post(
        "/api/courses/search", json={"filters": filters, "page": page, "page_size": page_size}
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def names(result: dict[str, Any]) -> list[str]:
    return [f"{c['subject']} {c['code']}" for c in result["courses"]]


def courses_in_snapshot(db: Any) -> int:
    """Distinct courses: cross-listed listings (CS 152 = COMM 122) count once."""
    return int(db.execute("SELECT count(DISTINCT course_id) FROM course_listings").fetchone()[0])


def test_no_filters_pages_through_every_course_once_in_catalog_order(
    client: TestClient, snapshot_db: Any
) -> None:
    total = courses_in_snapshot(snapshot_db)
    first = search(client, page_size=10)
    assert first["total"] == total
    assert len(first["courses"]) == 10
    everything = [n for page in range(1, 5) for n in names(search(client, page=page, page_size=50))]
    assert len(everything) == len(set(everything)) == total  # pages don't overlap or skip
    cs = [n for n in everything if n.startswith("CS ")]
    assert cs.index("CS 106A") < cs.index("CS 106B") < cs.index("CS 107")


def test_page_past_the_end_is_empty(client: TestClient, snapshot_db: Any) -> None:
    result = search(client, page=99)
    assert result["total"] == courses_in_snapshot(snapshot_db) and result["courses"] == []


def test_cross_listed_courses_appear_once_with_their_other_names(
    client: TestClient, snapshot_db: Any
) -> None:
    course_id, listings = snapshot_db.execute(
        "SELECT course_id, array_agg(subject || ' ' || code ORDER BY subject, code)"
        " FROM course_listings GROUP BY course_id HAVING count(*) > 2 ORDER BY course_id LIMIT 1"
    ).fetchone()
    everything = [
        c for page in range(1, 5) for c in search(client, page=page, page_size=50)["courses"]
    ]
    shown = [c for c in everything if f"{c['subject']} {c['code']}" in listings]
    assert len(shown) == 1  # the course appears once...
    card = shown[0]
    others = set(listings) - {f"{card['subject']} {card['code']}"}
    assert set(card["also_listed_as"]) == others  # ...with every other name it has


def test_a_department_filter_shows_that_departments_listing(
    client: TestClient, snapshot_db: Any
) -> None:
    subject, code, others = snapshot_db.execute(
        "SELECT l.subject, l.code, (SELECT count(*) FROM course_listings o"
        "  WHERE o.course_id = l.course_id AND o.id <> l.id)"
        " FROM course_listings l WHERE EXISTS (SELECT 1 FROM course_listings o"
        "  WHERE o.course_id = l.course_id AND o.subject < l.subject)"
        " ORDER BY l.subject, l.code LIMIT 1"
    ).fetchone()
    found = search(client, page_size=50, subjects=[subject])["courses"]
    card = next(c for c in found if c["code"] == code)
    assert card["subject"] == subject and len(card["also_listed_as"]) == others


def test_course_code_queries_put_the_exact_course_first(client: TestClient) -> None:
    for query in ("CS 106B", "cs106b", "Cs 106b"):
        assert names(search(client, query=query))[0] == "CS 106B"


def test_keyword_query(client: TestClient) -> None:
    assert "CS 161" in names(search(client, query="algorithms"))


def test_intro_psych_without_hard_prerequisites(client: TestClient) -> None:
    found = names(search(client, subjects=["PSYCH"], max_course_number=99, no_prerequisites=True))
    assert "PSYCH 1" in found
    assert all(int("".join(c for c in n.split()[1] if c.isdigit())) <= 99 for n in found)


def number(name: str) -> int:
    return int("".join(c for c in name.split()[1] if c.isdigit()))


def test_minimum_course_number(client: TestClient) -> None:
    every_cs = names(search(client, page_size=50, subjects=["CS"]))
    found = names(search(client, page_size=50, subjects=["CS"], min_course_number=100))
    assert any(number(n) < 100 for n in every_cs)  # the filter has something to drop
    assert "CS 161" in found and all(number(n) >= 100 for n in found)


def test_no_prerequisites_excludes_required(client: TestClient, snapshot_db: Any) -> None:
    required = {
        f"{s} {c}"
        for s, c in snapshot_db.execute(
            "SELECT subject, code FROM course_listings"
            " WHERE prereq_status IN ('required', 'consent')"
        )
    }
    found = set(names(search(client, page_size=50, no_prerequisites=True)))
    assert required and not (found & required)


def test_units_range_overlaps(client: TestClient, snapshot_db: Any) -> None:
    # "3–4 units" matches any course you can take for 3 or 4 units (e.g. a 1–5 unit course).
    expected = snapshot_db.execute(
        "SELECT count(DISTINCT course_id) FROM course_listings"
        " WHERE units_max >= 3 AND units_min <= 4"
    ).fetchone()[0]
    assert search(client, units_min=3, units_max=4)["total"] == expected
    for course in search(client, page_size=50, units_min=3, units_max=4)["courses"]:
        assert course["units_max"] >= 3 and course["units_min"] <= 4


def test_gers_quarters_and_careers(client: TestClient) -> None:
    result = search(client, page_size=50, gers=["WAY-FR"], quarters=["Autumn"], careers=["UG"])
    assert result["total"] > 0
    for course in result["courses"]:
        assert (
            "WAY-FR" in course["gers"] and "Autumn" in course["terms"] and course["career"] == "UG"
        )


def test_time_filters(client: TestClient) -> None:
    # CS 106B's lecture meets Mon/Wed/Fri, so "Fridays free" must exclude it.
    assert "CS 106B" not in names(search(client, page_size=50, query="CS 106B", days_off=["Fri"]))
    # A window that nothing fits.
    assert search(client, start_after=1400)["total"] == 0
    # A window everything fits: same as requiring any scheduled section.
    assert search(client, start_after=0, end_before=1440)["total"] > 0


def test_input_is_validated(client: TestClient) -> None:
    bad = [
        {"filters": {"days_off": ["Funday"]}},
        {"filters": {"careers": ["PHD"]}},
        {"page_size": 500},
        {"page": 0},
    ]
    for body in bad:
        assert client.post("/api/courses/search", json=body).status_code == 422


def test_sql_metacharacters_are_just_text(client: TestClient, snapshot_db: Any) -> None:
    for query in ("%", "_", "x'; DROP TABLE terms; --", "\\"):
        search(client, query=query)
    assert search(client)["total"] == courses_in_snapshot(snapshot_db)  # catalog intact


def test_subjects(client: TestClient) -> None:
    subjects = client.get("/api/subjects").json()
    assert "CS" in subjects and "PSYCH" in subjects
    assert subjects == sorted(subjects)
