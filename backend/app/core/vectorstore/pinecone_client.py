"""
Pinecone Vector Database Service
=================================
Handles index creation, vector upsert/query/delete with metadata filtering.
Supports hybrid search (dense + sparse) and batch operations with retry.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

from pinecone import Pinecone, ServerlessSpec
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.core.vectorstore.embedder import EmbeddingResult, EMBEDDING_DIMENSION

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# Data Models
# ─────────────────────────────────────────────
@dataclass
class VectorMetadata:
    """Metadata stored alongside each vector in Pinecone."""
    document_id: str
    chunk_index: int
    text: str  # chunk content for retrieval display
    source_org: str | None = None
    source_url: str | None = None
    language: str = "bn"
    topic: str | None = None
    crop: str | None = None
    disease: str | None = None
    category: str | None = None  # crop_cultivation, pest_control, etc.
    token_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in self.__dict__.items() if v is not None}
        return d


@dataclass
class QueryResult:
    """Single result from Pinecone similarity search."""
    vector_id: str
    score: float
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class QueryFilter:
    """Metadata filter for Pinecone queries."""
    language: list[str] | None = None
    source_org: list[str] | None = None
    topic: str | None = None
    crop: str | None = None
    disease: str | None = None
    category: str | None = None

    def to_pinecone_filter(self) -> dict[str, Any] | None:
        conditions = {}
        if self.language:
            conditions["language"] = {"$in": self.language}
        if self.source_org:
            conditions["source_org"] = {"$in": self.source_org}
        if self.topic:
            conditions["topic"] = {"$eq": self.topic}
        if self.crop:
            conditions["crop"] = {"$eq": self.crop}
        if self.disease:
            conditions["disease"] = {"$eq": self.disease}
        if self.category:
            conditions["category"] = {"$eq": self.category}
        return conditions if conditions else None


# ─────────────────────────────────────────────
# Pinecone Service
# ─────────────────────────────────────────────

# Namespace constants
NAMESPACE_CROPS = "crops"
NAMESPACE_DISEASES = "diseases"
NAMESPACE_PESTS = "pests"
NAMESPACE_WEATHER = "weather"
NAMESPACE_POLICY = "policy"
NAMESPACE_MARKET = "market"
NAMESPACE_GENERAL = "general"


class PineconeService:
    """
    Production Pinecone client with:
    - Serverless index creation (1024-dim, cosine)
    - Batch upsert with chunking (max 100 vectors per call)
    - Hybrid query (dense + sparse)
    - Metadata-filtered search
    - Vector deletion by ID or filter
    """

    UPSERT_BATCH_SIZE = 100

    def __init__(self):
        self._client = Pinecone(api_key=settings.PINECONE_API_KEY)
        self._index = None

    @property
    def index(self):
        if self._index is None:
            self._index = self._client.Index(settings.PINECONE_INDEX)
        return self._index

    def ensure_index_exists(self) -> None:
        """Create the index if it doesn't exist. Idempotent."""
        existing = [idx.name for idx in self._client.list_indexes()]
        if settings.PINECONE_INDEX in existing:
            logger.info(f"Index '{settings.PINECONE_INDEX}' already exists")
            return

        logger.info(f"Creating Pinecone index: {settings.PINECONE_INDEX}")
        self._client.create_index(
            name=settings.PINECONE_INDEX,
            dimension=EMBEDDING_DIMENSION,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region="us-east-1"),
        )
        logger.info("Pinecone index created successfully")

    # ─────────────────────────────────────────
    # UPSERT
    # ─────────────────────────────────────────
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=15))
    def upsert_vectors(
        self,
        vector_ids: list[str],
        embeddings: list[EmbeddingResult],
        metadata_list: list[VectorMetadata],
        namespace: str = NAMESPACE_GENERAL,
    ) -> int:
        """
        Upsert vectors in batches of 100 (Pinecone limit).
        Returns total number of vectors upserted.
        """
        if not (len(vector_ids) == len(embeddings) == len(metadata_list)):
            raise ValueError("vector_ids, embeddings, and metadata_list must have equal length")

        total_upserted = 0
        for i in range(0, len(vector_ids), self.UPSERT_BATCH_SIZE):
            batch_ids = vector_ids[i : i + self.UPSERT_BATCH_SIZE]
            batch_embeddings = embeddings[i : i + self.UPSERT_BATCH_SIZE]
            batch_metadata = metadata_list[i : i + self.UPSERT_BATCH_SIZE]

            vectors = []
            for vid, emb, meta in zip(batch_ids, batch_embeddings, batch_metadata):
                record = {
                    "id": vid,
                    "values": emb.dense,
                    "metadata": meta.to_dict(),
                }
                if emb.sparse:
                    record["sparse_values"] = emb.sparse
                vectors.append(record)

            self.index.upsert(vectors=vectors, namespace=namespace)
            total_upserted += len(vectors)
            logger.debug(f"Upserted batch: {total_upserted}/{len(vector_ids)}")

        logger.info(f"Upserted {total_upserted} vectors to namespace '{namespace}'")
        return total_upserted

    # ─────────────────────────────────────────
    # QUERY
    # ─────────────────────────────────────────
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
    def query(
        self,
        embedding: EmbeddingResult,
        top_k: int = 5,
        namespace: str = NAMESPACE_GENERAL,
        filter: QueryFilter | None = None,
        score_threshold: float = 0.0,
    ) -> list[QueryResult]:
        """
        Hybrid similarity search with optional metadata filtering.
        Returns results sorted by score descending.
        """
        query_params: dict[str, Any] = {
            "vector": embedding.dense,
            "top_k": top_k,
            "namespace": namespace,
            "include_metadata": True,
        }

        if embedding.sparse:
            query_params["sparse_vector"] = embedding.sparse

        if filter:
            pinecone_filter = filter.to_pinecone_filter()
            if pinecone_filter:
                query_params["filter"] = pinecone_filter

        response = self.index.query(**query_params)

        results = []
        for match in response.matches:
            if match.score < score_threshold:
                continue
            results.append(
                QueryResult(
                    vector_id=match.id,
                    score=match.score,
                    text=match.metadata.get("text", ""),
                    metadata=match.metadata,
                )
            )

        logger.debug(f"Query returned {len(results)} results (threshold={score_threshold})")
        return results

    def query_multi_namespace(
        self,
        embedding: EmbeddingResult,
        namespaces: list[str],
        top_k: int = 5,
        filter: QueryFilter | None = None,
        score_threshold: float = 0.0,
    ) -> list[QueryResult]:
        """Query across multiple namespaces and merge results by score."""
        all_results: list[QueryResult] = []
        for ns in namespaces:
            results = self.query(
                embedding=embedding,
                top_k=top_k,
                namespace=ns,
                filter=filter,
                score_threshold=score_threshold,
            )
            all_results.extend(results)

        all_results.sort(key=lambda r: r.score, reverse=True)
        return all_results[:top_k]

    # ─────────────────────────────────────────
    # DELETE
    # ─────────────────────────────────────────
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def delete_vectors(self, vector_ids: list[str], namespace: str = NAMESPACE_GENERAL) -> None:
        """Delete vectors by IDs."""
        if not vector_ids:
            return
        # Pinecone allows max 1000 IDs per delete call
        for i in range(0, len(vector_ids), 1000):
            batch = vector_ids[i : i + 1000]
            self.index.delete(ids=batch, namespace=namespace)
        logger.info(f"Deleted {len(vector_ids)} vectors from namespace '{namespace}'")

    def delete_by_metadata(self, filter: dict[str, Any], namespace: str = NAMESPACE_GENERAL) -> None:
        """Delete all vectors matching a metadata filter."""
        self.index.delete(filter=filter, namespace=namespace)
        logger.info(f"Deleted vectors by filter in namespace '{namespace}'")

    # ─────────────────────────────────────────
    # STATS
    # ─────────────────────────────────────────
    def get_stats(self) -> dict[str, Any]:
        """Get index statistics (vector count per namespace)."""
        return self.index.describe_index_stats().to_dict()
