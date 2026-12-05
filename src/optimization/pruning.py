"""Token optimization: subgraph pruning + top-K edge filtering + dedupe."""
from __future__ import annotations

import hashlib

from ..config import get_settings
from ..ingestion.normalizer import count_tokens


def edge_id(e: dict) -> str:
    return f"{e['head']}|{e['relation']}|{e['tail']}"


def short_id(e: dict) -> str:
    """Compact stable edge handle used in citations (resolvable via the edge index returned with each answer)."""
    return "E" + hashlib.sha1(edge_id(e).encode()).hexdigest()[:6]


def prune_edges(edges: list[dict], seeds: list[str], centrality: dict[str, float], top_k: int | None = None) -> list[dict]:
    """Merge duplicate triples, score, and keep the top-K per seed entity."""
    top_k = top_k or get_settings().prune_top_k
    merged: dict[str, dict] = {}
    for e in edges:
        k = edge_id(e)
        if k in merged:
            merged[k]["provenance"] = sorted(set(merged[k]["provenance"]) | set(e["provenance"]))
            merged[k]["hop"] = min(merged[k]["hop"], e["hop"])
        else:
            merged[k] = {**e, "provenance": list(e["provenance"])}
    for e in merged.values():
        e["score"] = e.get("weight", 1.0) / e["hop"] + 0.1 * (centrality.get(e["head"], 0) + centrality.get(e["tail"], 0))
    keep: dict[str, dict] = {}
    for seed in seeds:
        own = [e for e in merged.values() if seed in (e["head"], e["tail"]) or e.get("via") == seed]
        for e in sorted(own, key=lambda x: -x["score"])[:top_k]:
            keep[edge_id(e)] = e
    return sorted(keep.values(), key=lambda x: -x["score"])


def context_lines(edges: list[dict], labels: dict[str, str]) -> list[str]:
    out = []
    for e in edges:
        doc = e["provenance"][0].split("#")[0] if e["provenance"] else "unknown"
        rel = e["relation"].replace("_", " ").lower()
        out.append(f"- {labels.get(e['head'], e['head'])} {rel} {labels.get(e['tail'], e['tail'])} [Source: {doc} | {short_id(e)}]")
    return out


def token_report(baseline_text: str, optimized_text: str) -> dict:
    b, o = count_tokens(baseline_text), count_tokens(optimized_text)
    return {"baseline_tokens": b, "optimized_tokens": o, "reduction_pct": round(100 * (1 - o / b), 2) if b else 0.0}
