from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.tests.conftest import sign_in_as

BUSY = {"id": "b1", "label": "Gym", "days": ["Mon"], "start_minute": 1080, "end_minute": 1140}


@pytest.fixture
def classmate(client: TestClient) -> dict[str, str]:
    return sign_in_as(client, "classmate")


def two_sections(db: Any) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT t.name, s.class_id FROM sections s JOIN terms t ON t.id = s.term_id"
        " JOIN course_listings l ON l.id = s.listing_id"
        " WHERE l.subject = 'CS' AND l.code IN ('106B', '107') AND t.quarter = 'Winter'"
        " AND s.component = 'LEC' ORDER BY l.code LIMIT 2"
    ).fetchall()
    assert len(rows) == 2
    return [{"term": term, "class_id": class_id} for term, class_id in rows]


def test_a_new_student_has_an_empty_plan(client: TestClient, classmate: dict[str, str]) -> None:
    assert client.get("/api/plan", headers=classmate).json() == {
        "quarter": "Autumn",
        "sections": [],
        "busy_times": [],
        "cart": [],
    }


def test_plan_round_trips_with_details_from_the_catalog(
    client: TestClient, snapshot_db: Any
) -> None:
    refs = two_sections(snapshot_db)
    plan = {"quarter": "Winter", "sections": refs + refs[:1], "busy_times": [BUSY]}
    saved = client.put("/api/plan", json=plan)
    assert saved.status_code == 200, saved.text
    loaded = client.get("/api/plan").json()
    assert loaded == saved.json()
    assert loaded["quarter"] == "Winter" and loaded["busy_times"] == [BUSY]
    assert sorted(s["code"] for s in loaded["sections"]) == ["106B", "107"]  # duplicate dropped
    assert all(s["section"]["meetings"] for s in loaded["sections"])
    assert {s["key"] for s in loaded["sections"]} == {f"{r['term']}:{r['class_id']}" for r in refs}


def test_plans_belong_to_one_student(
    client: TestClient, snapshot_db: Any, classmate: dict[str, str]
) -> None:
    mine = {"quarter": "Winter", "sections": two_sections(snapshot_db), "busy_times": []}
    client.put("/api/plan", json=mine)
    client.put(
        "/api/plan", headers=classmate, json={"quarter": "Spring", "sections": [], "busy_times": []}
    )
    assert client.get("/api/plan").json()["quarter"] == "Winter"
    assert client.get("/api/plan", headers=classmate).json()["sections"] == []


def test_unknown_sections_are_rejected(client: TestClient, snapshot_db: Any) -> None:
    good = {"quarter": "Winter", "sections": two_sections(snapshot_db), "busy_times": []}
    client.put("/api/plan", json=good)
    bad = {**good, "sections": [{"term": "2026-2027 Winter", "class_id": 999999}]}
    assert client.put("/api/plan", json=bad).status_code == 404
    assert len(client.get("/api/plan").json()["sections"]) == 2  # unchanged


def test_sections_gone_from_the_catalog_are_dropped_on_load(
    client: TestClient, snapshot_db: Any
) -> None:
    refs = two_sections(snapshot_db)
    client.put("/api/plan", json={"quarter": "Winter", "sections": refs, "busy_times": []})
    snapshot_db.execute(
        'UPDATE saved_plans SET sections = sections || \'[{"term": "2026-2027 Winter",'
        ' "class_id": 999999}]\'::jsonb'
    )
    snapshot_db.commit()
    assert len(client.get("/api/plan").json()["sections"]) == 2


def test_plan_input_is_validated(client: TestClient) -> None:
    bad_busy = {**BUSY, "end_minute": 1000}
    for body in (
        {"quarter": "Fall", "sections": [], "busy_times": []},
        {"quarter": "Winter", "sections": [], "busy_times": [bad_busy]},
    ):
        assert client.put("/api/plan", json=body).status_code == 422


def test_cart_round_trips_with_course_details(client: TestClient, snapshot_db: Any) -> None:
    cart = [{"subject": "CS", "code": "107"}, {"subject": "CS", "code": "106B"}]
    plan = {"quarter": "Winter", "sections": [], "busy_times": [], "cart": cart + cart[:1]}
    saved = client.put("/api/plan", json=plan)
    assert saved.status_code == 200, saved.text
    loaded = client.get("/api/plan").json()
    assert loaded == saved.json()
    assert [(c["subject"], c["code"]) for c in loaded["cart"]] == [("CS", "107"), ("CS", "106B")]
    assert all(c["title"] and c["terms"] for c in loaded["cart"])  # details from the catalog


def test_unknown_cart_courses_are_rejected(client: TestClient) -> None:
    good = {
        "quarter": "Winter",
        "sections": [],
        "busy_times": [],
        "cart": [{"subject": "CS", "code": "107"}],
    }
    client.put("/api/plan", json=good)
    bad = {**good, "cart": [{"subject": "CS", "code": "9999"}]}
    assert client.put("/api/plan", json=bad).status_code == 404
    assert len(client.get("/api/plan").json()["cart"]) == 1  # unchanged


def test_cart_courses_gone_from_the_catalog_are_dropped_on_load(
    client: TestClient, snapshot_db: Any
) -> None:
    cart = [{"subject": "CS", "code": "107"}]
    client.put(
        "/api/plan", json={"quarter": "Winter", "sections": [], "busy_times": [], "cart": cart}
    )
    snapshot_db.execute(
        'UPDATE saved_plans SET cart = cart || \'[{"subject": "CS", "code": "9999"}]\'::jsonb'
    )
    snapshot_db.commit()
    assert [c["code"] for c in client.get("/api/plan").json()["cart"]] == ["107"]
