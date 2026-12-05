"""Step 4: dense embeddings (BAAI/bge-base-en-v1.5), normalized for cosine similarity."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from ..config import get_settings

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache
def _model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(get_settings().embedding_model)


def embed(texts: list[str], is_query: bool = False) -> np.ndarray:
    if is_query:
        texts = [QUERY_PREFIX + t for t in texts]
    return np.asarray(_model().encode(texts, normalize_embeddings=True, show_progress_bar=False), dtype="float32")
