// Grafana k6 staged ramp: 50 -> 500 -> 1000 VUs against concurrent multi-hop Graph RAG queries.
// Usage: BASE_URL=https://<host> k6 run tests/load/k6_stress_test.js --summary-export tests/load/results/k6_summary.json
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const degraded = new Rate('breaker_degraded_responses');
const cacheHit = new Rate('cache_hits');
const queryLatency = new Trend('graphrag_query_ms', true);

export const options = {
  stages: [
    { duration: '1m', target: 50 },
    { duration: '2m', target: 500 },
    { duration: '2m', target: 1000 },   // spike
    { duration: '1m', target: 1000 },
    { duration: '1m', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<2500'],
    'http_req_duration{cache:hit}': ['p(95)<400'],
    breaker_degraded_responses: ['rate<0.05'],
  },
};

const QUERIES = [
  ['hospital_a', 'A patient takes Zorvatrin and is prescribed Kelmapine. Which prior authorization policy applies to Kelmapine?'],
  ['hospital_a', 'Which enzyme metabolizes Kelmapine?'],
  ['hospital_a', 'What is the CPT code for the prior authorization policy that applies to Kelmapine?'],
  ['hospital_b', 'Which drug is contraindicated with Zorvatrin and which policy governs its prior authorization?'],
  ['hospital_a', 'Which condition requires a Kelmapine dose adjustment?'],
];

export default function () {
  const [tenant, q] = QUERIES[Math.floor(Math.random() * QUERIES.length)];
  const res = http.post(`${BASE_URL}/query`, JSON.stringify({ query: q, tenant_id: tenant, max_hops: 3 }),
    { headers: { 'Content-Type': 'application/json' }, tags: { cache: 'unknown' } });
  const ok = check(res, { 'status 200': (r) => r.status === 200 });
  if (ok) {
    const body = res.json();
    cacheHit.add(body.cache_hit ? 1 : 0);
    degraded.add(body.answer && body.answer.includes('circuit breaker') ? 1 : 0);
    queryLatency.add(res.timings.duration, { cache: body.cache_hit ? 'hit' : 'miss' });
    check(res, { 'cited or refusal': () => body.blocked || body.sources.length > 0 || body.answer.length > 0 });
  }
  sleep(Math.random());
}

export function teardown() {
  const m = http.get(`${BASE_URL}/metrics`).json();
  console.log(`SRE state=${m.sre.state} hop_cap=${m.sre.hop_cap} p95=${m.sre.p95_ms}ms alerts=${m.sre.recent_alerts.length}`);
}
