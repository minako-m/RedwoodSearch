"""The built website (`web/dist`), served by the API in production so the page and `/api` share one
address: the page's relative `fetch('/api/...')` calls just work, with no CORS or proxy.

In development the Vite dev server serves the page and forwards `/api` here instead, and `web/dist`
usually doesn't exist, so nothing is mounted.
"""

from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

WEB_DIST = Path(__file__).parents[1] / "web" / "dist"


class Website(StaticFiles):
    """Files from the build, and index.html for any other page path (so reloading a page works).
    Unknown /api paths stay a 404 rather than getting the page."""

    def __init__(self, directory: Path) -> None:
        super().__init__(directory=directory, html=True)

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as e:
            if e.status_code != 404 or path == "api" or path.startswith("api/"):
                raise
            return await super().get_response("index.html", scope)
