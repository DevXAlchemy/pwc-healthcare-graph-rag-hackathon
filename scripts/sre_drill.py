"""SRE -> RCA drill: inject latency, drive varied queries, confirm hop throttling and an RCA report."""
import json
import sys
import time

from fastapi.testclient import TestClient

from src.agents.sre import SRE
from src.api.main import app

QUESTIONS = [
    "Which enzyme metabolizes Kelmapine?", "Which policy covers prior authorization for Dravolide?",
    "What condition requires a Kelmapine dose adjustment?", "Which drug is contraindicated with Zorvatrin?",
    "What is the CPT code for the policy that applies to Kelmapine?", "Which enzyme does Lumexil inhibit?",
    "What does Pantrecor treat?", "Which condition does Nefrosin treat?",
]

with TestClient(app) as c:
    c.post("/admin/reset")
    c.post("/admin/fault", params={"latency_ms": 3000})
    for q in QUESTIONS:
        r = c.post("/query", json={"query": q, "tenant_id": "hospital_a", "max_hops": 3}).json()
        print(f"{r['latency_ms']['wall']:.0f}ms hops={r['max_hops']} :: {q}")
    time.sleep(1)
    print(json.dumps(c.get("/metrics").json()["sre"], indent=2))
    c.post("/admin/fault", params={"latency_ms": 0})
    print(c.get("/incidents").json()["reports"])
