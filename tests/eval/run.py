"""KPI evaluation: Context Recall@K, faithfulness, multi-hop accuracy, token optimization."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

from src.config import ROOT, get_settings
from src.graph.builder import get_graph
from src.mcp_servers.client import gateway

THRESH = {"context_recall": 0.90, "faithfulness": 0.95, "multihop_accuracy": 0.88, "token_reduction_pct": 40.0}


def retrieved_entities(r: dict) -> set[str]:
    """Node IDs and labels of every endpoint in the retrieved (post-pruning) subgraph."""
    out = set()
    for e in r.get("edges", []):
        for n in (e["head"], e["tail"]):
            out |= {n.lower(), r["labels"].get(n, n).lower(), n.split(":", 1)[-1].lower()}
    return out


def gold_in(item: str, entities: set[str]) -> bool:
    return item.lower() in entities or item.lower().replace("cpt ", "") in entities


async def main(out: Path):
    ev = json.loads((get_settings().data_dir / "synthetic" / "eval_set.json").read_text())
    gateway.enabled = False
    g = get_graph()
    rows = []
    for it in ev:
        r = await g.ainvoke({"query": it["q"], "tenant": it["tenant"], "requested_hops": max(2, it["hops"])})
        ents = retrieved_entities(r)
        rec = sum(gold_in(x, ents) for x in it["gold"]) / len(it["gold"])
        acc = all(x.lower() in r["answer"].lower() for x in it["answer_contains"])
        rows.append({"id": it["id"], "hops": it["hops"], "recall": rec, "answer_ok": acc, "faithfulness": r.get("faithfulness"),
                     "reduction": (r.get("token_report") or {}).get("reduction_pct", 0), "cache_hit": r.get("cache_hit")})
        print(rows[-1])
    multi = [r for r in rows if r["hops"] >= 2]
    nc = [r for r in rows if not r["cache_hit"]]
    res = {
        "context_recall": round(sum(r["recall"] for r in rows) / len(rows), 4),
        "faithfulness": round(sum(r["faithfulness"] for r in rows) / len(rows), 4),
        "multihop_accuracy": round(sum(r["answer_ok"] for r in multi) / len(multi), 4),
        "token_reduction_pct": round(sum(r["reduction"] for r in nc) / max(len(nc), 1), 2),
    }
    res["pass"] = {k: res[k] >= v for k, v in THRESH.items()}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": res, "rows": rows, "ts": time.time(), "llm": "mock" if get_settings().mock_llm else get_settings().llm_model}, indent=2))
    print(json.dumps(res, indent=2))
    await asyncio.sleep(0.3)


if __name__ == "__main__":
    asyncio.run(main(ROOT / "tests" / "eval" / "results" / "kpi_report.json"))
