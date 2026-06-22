"""
BAAI/bge-m3 Embedding Service
==============================
Produces 1024-dim dense vectors + sparse vectors for hybrid search.
Supports both single and batch embedding with automatic retry.
"""

import logging
from dataclasses import dataclass
from typing import Any

import numpy as np
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

EMBEDDING_DIMENSION = 1024


@dataclass
class EmbeddingResult:
    dense: list[float]  # 1024-dim dense vector
    sparse: dict[str, Any] | None = None  # {"indices": [...], "values": [...]}


class EmbeddingService:
    """
    Wraps BAAI/bge-m3 model for multilingual embeddings (Bangla + English).
    Loads model lazily on first call to avoid startup latency.
    """

    def __init__(self):
        self._model = None

    def _load_model(self):
        if self._model is None:
            logger.info("Loading BAAI/bge-m3 model...")
            from FlagEmbedding import BGEM3FlagModel

            self._model = BGEM3FlagModel("BAAI/bge-m3", use_fp16=True)
            logger.info("BGE-M3 model loaded successfully")

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def embed_text(self, text: str) -> EmbeddingResult:
        """Embed a single text, returns dense + sparse vectors."""
        self._load_model()
        output = self._model.encode(
            [text],
            batch_size=1,
            max_length=512,
            return_dense=True,
            return_sparse=True,
        )
        dense = output["dense_vecs"][0].tolist()
        sparse = self._extract_sparse(output["lexical_weights"][0])
        return EmbeddingResult(dense=dense, sparse=sparse)

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def embed_batch(self, texts: list[str], batch_size: int = 32) -> list[EmbeddingResult]:
        """Embed multiple texts efficiently in batches."""
        self._load_model()
        results: list[EmbeddingResult] = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            output = self._model.encode(
                batch,
                batch_size=batch_size,
                max_length=512,
                return_dense=True,
                return_sparse=True,
            )
            for j in range(len(batch)):
                dense = output["dense_vecs"][j].tolist()
                sparse = self._extract_sparse(output["lexical_weights"][j])
                results.append(EmbeddingResult(dense=dense, sparse=sparse))

            logger.debug(f"Embedded batch {i // batch_size + 1}, total: {len(results)}/{len(texts)}")

        return results

    @staticmethod
    def _extract_sparse(lexical_weights: dict) -> dict[str, Any]:
        """Convert BGE-M3 lexical weights to Pinecone sparse vector format."""
        if not lexical_weights:
            return {"indices": [], "values": []}
        indices = [int(k) for k in lexical_weights.keys()]
        values = [float(v) for v in lexical_weights.values()]
        return {"indices": indices, "values": values}

    @property
    def dimension(self) -> int:
        return EMBEDDING_DIMENSION
