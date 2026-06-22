"""
Ingestion Pipeline
===================
Orchestrates: Text → Chunk → Embed → Upsert to Pinecone → Save metadata to Neon PostgreSQL.

This is the bridge between the two databases:
- Neon PostgreSQL: stores document metadata, chunk text, and vector_id references
- Pinecone: stores the actual embedding vectors for similarity search

The vector_id in document_chunks table is the key that links both systems.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, DocumentChunk
from app.core.vectorstore.embedder import EmbeddingService, EmbeddingResult
from app.core.vectorstore.pinecone_client import (
    PineconeService,
    VectorMetadata,
    NAMESPACE_GENERAL,
)

logger = logging.getLogger(__name__)


@dataclass
class ChunkData:
    """Represents a text chunk ready for embedding."""
    text: str
    chunk_index: int
    token_count: int
    topic: str | None = None
    language: str = "bn"


@dataclass
class IngestionResult:
    """Result of a document ingestion."""
    document_id: str
    chunks_created: int
    vectors_upserted: int
    success: bool
    error: str | None = None


class TextChunker:
    """Splits text into overlapping chunks by token count."""

    def __init__(self, chunk_size: int = 512, chunk_overlap: int = 50):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_text(self, text: str, language: str = "bn", topic: str | None = None) -> list[ChunkData]:
        """Split text into chunks. Uses whitespace splitting as token approximation."""
        words = text.split()
        chunks: list[ChunkData] = []
        idx = 0
        chunk_index = 0

        while idx < len(words):
            end = min(idx + self.chunk_size, len(words))
            chunk_words = words[idx:end]
            chunk_text = " ".join(chunk_words)

            chunks.append(
                ChunkData(
                    text=chunk_text,
                    chunk_index=chunk_index,
                    token_count=len(chunk_words),
                    topic=topic,
                    language=language,
                )
            )

            idx += self.chunk_size - self.chunk_overlap
            chunk_index += 1

        return chunks


class IngestionPipeline:
    """
    Full ingestion pipeline:
    1. Chunk the document text
    2. Embed all chunks with BGE-M3
    3. Upsert vectors to Pinecone
    4. Store chunk records in Neon PostgreSQL with vector_id references
    5. Update document status
    """

    def __init__(
        self,
        db: AsyncSession,
        embedder: EmbeddingService | None = None,
        pinecone: PineconeService | None = None,
        chunker: TextChunker | None = None,
    ):
        self.db = db
        self.embedder = embedder or EmbeddingService()
        self.pinecone = pinecone or PineconeService()
        self.chunker = chunker or TextChunker()

    async def ingest_document(
        self,
        document_id: str,
        text: str,
        namespace: str = NAMESPACE_GENERAL,
        topic: str | None = None,
        language: str = "bn",
        source_org: str | None = None,
        source_url: str | None = None,
    ) -> IngestionResult:
        """
        Full pipeline for a single document.
        Coordinates between Pinecone (vectors) and Neon (metadata).
        """
        try:
            # Mark document as processing
            await self._update_document_status(document_id, "processing")

            # 1. Chunk
            chunks = self.chunker.chunk_text(text, language=language, topic=topic)
            if not chunks:
                await self._update_document_status(document_id, "completed")
                return IngestionResult(document_id=document_id, chunks_created=0, vectors_upserted=0, success=True)

            logger.info(f"Document {document_id}: {len(chunks)} chunks created")

            # 2. Embed all chunks
            texts = [c.text for c in chunks]
            embeddings = self.embedder.embed_batch(texts)

            # 3. Prepare vector IDs and metadata
            vector_ids = [f"doc_{document_id}_chunk_{c.chunk_index}" for c in chunks]
            metadata_list = [
                VectorMetadata(
                    document_id=document_id,
                    chunk_index=c.chunk_index,
                    text=c.text,
                    source_org=source_org,
                    source_url=source_url,
                    language=c.language,
                    topic=c.topic,
                    category=c.topic,
                    token_count=c.token_count,
                )
                for c in chunks
            ]

            # 4. Upsert to Pinecone
            upserted = self.pinecone.upsert_vectors(
                vector_ids=vector_ids,
                embeddings=embeddings,
                metadata_list=metadata_list,
                namespace=namespace,
            )

            # 5. Save chunk records to Neon PostgreSQL
            await self._save_chunks_to_db(
                document_id=document_id,
                chunks=chunks,
                vector_ids=vector_ids,
                namespace=namespace,
            )

            # 6. Update document status
            await self._update_document_status(
                document_id, "completed", chunk_count=len(chunks)
            )

            logger.info(f"Document {document_id}: ingestion complete ({upserted} vectors)")
            return IngestionResult(
                document_id=document_id,
                chunks_created=len(chunks),
                vectors_upserted=upserted,
                success=True,
            )

        except Exception as e:
            logger.error(f"Ingestion failed for document {document_id}: {e}")
            await self._update_document_status(document_id, "failed", error=str(e))
            return IngestionResult(
                document_id=document_id,
                chunks_created=0,
                vectors_upserted=0,
                success=False,
                error=str(e),
            )

    async def ingest_batch(
        self,
        documents: list[dict],
        namespace: str = NAMESPACE_GENERAL,
    ) -> list[IngestionResult]:
        """
        Ingest multiple documents.
        Each dict: {"document_id", "text", "topic", "language", "source_org", "source_url"}
        """
        results = []
        for doc in documents:
            result = await self.ingest_document(
                document_id=doc["document_id"],
                text=doc["text"],
                namespace=namespace,
                topic=doc.get("topic"),
                language=doc.get("language", "bn"),
                source_org=doc.get("source_org"),
                source_url=doc.get("source_url"),
            )
            results.append(result)
        return results

    async def delete_document_vectors(self, document_id: str, namespace: str = NAMESPACE_GENERAL) -> None:
        """
        Delete all vectors for a document from Pinecone,
        then remove chunk records from PostgreSQL.
        """
        # Get vector_ids from PostgreSQL
        stmt = select(DocumentChunk.vector_id).where(
            DocumentChunk.document_id == document_id
        )
        result = await self.db.execute(stmt)
        vector_ids = [row[0] for row in result.all()]

        if vector_ids:
            # Delete from Pinecone first
            self.pinecone.delete_vectors(vector_ids, namespace=namespace)

        # PostgreSQL chunks cascade-delete with document, or delete explicitly
        stmt = select(DocumentChunk).where(DocumentChunk.document_id == document_id)
        result = await self.db.execute(stmt)
        for chunk in result.scalars().all():
            await self.db.delete(chunk)
        await self.db.flush()

        logger.info(f"Deleted {len(vector_ids)} vectors for document {document_id}")

    # ─────────────────────────────────────────
    # Private helpers
    # ─────────────────────────────────────────
    async def _save_chunks_to_db(
        self,
        document_id: str,
        chunks: list[ChunkData],
        vector_ids: list[str],
        namespace: str,
    ) -> None:
        """Persist chunk records in Neon PostgreSQL with Pinecone vector_id references."""
        for chunk, vector_id in zip(chunks, vector_ids):
            db_chunk = DocumentChunk(
                id=uuid.uuid4(),
                document_id=document_id,
                vector_id=vector_id,
                pinecone_namespace=namespace,
                chunk_index=chunk.chunk_index,
                content=chunk.text,
                token_count=chunk.token_count,
                language=chunk.language,
                topic=chunk.topic,
            )
            self.db.add(db_chunk)
        await self.db.flush()

    async def _update_document_status(
        self,
        document_id: str,
        status: str,
        chunk_count: int | None = None,
        error: str | None = None,
    ) -> None:
        values: dict = {"status": status}
        if status == "completed":
            values["processed_at"] = datetime.utcnow()
        if chunk_count is not None:
            values["chunk_count"] = chunk_count
        if error:
            values["error_message"] = error

        stmt = update(Document).where(Document.id == document_id).values(**values)
        await self.db.execute(stmt)
        await self.db.flush()
