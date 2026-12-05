from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.tests.conftest import sign_in_as

PUBLIC = {"/api/health", "/api/auth/config", "/api/auth/google"}


@pytest.fixture
def anonymous(client: TestClient) -> TestClient:
    """The same API (test database, fake Google) with no session key."""
    return TestClient(app)


def test_a_stanford_student_signs_in(anonymous: TestClient) -> None:
    response = anonymous.post("/api/auth/google", json={"credential": "student"})
    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {"email": "student@stanford.edu", "name": "Student", "picture_url": None}
    me = anonymous.get("/api/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["email"] == "student@stanford.edu"


@pytest.mark.parametrize("credential", ["gmail", "no-workspace", "unverified"])
def test_only_verified_stanford_accounts_get_in(anonymous: TestClient, credential: str) -> None:
    response = anonymous.post("/api/auth/google", json={"credential": credential})
    assert response.status_code == 403
    assert "stanford.edu" in response.json()["detail"]


def test_bad_tokens_are_refused(anonymous: TestClient) -> None:
    assert anonymous.post("/api/auth/google", json={"credential": "forged"}).status_code == 401
    assert anonymous.post("/api/auth/google", json={"credential": ""}).status_code == 422


def _protected_routes() -> list[tuple[str, str]]:
    return [
        (method.upper(), path.replace("{subject}", "CS").replace("{code}", "106B"))
        for path, operations in app.openapi()["paths"].items()
        if path not in PUBLIC
        for method in operations
    ]


def test_every_route_but_health_and_sign_in_needs_a_session(anonymous: TestClient) -> None:
    routes = _protected_routes()
    assert ("POST", "/api/chat") in routes and ("GET", "/api/plan") in routes
    for method, path in routes:
        for headers in ({}, {"Authorization": "Bearer made-up-key"}):
            response = anonymous.request(method, path, headers=headers, json={})
            assert response.status_code == 401, (method, path, headers)
    assert anonymous.get("/api/health").status_code == 200


def test_expired_sessions_stop_working(anonymous: TestClient, db: Any) -> None:
    headers = sign_in_as(anonymous, "classmate")
    assert anonymous.get("/api/me", headers=headers).status_code == 200
    db.execute(
        "UPDATE sessions SET expires_at = now() - interval '1 minute' WHERE user_id ="
        " (SELECT id FROM users WHERE email = 'classmate@stanford.edu')"
    )
    db.commit()
    assert anonymous.get("/api/me", headers=headers).status_code == 401


def test_signing_out_ends_the_session(anonymous: TestClient) -> None:
    headers = sign_in_as(anonymous, "student")
    assert anonymous.post("/api/auth/signout", headers=headers).status_code == 204
    assert anonymous.get("/api/me", headers=headers).status_code == 401


def test_session_keys_are_stored_only_as_hashes(anonymous: TestClient, db: Any) -> None:
    key = sign_in_as(anonymous, "student")["Authorization"].removeprefix("Bearer ")
    stored = [bytes(row[0]) for row in db.execute("SELECT token_hash FROM sessions")]
    assert stored and all(key.encode() not in h for h in stored)


def test_signing_in_again_keeps_one_account(anonymous: TestClient, db: Any) -> None:
    sign_in_as(anonymous, "student")
    sign_in_as(anonymous, "student")
    count = db.execute("SELECT count(*) FROM users WHERE google_sub = 'student'").fetchone()[0]
    assert count == 1


def test_the_sign_in_button_config_is_public(anonymous: TestClient) -> None:
    response = anonymous.get("/api/auth/config")
    assert response.status_code == 200 and "google_client_id" in response.json()
