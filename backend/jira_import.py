"""
Jira Bulk Import Script
-----------------------
Imports Comcast RCA CSV data into Jira Software (Kanban) project via REST API.

Usage:
  python jira_import.py                  # Dry-run (no tickets created)
  python jira_import.py --run            # Import all tickets
  python jira_import.py --run --limit 5  # Import first 5 tickets (for testing)
"""

import csv
import os
import sys
import time
import argparse
import requests
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

import truststore
truststore.inject_into_ssl()

load_dotenv()

# ── Config ──────────────────────────────────────────────────────────────
JIRA_BASE_URL = os.getenv("JIRA_BASE_URL").rstrip("/")
JIRA_EMAIL = os.getenv("JIRA_EMAIL")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN")
PROJECT_KEY = os.getenv("JIRA_PROJECT_KEY")

CSV_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "Comcast_RCA_Final_Dataset.csv")

AUTH = HTTPBasicAuth(JIRA_EMAIL, JIRA_API_TOKEN)
HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}

# ── Helpers ─────────────────────────────────────────────────────────────

def test_connection():
    """Verify Jira credentials and project access."""
    url = f"{JIRA_BASE_URL}/rest/api/3/myself"
    resp = requests.get(url, auth=AUTH, headers=HEADERS)
    if resp.status_code != 200:
        print(f"[ERROR] Auth failed ({resp.status_code}): {resp.text}")
        sys.exit(1)
    user = resp.json()
    print(f"[OK] Connected as: {user['displayName']} ({user['emailAddress']})")

    # Check project exists
    url = f"{JIRA_BASE_URL}/rest/api/3/project/{PROJECT_KEY}"
    resp = requests.get(url, auth=AUTH, headers=HEADERS)
    if resp.status_code != 200:
        print(f"[ERROR] Project '{PROJECT_KEY}' not found ({resp.status_code}): {resp.text}")
        sys.exit(1)
    print(f"[OK] Project found: {resp.json()['name']} ({PROJECT_KEY})")


def get_transitions(issue_key):
    """Get available transitions for an issue, with retry for propagation delay."""
    url = f"{JIRA_BASE_URL}/rest/api/3/issue/{issue_key}/transitions"
    for attempt in range(3):
        try:
            resp = requests.get(url, auth=AUTH, headers=HEADERS, timeout=30)
            if resp.status_code == 404 and attempt < 2:
                time.sleep(2)
                continue
            resp.raise_for_status()
            return resp.json()["transitions"]
        except requests.exceptions.RequestException as e:
            if attempt < 2:
                time.sleep(3)
            else:
                print(f"\n  [ERROR] get_transitions failed for {issue_key}: {e}")
                return []


# CSV Status → Jira target status name
STATUS_MAP = {
    "pending": "Pending",
    "open": "Open",
    "solved": "Done",
    "closed": "Done",
}


def transition_issue(issue_key, target_status):
    """Transition an issue to the given target status."""
    target_lower = target_status.lower()
    transitions = get_transitions(issue_key)

    match = None
    for t in transitions:
        if t["name"].lower() == target_lower:
            match = t
            break

    if not match:
        # Fallback: partial match
        for t in transitions:
            if target_lower in t["name"].lower():
                match = t
                break

    if not match:
        print(f"  [WARN] No '{target_status}' transition for {issue_key}. Available: {[t['name'] for t in transitions]}")
        return False

    url = f"{JIRA_BASE_URL}/rest/api/3/issue/{issue_key}/transitions"
    payload = {"transition": {"id": match["id"]}}
    resp = requests.post(url, json=payload, auth=AUTH, headers=HEADERS)
    if resp.status_code == 204:
        return True
    else:
        print(f"  [WARN] Transition failed for {issue_key}: {resp.status_code} {resp.text}")
        return False


def build_description(row):
    """Build a rich Jira description from CSV fields."""
    sections = []

    sections.append(f"*Customer Complaint:* {row['Customer Complaint']}")
    sections.append(f"*Date:* {row['Date']} {row['Time']}")
    sections.append(f"*Received Via:* {row['Received Via']}")
    sections.append(f"*Location:* {row['City']}, {row['State']} {row['Zip code']}")
    sections.append(f"*Area:* {row['Area']}")
    sections.append(f"*Filing on Behalf:* {row['Filing on Behalf of Someone']}")

    if row.get("Root_Cause") and row["Root_Cause"].strip():
        sections.append(f"\n*Root Cause:*\n{row['Root_Cause']}")

    if row.get("Resolution") and row["Resolution"].strip() and "N/A" not in row["Resolution"]:
        sections.append(f"\n*Resolution:*\n{row['Resolution']}")

    if row.get("Pending_Reason") and row["Pending_Reason"].strip() and "N/A" not in row["Pending_Reason"]:
        sections.append(f"\n*Pending Reason:*\n{row['Pending_Reason']}")

    return "\n".join(sections)


def build_description_adf(row):
    """Build Atlassian Document Format (ADF) description for Jira Cloud API v3."""
    content_blocks = []

    def text_block(text):
        return {"type": "paragraph", "content": [{"type": "text", "text": text}]}

    def bold_text_block(label, value):
        return {
            "type": "paragraph",
            "content": [
                {"type": "text", "text": label, "marks": [{"type": "strong"}]},
                {"type": "text", "text": f" {value}"}
            ]
        }

    content_blocks.append(bold_text_block("Customer Complaint:", row["Customer Complaint"]))
    content_blocks.append(bold_text_block("Date:", f"{row['Date']} {row['Time']}"))
    content_blocks.append(bold_text_block("Received Via:", row["Received Via"]))
    content_blocks.append(bold_text_block("Location:", f"{row['City']}, {row['State']} {row['Zip code']}"))
    content_blocks.append(bold_text_block("Area:", row["Area"]))
    content_blocks.append(bold_text_block("Filing on Behalf:", row["Filing on Behalf of Someone"]))

    if row.get("Root_Cause") and row["Root_Cause"].strip():
        content_blocks.append({"type": "rule"})
        content_blocks.append(bold_text_block("Root Cause:", row["Root_Cause"]))

    if row.get("Resolution") and row["Resolution"].strip() and "N/A" not in row["Resolution"]:
        content_blocks.append(bold_text_block("Resolution:", row["Resolution"]))

    # Always include Pending_Reason if it has any non-empty value
    pending_reason = row.get("Pending_Reason", "").strip()
    if pending_reason:
        content_blocks.append(bold_text_block("Pending Reason:", pending_reason))

    return {
        "version": 1,
        "type": "doc",
        "content": content_blocks
    }


def create_issue(row):
    """Create a single Jira issue from a CSV row. Returns issue key or None."""
    ticket_num = row["Ticket #"]
    complaint = row["Customer Complaint"]
    summary = f"[#{ticket_num}] {complaint}"

    # Jira summary max 255 chars
    if len(summary) > 255:
        summary = summary[:252] + "..."

    # Build labels from CSV fields
    labels = []
    area = row.get("Area", "").strip()
    if area:
        labels.append(f"Area-{area}")
    received_via = row.get("Received Via", "").strip().replace(" ", "-")
    if received_via:
        labels.append(f"Via-{received_via}")
    original_status = row.get("Status", "").strip()
    if original_status:
        labels.append(f"Original-{original_status}")

    payload = {
        "fields": {
            "project": {"key": PROJECT_KEY},
            "summary": summary,
            "description": build_description_adf(row),
            "issuetype": {"name": "Task"},
            "labels": labels
        }
    }

    url = f"{JIRA_BASE_URL}/rest/api/3/issue"

    for attempt in range(3):
        try:
            resp = requests.post(url, json=payload, auth=AUTH, headers=HEADERS, timeout=30)
            break
        except requests.exceptions.RequestException as e:
            if attempt < 2:
                print(f"\n  [RETRY] Attempt {attempt+1} failed: {e}. Retrying in 5s...")
                time.sleep(5)
            else:
                print(f"\n  [ERROR] Failed after 3 attempts: {e}")
                return None

    if resp.status_code == 201:
        issue_key = resp.json()["key"]
        return issue_key
    else:
        print(f"  [ERROR] Failed to create ticket #{ticket_num}: {resp.status_code}")
        print(f"          {resp.text[:300]}")
        return None


# ── Main ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Import Comcast CSV to Jira")
    parser.add_argument("--run", action="store_true", help="Actually create tickets (default is dry-run)")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of tickets to import (0 = all)")
    parser.add_argument("--skip", type=int, default=0, help="Skip first N rows (for resuming)")
    args = parser.parse_args()

    print("=" * 60)
    print("  Comcast RCA → Jira Bulk Import")
    print("=" * 60)

    # Test connection
    test_connection()

    # Read CSV
    with open(CSV_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    total = len(rows)
    if args.skip > 0:
        rows = rows[args.skip:]
        print(f"\n[INFO] Skipped first {args.skip} rows")
    if args.limit > 0:
        rows = rows[:args.limit]
    print(f"\n[INFO] Importing {len(rows)} of {total} total tickets")

    if not args.run:
        print("\n[DRY-RUN] No tickets will be created. Use --run to execute.")
        print(f"  Sample summary: [#{rows[0]['Ticket #']}] {rows[0]['Customer Complaint']}")
        print(f"  Total to import: {len(rows)}")
        for s in ["open", "closed", "solved", "pending"]:
            count = sum(1 for r in rows if r['Status'].strip().lower() == s)
            target = STATUS_MAP.get(s, "Open")
            print(f"  CSV '{s.title()}' → Jira '{target}': {count}")
        return

    # Import
    created = 0
    failed = 0
    transitioned = 0

    for i, row in enumerate(rows, 1):
        ticket_num = row["Ticket #"]
        status = row.get("Status", "").strip().lower()

        print(f"\n[{i}/{len(rows)}] Creating ticket #{ticket_num}...", end=" ")
        issue_key = create_issue(row)

        if issue_key:
            created += 1
            print(f"→ {issue_key}", end="")

            # Transition to target status based on CSV Status
            # Default Kanban status is "Backlog", so all statuses need a transition
            target = STATUS_MAP.get(status)
            if target:
                if transition_issue(issue_key, target):
                    transitioned += 1
                    print(f" → {target}", end="")
            print()
        else:
            failed += 1

        # Rate limiting: Jira Cloud allows ~50 req/sec, be conservative
        if i % 50 == 0:
            print(f"\n  [PAUSE] Sleeping 2s to respect rate limits...")
            time.sleep(2)

    # Summary
    print("\n" + "=" * 60)
    print(f"  IMPORT COMPLETE")
    print(f"  Created:      {created}")
    print(f"  Transitioned: {transitioned} (to Done)")
    print(f"  Failed:       {failed}")
    print("=" * 60)


if __name__ == "__main__":
    main()
