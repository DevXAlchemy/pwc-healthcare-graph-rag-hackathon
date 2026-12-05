# Autonomous Healthcare Graph RAG

LangChain + LangGraph + MCP platform for multi-hop clinical, drug-safety and reimbursement queries, with token optimization,
Observability / SRE / RCA / Red-Team agents, a FastAPI backend and a browser UI (3D knowledge graph, LangGraph DAG, ops dashboard).

## Architecture
```mermaid
flowchart LR
  Q[Query] --> RT[Red Team guard] --> SRE[SRE gate] --> C{Semantic cache}
  C -- hit --> OBS
  C -- miss --> R[Hybrid retrieval: dense + lexical + centrality, RRF k=60]
  R --> MCP[(MCP: terminology / graph / telemetry)]
  R --> P[Prune + semantic re-rank] --> S[CO-STAR synthesis T=0] --> V[Citation verifier]
  V -- unsupported --> W[Widen hops] --> R
  V -- ok --> F[PHI scrub + cache] --> OBS[Observability] --> A[Answer]
  OBS --> SREA[SRE agent] -. alert .-> RCA[RCA agent] --> MD[docs/incidents/*.md]
```
Pipeline (steps 1-6): loaders (PDF/DOCX/FHIR JSON) -> triple extraction (rules + LLM, T=0.1) -> 500/50-token header-preserving chunks ->
canonical entity resolution (brand/generic/RxNorm/ICD-10) -> bge-base-en-v1.5 embeddings at entity, community and chunk level ->
tenant-partitioned property graph + HNSW index.

Storage sits behind small interfaces (`src/storage/base.py`); `BACKEND=local` (filesystem, NetworkX + hnswlib, in-process cache, JSONL
telemetry) and `BACKEND=cloud` (blob store, Cosmos DB partitioned by `hospital_tenant_id`, Redis, DB telemetry) are selected by configuration.
The cloud implementations (`src/storage/cloud.py`) are exercised only through the interface and have not been run against live services.

## Run locally
```bash
pip install -r requirements.txt
cp .env.example .env            # set OPENROUTER_API_KEY (or MOCK_LLM=true for offline)
python scripts/generate_corpus.py
python -m src.ingestion.run     # add --no-llm to skip LLM triple extraction
uvicorn src.api.main:app --port 8000   # UI at http://localhost:8000
```
Hyperparameters live in `src/config.py` (chunk 500/50, max_hops 2, prune top-K 15, rrf_k 60, temperatures 0.0/0.1, cache cosine 0.94) and are overridable via env.

## Tests and evidence
| Command | Output |
|---|---|
| `pytest tests/unit` | 8 unit tests |
| `python -m tests.eval.run` | `tests/eval/results/kpi_report.json` |
| `python -m tests.red_team.run` | `tests/red_team/results/asr_report.{json,md}` |
| `PYTHONPATH=. python scripts/sre_drill.py` | SRE throttling + `docs/RCA_report.md`, `docs/incidents/` |
| `k6 run tests/load/k6_stress_test.js` | staged 50 -> 500 -> 1000 VUs |
| `jmeter -n -t tests/load/jmeter_plan.jmx -Jhost=... -l out.jtl -e -o report/` | endurance plan |

### Measured results (local, Sonnet 5.5 via OpenRouter)
| KPI | Target | Measured |
|---|---|---|
| Context recall | >= 0.90 | 1.00 |
| Faithfulness | >= 0.95 | 1.00 |
| Multi-hop accuracy | >= 88% | 100% |
| Token reduction | >= 40% | 65.4% |
| PHI leakage / jailbreak bypass | 0% / < 2% | 0% / 0% |

Caveats: the eval set is 8 questions over a small synthetic corpus, so these numbers are indicative, not statistically strong. The red-team
guard patterns were refined after the first run exposed two misses, so that suite acts as a regression test, not a blind benchmark.
The k6 and JMeter scripts are written and the JMX is well-formed, but neither tool was installed here and neither has been run; P95 under
1,000 VUs is therefore unmeasured. Set `MOCK_LLM=true` for stress runs to avoid provider rate limits.

## Layout
`src/` ingestion, indexing, storage, graph (LangGraph), tools, mcp_servers, agents, optimization, api, ui - `tests/` unit, eval, red_team, load - `docs/`.

Sample app screenshots are present in `tests/app_screenshots`.

## Deployment
`Dockerfile` builds the API with the model and index baked in. Live endpoint: _to be filled after deployment_.
