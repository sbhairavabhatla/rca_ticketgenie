import pandas as pd
import os
from datetime import datetime

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
ORIGINAL_CSV = os.path.join(DATA_DIR, "Comcast_RCA_Final_Dataset.csv")
TICKETS_CSV = os.path.join(DATA_DIR, "tickets.csv")
WATCHLIST_CSV = os.path.join(DATA_DIR, "watchlist.csv")

TICKET_COLUMNS = [
    "Ticket #", "Customer Complaint", "Date", "Date_month_year", "Time",
    "Received Via", "City", "State", "Zip code", "Status",
    "Filing on Behalf of Someone", "Area", "Root_Cause", "Resolution",
    "Pending_Reason", "Customer_Name", "Contact_Info"
]

WATCHLIST_COLUMNS = [
    "User_Name", "Email", "Phone", "Ticket_ID", "Target_Status", "Timestamp"
]


def init_tickets_csv():
    """Initialize tickets.csv from the original dataset if it doesn't exist.
    Adds Customer_Name and Contact_Info columns."""
    if os.path.exists(TICKETS_CSV):
        return
    df = pd.read_csv(ORIGINAL_CSV)
    df["Customer_Name"] = ""
    df["Contact_Info"] = ""
    df.to_csv(TICKETS_CSV, index=False)


def init_watchlist_csv():
    """Create an empty watchlist.csv with headers if it doesn't exist."""
    if os.path.exists(WATCHLIST_CSV):
        return
    df = pd.DataFrame(columns=WATCHLIST_COLUMNS)
    df.to_csv(WATCHLIST_CSV, index=False)


def load_tickets() -> pd.DataFrame:
    """Load the live tickets database."""
    init_tickets_csv()
    return pd.read_csv(TICKETS_CSV)


def load_original_dataset() -> pd.DataFrame:
    """Load the original dataset for ChromaDB ingestion."""
    return pd.read_csv(ORIGINAL_CSV)


def get_next_ticket_id() -> int:
    """Get the next ticket ID by finding the max and adding 1."""
    df = load_tickets()
    numeric_ids = pd.to_numeric(df["Ticket #"], errors="coerce").dropna()
    return int(numeric_ids.max()) + 1


def append_ticket(customer_name: str, contact_info: str, complaint: str, area: str) -> dict:
    """Create a new ticket with auto-filled defaults and append to tickets.csv."""
    now = datetime.now()
    ticket_id = get_next_ticket_id()

    new_ticket = {
        "Ticket #": ticket_id,
        "Customer Complaint": complaint,
        "Date": now.strftime("%d-%m-%y"),
        "Date_month_year": now.strftime("%d-%b-%y"),
        "Time": now.strftime("%I:%M:%S %p"),
        "Received Via": "Web-Portal",
        "City": "",
        "State": "",
        "Zip code": "",
        "Status": "Open",
        "Filing on Behalf of Someone": "No",
        "Area": area,
        "Root_Cause": "[DRAFT] Initial assessment pending...",
        "Resolution": "N/A (Work in Progress)",
        "Pending_Reason": "Initial Investigation Queued",
        "Customer_Name": customer_name,
        "Contact_Info": contact_info,
    }

    df = pd.DataFrame([new_ticket])
    df.to_csv(TICKETS_CSV, mode="a", header=False, index=False)

    return new_ticket


def append_watchlist(user_name: str, email: str, phone: str, ticket_id: str, target_status: str) -> dict:
    """Add an entry to the watchlist."""
    init_watchlist_csv()
    now = datetime.now()

    entry = {
        "User_Name": user_name,
        "Email": email,
        "Phone": phone,
        "Ticket_ID": ticket_id,
        "Target_Status": target_status,
        "Timestamp": now.isoformat(),
    }

    df = pd.DataFrame([entry])
    df.to_csv(WATCHLIST_CSV, mode="a", header=False, index=False)

    return entry
