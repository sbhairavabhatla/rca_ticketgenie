import os
import json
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
    is_global_fallback: bool            # True if area search fell back to global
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
    """Query ChromaDB with sanitized query, return top 20 candidates."""
    search_result = vector_store.search(state["sanitized_query"], state["area"])
    results = search_result["results"]
    is_global_fallback = search_result["is_global_fallback"]

    best_similarity = results[0]["similarity"] if results else 0.0

    print(f"[DEBUG] Sanitized query: {state['sanitized_query']}")
    print(f"[DEBUG] Global fallback: {is_global_fallback}")
    print(f"[DEBUG] Best embedding similarity: {best_similarity}")
    for i, r in enumerate(results[:3]):
        print(f"[DEBUG] Result #{i+1}: sim={r['similarity']}, complaint={r['metadata'].get('Customer Complaint','')[:60]}")

    return {
        "top_results": results,
        "similarity": best_similarity,
        "is_global_fallback": is_global_fallback,
    }


# ── Node 2b: LLM Re-ranking (Cross-Encoder) ───────────────────

def rerank_node(state: TriageState) -> dict:
    """Use GPT-4o-mini as a cross-encoder to re-rank the top 20 candidates
    down to 6. Updates similarity with the LLM relevance score."""
    results = state.get("top_results") or []
    if not results:
        return {"top_results": [], "similarity": 0.0}

    ticket_lines = []
    for i, r in enumerate(results, 1):
        meta = r["metadata"]
        ticket_lines.append(
            f'{i}. ID="{meta.get("Ticket #")}", '
            f'Complaint="{meta.get("Customer Complaint")}", '
            f'Root_Cause="{meta.get("Root_Cause")}", '
            f'Status="{meta.get("Status")}", '
            f'Area="{meta.get("Area")}"'
        )

    tickets_block = "\n".join(ticket_lines)

    prompt = f"""You are a Senior Telecom Diagnostic Expert. Evaluate these {len(results)} historical tickets against the user's reported issue.

User issue: "{state['user_message']}"
Sanitized query: "{state['sanitized_query']}"

Tickets:
{tickets_block}

Assign a relevance score (0.0 to 1.0) based on technical root cause alignment, not just superficial word matching.
Return ONLY a JSON object (no markdown, no code fences):
{{"top_6": [{{
  "ticket_id": "...",
  "score": 0.95,
  "reason": "one-sentence justification"
}}, ...]}}

Rules:
- Select exactly 6 tickets (or fewer if less than 6 candidates).
- Order by score descending.
- Score based on how well the root cause explains the user's symptom.
- Output valid JSON only."""

    completion = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.2,
        max_tokens=600,
    )

    try:
        parsed = json.loads(completion.choices[0].message.content.strip())
        top_6 = parsed.get("top_6", [])
    except (json.JSONDecodeError, KeyError):
        # Fallback: take first 6 by embedding similarity
        print("[DEBUG] Re-ranker JSON parse failed, falling back to embedding order")
        top_6_results = results[:6]
        best = top_6_results[0]["similarity"] if top_6_results else 0.0
        return {"top_results": top_6_results, "similarity": best}

    # Build a lookup from ticket_id → original result
    result_map = {}
    for r in results:
        tid = r["metadata"].get("Ticket #", "")
        if tid not in result_map:
            result_map[tid] = r

    reranked = []
    for entry in top_6:
        tid = str(entry.get("ticket_id", ""))
        original = result_map.get(tid)
        if original:
            reranked.append({
                "similarity": round(float(entry.get("score", 0)), 4),
                "metadata": original["metadata"],
                "rerank_reason": entry.get("reason", ""),
            })

    if not reranked:
        # Safety net: if re-ranker returned unknown IDs
        reranked = results[:6]

    best_score = reranked[0]["similarity"] if reranked else 0.0

    print(f"[DEBUG] Re-ranker returned {len(reranked)} tickets, best score: {best_score}")
    for i, r in enumerate(reranked[:3]):
        print(f"[DEBUG] Reranked #{i+1}: score={r['similarity']}, complaint={r['metadata'].get('Customer Complaint','')[:60]}")

    return {
        "top_results": reranked,
        "similarity": best_score,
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
    """Review all search results, generate a general overview AND
    per-ticket one-line summaries injected into each result."""
    results = state.get("top_results") or []

    # Build a concise summary of each result for the LLM
    ticket_lines = []
    for i, r in enumerate(results, 1):
        meta = r["metadata"]
        ticket_lines.append(
            f"{i}. Ticket #{meta.get('Ticket #')}: "
            f"Complaint=\"{meta.get('Customer Complaint')}\", "
            f"Root_Cause=\"{meta.get('Root_Cause')}\", "
            f"Status=\"{meta.get('Status')}\", "
            f"Area=\"{meta.get('Area')}\""
        )

    tickets_block = "\n".join(ticket_lines)

    prompt = f"""You are a telecom diagnostic AI. The customer reported: "{state['user_message']}"
We found {len(results)} historical tickets that may match:

{tickets_block}

Respond in EXACTLY this JSON format (no markdown, no code fences):
{{
  "overview": "A 1-2 sentence general overview of what you found and asking the user to review the tickets below.",
  "summaries": [
    "Relates to [issue in plain language] caused by [root cause in plain language]. Currently [Status].",
    ...one entry per ticket in the same order...
  ]
}}

Rules:
- The overview should mention how many cases were found and the main themes.
- Each summary must be exactly one sentence, plain language, no ticket IDs.
- Translate technical root causes into human-friendly language.
- Output valid JSON only. No extra text."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.5,
        max_tokens=500,
    )

    try:
        parsed = json.loads(completion.choices[0].message.content.strip())
        overview = parsed.get("overview", "")
        summaries = parsed.get("summaries", [])
    except (json.JSONDecodeError, KeyError):
        overview = completion.choices[0].message.content.strip()
        summaries = []

    # Inject per-ticket summaries into the results
    updated_results = []
    for i, r in enumerate(results):
        entry = {**r}
        entry["summary"] = summaries[i] if i < len(summaries) else ""
        updated_results.append(entry)

    return {
        "response": overview,
        "top_results": updated_results,
    }


# ── Build the Graph ────────────────────────────────────────────

def build_graph():
    """Build and compile the LangGraph triage state machine."""
    graph = StateGraph(TriageState)

    graph.add_node("extraction_node", extraction_node)
    graph.add_node("search_node", search_node)
    graph.add_node("rerank_node", rerank_node)
    graph.add_node("decision_node", decision_node)
    graph.add_node("clarification_node", clarification_node)
    graph.add_node("triage_summary_node", triage_summary_node)

    graph.set_entry_point("extraction_node")
    graph.add_edge("extraction_node", "search_node")
    graph.add_edge("search_node", "rerank_node")
    graph.add_edge("rerank_node", "decision_node")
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
        "is_global_fallback": False,
        "response": "",
        "status": "",
    }

    result = triage_graph.invoke(initial_state)

    return {
        "response": result["response"],
        "status": result["status"],
        "similarity": result["similarity"],
        "is_global_fallback": result.get("is_global_fallback", False),
        "sanitized_query": result.get("sanitized_query", ""),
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

Provide a structured Consultant Breakdown using EXACTLY these three section markers on their own lines:

[SYMPTOM_CORRELATION]
Explain how the customer's complaint maps to the identified issue.

[DIAGNOSTIC_FINDINGS]
Explain the verified technical root cause in plain language.

[ACTION_PLAN]
Describe the resolution that was successfully applied. Present this as a confirmed fix.

Rules:
- Start each section with the marker on its own line, e.g. "[SYMPTOM_CORRELATION]"
- Keep each section to 2-3 sentences.
- Do NOT include any other headers, numbering, or markdown formatting.
- Be professional and clear."""

    else:
        status_context = f"""This ticket is STILL OPEN (Status: {ticket_status}).
Preliminary Root Cause: {meta.get('Root_Cause')}
Pending Reason: {meta.get('Pending_Reason')}"""

        prompt = f"""You are a senior telecom consultant providing a Root Cause Analysis. The customer reported: "{user_message}"
Analyzing Ticket #{meta.get('Ticket #')}.

{status_context}

IMPORTANT: This ticket has NOT been resolved yet. Do NOT present any information as a confirmed fix.

Provide a structured Consultant Breakdown using EXACTLY these three section markers on their own lines:

[SYMPTOM_CORRELATION]
Explain how the customer's complaint maps to the identified issue.

[DIAGNOSTIC_FINDINGS]
Present the root cause as an initial assessment that is still under investigation. Use language like "initial analysis suggests" or "the preliminary diagnosis indicates."

[ACTION_PLAN]
Explain why the ticket is still pending ("{meta.get('Pending_Reason')}") and what the customer can expect next. Be transparent that this is still being worked on.

Rules:
- Start each section with the marker on its own line, e.g. "[SYMPTOM_CORRELATION]"
- Keep each section to 2-3 sentences.
- Do NOT include any other headers, numbering, or markdown formatting.
- Be professional and clear."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.7,
        max_tokens=400,
    )
    return completion.choices[0].message.content
