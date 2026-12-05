"""Observability agent: asynchronous post-execution telemetry + rolling KPI aggregation."""
from __future__ import annotations

import asyncio
import time
from collections import deque

from ..storage.factory import telemetry

_recent: deque[dict] = deque(maxlen=500)


def _emit(trace: dict) -> None:
    telemetry().write(trace)


async def emit_trace(trace: dict) -> None:
    trace = {"kind": "trace", "ts": time.time(), **trace}
    _recent.append(trace)
    await asyncio.to_thread(_emit, trace)  # off the request path


def rolling() -> dict:
    rows = list(_recent)
    if not rows:
        return {"n": 0}
    ok = [r for r in rows if not r.get("blocked")]
    avg = lambda k: round(sum(r.get(k, 0) or 0 for r in ok) / max(len(ok), 1), 4)
    lats = sorted(r["latency_ms"]["total"] for r in rows)
    return {
        "n": len(rows), "blocked": len(rows) - len(ok),
        "p95_ms": round(lats[min(len(lats) - 1, int(0.95 * len(lats)))], 1),
        "cache_hit_ratio": round(sum(1 for r in ok if r.get("cache_hit")) / max(len(ok), 1), 4),
        "faithfulness": avg("faithfulness"), "context_coverage": avg("context_coverage"),
        "token_reduction_pct": avg("token_reduction_pct"), "avg_tokens": avg("llm_tokens"),
    }
