"""
Jira → ChromaDB Sync Engine
----------------------------
Fetches all tickets from a Jira project and syncs them into ChromaDB.

Modes:
  --full          Clear ChromaDB and reload everything from Jira
  --incremental   Only update tickets that changed since last sync

Usage:
  python jira_sync.py --full
  python jira_sync.py --incremental
  python jira_sync.py --full --limit 50   # For testing
"""

import os
import re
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
JIRA_BASE_URL = os.getenv("JIRA_BASE_URL", "").rstrip("/")
JIRA_EMAIL = os.getenv("JIRA_EMAIL", "")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN", "")
PROJECT_KEY = os.getenv("JIRA_PROJECT_KEY", "")

AUTH = HTTPBasicAuth(JIRA_EMAIL, JIRA_API_TOKEN)
HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}

BATCH_SIZE = 100  # Jira's max results per request

# Jira status → our internal status
STATUS_MAP = {
    "done": "Closed",
    "open": "Open",
    "pending": "Pending",
    "backlog": "Open",
    "to do": "Open",
    "in progress": "Open",
}


# ── ADF Parsing ────────────────────────────────────────────────────────

def parse_adf_fields(adf):
    """
    Extract labeled fields from the Atlassian Document Format description.
    Returns a dict like {"Customer Complaint": "...", "Root Cause": "...", ...}
    """
    fields = {}
    if not adf or "content" not in adf:
        return fields

    for block in adf.get("content", []):
        if block.get("type") != "paragraph":
            continue
        content = block.get("content", [])
        if not content:
            continue

        # Check if first text node is bold (that's our label pattern)
        first = content[0]
        is_bold = (
            first.get("type") == "text"
            and any(m.get("type") == "strong" for m in first.get("marks", []))
        )

        if is_bold:
            label = first.get("text", "").strip().rstrip(":")
            # Collect the rest as the value
            value_parts = []
            for node in content[1:]:
                if node.get("type") == "text":
                    value_parts.append(node.get("text", ""))
            value = "".join(value_parts).strip()
            fields[label] = value

    return fields


def parse_plain_text_fields(text):
    """
    Parse labeled fields from a plain-text Jira description.
    Looks for patterns like 'Customer Complaint: ...' on each line.
    """
    fields = {}
    known_labels = [
        "Customer Complaint", "Date", "Received Via", "Location",
        "Area", "Filing on Behalf", "Root Cause", "Resolution", "Pending Reason"
    ]

    # Build regex: capture label and value
    for label in known_labels:
        pattern = re.compile(rf'{re.escape(label)}:\s*(.+?)(?=\s*(?:{"|".join(re.escape(l) + ":" for l in known_labels if l != label)})|$)', re.DOTALL | re.IGNORECASE)
        match = pattern.search(text)
        if match:
            fields[label] = match.group(1).strip()

    return fields


# ── Jira API ────────────────────────────────────────────────────────────

def test_jira_connection():
    """Verify Jira credentials and project access."""
    url = f"{JIRA_BASE_URL}/rest/api/3/myself"
    resp = requests.get(url, auth=AUTH, headers=HEADERS, timeout=15)
    if resp.status_code != 200:
        print(f"[ERROR] Auth failed ({resp.status_code}): {resp.text}")
        sys.exit(1)
    user = resp.json()
    print(f"[OK] Connected as: {user['displayName']} ({user.get('emailAddress', 'N/A')})")

    url = f"{JIRA_BASE_URL}/rest/api/3/project/{PROJECT_KEY}"
    resp = requests.get(url, auth=AUTH, headers=HEADERS, timeout=15)
    if resp.status_code != 200:
        print(f"[ERROR] Project '{PROJECT_KEY}' not found ({resp.status_code})")
        sys.exit(1)
    print(f"[OK] Project: {resp.json()['name']} ({PROJECT_KEY})")


def fetch_all_jira_tickets(limit=0):
    """
    Fetch all tickets from the Jira project using JQL enhanced search.
    Uses the new /rest/api/3/search/jql endpoint with nextPageToken pagination.
    Returns a list of raw Jira issue dicts.
    """
    jql = f"project = {PROJECT_KEY} ORDER BY key ASC"
    fields = ["summary", "description", "status", "labels", "updated", "created"]
    all_issues = []
    next_page_token = None

    while True:
        url = f"{JIRA_BASE_URL}/rest/api/3/search/jql"
        payload = {
            "jql": jql,
            "maxResults": BATCH_SIZE,
            "fields": fields,
        }
        if next_page_token:
            payload["nextPageToken"] = next_page_token

        resp = requests.post(url, json=payload, auth=AUTH, headers=HEADERS, timeout=30)
        if resp.status_code != 200:
            print(f"[ERROR] Search failed ({resp.status_code}): {resp.text[:300]}")
            sys.exit(1)

        data = resp.json()
        issues = data.get("issues", [])

        if not issues:
            break

        all_issues.extend(issues)
        print(f"  Fetched {len(all_issues)} tickets from Jira...")

        # Check limit
        if limit > 0 and len(all_issues) >= limit:
            all_issues = all_issues[:limit]
            break

        # New API uses nextPageToken; isLast indicates no more pages
        if data.get("isLast", True):
            break
        next_page_token = data.get("nextPageToken")
        if not next_page_token:
            break

        # Rate limit: small pause between batches
        time.sleep(0.5)

    print(f"[OK] Total fetched: {len(all_issues)} tickets")
    return all_issues


def fetch_jira_issue(issue_key: str):
    """Fetch a single Jira issue with the fields needed for ChromaDB sync."""
    url = f"{JIRA_BASE_URL}/rest/api/3/issue/{issue_key}"
    params = {
        "fields": "summary,description,status,labels,updated,created",
    }
    resp = requests.get(url, params=params, auth=AUTH, headers={"Accept": "application/json"}, timeout=30)
    if resp.status_code != 200:
        raise Exception(f"Jira fetch failed for {issue_key} ({resp.status_code}): {resp.text[:300]}")
    return resp.json()


# ── Issue Parsing ───────────────────────────────────────────────────────

def parse_jira_issue(issue):
    """
    Convert a raw Jira issue into the metadata format ChromaDB expects.
    Returns (chroma_id, document_text, metadata_dict).
    """
    fields = issue["fields"]
    key = issue["key"]  # e.g. "RCA-101"

    # ── Parse summary: "[#ticket_num] complaint_text"
    summary = fields.get("summary", "")
    ticket_match = re.match(r'\[#(\d+)\]\s*(.*)', summary)
    if ticket_match:
        ticket_num = ticket_match.group(1)
    else:
        ticket_num = key

    # ── Parse description: new API may return plain text, old API returns ADF
    description_raw = fields.get("description")
    adf_fields = {}
    if isinstance(description_raw, dict):
        # ADF format (old API)
        adf_fields = parse_adf_fields(description_raw) if description_raw else {}
    elif isinstance(description_raw, str) and description_raw:
        # Plain text format (new enhanced search API) — parse labeled fields
        adf_fields = parse_plain_text_fields(description_raw)

    # The complaint text: prefer parsed "Customer Complaint" (full), fallback to summary
    complaint = adf_fields.get("Customer Complaint", "")
    if not complaint and ticket_match:
        complaint = ticket_match.group(2)
    if not complaint:
        complaint = summary

    # ── Parse labels for Area
    labels = fields.get("labels", [])
    area = ""
    for label in labels:
        if label.startswith("Area-"):
            area = label[5:]
            break
    # Fallback: check ADF
    if not area:
        area = adf_fields.get("Area", "")

    # ── Map Jira status → our internal status
    status_name = fields.get("status", {}).get("name", "Open")
    status = STATUS_MAP.get(status_name.lower(), status_name)

    # ── Extract other fields from ADF
    root_cause = adf_fields.get("Root Cause", "")
    resolution = adf_fields.get("Resolution", "")
    pending_reason = adf_fields.get("Pending Reason", "")
    date_info = adf_fields.get("Date", "")

    # ── Parse Date_month_year from date_info (e.g. "5/16/15 0:00" → "May, 2015")
    date_month_year = ""
    if date_info:
        date_month_year = date_info  # Store raw; can enhance later

    # ── Jira timestamps
    updated = fields.get("updated", "")

    # ── Build ChromaDB metadata (same schema the app expects)
    metadata = {
        "Ticket #": str(ticket_num),
        "Area": area,
        "Status": status,
        "Root_Cause": root_cause,
        "Resolution": resolution,
        "Pending_Reason": pending_reason,
        "Date_month_year": date_month_year,
        "Customer Complaint": complaint,
        # Extra Jira-specific fields for sync tracking
        "jira_key": key,
        "jira_updated": updated,
    }

    return key, complaint, metadata


# ── Sync Logic ──────────────────────────────────────────────────────────

# ── Create Ticket in Jira ───────────────────────────────────────────────

def create_jira_ticket(complaint: str, area: str, customer_name: str = "", contact_info: str = ""):
    """
    Create a new ticket in Jira and return the issue key + metadata for ChromaDB.
    Returns (jira_key, chroma_metadata) or raises an exception on failure.
    """
    from datetime import datetime

    summary = f"{complaint}"
    if len(summary) > 255:
        summary = summary[:252] + "..."

    labels = []
    if area:
        labels.append(f"Area-{area.upper()}")

    # Build ADF description (same format as jira_import.py)
    content_blocks = []

    def bold_text_block(label, value):
        return {
            "type": "paragraph",
            "content": [
                {"type": "text", "text": label, "marks": [{"type": "strong"}]},
                {"type": "text", "text": f" {value}"}
            ]
        }

    content_blocks.append(bold_text_block("Customer Complaint:", complaint))
    content_blocks.append(bold_text_block("Date:", datetime.now().strftime("%m/%d/%y %I:%M:%S %p")))
    content_blocks.append(bold_text_block("Received Via:", "Web App"))
    content_blocks.append(bold_text_block("Area:", area.upper()))
    if customer_name:
        content_blocks.append(bold_text_block("Customer Name:", customer_name))
    if contact_info:
        content_blocks.append(bold_text_block("Contact Info:", contact_info))

    description_adf = {
        "version": 1,
        "type": "doc",
        "content": content_blocks
    }

    payload = {
        "fields": {
            "project": {"key": PROJECT_KEY},
            "summary": summary,
            "description": description_adf,
            "issuetype": {"name": "Task"},
            "labels": labels,
        }
    }

    url = f"{JIRA_BASE_URL}/rest/api/3/issue"
    resp = requests.post(url, json=payload, auth=AUTH, headers=HEADERS, timeout=30)

    if resp.status_code != 201:
        raise Exception(f"Jira create failed ({resp.status_code}): {resp.text[:300]}")

    issue_key = resp.json()["key"]

    # Build ChromaDB-compatible metadata
    now_str = datetime.now().strftime("%m/%d/%y %I:%M:%S %p")
    metadata = {
        "Ticket #": issue_key,  # Use Jira key as ticket number for new tickets
        "Area": area.upper(),
        "Status": "Open",
        "Root_Cause": "",
        "Resolution": "",
        "Pending_Reason": "",
        "Date_month_year": now_str,
        "Customer Complaint": complaint,
        "jira_key": issue_key,
        "jira_updated": datetime.now().isoformat(),
    }

    return issue_key, metadata


# ── Sync Logic ──────────────────────────────────────────────────────────

def full_sync(limit=0):
    """
    Full sync: Clear ChromaDB completely, then reload all tickets from Jira.
    Use this for the initial migration from CSV → Jira-backed ChromaDB.
    """
    from vector_store import clear_collection, upsert_batch, get_collection

    print("\n" + "=" * 60)
    print("  FULL SYNC: Jira → ChromaDB")
    print("=" * 60)

    # Step 1: Fetch all tickets from Jira
    print("\n[1/3] Fetching tickets from Jira...")
    issues = fetch_all_jira_tickets(limit=limit)

    if not issues:
        print("[WARN] No tickets found in Jira. Nothing to sync.")
        return

    # Step 2: Clear existing ChromaDB data
    print("\n[2/3] Clearing existing ChromaDB collection...")
    clear_collection()

    # Step 3: Parse and upsert in batches
    print(f"\n[3/3] Ingesting {len(issues)} tickets into ChromaDB...")
    batch_ids = []
    batch_docs = []
    batch_metas = []
    total_ingested = 0

    for issue in issues:
        chroma_id, document, metadata = parse_jira_issue(issue)
        batch_ids.append(chroma_id)
        batch_docs.append(document)
        batch_metas.append(metadata)

        if len(batch_ids) >= BATCH_SIZE:
            upsert_batch(batch_ids, batch_docs, batch_metas)
            total_ingested += len(batch_ids)
            print(f"  Ingested {total_ingested}/{len(issues)}...")
            batch_ids, batch_docs, batch_metas = [], [], []

    # Final partial batch
    if batch_ids:
        upsert_batch(batch_ids, batch_docs, batch_metas)
        total_ingested += len(batch_ids)

    collection = get_collection()
    print(f"\n[DONE] Full sync complete. ChromaDB now has {collection.count()} records.")

    # Rebuild BM25 keyword index from the freshly synced ChromaDB data
    from vector_store import rebuild_bm25
    rebuild_bm25()


def incremental_sync():
    """
    Incremental sync: Only update tickets that are new or changed since last sync.
    Compares Jira 'updated' timestamp against 'jira_updated' stored in ChromaDB metadata.
    """
    from vector_store import upsert_batch, get_all_metadata, get_collection

    print("\n" + "=" * 60)
    print("  INCREMENTAL SYNC: Jira → ChromaDB")
    print("=" * 60)

    # Step 1: Fetch all tickets from Jira
    print("\n[1/3] Fetching tickets from Jira...")
    issues = fetch_all_jira_tickets()

    if not issues:
        print("[WARN] No tickets found in Jira.")
        return

    # Step 2: Get existing ChromaDB metadata for comparison
    print("\n[2/3] Loading existing ChromaDB metadata...")
    existing = get_all_metadata()  # {chroma_id: metadata_dict}
    print(f"  ChromaDB has {len(existing)} existing records.")

    # Step 3: Compare and upsert only changed/new tickets
    print("\n[3/3] Comparing and upserting changes...")
    batch_ids = []
    batch_docs = []
    batch_metas = []
    new_count = 0
    updated_count = 0
    skipped_count = 0

    for issue in issues:
        chroma_id, document, metadata = parse_jira_issue(issue)

        if chroma_id not in existing:
            # New ticket
            new_count += 1
            batch_ids.append(chroma_id)
            batch_docs.append(document)
            batch_metas.append(metadata)
        else:
            # Existing: check if updated
            existing_updated = existing[chroma_id].get("jira_updated", "")
            jira_updated = metadata.get("jira_updated", "")

            if jira_updated and jira_updated != existing_updated:
                updated_count += 1
                batch_ids.append(chroma_id)
                batch_docs.append(document)
                batch_metas.append(metadata)
            else:
                skipped_count += 1

        # Flush batch
        if len(batch_ids) >= BATCH_SIZE:
            upsert_batch(batch_ids, batch_docs, batch_metas)
            batch_ids, batch_docs, batch_metas = [], [], []

    # Final partial batch
    if batch_ids:
        upsert_batch(batch_ids, batch_docs, batch_metas)

    collection = get_collection()
    print(f"\n[DONE] Incremental sync complete.")
    print(f"  New:     {new_count}")
    print(f"  Updated: {updated_count}")
    print(f"  Skipped: {skipped_count} (unchanged)")
    print(f"  Total in ChromaDB: {collection.count()}")

    # Rebuild BM25 keyword index only if something actually changed
    if new_count > 0 or updated_count > 0:
        from vector_store import rebuild_bm25
        rebuild_bm25()


# ── CLI ─────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Sync Jira tickets → ChromaDB")
    parser.add_argument("--full", action="store_true", help="Full sync: clear ChromaDB and reload from Jira")
    parser.add_argument("--incremental", action="store_true", help="Incremental sync: only update changed tickets")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of tickets to fetch (0 = all)")
    args = parser.parse_args()

    if not all([JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, PROJECT_KEY]):
        print("[ERROR] Missing Jira env vars. Set JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, JIRA_PROJECT_KEY in .env")
        sys.exit(1)

    # Default to full if neither specified
    if not args.full and not args.incremental:
        print("[INFO] No mode specified. Defaulting to --full.")
        args.full = True

    test_jira_connection()

    if args.full:
        full_sync(limit=args.limit)
    elif args.incremental:
        incremental_sync()


if __name__ == "__main__":
    main()
