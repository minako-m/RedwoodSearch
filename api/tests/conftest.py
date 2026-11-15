from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.main import app, get_conn
from ingest.load import load
from ingest.parse import load_listings

FIXTURE_DIR = Path(__file__).parents[2] / "ingest" / "fixtures" / "2026-2027"


@pytest.fixture(scope="module")
def client(migrated_db_url: str) -> Iterator[TestClient]:
    """The API, backed by the test database loaded with the snapshot."""
    with psycopg.connect(migrated_db_url) as conn:
        load(conn, load_listings(FIXTURE_DIR))

    def test_conn() -> Iterator[psycopg.Connection]:
        with psycopg.connect(migrated_db_url) as conn:
            yield conn

    app.dependency_overrides[get_conn] = test_conn
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def snapshot_db(client: TestClient, migrated_db_url: str) -> Iterator[psycopg.Connection]:
    """A connection to the loaded test database, for looking up test inputs."""
    with psycopg.connect(migrated_db_url) as conn:
        yield conn
