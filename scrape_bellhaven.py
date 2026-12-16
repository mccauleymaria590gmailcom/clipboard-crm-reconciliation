"""Read-only Bellhaven community scraper for the Clipboard assessment.

Run: python scrape_bellhaven.py
Output: data/bellhaven_communities.csv and data/bellhaven_communities.json
"""

import csv
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://analyst-assessment-production.up.railway.app"
OUTPUT_DIR = Path("data")
TIMEOUT_SECONDS = 25
CITY_STATE_ZIP = re.compile(r"^(.+?),\s*([A-Z]{2})\s+(\d{5}(?:-\d{4})?)$")


def fetch(session, url):
    response = session.get(url, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def list_community_urls(session):
    found = {}
    for page in range(1, 4):
        url = f"{BASE_URL}/communities?page={page}"
        soup = fetch(session, url)
        anchors = soup.select('a[href]')
        count = 0
        for a in anchors:
            absolute_url = urljoin(BASE_URL, a["href"]).split("#", 1)[0]
            parsed = urlparse(absolute_url)
            if parsed.netloc != urlparse(BASE_URL).netloc:
                continue
            if not parsed.path.startswith("/communities/"):
                continue
            if parsed.path.rstrip("/") == "/communities":
                continue
            found[absolute_url] = a.get_text(" ", strip=True)
            count += 1
        print(f"Directory page {page}: {count} links found ({len(found)} unique total)")
    return found


def scrape_community(session, url):
    soup = fetch(session, url)
    h1 = soup.find("h1")
    if not h1:
        raise ValueError(f"No community heading found: {url}")

    # Individual pages contain named sections: Address, Care Offerings,
    # Administrator and Phone. Convert visible text into separate lines.
    main = soup.find("main") or soup.body or soup
    lines = [" ".join(line.split()) for line in main.get_text("\n", strip=True).splitlines()]
    lines = [line for line in lines if line]
    def section(name, next_headers):
        try:
            start = lines.index(name) + 1
        except ValueError:
            return []
        end = next((i for i in range(start, len(lines)) if lines[i] in next_headers), len(lines))
        return lines[start:end]

    address_lines = section("Address", {"Care Offerings", "Administrator", "Phone"})
    care_lines = section("Care Offerings", {"Administrator", "Phone"})
    administrator_lines = section("Administrator", {"Phone", "← Back to all communities"})
    phone_lines = section("Phone", {"← Back to all communities"})

    street_address = ""
    city = state = zip_code = ""
    for i, line in enumerate(address_lines):
        match = CITY_STATE_ZIP.match(line)
        if match:
            city, state, zip_code = match.groups()
            street_address = ", ".join(address_lines[:i])
            break
    if not city or not street_address:
        raise ValueError(f"Cannot parse complete address for {url}: {address_lines!r}")

    return {
        "name": h1.get_text(" ", strip=True),
        "street_address": street_address,
        "city": city,
        "state": state,
        "zip": zip_code,
        "care_offerings": "; ".join(care_lines),
        "administrator": administrator_lines[0] if administrator_lines else "",
        "phone": phone_lines[0] if phone_lines else "",
        "source_url": url,
    }


def main():
    session = requests.Session()
    session.headers.update({"User-Agent": "BellhavenAssessmentReviewer/1.0"})
    urls = list_community_urls(session)
    if len(urls) != 34:
        print(f"WARNING: Directory claims 34 communities; discovered {len(urls)}. Investigate before CRM writes.")
    records = []
    for i, url in enumerate(urls, start=1):
        try:
            record = scrape_community(session, url)
            records.append(record)
            print(f"[{i}/{len(urls)}] {record['name']} — {record['city']}, {record['state']}")
        except Exception as exc:
            print(f"ERROR: {url}: {exc}")
    if len(records) != 34:
        raise RuntimeError(f"Scraped {len(records)} of expected 34 communities. No output saved; inspect errors.")
    OUTPUT_DIR.mkdir(exist_ok=True)
    keys = list(records[0].keys())
    with (OUTPUT_DIR / "bellhaven_communities.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        writer.writerows(records)
    with (OUTPUT_DIR / "bellhaven_communities.json").open("w", encoding="utf-8") as handle:
        json.dump(records, handle, indent=2, ensure_ascii=False)
    print("\nSUCCESS: 34 communities saved to data/bellhaven_communities.csv and .json")
    print("Read-only scrape completed. No CRM API writes performed.")


if __name__ == "__main__":
    main()
