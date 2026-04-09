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
    search_result: Optional[dict]
    similarity: float
    response: str
    status: str  # matched_closed, matched_open, no_match


def search_node(state: TriageState) -> dict:
    """Query ChromaDB with the user's complaint filtered by area."""
    result = vector_store.search(state["user_message"], state["area"])
    return {
        "search_result": result.get("metadata"),
        "similarity": result.get("similarity", 0.0),
    }


def decision_node(state: TriageState) -> dict:
    """Determine ticket status category based on similarity and ticket status."""
    if state["similarity"] < 0.85 or state["search_result"] is None:
        return {"status": "no_match"}

    ticket_status = state["search_result"].get("Status", "").strip()

    if ticket_status in ("Closed", "Solved"):
        return {"status": "matched_closed"}
    else:
        return {"status": "matched_open"}


def response_node(state: TriageState) -> dict:
    """Generate a natural-language response using GPT-4o."""
    status = state["status"]
    result = state["search_result"]
    similarity = state["similarity"]

    if status == "no_match":
        prompt = f"""You are a telecom support AI agent. The customer reported: "{state['user_message']}"
After searching our historical database in the {state['area']} area, no similar issue was found (best match similarity: {similarity:.0%}).

Generate a brief, empathetic response explaining that no matching historical issue was found and suggesting we create a new ticket to investigate their specific problem. Keep it conversational and professional. 2-3 sentences max."""

    elif status == "matched_closed":
        prompt = f"""You are a telecom support AI agent. The customer reported: "{state['user_message']}"
We found a matching historical ticket with {similarity:.0%} confidence.

Ticket #{result.get('Ticket #')} - Status: {result.get('Status')}
Root Cause: {result.get('Root_Cause')}
Resolution: {result.get('Resolution')}

Synthesize a natural, professional response summarizing the root cause and how it was resolved. Speak directly to the customer. Make it clear and easy to understand. 3-4 sentences max."""

    else:  # matched_open
        prompt = f"""You are a telecom support AI agent. The customer reported: "{state['user_message']}"
We found a matching historical ticket with {similarity:.0%} confidence.

Ticket #{result.get('Ticket #')} - Status: {result.get('Status')}
Root Cause: {result.get('Root_Cause')}
Pending Reason: {result.get('Pending_Reason')}

Synthesize a natural, professional response explaining the identified root cause and the current pending status. Let the customer know this is an active investigation and offer them the option to watch this ticket for updates. 3-4 sentences max."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.7,
        max_tokens=300,
    )

    return {"response": completion.choices[0].message.content}


def build_graph():
    """Build and compile the LangGraph triage state machine."""
    graph = StateGraph(TriageState)

    graph.add_node("search_node", search_node)
    graph.add_node("decision_node", decision_node)
    graph.add_node("response_node", response_node)

    graph.set_entry_point("search_node")
    graph.add_edge("search_node", "decision_node")
    graph.add_edge("decision_node", "response_node")
    graph.add_edge("response_node", END)

    return graph.compile()


# Pre-compile the graph
triage_graph = build_graph()


def run_triage(user_message: str, area: str) -> dict:
    """Execute the full triage pipeline and return the result."""
    initial_state = {
        "user_message": user_message,
        "area": area,
        "search_result": None,
        "similarity": 0.0,
        "response": "",
        "status": "",
    }

    result = triage_graph.invoke(initial_state)

    return {
        "response": result["response"],
        "status": result["status"],
        "similarity": result["similarity"],
        "ticket": result["search_result"],
    }
