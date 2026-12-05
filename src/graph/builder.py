"""Cyclic LangGraph StateGraph wiring all nodes and agents."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from . import nodes as n
from .state import RAGState


def build_graph():
    g = StateGraph(RAGState)
    for name in ("red_team_guard", "sre_gate", "cache_lookup", "degraded_response", "retrieve", "synthesize", "citation_verify", "widen", "finalize", "observe"):
        g.add_node(name, getattr(n, name))
    g.add_edge(START, "red_team_guard")
    g.add_conditional_edges("red_team_guard", lambda s: "observe" if s["blocked"] else "sre_gate", {"observe": "observe", "sre_gate": "sre_gate"})
    g.add_edge("sre_gate", "cache_lookup")
    g.add_conditional_edges("cache_lookup", lambda s: "observe" if s["cache_hit"] else ("degraded_response" if s["degraded"] else "retrieve"),
                            {"observe": "observe", "degraded_response": "degraded_response", "retrieve": "retrieve"})
    g.add_edge("degraded_response", "observe")
    g.add_edge("retrieve", "synthesize")
    g.add_edge("synthesize", "citation_verify")
    g.add_conditional_edges("citation_verify", n.after_verify, {"retry": "widen", "finalize": "finalize"})
    g.add_edge("widen", "retrieve")  # cycle: widen hop radius and re-retrieve
    g.add_edge("finalize", "observe")
    g.add_edge("observe", END)
    return g.compile()


GRAPH = None


def get_graph():
    global GRAPH
    if GRAPH is None:
        GRAPH = build_graph()
    return GRAPH
