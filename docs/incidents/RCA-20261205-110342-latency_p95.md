# Root Cause Analysis - latency_p95

- **Time (UTC):** 20261205-110342
- **Trigger:** P95 4225ms > 2500ms; max_hops throttled to 1
- **Observed P95:** 4225 ms
- **Traces analysed:** 20 (no traces in the 3 min before the alert; showing the 20 most recent)

## Stage latency (avg ms)
| Stage | Avg ms |
|---|---|
| retrieve | 2602.9 |
| synthesize | 2267.8 |
| cache_lookup | 114.1 |
| red_team_guard | 0.4 |
| citation_verify | 0.1 |
| finalize | 0.1 |
| sre_gate | 0.0 |
| degraded_response | 0.0 |

## Findings
- Slowest stage: **retrieve**.
- MCP tool timeouts in window: 0.
- Low-faithfulness answers in window: 0.
- Cache hit ratio in window: 0.00%.

## Probable root cause
Latency concentrated in `retrieve` coincident with the `latency_p95` alert.

## Remediation
1. Keep max_hops throttled to 1 until P95 recovers below 60% of the threshold.
2. Scale out replicas / raise store throughput.
3. Warm the semantic cache for frequent formulary queries.
