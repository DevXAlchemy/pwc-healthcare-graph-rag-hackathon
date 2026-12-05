"""Shared implementations behind the MCP servers (also used as in-process fallback)."""
from __future__ import annotations

import json

from ..config import get_settings
from ..optimization.pruning import prune_edges
from ..retrieval import lexical_entities, traverse
from ..storage.factory import graph_store, telemetry


def lookup_term(term: str, tenant_id: str = "") -> dict:
    tenant_id = tenant_id or get_settings().default_tenant
    ids = lexical_entities(tenant_id, term)
    out = []
    for i in ids:
        n = graph_store().node(tenant_id, i) or {}
        out.append({"id": i, "label": n.get("label"), "type": n.get("type"), "aliases": n.get("aliases", [])})
    return {"term": term, "matches": out}


def traverse_subgraph(tenant_id: str, seeds: list[str], max_hops: int = 2, top_k: int = 15) -> dict:
    store = graph_store()
    edges = prune_edges(traverse(tenant_id, seeds, max(1, min(3, max_hops))), seeds, store.centrality(tenant_id), top_k)
    raw = traverse(tenant_id, seeds, max(1, min(3, max_hops)))
    labels = {n: (store.node(tenant_id, n) or {}).get("label", n) for e in raw for n in (e["head"], e["tail"])}
    return {"edges": edges, "labels": labels, "raw_edge_count": len(raw), "raw_chunks": sorted({p for e in raw for p in e["provenance"]})}


def recent_traces(limit: int = 20) -> list[dict]:
    return telemetry().read("trace", limit)


def incidents(limit: int = 20) -> list[dict]:
    return telemetry().read("sre_alert", limit)


def dumps(o) -> str:
    return json.dumps(o, default=str)
