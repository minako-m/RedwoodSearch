"""Serving the built website next to the API (production), on a throwaway app and build folder."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.website import Website


def site(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>RedwoodSearch</title>")
    (tmp_path / "assets" / "app-123.js").write_text("console.log('hi')")
    app = FastAPI()

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/", Website(tmp_path), name="website")
    return TestClient(app)


def test_the_page_and_its_files_are_served(tmp_path: Path) -> None:
    client = site(tmp_path)
    assert "RedwoodSearch" in client.get("/").text
    script = client.get("/assets/app-123.js")
    assert script.status_code == 200 and "console.log" in script.text


def test_other_page_paths_get_the_page(tmp_path: Path) -> None:
    response = site(tmp_path).get("/profile")
    assert response.status_code == 200 and "RedwoodSearch" in response.text


def test_api_routes_win_and_unknown_api_paths_stay_404(tmp_path: Path) -> None:
    client = site(tmp_path)
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/nope").status_code == 404
    assert "RedwoodSearch" not in client.get("/api/nope").text
