"""Factory selecting backends from settings."""
from __future__ import annotations

from functools import lru_cache

from ..config import get_settings
from . import local


@lru_cache
def graph_store():
    s = get_settings()
    if s.backend == "cloud":
        from .cloud import CosmosGraphStore
        return CosmosGraphStore(s.cosmos_endpoint, s.cosmos_key)
    return local.LocalGraphStore(s.store_dir / "graph")


@lru_cache
def object_store():
    s = get_settings()
    if s.backend == "cloud":
        from .cloud import BlobObjectStore
        return BlobObjectStore(s.blob_connection_string)
    return local.LocalObjectStore(s.store_dir / "objects")


@lru_cache
def cache():
    s = get_settings()
    if s.redis_url:
        from .cloud import RedisCache
        return RedisCache(s.redis_url)
    return local.LocalCache()


@lru_cache
def telemetry():
    s = get_settings()
    if s.backend == "cloud":
        from .cloud import CosmosTelemetry
        return CosmosTelemetry(s.cosmos_endpoint, s.cosmos_key)
    return local.JsonlTelemetry(s.telemetry_dir)
