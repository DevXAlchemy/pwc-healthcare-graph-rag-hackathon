"""Hybrid retrieval: dense + lexical entry points fused by RRF with graph centrality, then k-hop traversal."""
from __future__ import annotations

import re
from collections import defaultdict
from functools import lru_cache

import numpy as np

from .config import get_settings
from .storage.factory import graph_store


@lru_cache(maxsize=16)
def _lex_index(tenant: str) -> list[tuple[str, str]]:
    ex = graph_store().export(tenant)
    pairs = [(a, n["id"]) for n in ex["nodes"] for a in n.get("aliases", [])]
    return sorted(pairs, key=lambda p: -len(p[0]))


def lexical_entities(tenant: str, query: str) -> list[str]:
    q, found = query.lower(), []
    for alias, nid in _lex_index(tenant):
        if re.search(r"(?<![\w.-])" + re.escape(alias) + r"(?![\w-])", q) and nid not in found:
            found.append(nid)
    return found


def hybrid_seeds(tenant: str, query: str, qvec: np.ndarray, n: int = 5) -> list[str]:
    s, store = get_settings(), graph_store()
    dense = [i for i, _ in store.vector_search(tenant, "entity", qvec, 8)]
    lex = lexical_entities(tenant, query)
    cent = store.centrality(tenant)
    score: dict[str, float] = defaultdict(float)
    for weight, ranked in ((2.0, lex), (1.0, dense)):
        for r, nid in enumerate(ranked, 1):
            score[nid] += weight / (s.rrf_k + r)
    for r, nid in enumerate(sorted(score, key=lambda i: -cent.get(i, 0)), 1):
        score[nid] += 1.0 / (s.rrf_k + r)
    return sorted(score, key=lambda i: -score[i])[:n]


def traverse(tenant: str, seeds: list[str], max_hops: int) -> list[dict]:
    store = graph_store()
    edges: list[dict] = []
    visited = set(seeds)
    frontier = [(sd, sd) for sd in seeds]
    for hop in range(1, max_hops + 1):
        nxt = []
        for node, origin in frontier:
            for e in store.neighbors(tenant, node):
                edges.append({**e, "provenance": [e["provenance"]], "hop": hop, "via": origin})
                other = e["tail"] if e["head"] == node else e["head"]
                if other not in visited:
                    visited.add(other)
                    nxt.append((other, origin))
        frontier = nxt
    return edges
