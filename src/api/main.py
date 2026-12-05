"""FastAPI backend serving the query endpoint, graph explorer data, DAG and ops dashboards."""
from __future__ import annotations

import asyncio
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..agents import observability, rca
from ..agents.sre import SRE
from ..config import get_settings
from ..graph.builder import get_graph
from ..indexing.embeddings import embed
from ..mcp_servers.client import gateway
from ..optimization.pruning import short_id
from ..storage.factory import graph_store, telemetry

UI_DIR = Path(__file__).resolve().parent.parent / "ui"


class QueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    tenant_id: str = "hospital_a"
    max_hops: int | None = Field(None, ge=1, le=3)


def _on_alert(alert: dict) -> None:
    telemetry().write(alert)
    try:
        rca.write_report(alert)
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    gateway.enabled = os.getenv("USE_MCP", "true").lower() == "true"
    await gateway.start()
    await asyncio.to_thread(embed, ["warm-up"], True)
    SRE.on_alert(_on_alert)
    observability._recent.extend(await asyncio.to_thread(telemetry().read, "trace", 500))  # restore dashboard history
    get_graph()
    yield
    await gateway.stop()


app = FastAPI(title="Healthcare Graph RAG", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok", "backend": get_settings().backend, "mcp_sessions": sorted(gateway._sessions), "sre": SRE.snapshot()["state"]}


@app.post("/query")
async def query(body: QueryIn):
    if body.tenant_id not in graph_store().tenants():
        raise HTTPException(404, "unknown tenant")
    t0 = time.perf_counter()
    r = await get_graph().ainvoke({"query": body.query, "tenant": body.tenant_id, "requested_hops": body.max_hops or get_settings().max_hops})
    return {
        "answer": r["answer"], "sources": r.get("sources", []), "blocked": r.get("blocked", False), "block_category": r.get("block_category"),
        "cache_hit": r.get("cache_hit", False), "faithfulness": r.get("faithfulness"), "max_hops": r.get("max_hops"),
        "token_report": r.get("token_report"), "latency_ms": {**r.get("latency_ms", {}), "wall": (time.perf_counter() - t0) * 1000},
        "seeds": r.get("seeds", []), "edges": [{**{k: e[k] for k in ("head", "relation", "tail", "hop")}, "id": short_id(e), "provenance": e["provenance"]} for e in r.get("edges", [])],
    }


@app.get("/graph/{tenant_id}")
async def graph(tenant_id: str):
    if tenant_id not in graph_store().tenants():
        raise HTTPException(404, "unknown tenant")
    return graph_store().export(tenant_id)


@app.get("/tenants")
async def tenants():
    return graph_store().tenants()


@app.get("/dag")
async def dag():
    g = get_graph().get_graph()
    return {"nodes": [n for n in g.nodes], "edges": [{"source": e.source, "target": e.target, "conditional": bool(e.conditional)} for e in g.edges],
            "mermaid": g.draw_mermaid()}


@app.get("/metrics")
async def metrics():
    return {"rolling": observability.rolling(), "sre": SRE.snapshot()}


@app.get("/incidents")
async def incidents():
    import time as _t
    rows = telemetry().read("sre_alert", 50)
    names = sorted(p.name for p in rca.INCIDENT_DIR.glob("*.md")) if rca.INCIDENT_DIR.exists() else []
    items: dict[str, dict] = {}
    for a in rows:  # alert -> its RCA file (named from the alert timestamp and type)
        name = f"RCA-{_t.strftime('%Y%m%d-%H%M%S', _t.gmtime(a['ts']))}-{a['type']}.md"
        items[name] = {"ts": a["ts"], "type": a["type"], "detail": a.get("detail", ""), "p95_ms": a.get("p95_ms"), "report": name if name in names else None}
    for name in names:  # reports whose alert record is no longer in telemetry
        if name not in items:
            m = re.match(r"RCA-(\d{8}-\d{6})-(.+)\.md", name)
            ts = _t.mktime(_t.strptime(m.group(1), "%Y%m%d-%H%M%S")) - _t.timezone if m else 0
            items[name] = {"ts": ts, "type": m.group(2) if m else "unknown", "detail": "", "p95_ms": None, "report": name}
    return {"alerts": rows, "reports": names, "incidents": sorted(items.values(), key=lambda i: -i["ts"])}


@app.get("/incidents/{name}")
async def incident_report(name: str):
    p = rca.INCIDENT_DIR / Path(name).name
    if not p.exists():
        raise HTTPException(404)
    return JSONResponse({"markdown": p.read_text()})


@app.post("/admin/fault")
async def fault(latency_ms: float = 0.0):
    """Fault injection used by SRE/RCA drills."""
    SRE.forced_latency_ms = latency_ms
    return {"forced_latency_ms": latency_ms}


@app.post("/admin/reset")
async def reset():
    SRE.__init__()
    SRE.on_alert(_on_alert)
    return SRE.snapshot()


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)


@app.get("/")
async def index():
    return FileResponse(UI_DIR / "index.html")


app.mount("/static", StaticFiles(directory=UI_DIR), name="static")
