"""End-to-end ingestion: raw docs -> chunks -> triples -> tenant-partitioned index."""
from __future__ import annotations

import json
from pathlib import Path

from ..config import get_settings
from ..indexing.builder import build_tenant
from ..storage.factory import graph_store, object_store
from .chunker import chunk_document
from .extractor import extract
from .loaders import load_tenant_documents
from .normalizer import EntityResolver


def run(source: Path | None = None, use_llm: bool = True) -> list[dict]:
    s = get_settings()
    source = source or s.data_dir / "synthetic"
    reports = []
    for tdir in sorted(p for p in source.iterdir() if p.is_dir()):
        tenant = tdir.name
        for f in tdir.iterdir():  # persist raw documents
            object_store().put(f"raw/{tenant}/{f.name}", f.read_bytes())
        docs = load_tenant_documents(tdir, tenant)
        chunks = [c for d in docs for c in chunk_document(d)]
        resolver = EntityResolver()
        triples = extract(chunks, resolver, use_llm=use_llm)
        rep = build_tenant(graph_store(), tenant, chunks, triples, resolver)
        object_store().put(f"snapshots/{tenant}/graph.json", json.dumps(graph_store().export(tenant)).encode())
        reports.append(rep)
        print(rep)
    return reports


if __name__ == "__main__":
    import sys

    run(use_llm="--no-llm" not in sys.argv)
