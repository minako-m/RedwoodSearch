import psycopg
from fastapi.testclient import TestClient

# Two scheduled sections in the same quarter whose meeting times clash.
CLASHING_PAIR = """
SELECT t.name, a.class_id, b.class_id
FROM sections a JOIN sections b ON a.term_id = b.term_id AND a.id < b.id
JOIN meetings ma ON ma.section_id = a.id JOIN meetings mb ON mb.section_id = b.id
JOIN course_listings la ON la.id = a.listing_id JOIN course_listings lb ON lb.id = b.listing_id
JOIN terms t ON t.id = a.term_id
WHERE a.timing = 'scheduled' AND b.timing = 'scheduled' AND la.course_id <> lb.course_id
  AND ma.days & mb.days <> 0
  AND ma.start_minute < mb.end_minute AND mb.start_minute < ma.end_minute
  AND (ma.start_date IS NULL OR mb.start_date IS NULL
       OR (ma.start_date <= mb.end_date AND mb.start_date <= ma.end_date))
ORDER BY t.name, a.class_id, b.class_id LIMIT 1
"""

CS106B_AUTUMN = """
SELECT t.name, s.class_id, s.component FROM sections s
JOIN course_listings l ON l.id = s.listing_id JOIN terms t ON t.id = s.term_id
WHERE l.subject = 'CS' AND l.code = '106B' AND t.quarter = 'Autumn' AND s.timing = 'scheduled'
ORDER BY s.component = 'LEC' DESC, s.section_number
"""


def _row(db: psycopg.Connection, query: str) -> tuple:  # type: ignore[type-arg]
    row = db.execute(query).fetchone()
    assert row is not None
    return row


def test_detects_a_real_conflict(client: TestClient, snapshot_db: psycopg.Connection) -> None:
    term, a, b = _row(snapshot_db, CLASHING_PAIR)
    response = client.post(
        "/api/schedule/check",
        json={"sections": [{"term": term, "class_id": a}, {"term": term, "class_id": b}]},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["valid"] is False
    assert {(c["section"], c["other"]) for c in result["conflicts"]} == {
        (f"{term}:{a}", f"{term}:{b}")
    }
    conflict = result["conflicts"][0]
    assert conflict["days"] and conflict["start_minute"] < conflict["end_minute"]


def test_lecture_plus_discussion_counts_units_once(
    client: TestClient, snapshot_db: psycopg.Connection
) -> None:
    rows = snapshot_db.execute(CS106B_AUTUMN).fetchall()
    lecture = rows[0]
    discussion = next(r for r in rows if r[2] == "DIS")
    response = client.post(
        "/api/schedule/check",
        json={"sections": [{"term": r[0], "class_id": r[1]} for r in (lecture, discussion)]},
    )
    result = response.json()
    assert (result["units_min"], result["units_max"]) == (3, 5)
    assert result["warnings"] == []


def test_busy_time_conflict(client: TestClient, snapshot_db: psycopg.Connection) -> None:
    term, class_id, _ = snapshot_db.execute(CS106B_AUTUMN).fetchone() or (None, None, None)
    all_week = {"id": "gym", "label": "Gym", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]}
    response = client.post(
        "/api/schedule/check",
        json={
            "sections": [{"term": term, "class_id": class_id}],
            "busy_times": [{**all_week, "start_minute": 0, "end_minute": 1440}],
        },
    )
    result = response.json()
    assert result["valid"] is False
    assert all(c["other"] == "gym" and c["other_is_busy"] for c in result["conflicts"])


def test_empty_schedule_is_valid(client: TestClient) -> None:
    result = client.post("/api/schedule/check", json={"sections": []}).json()
    assert result == {
        "valid": True,
        "conflicts": [],
        "warnings": [],
        "unchecked": [],
        "units_min": 0,
        "units_max": 0,
    }


def test_unknown_section_is_404(client: TestClient) -> None:
    response = client.post(
        "/api/schedule/check", json={"sections": [{"term": "2026-2027 Autumn", "class_id": -1}]}
    )
    assert response.status_code == 404
    assert "2026-2027 Autumn:-1" in response.json()["detail"]


def test_mixed_quarters_are_rejected(client: TestClient, snapshot_db: psycopg.Connection) -> None:
    rows = snapshot_db.execute(
        "SELECT DISTINCT ON (t.quarter) t.name, s.class_id"
        " FROM sections s JOIN terms t ON t.id = s.term_id"
        " ORDER BY t.quarter, s.class_id LIMIT 2"
    ).fetchall()
    response = client.post(
        "/api/schedule/check", json={"sections": [{"term": t, "class_id": c} for t, c in rows]}
    )
    assert response.status_code == 422


def test_busy_time_must_end_after_it_starts(client: TestClient) -> None:
    bad = {"id": "x", "label": "Gym", "days": ["Mon"], "start_minute": 600, "end_minute": 600}
    response = client.post("/api/schedule/check", json={"sections": [], "busy_times": [bad]})
    assert response.status_code == 422
