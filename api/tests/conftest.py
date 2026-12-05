from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import InvalidToken
from api.main import app, get_conn, get_token_verifier
from ingest.load import load
from ingest.parse import load_listings

FIXTURE_DIR = Path(__file__).parents[2] / "ingest" / "fixtures" / "2026-2027"


def _account(sub: str, email: str, **claims: Any) -> dict[str, Any]:
    return {"sub": sub, "email": email, "email_verified": True, "name": sub.title(), **claims}


# Stand-ins for the claims inside Google ID tokens, keyed by the fake "credential". Tests never call
# Google.
ACCOUNTS = {
    "student": _account("student", "student@stanford.edu", hd="stanford.edu"),
    "classmate": _account("classmate", "classmate@stanford.edu", hd="stanford.edu"),
    "gmail": _account("gmail", "someone@gmail.com"),
    "no-workspace": _account("no-workspace", "alum@stanford.edu"),  # stanford email, no `hd`
    "unverified": _account(
        "unverified", "new@stanford.edu", hd="stanford.edu", email_verified=False
    ),
}


class FakeVerifier:
    def verify(self, credential: str) -> dict[str, Any]:
        if credential not in ACCOUNTS:
            raise InvalidToken("not a token")
        return dict(ACCOUNTS[credential])


def sign_in_as(client: TestClient, credential: str) -> dict[str, str]:
    """Sign in with a fake account; returns the header that carries its session key."""
    response = client.post("/api/auth/google", json={"credential": credential})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture(scope="module")
def client(migrated_db_url: str) -> Iterator[TestClient]:
    """The API, backed by the test database loaded with the snapshot, signed in as a student."""
    with psycopg.connect(migrated_db_url) as conn:
        load(conn, load_listings(FIXTURE_DIR))

    def test_conn() -> Iterator[psycopg.Connection]:
        with psycopg.connect(migrated_db_url) as conn:
            yield conn

    app.dependency_overrides[get_conn] = test_conn
    app.dependency_overrides[get_token_verifier] = FakeVerifier
    client = TestClient(app)
    client.headers.update(sign_in_as(client, "student"))
    yield client
    app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def snapshot_db(client: TestClient, migrated_db_url: str) -> Iterator[psycopg.Connection]:
    """A connection to the loaded test database, for looking up test inputs."""
    with psycopg.connect(migrated_db_url) as conn:
        yield conn
