"""Google sign-in, stanford.edu accounts only, and the sessions that keep a student signed in.

The browser gets an ID token from Google's sign-in button and sends it here once. We verify it
(Google's signature, our client id, expiry), check it's a verified stanford.edu account, and hand
back our own random session key. Only a SHA-256 hash of that key is stored. Every later request
carries the key in an `Authorization: Bearer` header: the website and API live on different sites,
where browsers block cookies.
"""

import hashlib
import secrets
from dataclasses import dataclass
from typing import Any, Protocol

import psycopg
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2 import id_token

ALLOWED_DOMAIN = "stanford.edu"


class InvalidToken(Exception):
    """The credential isn't a valid Google ID token for this app."""


class SignInRefused(Exception):
    """A valid Google account, but not one allowed in (not a verified stanford.edu account)."""


class TokenVerifier(Protocol):
    def verify(self, credential: str) -> dict[str, Any]:
        """The token's claims; raises InvalidToken."""
        ...


class GoogleTokenVerifier:
    def __init__(self, client_id: str) -> None:
        self.client_id = client_id
        self._request = Request()

    def verify(self, credential: str) -> dict[str, Any]:
        try:
            claims: dict[str, Any] = id_token.verify_oauth2_token(  # type: ignore[no-untyped-call]
                credential, self._request, self.client_id
            )
        except (ValueError, GoogleAuthError) as e:
            raise InvalidToken(str(e)) from e
        return claims


@dataclass(frozen=True)
class User:
    id: int
    email: str
    name: str
    picture_url: str | None


def check_allowed(claims: dict[str, Any]) -> None:
    # `hd` is set only for accounts in an organization's Google Workspace. Asking Google's button
    # for stanford.edu is just a hint in the popup, so this check is what enforces it.
    email = str(claims.get("email", ""))
    if (
        claims.get("hd") != ALLOWED_DOMAIN
        or not email.lower().endswith("@" + ALLOWED_DOMAIN)
        or claims.get("email_verified") is not True
    ):
        raise SignInRefused(email)


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def sign_in(conn: psycopg.Connection, claims: dict[str, Any], days: int) -> tuple[str, User]:
    """Create or update the student's account and start a session. Returns (session key, user)."""
    check_allowed(claims)
    row = conn.execute(
        "INSERT INTO users (google_sub, email, name, picture_url) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (google_sub) DO UPDATE SET email = EXCLUDED.email, name = EXCLUDED.name,"
        "  picture_url = EXCLUDED.picture_url, last_seen_at = now()"
        " RETURNING id, email, name, picture_url",
        (claims["sub"], claims["email"], claims.get("name", ""), claims.get("picture")),
    ).fetchone()
    assert row is not None
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at)"
        " VALUES (%s, %s, now() + make_interval(days => %s))",
        (_hash(token), row[0], days),
    )
    conn.execute("DELETE FROM sessions WHERE expires_at < now()")  # tidy up old sessions
    conn.commit()
    return token, User(*row)


def user_for_token(conn: psycopg.Connection, token: str) -> User | None:
    row = conn.execute(
        "SELECT u.id, u.email, u.name, u.picture_url FROM sessions s"
        " JOIN users u ON u.id = s.user_id WHERE s.token_hash = %s AND s.expires_at > now()",
        (_hash(token),),
    ).fetchone()
    return User(*row) if row else None


def sign_out(conn: psycopg.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_hash(token),))
    conn.commit()
