import os
from typing import TypedDict, Optional
from langgraph.graph import StateGraph, END
from openai import OpenAI
from dotenv import load_dotenv
import vector_store

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


class TriageState(TypedDict):
    user_message: str
    area: str
    conversation_history: list          # [{role, content}, ...]
    sanitized_query: str                # PII-stripped technical keywords
    top_3_results: list                 # list of {similarity, metadata}
    similarity: float                   # best match score
    response: str
    status: str  # exact_match, broad_match, needs_clarification, no_match


# ── Node 1: PII Extraction & Keyword Synthesis ─────────────────

def extraction_node(state: TriageState) -> dict:
    """Strip PII from input, synthesize technical search keywords."""
    history = state.get("conversation_history") or []

    history_text = ""
    if history:
        history_text = "\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in history
        )
        history_text = f"\n\nConversation so far:\n{history_text}"

    prompt = f"""You are a technical data sanitizer for a telecom support system.
The user has reported a problem. Your job:
1. Strip ALL PII (names, phone numbers, emails, addresses, account numbers).
2. Extract ONLY the technical symptoms, hardware, and service issues mentioned.
3. Output 3 to 5 technical search keywords/phrases separated by commas.

User's latest message: "{state['user_message']}"{history_text}

Output ONLY the comma-separated technical keywords, nothing else."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.3,
        max_tokens=100,
    )

    sanitized = completion.choices[0].message.content.strip()
    return {"sanitized_query": sanitized}


# ── Node 2: Filtered Semantic Search ───────────────────────────

def search_node(state: TriageState) -> dict:
    """Query ChromaDB with sanitized query, return top 3."""
    results = vector_store.search(state["sanitized_query"], state["area"])

    best_similarity = results[0]["similarity"] if results else 0.0

    return {
        "top_3_results": results,
        "similarity": best_similarity,
    }


# ── Node 3: 2-Tier Decision Router ────────────────────────────

def decision_node(state: TriageState) -> dict:
    """Route based on 40% similarity threshold."""
    score = state["similarity"]

    if score >= 0.40:
        return {"status": "show_candidates"}
    else:
        return {"status": "needs_clarification"}


def route_decision(state: TriageState) -> str:
    """Conditional edge: route to response or clarification node."""
    if state["status"] == "needs_clarification":
        return "clarification_node"
    return "response_node"


# ── Node 4: Clarification (Tier 3) ────────────────────────────

def clarification_node(state: TriageState) -> dict:
    """Ask the user a clarifying question to narrow the search."""
    history = state.get("conversation_history") or []

    history_text = ""
    if history:
        history_text = "\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in history
        )
        history_text = f"\n\nConversation so far:\n{history_text}"

    prompt = f"""You are a telecom support AI agent. The customer reported: "{state['user_message']}"
We searched for: "{state['sanitized_query']}" in the {state['area']} area but couldn't find a confident match (best similarity: {state['similarity']:.0%}).{history_text}

Ask ONE specific, helpful clarifying question to narrow down their issue. For example, ask about error lights, specific error messages, time of day, or affected devices. Keep it conversational and empathetic. 1-2 sentences max."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.7,
        max_tokens=150,
    )

    return {"response": completion.choices[0].message.content}


# ── Node 5: Response Generation (show_candidates) ─────────────

def response_node(state: TriageState) -> dict:
    """Generate a brief intro message for the candidate cards."""
    prompt = f"""You are a telecom support AI agent. The customer reported: "{state['user_message']}"
We found some related issues in our database. The best match similarity was {state['similarity']:.0%}.

Generate a brief response saying you found a few candidate issues from the historical database and asking the customer to review and select the one that best matches their situation. Keep it to 1-2 sentences, conversational and professional."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.7,
        max_tokens=150,
    )
    return {"response": completion.choices[0].message.content}


# ── Build the Graph ────────────────────────────────────────────

def build_graph():
    """Build and compile the LangGraph triage state machine."""
    graph = StateGraph(TriageState)

    graph.add_node("extraction_node", extraction_node)
    graph.add_node("search_node", search_node)
    graph.add_node("decision_node", decision_node)
    graph.add_node("clarification_node", clarification_node)
    graph.add_node("response_node", response_node)

    graph.set_entry_point("extraction_node")
    graph.add_edge("extraction_node", "search_node")
    graph.add_edge("search_node", "decision_node")
    graph.add_conditional_edges("decision_node", route_decision, {
        "clarification_node": "clarification_node",
        "response_node": "response_node",
    })
    graph.add_edge("clarification_node", END)
    graph.add_edge("response_node", END)

    return graph.compile()


# Pre-compile the graph
triage_graph = build_graph()


def run_triage(user_message: str, area: str, conversation_history: list = None) -> dict:
    """Execute the full triage pipeline and return the result."""
    initial_state = {
        "user_message": user_message,
        "area": area,
        "conversation_history": conversation_history or [],
        "sanitized_query": "",
        "top_3_results": [],
        "similarity": 0.0,
        "response": "",
        "status": "",
    }

    result = triage_graph.invoke(initial_state)

    return {
        "response": result["response"],
        "status": result["status"],
        "similarity": result["similarity"],
        "ticket": result["top_3_results"][0]["metadata"] if result["top_3_results"] else None,
        "top_3_results": result["top_3_results"],
    }


def generate_breakdown(ticket_metadata: dict, user_message: str) -> str:
    """Generate a Consultant Breakdown for a specific ticket (used by /generate-breakdown)."""
    meta = ticket_metadata
    ticket_status = meta.get("Status", "").strip()

    if ticket_status in ("Closed", "Solved"):
        resolution_info = f"Resolution: {meta.get('Resolution')}"
    else:
        resolution_info = f"Pending Reason: {meta.get('Pending_Reason')}"

    prompt = f"""You are a senior telecom consultant providing a Root Cause Analysis. The customer reported: "{user_message}"
Analyzing Ticket #{meta.get('Ticket #')} (Status: {ticket_status}).

Root Cause: {meta.get('Root_Cause')}
{resolution_info}

Provide a structured Consultant Breakdown with these exact 3 sections:

**1. Symptom Correlation:** Explain how the customer's complaint maps to the identified issue.
**2. Probable Root Cause:** Explain the technical root cause in plain language.
**3. Diagnostic Steps:** Describe the resolution applied or the next steps pending.

Keep each section to 2-3 sentences. Be professional and clear."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.7,
        max_tokens=400,
    )
    return completion.choices[0].message.content
