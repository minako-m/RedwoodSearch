"""Each signed-in student's profile (major, track, honors, graduation quarter), and the majors they
pick from, each with its department's contacts from the Stanford Bulletin."""

from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from api.models import DepartmentContacts, FoundContact, Major, Profile, ProfileIn

_MAJORS = """
SELECT m.slug, m.degree, m.url, d.name, d.website, d.address, d.phone, d.emails, d.directories,
       d.source_url
FROM majors m JOIN major_departments d ON d.slug = m.department
"""


class UnknownMajor(LookupError):
    pass


def _major(row: dict[str, Any]) -> Major:
    return Major(
        slug=row["slug"],
        name=row["name"],
        degree=row["degree"],
        url=row["url"],
        contacts=DepartmentContacts(
            name=row["name"],
            website=row["website"],
            address=row["address"],
            phone=row["phone"],
            emails=row["emails"],
            directories=row["directories"],
            source_url=row["source_url"],
        ),
    )


def list_majors(conn: psycopg.Connection) -> list[Major]:
    rows = conn.cursor(row_factory=dict_row).execute(_MAJORS + " ORDER BY d.name, m.degree")
    return [_major(row) for row in rows]


def get_major(conn: psycopg.Connection, slug: str) -> Major | None:
    row = (
        conn.cursor(row_factory=dict_row)
        .execute(_MAJORS + " WHERE m.slug = %s", (slug,))
        .fetchone()
    )
    return _major(row) if row else None


def load_profile(conn: psycopg.Connection, user_id: int) -> Profile:
    row = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "SELECT major, track, honors, graduation, found_contacts FROM profiles"
            " WHERE user_id = %s",
            (user_id,),
        )
        .fetchone()
    )
    if row is None:
        row = {"major": None, "track": "", "honors": None, "graduation": None}
        row["found_contacts"] = None
    found = row["found_contacts"]
    return Profile(
        major=get_major(conn, row["major"]) if row["major"] else None,
        track=row["track"],
        honors=row["honors"],
        graduation=row["graduation"],
        found_contacts=None if found is None else [FoundContact.model_validate(c) for c in found],
    )


def save_profile(conn: psycopg.Connection, user_id: int, profile: ProfileIn) -> Profile:
    """Replace the student's profile. Changing the major forgets the named contacts found for the
    old one."""
    if profile.major is not None and get_major(conn, profile.major) is None:
        raise UnknownMajor(f"unknown major: {profile.major}")
    conn.execute(
        "INSERT INTO profiles (user_id, major, track, honors, graduation)"
        " VALUES (%s, %s, %s, %s, %s)"
        " ON CONFLICT (user_id) DO UPDATE SET major = EXCLUDED.major, track = EXCLUDED.track,"
        "  honors = EXCLUDED.honors, graduation = EXCLUDED.graduation,"
        "  found_contacts = CASE WHEN profiles.major IS NOT DISTINCT FROM EXCLUDED.major"
        "    THEN profiles.found_contacts END,"
        "  updated_at = now()",
        (
            user_id,
            profile.major,
            profile.track.strip(),
            profile.honors,
            profile.graduation,
        ),
    )
    conn.commit()
    return load_profile(conn, user_id)


def save_found_contacts(
    conn: psycopg.Connection, user_id: int, major: str, contacts: list[FoundContact]
) -> None:
    """Keep what the search found, unless the major changed while it ran."""
    conn.execute(
        "UPDATE profiles SET found_contacts = %s WHERE user_id = %s AND major = %s",
        (Jsonb([c.model_dump() for c in contacts]), user_id, major),
    )
    conn.commit()


def _quoted(text: str) -> str:
    return '"' + " ".join(text.replace('"', "'").split()) + '"'


def profile_summary(profile: Profile) -> str:
    """The profile as the AI assistant sees it. What the student typed is quoted, so it reads as
    information about them rather than as instructions."""
    lines = ["Student profile (from the Profile tab; quoted parts are what the student typed):"]
    major = profile.major
    facts = []
    if major:
        facts.append(f"major: {major.name} ({major.degree})")
    if profile.track:
        facts.append(f"track or concentration: {_quoted(profile.track)}")
    if profile.honors is not None:
        facts.append("doing honors" if profile.honors else "not doing honors")
    if profile.graduation:
        facts.append(f"graduating: {profile.graduation}")
    if not facts:
        return "Student profile: not filled in yet (they can add it in the Profile tab)."
    lines.append("- " + "; ".join(facts) + ".")
    if major:
        c = major.contacts
        details = [f"phone {c.phone}" if c.phone else ""]
        details += [f"{e.label.lower() or 'email'} {e.email}" for e in c.emails]
        details += [f"office {', '.join(c.address.splitlines())}" if c.address else ""]
        details += [f"website {c.website}" if c.website else ""]
        details += [
            f"{d.label} directory {d.url}" for d in c.directories if "staff" in d.label.lower()
        ]
        details = [d for d in details if d]
        lines.append(
            f"- {c.name} department contacts (Stanford Bulletin, {c.source_url}): "
            + "; ".join(details)
            + "."
        )
        for person in profile.found_contacts or []:
            lines.append(
                f"- Named contact (found on {person.source_url}): {_quoted(person.name)},"
                f" {_quoted(person.role)}, {person.email}."
            )
    return "\n".join(lines)
