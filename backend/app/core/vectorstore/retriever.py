"""
Retriever Service
==================
Bridges Pinecone query results back to Neon PostgreSQL for full citation data.

Flow:
1. User query → embed with BGE-M3
2. Search Pinecone (hybrid dense+sparse, with metadata filter)
3. Get vector_ids from results
4. Look up document_chunks in Neon by vector_id → join documents → sources
5. Return enriched results with full citation info
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import DocumentChunk, Document, Source
from app.core.vectorstore.embedder import EmbeddingService
from app.core.vectorstore.pinecone_client import (
    PineconeService,
    QueryFilter,
    QueryResult,
    NAMESPACE_GENERAL,
)

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    """A fully enriched retrieval result with citation data."""
    vector_id: str
    score: float
    text: str
    chunk_index: int
    # Citation info from Neon
    document_id: str | None = None
    document_title: str | None = None
    source_org: str | None = None
    source_url: str | None = None
    language: str = "bn"
    topic: str | None = None


class RetrieverService:
    """
    Production retriever that combines Pinecone similarity search
    with Neon PostgreSQL metadata enrichment for citations.
    """

    def __init__(
        self,
        db: AsyncSession,
        embedder: EmbeddingService | None = None,
        pinecone: PineconeService | None = None,
    ):
        self.db = db
        self.embedder = embedder or EmbeddingService()
        self.pinecone = pinecone or PineconeService()

    async def retrieve(
        self,
        query: str,
        top_k: int = 5,
        namespace: str = NAMESPACE_GENERAL,
        filter: QueryFilter | None = None,
        score_threshold: float = 0.65,
        enrich_from_db: bool = True,
    ) -> list[RetrievedChunk]:
        """
        Full retrieval pipeline:
        1. Embed query
        2. Search Pinecone
        3. Optionally enrich with Neon PostgreSQL data
        """
        # 1. Embed the query
        embedding = self.embedder.embed_text(query)

        # 2. Search Pinecone
        results = self.pinecone.query(
            embedding=embedding,
            top_k=top_k,
            namespace=namespace,
            filter=filter,
            score_threshold=score_threshold,
        )

        if not results:
            logger.info("No results above score threshold")
            return []

        # 3. Enrich with database metadata
        if enrich_from_db:
            return await self._enrich_results(results)

        # Return Pinecone-only results
        return [
            RetrievedChunk(
                vector_id=r.vector_id,
                score=r.score,
                text=r.text,
                chunk_index=r.metadata.get("chunk_index", 0),
                source_org=r.metadata.get("source_org"),
                language=r.metadata.get("language", "bn"),
                topic=r.metadata.get("topic"),
            )
            for r in results
        ]

    async def retrieve_multi_namespace(
        self,
        query: str,
        namespaces: list[str],
        top_k: int = 5,
        filter: QueryFilter | None = None,
        score_threshold: float = 0.65,
    ) -> list[RetrievedChunk]:
        """Search across multiple Pinecone namespaces."""
        embedding = self.embedder.embed_text(query)
        results = self.pinecone.query_multi_namespace(
            embedding=embedding,
            namespaces=namespaces,
            top_k=top_k,
            filter=filter,
            score_threshold=score_threshold,
        )
        if not results:
            return []
        return await self._enrich_results(results)

    async def _enrich_results(self, results: list[QueryResult]) -> list[RetrievedChunk]:
        """
        Look up vector_ids in Neon PostgreSQL to get full citation metadata.
        This is the key integration point between Pinecone and PostgreSQL.
        """
        vector_ids = [r.vector_id for r in results]

        # Query PostgreSQL: chunks → documents → sources
        stmt = (
            select(DocumentChunk)
            .options(selectinload(DocumentChunk.document).selectinload(Document.source))
            .where(DocumentChunk.vector_id.in_(vector_ids))
        )
        db_result = await self.db.execute(stmt)
        chunks_by_vector_id = {
            chunk.vector_id: chunk for chunk in db_result.scalars().all()
        }

        enriched: list[RetrievedChunk] = []
        for result in results:
            chunk = chunks_by_vector_id.get(result.vector_id)
            if chunk and chunk.document:
                enriched.append(
                    RetrievedChunk(
                        vector_id=result.vector_id,
                        score=result.score,
                        text=chunk.content,
                        chunk_index=chunk.chunk_index,
                        document_id=str(chunk.document_id),
                        document_title=chunk.document.title,
                        source_org=chunk.document.source.slug if chunk.document.source else None,
                        source_url=chunk.document.source_url,
                        language=chunk.language,
                        topic=chunk.topic,
                    )
                )
            else:
                # Fallback: use Pinecone metadata if DB record missing
                enriched.append(
                    RetrievedChunk(
                        vector_id=result.vector_id,
                        score=result.score,
                        text=result.text,
                        chunk_index=result.metadata.get("chunk_index", 0),
                        source_org=result.metadata.get("source_org"),
                        language=result.metadata.get("language", "bn"),
                        topic=result.metadata.get("topic"),
                    )
                )

        return enriched
