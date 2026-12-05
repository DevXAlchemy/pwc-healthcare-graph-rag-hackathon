"""Steps 4-6: build tenant-partitioned property graph + HNSW indexes at three granularities."""
from __future__ import annotations

from collections import defaultdict

import networkx as nx
import numpy as np

from ..ingestion.models import Chunk, Triple
from ..ingestion.normalizer import EntityResolver
from ..llm import MockChatModel, get_llm
from .embeddings import embed


def _describe(nid: str, label: str, triples: list[Triple], resolver: EntityResolver) -> str:
    facts = [f"{resolver.labels.get(t.head, t.head)} {t.relation.replace('_', ' ').lower()} {resolver.labels.get(t.tail, t.tail)}"
             for t in triples if nid in (t.head, t.tail)]
    return f"{label} ({nid}). " + "; ".join(facts[:8])


def _communities(nodes: dict[str, dict], triples: list[Triple]) -> list[set[str]]:
    g = nx.Graph()
    g.add_nodes_from(nodes)
    g.add_edges_from((t.head, t.tail) for t in triples)
    return [set(c) for c in nx.algorithms.community.greedy_modularity_communities(g) if len(c) > 1]


def _summarize(members: set[str], nodes: dict, triples: list[Triple], resolver: EntityResolver) -> str:
    facts = [f"{resolver.labels.get(t.head, t.head)} {t.relation.replace('_', ' ').lower()} {resolver.labels.get(t.tail, t.tail)}"
             for t in triples if t.head in members and t.tail in members]
    base = "Community facts: " + "; ".join(facts)
    llm = get_llm(0.0)
    if isinstance(llm, MockChatModel):
        return base
    try:
        return llm.invoke("Summarize these clinical relations in 2 sentences, using only the facts given:\n" + base).content
    except Exception:
        return base


def build_tenant(store, tenant: str, chunks: list[Chunk], triples: list[Triple], resolver: EntityResolver) -> dict:
    nodes: dict[str, dict] = {}
    for t in triples:
        for nid in (t.head, t.tail):
            label = resolver.labels.get(nid, nid)
            nodes.setdefault(nid, {"label": label, "type": nid.split(":")[0], "chunks": []})
            if t.provenance not in nodes[nid]["chunks"]:
                nodes[nid]["chunks"].append(t.provenance)  # entity -> chunk pointer
    by_id: dict[str, list[str]] = defaultdict(list)
    for alias, nid in resolver.alias.items():
        by_id[nid].append(alias)
    for nid, n in nodes.items():
        n["aliases"] = sorted(set(by_id.get(nid, []) + [n["label"].lower()]))
        n["description"] = _describe(nid, n["label"], triples, resolver)

    comms = _communities(nodes, triples)
    comm_ids = [f"COMM:{i}" for i in range(len(comms))]
    comm_text = [_summarize(c, nodes, triples, resolver) for c in comms]
    for cid, members in zip(comm_ids, comms):
        for m in members:
            nodes[m].setdefault("communities", []).append(cid)

    ent_ids = list(nodes)
    vectors = {
        "entity": (ent_ids, embed([nodes[i]["description"] for i in ent_ids])),
        "chunk": ([c.chunk_id for c in chunks], embed([c.text for c in chunks])),
    }
    if comms:
        vectors["community"] = (comm_ids, embed(comm_text))
    chunk_rows = [dict(chunk_id=c.chunk_id, doc_id=c.doc_id, header=c.header, text=c.text, tokens=c.tokens, entity_ids=c.entity_ids) for c in chunks]
    edges = [dict(head=t.head, relation=t.relation, tail=t.tail, provenance=t.provenance, weight=t.weight) for t in triples]
    store.write_tenant(tenant, nodes, edges, chunk_rows, vectors)
    return {"tenant": tenant, "nodes": len(nodes), "edges": len(edges), "chunks": len(chunks), "communities": len(comms)}
