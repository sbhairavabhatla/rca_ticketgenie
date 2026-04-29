import os
import json
from typing import TypedDict, Optional
from langgraph.graph import StateGraph, END
from openai import OpenAI
from dotenv import load_dotenv
import vector_store

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


def _has_detailed_resolution(metadata: dict) -> bool:
    """Prefer tickets with both a confirmed root cause and a concrete resolution."""
    return bool((metadata.get("Root_Cause") or "").strip()) and bool((metadata.get("Resolution") or "").strip())


def _prioritize_demo_results(results: list) -> list:
    """Keep the strongest semantic match first and use diagnostic detail as a tiebreaker."""
    return sorted(
        results,
        key=lambda item: (
            -item.get("similarity", 0),
            0 if _has_detailed_resolution(item.get("metadata", {})) else 1,
        ),
    )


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

    prompt = f"""You are a PII removal filter for a telecom support system.

Your ONLY job: remove any PII (names, phone numbers, emails, addresses, account numbers, SSNs) from the user's message.

STRICT RULES:
- ONLY delete PII. Do NOT add, rephrase, expand, or reword anything.
- If the message has no PII, return it EXACTLY as-is, word for word.
- "Bundled Service" → "Bundled Service" (no change, no expansion)
- "My name is John and my internet is slow" → "my internet is slow"
- Do NOT convert to keywords or comma-separated lists.
- Do NOT turn short phrases into full sentences.

User's message: "{state['user_message']}"{history_text}

Output ONLY the PII-stripped text, nothing else."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.2,
        max_tokens=150,
    )

    sanitized = completion.choices[0].message.content.strip()
    return {"sanitized_query": sanitized}


# ── Node 2: Filtered Semantic Search ───────────────────────────

SIMILARITY_THRESHOLD = 0.55


def search_node(state: TriageState) -> dict:
    """Query ChromaDB with sanitized query via hybrid search.
    Only keeps results at or above the similarity threshold (max 6).
    If none pass the threshold, returns empty so clarification is triggered.
    """
    results = vector_store.search(state["sanitized_query"], state["area"])
    results = _prioritize_demo_results(results)

    # Filter to only results that meet the threshold
    filtered = [r for r in results if r.get("similarity", 0.0) >= SIMILARITY_THRESHOLD]

    best_similarity = filtered[0]["similarity"] if filtered else 0.0

    print(f"[DEBUG] Sanitized query: {state['sanitized_query']}")
    print(f"[DEBUG] Total results: {len(results)}, Above {SIMILARITY_THRESHOLD:.0%}: {len(filtered)}")
    for i, r in enumerate(filtered[:3]):
        print(f"[DEBUG] Result #{i+1}: sim={r['similarity']}, rrf={r.get('rrf_score', 'n/a')}, complaint={r['metadata'].get('Customer Complaint','')[:60]}")

    return {
        "top_results": filtered,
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
We searched only against previously resolved tickets in the {state['area']} area, but couldn't find a confident match (best similarity: {state['similarity']:.0%}).{history_text}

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
We found {len(results)} previously resolved tickets that may match:

{tickets_block}

Respond in EXACTLY this JSON format (no markdown, no code fences):
{{
    "overview": "A single sentence that says 'Here are the tickets matching the current issue' followed by a brief comma-separated list of the main root cause themes found across these tickets (e.g. interference, congestion, outdated equipment, external damage), ending with 'Please review the strongest matches below.' Do NOT mention counts or closed/resolved status.",
    "summaries": [
        "Resolved a case involving [issue in plain language]; the confirmed root cause was [root cause in plain language], and the proven fix was [resolution in plain language].",
        ...one entry per ticket in the same order...
    ]
}}

Rules:
- The overview should mention how many resolved cases were found and the main themes.
- Each summary must be exactly one sentence, plain language, no ticket IDs.
- Emphasize confirmed root cause and proven resolution.
- Translate technical details into human-friendly language.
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
In 2 crisp sentences, explain why this resolved ticket is a strong match for the customer's complaint.

[DIAGNOSTIC_FINDINGS]
State the verified technical root cause in plain, direct language. When appropriate, mention which team most likely confirmed the root cause.

[ACTION_PLAN]
Write numbered steps that follow the Incident Lifecycle workflow: (1) Initial Triage & Data Gathering, (2) Technical Root Cause Analysis, (3) Cross-Functional Resolution with the specific technical fix, (4) Verification, (5) Customer Communication. Use 4-5 steps for simple/straightforward resolutions and 6-7 steps for complex multi-team resolutions. Choose the count based on the actual complexity of THIS ticket's root cause and resolution — do NOT pad.

Each step MUST be technically specific and actionable so a new support engineer reading it could repeat the resolution. Include concrete technical details such as: log sources checked (e.g. CMTS logs, OLT alarms, RADIUS auth logs, billing ledger entries), commands or tools used (e.g. ping/traceroute, signal level checks, SNR/MER readings, DOCSIS provisioning, ONT firmware push, RPD reboot, BGP route flap check, OSS/BSS lookups), exact configuration items (e.g. firmware version, VLAN ID, service profile, subscription flag, billing cycle code), and the specific corrective action taken (e.g. "pushed firmware v2.4.1 to ONT via OLT", "updated billing ledger status from PENDING to ACTIVE", "re-provisioned cable modem with correct DOCSIS config file", "replaced damaged fiber strand at splice point"). Avoid generic phrases like "investigated the issue" or "resolved the problem" — always say HOW.

Each step must start with the team or role name followed by a colon. Use ONLY these team names (do NOT prefix with "Tier 1", "Tier 2", "Tier 3"): "Support", "Network Operations", "Engineering", "Field Support", "Provisioning", "Billing", "Revenue Operations", "Service Agent". End with a Service Agent step containing a brief, empathetic customer-communication note explaining the technical root cause in clear terms.

Rules:
- Start each section with the marker on its own line, e.g. "[SYMPTOM_CORRELATION]"
- Keep SYMPTOM_CORRELATION and DIAGNOSTIC_FINDINGS to 1-2 tight sentences each.
- In ACTION_PLAN, use numbered lines exactly like:
1. Support: Pulled CMTS logs and confirmed T3/T4 timeouts on customer's modem MAC.
2. Network Operations: Identified upstream SNR drop to 22 dB on node N-417, indicating ingress noise.
3. Field Support: Dispatched technician who located and replaced a corroded F-connector at the tap.
4. Service Agent: Notified customer that a faulty connector was causing the signal loss and confirmed restored speeds.
- Use 4-5 steps for simple resolutions, 6-7 for complex ones. Do NOT always produce the same count.
- Do NOT use "Tier 1", "Tier 2", or "Tier 3" anywhere. Use only the bare team names listed above.
- Base team ownership and technical actions on this ticket's actual root cause and resolution. Do not invent unrelated work.
- For billing issues prefer Support, Billing, Revenue Operations, Service Agent and reference billing-system specifics (ledger entries, subscription flags, charge codes, proration logic).
- For network/service issues prefer Support, Network Operations, Engineering, Provisioning, Field Support, Service Agent and reference network-layer specifics.
- The final step must be a Service Agent customer-facing message that is transparent and empathetic.
- Do NOT include any other headers or markdown formatting outside the required section markers and numbered steps.
- Be professional, technical, and concrete."""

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
Write numbered steps following the Incident Lifecycle workflow: Initial Triage & Data Gathering → Technical Root Cause Analysis → Cross-Functional Handoff → In-Progress Work → Customer Communication. Use 4-5 steps for simple in-progress cases and 6-7 steps for complex ones. Choose the count based on THIS ticket's actual complexity — do NOT pad.

Each step MUST be technically specific so a new support engineer could continue the work. Include concrete technical details such as: log sources reviewed (CMTS, OLT, RADIUS, billing ledger), tools and diagnostic commands used (signal/SNR readings, traceroute, DOCSIS config check, OSS/BSS lookup), specific configuration items (firmware versions, VLAN, service profile, subscription flag), and the precise corrective action either already taken or planned (e.g. "pushed updated DOCSIS config to modem", "scheduled fiber splice repair at splice point S-12", "awaiting Engineering approval to roll back firmware v3.1.0"). Avoid generic phrases like "investigated the issue" — always say HOW.

Mark already-completed steps in past tense and remaining in-progress / upcoming steps in present or future tense. Reference the pending reason ("{meta.get('Pending_Reason')}") naturally in one of the in-progress steps. Each step must start with the team or role name followed by a colon. Use ONLY these team names (do NOT prefix with "Tier 1", "Tier 2", "Tier 3"): "Support", "Network Operations", "Engineering", "Field Support", "Provisioning", "Billing", "Revenue Operations", "Service Agent". End with a Service Agent customer-update step that is transparent and empathetic about what is still pending.

Rules:
- Start each section with the marker on its own line, e.g. "[SYMPTOM_CORRELATION]"
- Keep SYMPTOM_CORRELATION and DIAGNOSTIC_FINDINGS to 1-2 tight sentences each.
- In ACTION_PLAN, use numbered lines exactly like:
1. Support: Pulled modem logs and confirmed repeated T3 timeouts since 14:22 UTC.
2. Network Operations: Identified ingress noise on upstream channel 3 dropping SNR to 21 dB.
3. Engineering: Currently analyzing whether a recent firmware push (v3.1.0) is contributing; rollback pending change-window approval.
4. Service Agent: Informed customer that the issue is being actively worked and provided an ETA for the next update.
- Use 4-5 steps for simple cases, 6-7 for complex ones.
- Do NOT use "Tier 1", "Tier 2", or "Tier 3" anywhere. Use only the bare team names listed above.
- Base team ownership and technical actions on this ticket's actual root cause and pending reason.
- For network/service issues prefer Support, Network Operations, Engineering, Provisioning, Field Support, Service Agent and reference network-layer specifics.
- For billing issues prefer Support, Billing, Revenue Operations, Service Agent and reference billing-system specifics.
- Do NOT present anything as a confirmed final fix — this ticket is still open.
- Do NOT include any other headers or markdown formatting outside the required section markers and numbered steps.
- Be professional, technical, and concrete."""

    completion = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "system", "content": prompt}],
        temperature=0.7,
        max_tokens=900,
    )
    return completion.choices[0].message.content
