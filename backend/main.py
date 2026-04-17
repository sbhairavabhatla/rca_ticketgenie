from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from contextlib import asynccontextmanager
import vector_store
import data_manager
from graph import run_triage, generate_breakdown
from jira_sync import create_jira_ticket
from typing import Optional
import os
from openai import OpenAI
import tempfile


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize data and ChromaDB on startup, then sync with Jira."""
    data_manager.init_tickets_csv()
    data_manager.init_watchlist_csv()
    vector_store.init_collection()

    # Sync ChromaDB with Jira on every startup
    from jira_sync import incremental_sync
    try:
        incremental_sync()
    except Exception as e:
        print(f"[WARN] Jira sync failed on startup: {e}. Using existing ChromaDB data.")

    yield


app = FastAPI(title="RCA Triage Agent", lifespan=lifespan)

# Initialize OpenAI client for Whisper
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174"],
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
    """Create a new ticket in Jira, then sync to ChromaDB."""
    # Step 1: Create in Jira (source of truth)
    jira_key, metadata = create_jira_ticket(
        complaint=req.complaint,
        area=req.area.upper(),
        customer_name=req.customer_name,
        contact_info=req.contact_info,
    )

    # Step 2: Add to ChromaDB so it's searchable immediately
    vector_store.upsert_batch(
        ids=[jira_key],
        documents=[req.complaint],
        metadatas=[metadata],
    )

    return {"success": True, "ticket_id": jira_key}


@app.post("/generate-breakdown")
async def gen_breakdown(req: BreakdownRequest):
    """Generate a Consultant Breakdown for a user-selected ticket."""
    breakdown = generate_breakdown(req.ticket_metadata, req.user_message)
    return {"breakdown": breakdown}


@app.post("/transcribe")
async def transcribe_audio(audio: UploadFile = File(...)):
    """Transcribe audio using OpenAI Whisper API."""
    try:
        # Save the uploaded file temporarily
        with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as temp_audio:
            content = await audio.read()
            temp_audio.write(content)
            temp_audio_path = temp_audio.name
        
        # Transcribe using Whisper
        with open(temp_audio_path, "rb") as audio_file:
            transcript = openai_client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                language="en"
            )
        
        # Clean up temp file
        os.unlink(temp_audio_path)
        
        return {"text": transcript.text}
    
    except Exception as e:
        return {"error": str(e)}, 500
