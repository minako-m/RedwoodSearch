from typing import Any

from fastapi.testclient import TestClient

AUTUMN = "2026-2027 Autumn"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def suggest(client: TestClient, **body: Any) -> dict[str, Any]:
    response = client.post(
        "/api/schedule/suggest", json={"subject": "CS", "code": "106B", "term": AUTUMN, **body}
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def as_refs(keys: list[str]) -> list[dict[str, Any]]:
    return [{"term": key.rsplit(":", 1)[0], "class_id": int(key.rsplit(":", 1)[1])} for key in keys]


def test_suggests_a_lecture_and_a_discussion(client: TestClient, snapshot_db: Any) -> None:
    options = suggest(client)["options"]
    assert 1 <= len(options) <= 5
    components = dict(
        snapshot_db.execute(
            "SELECT t.name || ':' || s.class_id, s.component FROM sections s"
            " JOIN terms t ON t.id = s.term_id JOIN course_listings l ON l.id = s.listing_id"
            " WHERE l.subject = 'CS' AND l.code = '106B'"
        ).fetchall()
    )
    for option in options:
        assert sorted(components[key] for key in option["sections"]) == ["DIS", "LEC"]


def test_every_suggestion_passes_the_conflict_checker(client: TestClient) -> None:
    gym = {
        "id": "gym",
        "label": "Gym",
        "days": ["Tue", "Thu"],
        "start_minute": 900,
        "end_minute": 1020,
    }
    for option in suggest(client, busy_times=[gym], k=10)["options"]:
        check = client.post(
            "/api/schedule/check",
            json={"sections": as_refs(option["sections"]), "busy_times": [gym]},
        ).json()
        assert check["valid"], option


def test_suggestions_work_around_the_plan(client: TestClient) -> None:
    first = suggest(client)["options"][0]["sections"]
    # Put that option's discussion in the plan as if it were another course's class: since it's
    # CS 106B's own section, it's ignored (swap mode), so suggestions are unchanged.
    assert suggest(client, sections=as_refs(first))["options"][0]["sections"] == first


def test_nothing_fits_a_fully_busy_week(client: TestClient) -> None:
    busy = {"id": "b", "label": "Busy", "days": WEEKDAYS, "start_minute": 0, "end_minute": 1440}
    assert suggest(client, busy_times=[busy])["options"] == []


def test_k_limits_results(client: TestClient) -> None:
    assert len(suggest(client, k=2)["options"]) == 2


def test_course_not_offered_that_term_is_404(client: TestClient) -> None:
    response = client.post(
        "/api/schedule/suggest", json={"subject": "CS", "code": "9999", "term": AUTUMN}
    )
    assert response.status_code == 404


def test_plan_from_another_term_is_422(client: TestClient) -> None:
    response = client.post(
        "/api/schedule/suggest",
        json={
            "subject": "CS",
            "code": "106B",
            "term": AUTUMN,
            "sections": [{"term": "2026-2027 Winter", "class_id": 1}],
        },
    )
    assert response.status_code == 422
