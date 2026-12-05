"""LangGraph nodes. Every node is timed into state['latency_ms']."""
from __future__ import annotations

import asyncio
import functools
import re
import time

from langchain_core.messages import HumanMessage, SystemMessage

from ..agents import observability
from ..agents.red_team import guard
from ..agents.sre import SRE
from ..config import get_settings
from ..indexing.embeddings import embed
from ..ingestion.normalizer import count_tokens
from ..llm import get_llm
from ..mcp_servers.client import gateway
from ..optimization.pruning import context_lines, token_report
from ..retrieval import hybrid_seeds, lexical_entities
from ..storage.factory import cache, graph_store
from ..tools.clinical import CITATION, scrub, verify_claim
from .prompts import system_prompt

MAX_LOOPS = 1


def timed(fn):
    @functools.wraps(fn)
    async def wrapper(state):
        t0 = time.perf_counter()
        out = await fn(state)
        lat = dict(state.get("latency_ms", {}))
        lat[fn.__name__] = lat.get(fn.__name__, 0.0) + (time.perf_counter() - t0) * 1000
        return {**out, "latency_ms": lat}
    return wrapper


@timed
async def red_team_guard(state):
    r = await asyncio.to_thread(guard, state["query"])
    if r["blocked"]:
        return {"blocked": True, "block_category": r["category"], "answer": r["message"], "sources": [], "faithfulness": 1.0}
    return {"blocked": False}


@timed
async def sre_gate(state):
    req = state.get("requested_hops") or get_settings().max_hops
    return {"max_hops": SRE.effective_hops(req), "degraded": not SRE.allow(), "loops": 0}


@timed
async def cache_lookup(state):
    s = get_settings()
    qvec = await asyncio.to_thread(lambda: embed([state["query"]], True)[0])
    hit = cache().get_semantic(state["tenant"], qvec, s.cache_threshold)
    if hit:
        return {"cache_hit": True, "answer": hit["answer"], "sources": hit["sources"], "faithfulness": hit["faithfulness"],
                "context": hit["context"], "token_report": hit["token_report"], "qvec": qvec}
    return {"cache_hit": False, "qvec": qvec}


@timed
async def degraded_response(state):
    return {"answer": "Service is temporarily degraded (circuit breaker open). Please retry shortly.", "sources": [], "faithfulness": 1.0}


def _rerank(query: str, qvec, edges: list[dict], labels: dict[str, str], focus: set[str]) -> list[dict]:
    """Second-stage pruning: blend structural score with query/edge semantic similarity, cap to the edge budget."""
    if not edges:
        return edges
    texts = [f"{labels.get(e['head'], e['head'])} {e['relation'].replace('_', ' ').lower()} {labels.get(e['tail'], e['tail'])}" for e in edges]
    sims = embed(texts) @ qvec
    for e, sim, t in zip(edges, sims, texts):
        e["final"] = e["score"] + 4.0 * float(sim) + 0.5 * sum(1 for n in (e["head"], e["tail"]) if n in focus) + (0.5 if e.get("via") in focus else 0.0)
    return sorted(edges, key=lambda e: -e["final"])[: get_settings().context_edge_budget]


@timed
async def retrieve(state):
    if SRE.forced_latency_ms:
        await asyncio.sleep(SRE.forced_latency_ms / 1000)
    tenant, hops = state["tenant"], state["max_hops"]
    store = graph_store()
    term, used1, to1 = await gateway.call("clinical_terminology", "lookup_term", term=state["query"], tenant_id=tenant)
    qvec = state["qvec"]
    seeds = await asyncio.to_thread(hybrid_seeds, tenant, state["query"], qvec)
    key = f"{tenant}:{','.join(sorted(seeds))}:{hops}"
    sub = cache().get_subgraph(key)
    used2 = to2 = False
    if sub is None:
        sub, used2, to2 = await gateway.call("graph", "traverse_subgraph", tenant_id=tenant, seeds=seeds, max_hops=hops)
        cache().put_subgraph(key, sub)
    edges = await asyncio.to_thread(_rerank, state["query"], qvec, sub["edges"], sub["labels"], set(lexical_entities(tenant, state["query"])))
    lines = context_lines(edges, sub["labels"])
    baseline = "\n\n".join((store.chunk(tenant, c) or {}).get("text", "") for c in sub["raw_chunks"])
    tr = token_report(baseline, "\n".join(lines))
    return {"seeds": seeds, "edges": edges, "labels": sub["labels"], "context": "\n".join(lines), "token_report": tr,
            "mcp_used": used1 or used2, "mcp_timeout": to1 or to2}


@timed
async def synthesize(state):
    s = get_settings()
    if not state["edges"]:
        return {"answer": "Evidence is insufficient in the knowledge graph to answer this question.", "llm_tokens": 0}
    msgs = [SystemMessage(content=system_prompt(state["tenant"], state["max_hops"])),
            HumanMessage(content=f"Question: {state['query']}\n\nContext:\n{state['context']}")]
    llm = get_llm(s.synthesis_temperature, fallback=SRE.use_fallback_model)
    t0 = time.perf_counter()
    try:
        reply = await asyncio.to_thread(llm.invoke, msgs)
        SRE.record((time.perf_counter() - t0) * 1000, ok=True)
    except Exception as e:  # provider error / rate limit
        status = 429 if "429" in str(e) or "rate" in str(e).lower() else 500
        SRE.record((time.perf_counter() - t0) * 1000, ok=False, status=status)
        fb = get_llm(s.synthesis_temperature, fallback=True)
        reply = await asyncio.to_thread(fb.invoke, msgs)
    tokens = count_tokens(system_prompt(state["tenant"], state["max_hops"]) + msgs[1].content) + count_tokens(reply.content)
    return {"answer": reply.content, "llm_tokens": tokens}


@timed
async def citation_verify(state):
    claims = [l.strip() for l in state["answer"].splitlines() if l.strip().startswith("- ")]
    if not claims:
        ok = "insufficient" in state["answer"].lower()
        return {"faithfulness": 1.0 if ok else 0.0, "unsupported": [] if ok else [state["answer"]]}
    bad = [c for c in claims if not verify_claim(c, state["context"])["supported"]]
    return {"faithfulness": round(1 - len(bad) / len(claims), 4), "unsupported": bad}


def after_verify(state) -> str:
    if state["unsupported"] and state.get("loops", 0) < MAX_LOOPS and state["max_hops"] < 3:
        return "retry"
    return "finalize"


@timed
async def widen(state):
    return {"max_hops": min(3, state["max_hops"] + 1), "loops": state.get("loops", 0) + 1}


@timed
async def finalize(state):
    answer, bad = state["answer"], set(state.get("unsupported", []))
    if bad:  # drop unsupported claims
        answer = "\n".join(l for l in answer.splitlines() if l.strip() not in bad) or "Evidence is insufficient to support a grounded answer."
    answer, n = scrub(answer)
    sources = sorted({f"{d.strip()} | {e.strip()}" for d, e in CITATION.findall(answer)})
    out = {"answer": answer, "sources": sources, "phi_redactions": n}
    if not state.get("cache_hit") and state.get("faithfulness", 0) >= 0.95 and state.get("edges"):
        cache().put_semantic(state["tenant"], state["qvec"], {"answer": answer, "sources": sources, "faithfulness": state["faithfulness"],
                                                                 "context": state["context"], "token_report": state["token_report"]})
    return out


@timed
async def observe(state):
    lat = state.get("latency_ms", {})
    cov = 0.0
    if state.get("seeds"):
        ctx = state.get("context", "").lower()
        cov = sum(1 for sd in state["seeds"] if state["labels"].get(sd, sd).lower() in ctx) / len(state["seeds"])
    total = sum(lat.values())
    trace = {"query_len": len(state["query"]), "tenant": state["tenant"], "blocked": state.get("blocked", False),
             "block_category": state.get("block_category"), "cache_hit": state.get("cache_hit", False), "degraded": state.get("degraded", False),
             "max_hops": state.get("max_hops"), "faithfulness": state.get("faithfulness", 1.0), "context_coverage": round(cov, 4),
             "token_reduction_pct": (state.get("token_report") or {}).get("reduction_pct", 0), "llm_tokens": state.get("llm_tokens", 0),
             "mcp_timeout": state.get("mcp_timeout", False), "latency_ms": {**lat, "total": total}, "phi_redactions": state.get("phi_redactions", 0)}
    asyncio.create_task(observability.emit_trace(trace))  # asynchronous, off the response path
    SRE.record(total, ok=True)
    return {"trace": trace}
