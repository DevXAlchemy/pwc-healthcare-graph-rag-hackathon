from __future__ import annotations

from typing import Any, TypedDict


class RAGState(TypedDict, total=False):
    query: str
    qvec: Any
    tenant: str
    requested_hops: int
    max_hops: int
    blocked: bool
    block_category: str | None
    cache_hit: bool
    degraded: bool
    seeds: list[str]
    edges: list[dict]
    labels: dict[str, str]
    context: str
    token_report: dict
    answer: str
    sources: list[str]
    faithfulness: float
    unsupported: list[str]
    loops: int
    llm_tokens: int
    phi_redactions: int
    mcp_timeout: bool
    mcp_used: bool
    latency_ms: dict[str, float]
    trace: dict[str, Any]
