"""Central configuration: backend selection and the six tunable hyperparameters."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # --- runtime profile -------------------------------------------------
    backend: str = "local"  # local | cloud
    mock_llm: bool = False
    data_dir: Path = ROOT / "data"
    default_tenant: str = "hospital_a"

    # --- LLM ---------------------------------------------------------------
    llm_provider: str = "openrouter"
    openrouter_api_key: str = ""
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "anthropic/claude-sonnet-5.5"
    fallback_model: str = "anthropic/claude-haiku-5.5"

    # --- hyperparameters (1-6) ------------------------------------------------
    chunk_size: int = 500
    chunk_overlap: int = 50
    max_hops: int = Field(2, ge=1, le=3)
    prune_top_k: int = 15
    context_edge_budget: int = 10  # final edges injected into the LLM prompt after semantic re-ranking
    rrf_k: int = 60
    synthesis_temperature: float = 0.0
    extraction_temperature: float = 0.1
    cache_threshold: float = 0.94

    # --- embeddings ----------------------------------------------------------
    embedding_model: str = "BAAI/bge-base-en-v1.5"

    # --- SRE ---------------------------------------------------------------
    sre_p95_threshold_ms: float = 2500.0
    sre_window: int = 50
    breaker_failure_threshold: int = 5
    breaker_reset_seconds: float = 20.0

    # --- cloud backend ---------------------------------------------------------
    blob_connection_string: str = ""
    cosmos_endpoint: str = ""
    cosmos_key: str = ""
    redis_url: str = ""

    @property
    def store_dir(self) -> Path:
        return self.data_dir / "store"

    @property
    def telemetry_dir(self) -> Path:
        return self.data_dir / "telemetry"


@lru_cache
def get_settings() -> Settings:
    return Settings()
