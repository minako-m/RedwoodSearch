import gzip
from pathlib import Path

import psycopg

from ingest.bulletin_contacts import load, majors, parse_contacts

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "bulletin" / "2026-2027"


def page(department: str) -> str:
    return gzip.decompress(
        (FIXTURE_DIR / "contacts" / f"{department}.html.gz").read_bytes()
    ).decode()


def test_majors_come_from_the_sitemap() -> None:
    found = majors((FIXTURE_DIR / "sitemap.xml").read_bytes())
    assert [(m.slug, m.department, m.degree) for m in found] == [
        ("aeronautics-and-astronautics--bachelor-of-science", "aeronautics-and-astronautics", "BS"),
        ("computer-science--bachelor-of-science", "computer-science", "BS"),
        ("psychology--bachelor-of-arts", "psychology", "BA"),
    ]


def test_contacts_are_read_from_the_contact_page() -> None:
    contacts = parse_contacts(page("psychology"))
    assert contacts is not None
    assert contacts.name == "Psychology"
    assert contacts.website == "https://psychology.stanford.edu/"
    assert (
        contacts.address
        == "Department of Psychology\n450 Jane Stanford Way\nBuilding 420\nStanford, CA 94305"
    )
    assert contacts.phone == "(650) 725-2400"
    assert contacts.emails == [{"label": "Inquiries", "email": "psych-info@lists.stanford.edu"}]
    assert {
        "label": "Administrative Staff",
        "url": "https://psychology.stanford.edu/people/administrative-staff",
    } in (contacts.directories)


def test_a_department_without_an_email_has_none() -> None:
    contacts = parse_contacts(page("computer-science"))
    assert contacts is not None
    assert contacts.name == "Computer Science"
    assert contacts.emails == []
    assert contacts.phone == "(650) 723-2300"
    assert len(contacts.directories) == 8


def test_a_page_without_contacts_gives_none() -> None:
    assert parse_contacts("<html><body><h1>Not found</h1></body></html>") is None


def test_load_fills_majors_and_departments(migrated_db_url: str) -> None:
    with psycopg.connect(migrated_db_url) as conn:
        assert load(conn, FIXTURE_DIR) == (3, 3)
        assert load(conn, FIXTURE_DIR) == (3, 3)  # loading again updates in place
        rows = conn.execute(
            "SELECT m.slug, m.degree, d.name, d.phone FROM majors m"
            " JOIN major_departments d ON d.slug = m.department ORDER BY m.slug"
        ).fetchall()
    assert rows[1] == (
        "computer-science--bachelor-of-science",
        "BS",
        "Computer Science",
        "(650) 723-2300",
    )
    assert len(rows) == 3
