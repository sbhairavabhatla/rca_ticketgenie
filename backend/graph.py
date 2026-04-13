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
    top_results: list                   # list of {similarity, metadata}
    similarity: float                   # best match score
    response: str
    status: str  # show_candidates, needs_clarification


# ── Node 1: PII Extraction & Keyword Synthesis ─────────────────

def extraction_node(state: TriageState) -> dict:
    """Strip PII from input, preserve natural language for semantic search."""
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
2. Keep the original complaint phrasing as close to the user's words as possible.
3. Output a single clean sentence describing only the technical issue.

IMPORTANT: Do NOT convert to keywords or comma-separated lists. Preserve the natural language structure of the complaint.

User's latest message: "{state['user_message']}"{history_text}

Output ONLY the cleaned sentence, nothing else."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.2,
        max_tokens=150,
    )

    sanitized = completion.choices[0].message.content.strip()
    return {"sanitized_query": sanitized}


# ── Node 2: Filtered Semantic Search ───────────────────────────

def search_node(state: TriageState) -> dict:
    """Query ChromaDB with sanitized query, return top 6."""
    results = vector_store.search(state["sanitized_query"], state["area"])

    best_similarity = results[0]["similarity"] if results else 0.0

    print(f"[DEBUG] Sanitized query: {state['sanitized_query']}")
    print(f"[DEBUG] Best similarity: {best_similarity}")
    for i, r in enumerate(results[:3]):
        print(f"[DEBUG] Result #{i+1}: sim={r['similarity']}, complaint={r['metadata'].get('Customer Complaint','')[:60]}")

    return {
        "top_results": results,
        "similarity": best_similarity,
    }


# ── Node 3: 2-Tier Decision Router ────────────────────────────

def decision_node(state: TriageState) -> dict:
    """Route based on 60% similarity threshold."""
    score = state["similarity"]

    if score >= 0.60:
        return {"status": "show_candidates"}
    else:
        return {"status": "needs_clarification"}


def route_decision(state: TriageState) -> str:
    """Conditional edge: route to triage summary or clarification node."""
    if state["status"] == "needs_clarification":
        return "clarification_node"
    return "triage_summary_node"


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


# ── Node 5: Triage Summary (AI "Wake Up") ─────────────────────

def triage_summary_node(state: TriageState) -> dict:
    """Review all search results and generate a per-ticket diagnostic summary
    to help the user distinguish between similar complaints."""
    results = state.get("top_results") or []

    # Build a concise summary of each result for the LLM
    ticket_summaries = []
    for i, r in enumerate(results, 1):
        meta = r["metadata"]
        ticket_summaries.append(
            f"- Ticket #{meta.get('Ticket #')}: "
            f"Complaint=\"{meta.get('Customer Complaint')}\", "
            f"Root_Cause=\"{meta.get('Root_Cause')}\", "
            f"Status=\"{meta.get('Status')}\", "
            f"Area=\"{meta.get('Area')}\""
        )

    tickets_block = "\n".join(ticket_summaries)

    prompt = f"""You are a telecom diagnostic AI. The customer reported: "{state['user_message']}"
We found {len(results)} historical tickets that may match:

{tickets_block}

Write a Triage Summary with this exact format:
1. A single opening sentence: "I found [N] related cases. Here's what each one involves:"
2. For EACH ticket, write exactly one sentence: "Ticket [ID] relates to [root cause in plain language] and is currently [Status]."
3. A single closing sentence asking the customer to select the ticket that best matches their situation.

Rules:
- Translate technical root causes into plain, human-friendly language.
- Do NOT add any extra analysis or recommendations.
- Keep each ticket summary to exactly one sentence."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.5,
        max_tokens=400,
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
    graph.add_node("triage_summary_node", triage_summary_node)

    graph.set_entry_point("extraction_node")
    graph.add_edge("extraction_node", "search_node")
    graph.add_edge("search_node", "decision_node")
    graph.add_conditional_edges("decision_node", route_decision, {
        "clarification_node": "clarification_node",
        "triage_summary_node": "triage_summary_node",
    })
    graph.add_edge("clarification_node", END)
    graph.add_edge("triage_summary_node", END)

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
        "top_results": [],
        "similarity": 0.0,
        "response": "",
        "status": "",
    }

    result = triage_graph.invoke(initial_state)

    return {
        "response": result["response"],
        "status": result["status"],
        "similarity": result["similarity"],
        "ticket": result["top_results"][0]["metadata"] if result["top_results"] else None,
        "top_results": result["top_results"],
    }


def generate_breakdown(ticket_metadata: dict, user_message: str) -> str:
    """Generate a Consultant Breakdown for a specific ticket (used by /generate-breakdown).
    Status-aware: Closed/Solved tickets get a proven resolution narrative,
    Open/Pending tickets get a preliminary diagnosis narrative."""
    meta = ticket_metadata
    ticket_status = meta.get("Status", "").strip()

    if ticket_status in ("Closed", "Solved"):
        status_context = f"""This ticket is RESOLVED (Status: {ticket_status}).
Resolution: {meta.get('Resolution')}
Root Cause: {meta.get('Root_Cause')}"""

        prompt = f"""You are a senior telecom consultant providing a Root Cause Analysis. The customer reported: "{user_message}"
Analyzing Ticket #{meta.get('Ticket #')}.

{status_context}

Provide a structured Consultant Breakdown with these exact 3 sections:

**1. Symptom Correlation:** Explain how the customer's complaint maps to the identified issue.
**2. Confirmed Root Cause:** Explain the verified technical root cause in plain language.
**3. Proven Resolution:** Describe the resolution that was successfully applied. Present this as a confirmed fix.

Keep each section to 2-3 sentences. Be professional and clear."""

    else:
        status_context = f"""This ticket is STILL OPEN (Status: {ticket_status}).
Preliminary Root Cause: {meta.get('Root_Cause')}
Pending Reason: {meta.get('Pending_Reason')}"""

        prompt = f"""You are a senior telecom consultant providing a Root Cause Analysis. The customer reported: "{user_message}"
Analyzing Ticket #{meta.get('Ticket #')}.

{status_context}

IMPORTANT: This ticket has NOT been resolved yet. Do NOT present any information as a confirmed fix.

Provide a structured Consultant Breakdown with these exact 3 sections:

**1. Symptom Correlation:** Explain how the customer's complaint maps to the identified issue.
**2. Preliminary Diagnosis:** Present the root cause as an initial assessment that is still under investigation. Use language like "initial analysis suggests" or "the preliminary diagnosis indicates."
**3. Current Status & Next Steps:** Explain why the ticket is still pending ("{meta.get('Pending_Reason')}") and what the customer can expect next. Be transparent that this is still being worked on.

Keep each section to 2-3 sentences. Be professional and clear."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.7,
        max_tokens=400,
    )
    return completion.choices[0].message.content
