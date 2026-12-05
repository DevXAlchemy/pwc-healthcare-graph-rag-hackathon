"""Local backends: filesystem, NetworkX + hnswlib, in-process cache, JSONL telemetry."""
from __future__ import annotations

import json
import pickle
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

import hnswlib
import networkx as nx
import numpy as np


class LocalObjectStore:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def put(self, key: str, data: bytes) -> None:
        p = self.root / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def list(self, prefix: str = "") -> list[str]:
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file() and str(p.relative_to(self.root)).startswith(prefix))


class LocalGraphStore:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self._graphs: dict[str, nx.MultiDiGraph] = {}
        self._chunks: dict[str, dict[str, dict]] = {}
        self._index: dict[tuple[str, str], tuple[hnswlib.Index, list[str]]] = {}
        self._cent: dict[str, dict[str, float]] = {}
        self._lock = threading.Lock()

    def _dir(self, tenant: str) -> Path:
        d = self.root / tenant
        d.mkdir(parents=True, exist_ok=True)
        return d

    def tenants(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir() if (p / "graph.pkl").exists())

    def write_tenant(self, tenant, nodes, edges, chunks, vectors):
        g = nx.MultiDiGraph()
        for nid, attrs in nodes.items():
            g.add_node(nid, **attrs)
        for e in edges:
            g.add_edge(e["head"], e["tail"], relation=e["relation"], provenance=e["provenance"], weight=e.get("weight", 1.0))
        d = self._dir(tenant)
        with open(d / "graph.pkl", "wb") as f:
            pickle.dump({"graph": g, "chunks": {c["chunk_id"]: c for c in chunks}}, f)
        for level, (ids, mat) in vectors.items():
            idx = hnswlib.Index(space="cosine", dim=mat.shape[1])
            idx.init_index(max_elements=max(len(ids), 1), ef_construction=200, M=16)
            idx.add_items(mat, list(range(len(ids))))
            idx.save_index(str(d / f"{level}.hnsw"))
            (d / f"{level}.json").write_text(json.dumps({"ids": ids, "dim": int(mat.shape[1])}))
        self._graphs.pop(tenant, None)
        for k in [k for k in self._index if k[0] == tenant]:
            self._index.pop(k)

    def _load(self, tenant: str):
        if tenant not in self._graphs:
            with self._lock:
                if tenant not in self._graphs:
                    with open(self._dir(tenant) / "graph.pkl", "rb") as f:
                        blob = pickle.load(f)
                    self._graphs[tenant], self._chunks[tenant] = blob["graph"], blob["chunks"]
        return self._graphs[tenant]

    def vector_search(self, tenant, level, qvec, k):
        key = (tenant, level)
        if key not in self._index:
            d = self._dir(tenant)
            meta = json.loads((d / f"{level}.json").read_text())
            idx = hnswlib.Index(space="cosine", dim=meta["dim"])
            idx.load_index(str(d / f"{level}.hnsw"))
            idx.set_ef(max(50, k))
            self._index[key] = (idx, meta["ids"])
        idx, ids = self._index[key]
        labels, dists = idx.knn_query(qvec.reshape(1, -1), k=min(k, len(ids)))
        return [(ids[int(l)], float(1.0 - d)) for l, d in zip(labels[0], dists[0])]

    def neighbors(self, tenant, node_id):
        g = self._load(tenant)
        if node_id not in g:
            return []
        out = [{"head": node_id, "tail": v, **d} for _, v, d in g.out_edges(node_id, data=True)]
        out += [{"head": u, "tail": node_id, **d} for u, _, d in g.in_edges(node_id, data=True)]
        return out

    def node(self, tenant, node_id):
        g = self._load(tenant)
        return {"id": node_id, **g.nodes[node_id]} if node_id in g else None

    def chunk(self, tenant, chunk_id):
        self._load(tenant)
        return self._chunks[tenant].get(chunk_id)

    def centrality(self, tenant):
        if tenant not in self._cent:
            g = self._load(tenant)
            self._cent[tenant] = nx.degree_centrality(nx.Graph(g)) if len(g) else {}
        return self._cent[tenant]

    def export(self, tenant):
        g = self._load(tenant)
        return {
            "nodes": [{"id": n, **a} for n, a in g.nodes(data=True)],
            "links": [{"source": u, "target": v, **d} for u, v, d in g.edges(data=True)],
        }


class LocalCache:
    """Semantic cache (cosine >= threshold) and exact-key subgraph cache with LRU eviction."""

    def __init__(self, max_items: int = 2048):
        self._sem: dict[str, list[tuple[np.ndarray, Any]]] = {}
        self._sub: OrderedDict[str, Any] = OrderedDict()
        self.max_items = max_items
        self._lock = threading.Lock()

    def get_semantic(self, tenant, qvec, threshold):
        with self._lock:
            best, best_s = None, threshold
            for vec, val in self._sem.get(tenant, []):
                s = float(np.dot(vec, qvec))
                if s >= best_s:
                    best, best_s = val, s
            return best

    def put_semantic(self, tenant, qvec, value):
        with self._lock:
            items = self._sem.setdefault(tenant, [])
            items.append((qvec, value))
            del items[:-self.max_items]

    def get_subgraph(self, key):
        with self._lock:
            if key in self._sub:
                self._sub.move_to_end(key)
                return self._sub[key]
            return None

    def put_subgraph(self, key, value):
        with self._lock:
            self._sub[key] = value
            while len(self._sub) > self.max_items:
                self._sub.popitem(last=False)


class JsonlTelemetry:
    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "events.jsonl"
        self._lock = threading.Lock()

    def write(self, record: dict) -> None:
        with self._lock, open(self.path, "a") as f:
            f.write(json.dumps(record, default=str) + "\n")

    def read(self, kind=None, limit=200):
        if not self.path.exists():
            return []
        with open(self.path) as f:
            rows = [json.loads(l) for l in f if l.strip()]
        if kind:
            rows = [r for r in rows if r.get("kind") == kind]
        return rows[-limit:]
