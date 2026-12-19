"""The business-operations LangGraph (durable, resumable).

    START
     ↓
    lead_received
     ↓
    understand_inquiry ── bad input → END (needs_intervention)
     ↓            └───── spam ───────────────┐
    research_company                          │
     ↓                                        │
    knowledge_lookup                          │
     ↓                                        │
    crm_check                                 │
     ↓                                        ▼
    qualify_lead ────── ignore ───────────► memory_update
     ↓                                        ▲
    draft_response ── no approval needed ─┐   │
     ↓                                    │   │
    approval (interrupt) ── rejected ─────┼───┤
     ↓ approved                           │   │
    crm_update ◄──────────────────────────┘   │
     ↓                                        │
    create_follow_up ── not a meeting lead ───┤
     ↓                                        │
    schedule_meeting ─────────────────────────┘
                                              ↓
                                          completed → END

TEACHING POINT: steps are functions, edges are data flow, conditional edges
are routing functions over typed state. The graph is compiled with a SQLite
checkpointer so a run can pause at `approval` and resume days later.
"""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agents.checkpointer import get_checkpointer
from agents.nodes.approval import approval, route_after_approval
from agents.nodes.completed import completed
from agents.nodes.create_follow_up import create_follow_up, route_after_follow_up
from agents.nodes.crm_check import crm_check
from agents.nodes.crm_update import crm_update
from agents.nodes.draft_response import draft_response, route_after_draft
from agents.nodes.knowledge_lookup import knowledge_lookup
from agents.nodes.lead_received import lead_received
from agents.nodes.memory_update import memory_update
from agents.nodes.qualify_lead import qualify_lead, route_after_qualify
from agents.nodes.research_company import research_company
from agents.nodes.schedule_meeting import schedule_meeting
from agents.nodes.understand_inquiry import route_after_understand, understand_inquiry
from agents.state import STEP_ORDER, OperationsState

GRAPH_NODES = [(name, label) for name, label, _ in STEP_ORDER]

GRAPH_EDGES = [
    ("lead_received", "understand_inquiry", None),
    ("understand_inquiry", "research_company", "email understood"),
    ("understand_inquiry", "qualify_lead", "spam"),
    ("research_company", "knowledge_lookup", None),
    ("knowledge_lookup", "crm_check", None),
    ("crm_check", "qualify_lead", None),
    ("qualify_lead", "draft_response", "worth a reply"),
    ("qualify_lead", "memory_update", "ignore"),
    ("draft_response", "approval", "approval required"),
    ("draft_response", "crm_update", "no approval needed"),
    ("approval", "crm_update", "approved"),
    ("approval", "memory_update", "rejected"),
    ("crm_update", "create_follow_up", None),
    ("create_follow_up", "schedule_meeting", "book meeting"),
    ("create_follow_up", "memory_update", "no meeting"),
    ("schedule_meeting", "memory_update", None),
    ("memory_update", "completed", None),
]


def build_graph() -> StateGraph:
    graph = StateGraph(OperationsState)
    graph.add_node("lead_received", lead_received)
    graph.add_node("understand_inquiry", understand_inquiry)
    graph.add_node("research_company", research_company)
    graph.add_node("knowledge_lookup", knowledge_lookup)
    graph.add_node("crm_check", crm_check)
    graph.add_node("qualify_lead", qualify_lead)
    graph.add_node("draft_response", draft_response)
    graph.add_node("approval", approval)
    graph.add_node("crm_update", crm_update)
    graph.add_node("create_follow_up", create_follow_up)
    graph.add_node("schedule_meeting", schedule_meeting)
    graph.add_node("memory_update", memory_update)
    graph.add_node("completed", completed)

    graph.add_edge(START, "lead_received")
    graph.add_edge("lead_received", "understand_inquiry")
    graph.add_conditional_edges(
        "understand_inquiry",
        route_after_understand,
        {"research_company": "research_company", "qualify_lead": "qualify_lead", "end": END},
    )
    graph.add_edge("research_company", "knowledge_lookup")
    graph.add_edge("knowledge_lookup", "crm_check")
    graph.add_edge("crm_check", "qualify_lead")
    graph.add_conditional_edges(
        "qualify_lead",
        route_after_qualify,
        {"draft_response": "draft_response", "memory_update": "memory_update"},
    )
    graph.add_conditional_edges(
        "draft_response", route_after_draft, {"approval": "approval", "crm_update": "crm_update"}
    )
    graph.add_conditional_edges(
        "approval", route_after_approval, {"crm_update": "crm_update", "memory_update": "memory_update"}
    )
    graph.add_edge("crm_update", "create_follow_up")
    graph.add_conditional_edges(
        "create_follow_up",
        route_after_follow_up,
        {"schedule_meeting": "schedule_meeting", "memory_update": "memory_update"},
    )
    graph.add_edge("schedule_meeting", "memory_update")
    graph.add_edge("memory_update", "completed")
    graph.add_edge("completed", END)
    return graph


_compiled: CompiledStateGraph | None = None


async def get_graph() -> CompiledStateGraph:
    """Compiled graph singleton (with the configured checkpointer)."""
    global _compiled
    if _compiled is None:
        _compiled = build_graph().compile(checkpointer=await get_checkpointer())
    return _compiled


def compile_with(checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    """Compile a *fresh* graph against a given checkpointer (used to prove durable resume)."""
    return build_graph().compile(checkpointer=checkpointer)


def reset_graph() -> None:
    global _compiled
    _compiled = None


def graph_description() -> dict:
    return {
        "nodes": [{"id": nid, "label": label} for nid, label in GRAPH_NODES],
        "edges": [{"source": s, "target": t, "label": label} for s, t, label in GRAPH_EDGES],
    }
