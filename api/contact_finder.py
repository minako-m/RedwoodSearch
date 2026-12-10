""" "Find a named contact": Claude searches stanford.edu for the people a student in a major should
email about registration and degree questions (student services, the director of undergraduate
studies).

Claude never gets the last word on a contact. It reports each person with the page it came from,
and the server fetches that page itself: a contact is kept only if the page is on stanford.edu and
shows both the name and the email. This is a separate call from the chat assistant, which has no
web tools.
"""

import html
import logging
import re
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlparse

import anthropic

from api.models import FoundContact, Major
from api.nl_search import AIUnavailable
from ingest.fetch import USER_AGENT

log = logging.getLogger(__name__)

FINDER_MODEL = "claude-opus-5-5"
MAX_CALLS = 6  # model calls per search, counting resumed (paused) turns
MAX_CONTACTS = 6
PAGE_BYTES = 3_000_000
PAGE_TIMEOUT_SECONDS = 10

REPORT_TOOL = {
    "name": "report_contacts",
    "description": "Report the contacts you found. Call this once, at the end.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "contacts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Exactly as written on the page.",
                        },
                        "role": {
                            "type": "string",
                            "description": 'e.g. "Student Services Officer".',
                        },
                        "email": {
                            "type": "string",
                            "description": "Exactly as written on the page.",
                        },
                        "source_url": {
                            "type": "string",
                            "description": "The stanford.edu page with both name and email.",
                        },
                    },
                    "required": ["name", "role", "email", "source_url"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["contacts"],
        "additionalProperties": False,
    },
}

WEB_TOOLS = [
    {
        "type": "web_search_20260209",
        "name": "web_search",
        "max_uses": 4,
        "allowed_domains": ["stanford.edu"],
    },
    {
        "type": "web_fetch_20260209",
        "name": "web_fetch",
        "max_uses": 4,
        "allowed_domains": ["stanford.edu"],
    },
]


def _prompt(major: Major) -> str:
    start = major.contacts.website or "the department's website"
    directories = "\n".join(f"- {d.label}: {d.url}" for d in major.contacts.directories)
    return f"""\
A Stanford undergraduate majoring in {major.name} ({major.degree}) needs the people to email about \
registration, petitions, and degree-progress questions: the department's student services officer \
or undergraduate program coordinator, and the director of undergraduate studies.

Find them on stanford.edu. Start from {start}. The department's directories:
{directories or "- (none listed)"}

Only report people whose name and email you saw together on one stanford.edu page, and give that \
page's address. Copy names and emails exactly. Report at most {MAX_CONTACTS}. If you find nobody, \
report an empty list. Finish by calling report_contacts."""


class ContactFinder(Protocol):
    """Finds named contacts for a major. The real one asks Claude; tests use a fake."""

    def find(self, major: Major) -> list[FoundContact]: ...


class ClaudeContactFinder:
    def __init__(
        self, client: anthropic.Anthropic, fetch_page: Callable[[str], str | None]
    ) -> None:
        self.client = client
        self.fetch_page = fetch_page

    def find(self, major: Major) -> list[FoundContact]:
        reported = self._ask(major)
        return verified(reported, self.fetch_page)

    def _ask(self, major: Major) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = [{"role": "user", "content": _prompt(major)}]
        for _ in range(MAX_CALLS):
            try:
                response = self.client.beta.messages.create(  # type: ignore[call-overload]
                    model=FINDER_MODEL,
                    max_tokens=16000,
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    output_config={"effort": "low"},
                    tools=[*WEB_TOOLS, REPORT_TOOL],
                    messages=messages,
                )
            except anthropic.APIError as e:
                log.warning("contact search failed: %s", e)
                raise AIUnavailable(
                    "The contact search is unavailable right now. Try again shortly."
                ) from e
            log.info(
                "contact search step: %s input / %s output tokens",
                response.usage.input_tokens,
                response.usage.output_tokens,
            )
            for block in response.content:
                if block.type == "tool_use" and block.name == "report_contacts":
                    contacts = (
                        block.input.get("contacts", []) if isinstance(block.input, dict) else []
                    )
                    return [c for c in contacts if isinstance(c, dict)]
            if response.stop_reason != "pause_turn":
                return []  # finished (or refused) without reporting
            messages.append({"role": "assistant", "content": response.content})
        return []


def _is_stanford(host: str | None) -> bool:
    host = (host or "").lower()
    return host == "stanford.edu" or host.endswith(".stanford.edu")


_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)*stanford\.edu$")


def fetch_stanford_page(url: str) -> str | None:
    """The page's text, if it's an https stanford.edu page that loads (after redirects, too)."""
    if urlparse(url).scheme != "https" or not _is_stanford(urlparse(url).hostname):
        return None
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=PAGE_TIMEOUT_SECONDS) as response:
            if not _is_stanford(urlparse(response.geturl()).hostname):
                return None
            body: bytes = response.read(PAGE_BYTES)
    except (OSError, ValueError):
        return None
    return body.decode("utf-8", "replace")


def _plain(page: str) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split()).lower()


def verified(
    reported: list[dict[str, Any]], fetch_page: Callable[[str], str | None]
) -> list[FoundContact]:
    """Only contacts whose stanford.edu email and name both appear on the page given."""
    kept: list[FoundContact] = []
    pages: dict[str, str | None] = {}
    for item in reported[:MAX_CONTACTS]:
        try:
            contact = FoundContact.model_validate(
                {
                    k: " ".join(str(item.get(k, "")).split())
                    for k in ("name", "role", "email", "source_url")
                }
            )
        except ValueError:
            continue
        if not contact.name or not _EMAIL.match(contact.email):
            continue
        if any(c.email.lower() == contact.email.lower() for c in kept):
            continue
        if contact.source_url not in pages:
            pages[contact.source_url] = fetch_stanford_page_or_none(fetch_page, contact.source_url)
        page = pages[contact.source_url]
        if page is None:
            continue
        raw, text = page.lower(), _plain(page)
        if contact.email.lower() in raw and contact.name.lower() in text:
            kept.append(contact)
    return kept


def fetch_stanford_page_or_none(fetch_page: Callable[[str], str | None], url: str) -> str | None:
    """Only ever fetches https stanford.edu addresses, whatever `fetch_page` would do."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not _is_stanford(parsed.hostname):
        return None
    return fetch_page(url)
