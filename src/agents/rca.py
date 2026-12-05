"""RCA agent: correlates an SRE alert with telemetry and writes a markdown report."""
from __future__ import annotations

import time
from pathlib import Path

from ..config import ROOT
from ..storage.factory import telemetry

INCIDENT_DIR = ROOT / "docs" / "incidents"


def diagnose(alert: dict, window: int = 200, lookback_s: float = 180.0) -> dict:
    """Correlate against traces from the minutes leading up to the alert, not the whole history."""
    ts = alert.get("ts", time.time())
    recent = telemetry().read("trace", window)
    traces = [t for t in recent if ts - lookback_s <= t.get("ts", 0) <= ts + 5]
    fallback = not traces
    if fallback:  # alert fired on stale SRE samples: use the latest traces instead of reporting nothing
        traces = recent[-20:]
    stages: dict[str, list[float]] = {}
    for t in traces:
        for k, v in (t.get("latency_ms") or {}).items():
            stages.setdefault(k, []).append(v)
    avg = {k: sum(v) / len(v) for k, v in stages.items() if k != "total" and v}
    worst = max(avg, key=avg.get) if avg else "unknown"
    mcp_timeouts = sum(1 for t in traces if t.get("mcp_timeout"))
    low_faith = [t for t in traces if t.get("faithfulness", 1) < 0.95 and not t.get("blocked")]
    return {"traces": len(traces), "stage_avg_ms": avg, "worst_stage": worst, "mcp_timeouts": mcp_timeouts, "fallback": fallback,
            "low_faithfulness": len(low_faith), "cache_hit_ratio": sum(1 for t in traces if t.get("cache_hit")) / max(len(traces), 1)}


REMEDIATION = {
    "latency_p95": ["Keep max_hops throttled to 1 until P95 recovers below 60% of the threshold.", "Scale out replicas / raise store throughput.", "Warm the semantic cache for frequent formulary queries."],
    "rate_limit": ["Keep fallback model routing active.", "Add request queueing/backoff; raise provider quota.", "Increase semantic cache TTL to absorb repeats."],
    "circuit_open": ["Inspect upstream dependency health and MCP tool timeouts.", "Breaker half-opens automatically after the reset window; verify a successful probe.", "Roll back recent configuration changes if failures persist."],
}


def write_report(alert: dict, out_dir: Path | None = None) -> Path:
    d = diagnose(alert)
    out_dir = out_dir or INCIDENT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S", time.gmtime(alert.get("ts", time.time())))
    path = out_dir / f"RCA-{ts}-{alert['type']}.md"
    rows = "\n".join(f"| {k} | {v:.1f} |" for k, v in sorted(d["stage_avg_ms"].items(), key=lambda x: -x[1]))
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(REMEDIATION.get(alert["type"], ["Investigate manually."]), 1))
    path.write_text(f"""# Root Cause Analysis - {alert['type']}

- **Time (UTC):** {ts}
- **Trigger:** {alert['detail']}
- **Observed P95:** {alert.get('p95_ms', 0):.0f} ms
- **Traces analysed:** {d['traces']}{' (no traces in the 3 min before the alert; showing the 20 most recent)' if d['fallback'] else ''}

## Stage latency (avg ms)
| Stage | Avg ms |
|---|---|
{rows or '| n/a | n/a |'}

## Findings
- Slowest stage: **{d['worst_stage']}**.
- MCP tool timeouts in window: {d['mcp_timeouts']}.
- Low-faithfulness answers in window: {d['low_faithfulness']}.
- Cache hit ratio in window: {d['cache_hit_ratio']:.2%}.

## Probable root cause
Latency concentrated in `{d['worst_stage']}` coincident with the `{alert['type']}` alert.

## Remediation
{steps}
""")
    latest = INCIDENT_DIR.parent / "RCA_report.md"
    latest.write_text(path.read_text())
    return path
