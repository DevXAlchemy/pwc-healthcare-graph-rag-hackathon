"""Cloud backends: blob object store, document DB graph store, Redis cache, DB telemetry.

SDK imports are deferred so the local profile has no dependency on them.
"""
from __future__ import annotations

import json
import pickle
from typing import Any

import numpy as np


class BlobObjectStore:
    def __init__(self, connection_string: str, container: str = "clinical-docs"):
        from azure.storage.blob import BlobServiceClient

        self.client = BlobServiceClient.from_connection_string(connection_string).get_container_client(container)

    def put(self, key, data):
        self.client.upload_blob(key, data, overwrite=True)

    def get(self, key):
        return self.client.download_blob(key).readall()

    def list(self, prefix=""):
        return [b.name for b in self.client.list_blobs(name_starts_with=prefix)]


class CosmosGraphStore:
    """Adjacency lists and embeddings in a container partitioned by /hospital_tenant_id."""

    def __init__(self, endpoint: str, key: str, database: str = "graphrag"):
        from azure.cosmos import CosmosClient, PartitionKey

        db = CosmosClient(endpoint, key).create_database_if_not_exists(database)
        pk = PartitionKey(path="/hospital_tenant_id")
        self.nodes = db.create_container_if_not_exists("nodes", pk)
        self.chunks = db.create_container_if_not_exists("chunks", pk)
        self.vecs = db.create_container_if_not_exists("vectors", pk)

    def tenants(self):
        q = "SELECT DISTINCT VALUE c.hospital_tenant_id FROM c"
        return sorted(self.nodes.query_items(q, enable_cross_partition_query=True))

    def write_tenant(self, tenant, nodes, edges, chunks, vectors):
        adj: dict[str, list] = {n: [] for n in nodes}
        for e in edges:
            adj.setdefault(e["head"], []).append(e)
            adj.setdefault(e["tail"], []).append(e)
        for nid, attrs in nodes.items():
            self.nodes.upsert_item({"id": nid, "hospital_tenant_id": tenant, **attrs, "edges": adj.get(nid, [])})
        for c in chunks:
            self.chunks.upsert_item({**c, "id": c["chunk_id"], "hospital_tenant_id": tenant})
        for level, (ids, mat) in vectors.items():
            for i, v in zip(ids, mat):
                self.vecs.upsert_item({"id": f"{level}:{i}", "ref": i, "level": level, "hospital_tenant_id": tenant, "embedding": v.tolist()})

    def vector_search(self, tenant, level, qvec, k):
        q = ("SELECT TOP @k c.ref, VectorDistance(c.embedding, @v) AS score FROM c WHERE c.level=@l "
             "ORDER BY VectorDistance(c.embedding, @v)")
        params = [{"name": "@k", "value": k}, {"name": "@v", "value": qvec.tolist()}, {"name": "@l", "value": level}]
        return [(r["ref"], float(r["score"])) for r in self.vecs.query_items(q, parameters=params, partition_key=tenant)]

    def node(self, tenant, node_id):
        try:
            d = self.nodes.read_item(node_id, partition_key=tenant)
        except Exception:
            return None
        d.pop("edges", None)
        return d

    def neighbors(self, tenant, node_id):
        try:
            return self.nodes.read_item(node_id, partition_key=tenant).get("edges", [])
        except Exception:
            return []

    def chunk(self, tenant, chunk_id):
        try:
            return self.chunks.read_item(chunk_id, partition_key=tenant)
        except Exception:
            return None

    def centrality(self, tenant):
        q = "SELECT c.id, ARRAY_LENGTH(c.edges) AS deg FROM c"
        rows = list(self.nodes.query_items(q, partition_key=tenant))
        mx = max((r["deg"] for r in rows), default=1) or 1
        return {r["id"]: r["deg"] / mx for r in rows}

    def export(self, tenant):
        rows = list(self.nodes.query_items("SELECT * FROM c", partition_key=tenant))
        links = {(e["head"], e["relation"], e["tail"]): e for r in rows for e in r.get("edges", [])}
        return {"nodes": [{k: v for k, v in r.items() if k != "edges" and not k.startswith("_")} for r in rows],
                "links": [{"source": e["head"], "target": e["tail"], **e} for e in links.values()]}


class RedisCache:
    def __init__(self, url: str):
        import redis

        self.r = redis.Redis.from_url(url)

    def get_semantic(self, tenant, qvec, threshold):
        best, best_s = None, threshold
        for key in self.r.scan_iter(f"sem:{tenant}:*"):
            blob = pickle.loads(self.r.get(key) or b"")
            s = float(np.dot(blob["v"], qvec))
            if s >= best_s:
                best, best_s = blob["val"], s
        return best

    def put_semantic(self, tenant, qvec, value):
        self.r.set(f"sem:{tenant}:{abs(hash(qvec.tobytes()))}", pickle.dumps({"v": qvec, "val": value}), ex=3600)

    def get_subgraph(self, key):
        raw = self.r.get(f"sub:{key}")
        return json.loads(raw) if raw else None

    def put_subgraph(self, key, value):
        self.r.set(f"sub:{key}", json.dumps(value), ex=3600)


class CosmosTelemetry:
    def __init__(self, endpoint: str, key: str, database: str = "graphrag"):
        from azure.cosmos import CosmosClient, PartitionKey

        db = CosmosClient(endpoint, key).create_database_if_not_exists(database)
        self.c = db.create_container_if_not_exists("telemetry", PartitionKey(path="/kind"))

    def write(self, record):
        import uuid

        self.c.upsert_item({"id": str(uuid.uuid4()), "kind": record.get("kind", "trace"), **json.loads(json.dumps(record, default=str))})

    def read(self, kind=None, limit=200):
        q = "SELECT TOP @n * FROM c" + (" WHERE c.kind=@k" if kind else "") + " ORDER BY c._ts DESC"
        params = [{"name": "@n", "value": limit}] + ([{"name": "@k", "value": kind}] if kind else [])
        return list(reversed(list(self.c.query_items(q, parameters=params, enable_cross_partition_query=True))))
