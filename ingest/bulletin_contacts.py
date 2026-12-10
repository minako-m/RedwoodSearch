"""Undergraduate majors and their departments' contacts, from the Stanford Bulletin.

The majors come from the Bulletin sitemap that `ingest.bulletin_fetch` saves. Each major's
department has a "Contact Us" page (website, office address, phone, sometimes an inquiries email,
and links to its people directories). Those pages are downloaded once (resumable, 30 seconds apart
as robots.txt asks; about 30 minutes for all ~63 departments), parsed, and loaded into the
`major_departments` and `majors` tables. Re-run after a catalog refresh.

Usage: uv run python -m ingest.bulletin_contacts [--source data/raw/bulletin/2026-2027] [--no-fetch]
"""

import argparse
import gzip
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from psycopg.types.json import Jsonb

from db.settings import db_settings
from ingest.bulletin_fetch import BASE_URL, DELAY_SECONDS, get, major_urls

DEGREES = {"bachelor-of-arts": "BA", "bachelor-of-science": "BS"}
NEW_TAB = "opens in a new tab"  # a screen-reader label inside every outside link
BOM = "\ufeff"  # an invisible character the pages put after department names


@dataclass
class Major:
    slug: str  # "computer-science--bachelor-of-science"
    department: str  # "computer-science"
    degree: str  # "BS"
    url: str


@dataclass
class Contacts:
    name: str
    website: str | None = None
    address: str | None = None
    phone: str | None = None
    emails: list[dict[str, str]] = field(default_factory=list)  # {"label", "email"}
    directories: list[dict[str, str]] = field(default_factory=list)  # {"label", "url"}


def majors(sitemap: bytes) -> list[Major]:
    found = []
    for url in major_urls(sitemap):
        department, degree = urlparse(url).path.strip("/").split("/")[2:]
        found.append(Major(f"{department}--{degree}", department, DEGREES[degree], url))
    return found


def contact_url(department: str) -> str:
    return f"{BASE_URL}programs/undergraduate/{department}/contact-us"


class _Tokens(HTMLParser):
    """The page as a flat list of ("text", text) and ("link", href, text), from the "Find Us on
    Campus" heading on. The page repeats its content (rendered HTML, then data for the browser's
    scripts), so only the first copy is read."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.started = False
        self.done = False
        self.tokens: list[tuple[str, ...]] = []
        self._href: str | None = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.done:
            return
        attributes = dict(attrs)
        if tag == "h2" and attributes.get("id") == "find-us-on-campus":
            self.started = True
        if not self.started:
            return
        if tag == "a":
            self._href = attributes.get("href") or ""
            self._link_text = []
        elif tag == "br" and self._href is not None:
            self._link_text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            text = "".join(self._link_text).replace(BOM, "").replace(NEW_TAB, "")
            lines = [" ".join(line.split()) for line in text.split("\n")]
            self.tokens.append(("link", self._href, "\n".join(line for line in lines if line)))
            self._href = None
        elif tag == "article" and self.started:
            self.done = True  # the end of the first copy

    def handle_data(self, data: str) -> None:
        if not self.started or self.done:
            return
        if self._href is not None:
            self._link_text.append(data)
        elif (text := " ".join(data.replace(BOM, "").split())) and text != NEW_TAB:
            self.tokens.append(("text", text))


def parse_contacts(page: str) -> Contacts | None:
    """The department's contacts from its Contact Us page, or None if the page has none."""
    reader = _Tokens()
    reader.feed(page)
    links = [t for t in reader.tokens if t[0] == "link"]
    if not links:
        return None
    _, website, name = links[0]
    contacts = Contacts(name=name, website=website or None)
    label = ""
    in_directories = False
    for token in reader.tokens:
        if token[0] == "text":
            label = token[1]
            in_directories = in_directories or label == "Directories"
            continue
        _, href, text = token
        if token is links[0] or not text:
            continue
        if in_directories:
            contacts.directories.append({"label": text, "url": href})
        elif href.startswith("mailto:"):
            contacts.emails.append({"label": label, "email": href.removeprefix("mailto:")})
        elif href.startswith("tel:"):
            contacts.phone = contacts.phone or text
        elif label == "Address":
            contacts.address = contacts.address or text
    return contacts


def fetch(source: Path) -> None:
    """Download every department's Contact Us page not saved yet."""
    departments = sorted({m.department for m in majors((source / "sitemap.xml").read_bytes())})
    out = source / "contacts"
    out.mkdir(exist_ok=True)
    for i, department in enumerate(departments, 1):
        path = out / f"{department}.html.gz"
        if path.exists():
            continue
        time.sleep(DELAY_SECONDS)
        path.write_bytes(gzip.compress(get(contact_url(department))))
        print(f"[{i}/{len(departments)}] {path.name}", flush=True)


def load(conn: psycopg.Connection, source: Path) -> tuple[int, int]:
    """Load the majors and their departments' contacts. Majors whose department has no saved or
    readable contact page are skipped. Returns (departments, majors) loaded."""
    all_majors = majors((source / "sitemap.xml").read_bytes())
    loaded: set[str] = set()
    for department in sorted({m.department for m in all_majors}):
        path = source / "contacts" / f"{department}.html.gz"
        if not path.exists():
            continue
        contacts = parse_contacts(gzip.decompress(path.read_bytes()).decode("utf-8", "replace"))
        if contacts is None:
            continue
        conn.execute(
            "INSERT INTO major_departments"
            " (slug, name, website, address, phone, emails, directories, source_url)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, website = EXCLUDED.website,"
            "  address = EXCLUDED.address, phone = EXCLUDED.phone, emails = EXCLUDED.emails,"
            "  directories = EXCLUDED.directories, source_url = EXCLUDED.source_url",
            (
                department,
                contacts.name,
                contacts.website,
                contacts.address,
                contacts.phone,
                Jsonb(contacts.emails),
                Jsonb(contacts.directories),
                contact_url(department),
            ),
        )
        loaded.add(department)
    count = 0
    for major in all_majors:
        if major.department not in loaded:
            continue
        conn.execute(
            "INSERT INTO majors (slug, department, degree, url) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (slug) DO UPDATE SET department = EXCLUDED.department,"
            "  degree = EXCLUDED.degree, url = EXCLUDED.url",
            (major.slug, major.department, major.degree, major.url),
        )
        count += 1
    conn.commit()
    return len(loaded), count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=Path("data/raw/bulletin/2026-2027"))
    parser.add_argument("--no-fetch", action="store_true", help="only load what's already saved")
    args = parser.parse_args()
    if not args.no_fetch:
        fetch(args.source)
    with psycopg.connect(db_settings.database_url) as conn:
        departments, count = load(conn, args.source)
    print(f"loaded {count} majors from {departments} departments")


if __name__ == "__main__":
    main()
