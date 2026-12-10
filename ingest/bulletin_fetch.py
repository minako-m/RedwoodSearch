"""Download the Stanford Bulletin's undergraduate major pages (BA and BS requirements).

Page URLs come from the Bulletin's sitemap. robots.txt asks for a 30-second crawl delay, so a full
run takes about 35 minutes. Pages are saved as-is (gzipped) for a later parsing step; the download
is resumable, skipping pages already saved.

Stanford's terms of use allow downloading for personal, non-commercial use only: keep the raw pages
local (data/ is gitignored) and link back to the Bulletin rather than republishing its text.

Usage: uv run python -m ingest.bulletin_fetch [--year 2026-2027] [--out data/raw/bulletin]
"""

import argparse
import gzip
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

from ingest.fetch import USER_AGENT

BASE_URL = "https://bulletin.stanford.edu/"
SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
DEGREE_PAGES = ("bachelor-of-arts", "bachelor-of-science")
DELAY_SECONDS = 30.0  # robots.txt Crawl-delay
RETRIES = 3


def major_urls(sitemap: bytes) -> list[str]:
    """Major requirement pages: /programs/undergraduate/<department>/<degree> in the sitemap."""
    root = ET.fromstring(sitemap)
    urls = (loc.text.strip() for loc in root.iterfind(".//sm:loc", SITEMAP_NS) if loc.text)
    majors = []
    for url in urls:
        parts = urlparse(url).path.strip("/").split("/")
        is_major = len(parts) == 4 and parts[:2] == ["programs", "undergraduate"]
        if is_major and parts[3] in DEGREE_PAGES:
            majors.append(url)
    return sorted(set(majors))


def page_filename(url: str) -> str:
    """The CS BS page is saved as computer-science--bachelor-of-science.html.gz."""
    _, _, department, degree = urlparse(url).path.strip("/").split("/")
    return f"{department}--{degree}.html.gz"


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                body: bytes = response.read()
            # fail fast on truncated pages
            if not body.rstrip().endswith((b"</html>", b"</urlset>")):
                raise OSError(f"truncated response from {url}")
            return body
        except OSError:
            if attempt == RETRIES:
                raise
            time.sleep(DELAY_SECONDS * attempt)
    raise AssertionError("unreachable")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", default="2026-2027")
    parser.add_argument("--out", type=Path, default=Path("data/raw/bulletin"))
    args = parser.parse_args()

    out_dir: Path = args.out / args.year
    out_dir.mkdir(parents=True, exist_ok=True)

    sitemap = get(BASE_URL + "sitemap.xml")
    (out_dir / "sitemap.xml").write_bytes(sitemap)
    urls = major_urls(sitemap)

    for i, url in enumerate(urls, 1):
        path = out_dir / page_filename(url)
        if path.exists():  # resumable: skip pages already downloaded
            continue
        time.sleep(DELAY_SECONDS)
        body = get(url)
        path.write_bytes(gzip.compress(body))
        print(f"[{i}/{len(urls)}] {path.name}: {len(body) / 1e6:.1f} MB", flush=True)


if __name__ == "__main__":
    main()
