"""Read-only export of all Bellhaven CRM accounts using documented pagination.

Run from the clipboard-assessment directory with an active virtual environment:
    python fetch_crm_accounts.py

The token remains in the local .env file. No POST/PATCH requests are sent.
"""

import csv
import json
from pathlib import Path
import os

import requests
from dotenv import dotenv_values

BASE_URL = "https://analyst-assessment-production.up.railway.app/api/v1"
PAGE_SIZE = 50


def main():
    token = os.environ.get("CRM_API_TOKEN") or dotenv_values(".env").get("CRM_API_TOKEN")
    if not token:
        raise SystemExit("Missing CRM_API_TOKEN in .env")

    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    all_accounts = []
    page = 1
    expected_total = None

    while True:
        response = session.get(
            f"{BASE_URL}/accounts",
            params={"page": page, "page_size": PAGE_SIZE},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Unexpected API response structure")
        records = payload["data"]
        expected_total = int(payload["total"])
        all_accounts.extend(records)
        print(f"Page {page}: received {len(records)} accounts; total so far {len(all_accounts)}/{expected_total}")
        if len(all_accounts) >= expected_total:
            break
        if not records:
            raise RuntimeError("API returned an empty page before reaching total")
        page += 1
        if page > 100:
            raise RuntimeError("Unexpectedly many pages; stopping")

    ids = [record.get("account_id") for record in all_accounts]
    if len(ids) != len(set(ids)):
        raise RuntimeError("Duplicate account IDs encountered during pagination")
    if len(all_accounts) != expected_total:
        raise RuntimeError(f"Expected {expected_total} accounts, received {len(all_accounts)}")

    data_dir = Path("data")
    data_dir.mkdir(exist_ok=True)
    (data_dir / "crm_accounts.json").write_text(json.dumps(all_accounts, indent=2), encoding="utf-8")
    fields = list(dict.fromkeys(k for account in all_accounts for k in account))
    with (data_dir / "crm_accounts.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_accounts)
    print(f"SUCCESS: Saved {len(all_accounts)} CRM accounts to data/crm_accounts.json and .csv")
    print("Read-only export completed. No CRM writes performed.")


if __name__ == "__main__":
    main()
