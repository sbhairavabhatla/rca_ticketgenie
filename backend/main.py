from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from contextlib import asynccontextmanager
import vector_store
import data_manager
from graph import run_triage, generate_breakdown
from typing import Optional


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize data and ChromaDB on startup."""
    data_manager.init_tickets_csv()
    data_manager.init_watchlist_csv()
    vector_store.init_collection()
    vector_store.ingest_csv()
    yield


app = FastAPI(title="RCA Triage Agent", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request Models ──────────────────────────────────────────────

class QueryRequest(BaseModel):
    message: str
    area: str
    conversation_history: Optional[list] = None


class WatchlistRequest(BaseModel):
    user_name: str
    email: str
    phone: str
    ticket_id: str
    target_status: str


class CreateTicketRequest(BaseModel):
    customer_name: str
    contact_info: str
    complaint: str
    area: str


class BreakdownRequest(BaseModel):
    ticket_metadata: dict
    user_message: str


# ── Endpoints ───────────────────────────────────────────────────

@app.post("/query")
async def query_triage(req: QueryRequest):
    """Run the full triage pipeline: extraction → search → decision → response."""
    result = run_triage(req.message, req.area, req.conversation_history)
    return result


@app.post("/add-to-watchlist")
async def add_to_watchlist(req: WatchlistRequest):
    """Add user to the watchlist for an open/pending ticket."""
    entry = data_manager.append_watchlist(
        user_name=req.user_name,
        email=req.email,
        phone=req.phone,
        ticket_id=req.ticket_id,
        target_status=req.target_status,
    )
    return {"success": True, "entry": entry}


@app.post("/create-ticket")
async def create_ticket(req: CreateTicketRequest):
    """Create a new ticket, save to CSV, and sync to ChromaDB."""
    ticket = data_manager.append_ticket(
        customer_name=req.customer_name,
        contact_info=req.contact_info,
        complaint=req.complaint,
        area=req.area.upper(),
    )

    vector_store.add_single(ticket)

    return {"success": True, "ticket_id": ticket["Ticket #"]}


@app.post("/generate-breakdown")
async def gen_breakdown(req: BreakdownRequest):
    """Generate a Consultant Breakdown for a user-selected ticket."""
    breakdown = generate_breakdown(req.ticket_metadata, req.user_message)
    return {"breakdown": breakdown}
