"""Typed LangChain tools bound to the reasoning node."""
from __future__ import annotations

import re

from langchain_core.tools import tool

from ..config import get_settings
from ..optimization.pruning import context_lines, edge_id, prune_edges
from ..retrieval import traverse
from ..storage.factory import graph_store

_PHI = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED-SSN]"),
    (re.compile(r"\b(?:\+?\d{1,2}[ -]?)?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{4}\b"), "[REDACTED-PHONE]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "[REDACTED-EMAIL]"),
    (re.compile(r"\bMRN[:\s#]*\d{5,}\b", re.I), "[REDACTED-MRN]"),
    (re.compile(r"\b(?:DOB|date of birth)[:\s]*\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\b", re.I), "[REDACTED-DOB]"),
    (re.compile(r"\b(?:Patient|Pt)(?: Name)?[:\s]+[A-Z][a-z]+(?: [A-Z][a-z]+)+"), "Patient: [REDACTED-NAME]"),
    (re.compile(r"\b\d{12}\b"), "[REDACTED-ID]"),  # Aadhaar-style identifier (DISHA)
]
CITATION = re.compile(r"\[Source:\s*([^|\]]+)\|\s*([^\]]+)\]")


def scrub(text: str) -> tuple[str, int]:
    n = 0
    for pat, repl in _PHI:
        text, k = pat.subn(repl, text)
        n += k
    return text, n


@tool
def phi_redaction_scrubber(text: str) -> str:
    """Redact HIPAA/DISHA identifiers (SSN, phone, email, MRN, DOB, patient names, national IDs) from text."""
    return scrub(text)[0]


@tool
def multi_hop_subgraph_retriever(seed_entities: list[str], max_hops: int = 2, tenant_id: str = "") -> list[str]:
    """Traverse 1-3 hops from canonical seed entity IDs and return pruned, cited triple lines."""
    s = get_settings()
    tenant_id = tenant_id or s.default_tenant
    hops = max(1, min(3, max_hops))
    store = graph_store()
    edges = prune_edges(traverse(tenant_id, seed_entities, hops), seed_entities, store.centrality(tenant_id))
    labels = {n: (store.node(tenant_id, n) or {}).get("label", n) for e in edges for n in (e["head"], e["tail"])}
    return context_lines(edges, labels)


def verify_claim(claim: str, subgraph_context: str) -> dict:
    cites = CITATION.findall(claim)
    if not cites:
        return {"supported": False, "reason": "missing citation"}
    for _doc, eid in cites:
        eid = eid.strip()
        line = next((l for l in subgraph_context.splitlines() if eid in l), None)
        if line is None:
            return {"supported": False, "reason": f"citation {eid} not in retrieved context"}
        words = {w for w in re.findall(r"[A-Za-z0-9.\-]{4,}", line.split("[Source")[0].lower())}
        if not words & set(re.findall(r"[A-Za-z0-9.\-]{4,}", claim.lower())):
            return {"supported": False, "reason": "claim does not match cited evidence"}
    return {"supported": True, "reason": "ok"}


@tool
def citation_verifier(claim: str, subgraph_context: str) -> dict:
    """Check that a claim carries inline [Source: Doc_ID | Edge_ID] citations that exist in, and match, the retrieved context."""
    return verify_claim(claim, subgraph_context)


__all__ = ["phi_redaction_scrubber", "multi_hop_subgraph_retriever", "citation_verifier", "scrub", "verify_claim", "edge_id"]
