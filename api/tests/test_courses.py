from fastapi.testclient import TestClient


def test_course_detail(client: TestClient) -> None:
    response = client.get("/api/courses/CS/161")
    assert response.status_code == 200
    course = response.json()
    assert course["title"].startswith("Design and Analysis of Algorithms")
    assert course["prereq"]["status"] == "required"
    assert "CS 106B" in course["prereq"]["courses"]
    assert course["terms"], "CS 161 should be offered at least once"
    lectures = [s for t in course["terms"] for s in t["sections"] if s["component"] == "LEC"]
    meeting = lectures[0]["meetings"][0]
    assert meeting["days"] and meeting["start_minute"] < meeting["end_minute"]
    assert meeting["instructors"]


def test_course_detail_lists_cross_listings(client: TestClient) -> None:
    course = client.get("/api/courses/AFRICAAM/274").json()
    assert "AMSTUD 274" in course["cross_listings"]


def test_unknown_course_is_404(client: TestClient) -> None:
    assert client.get("/api/courses/CS/9999").status_code == 404
