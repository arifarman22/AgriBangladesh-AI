"""
Document Ingestion Pipeline (Orchestrator)
============================================
Full end-to-end pipeline:

  Source Website → Scrape → PDF Extract → Clean → Dedup Check →
  Metadata Tag → Chunk → Embed → Upsert Pinecone → Save Neon PostgreSQL

Coordinates all sub-modules into a single callable pipeline.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, Source
from app.core.ingestion.scrapers import BaseScraper, ScrapedDocument, SourceOrg
from app.core.ingestion.scrapers.sources import get_scraper, SCRAPER_REGISTRY
from app.core.ingestion.pdf_extractor import PDFExtractor
from app.core.ingestion.text_cleaner import TextCleaner
from app.core.ingestion.metadata_tagger import MetadataTagger, DocumentTags
from app.core.ingestion.dedup import DeduplicationService
from app.core.vectorstore.ingestion import IngestionPipeline as VectorIngestion
from app.core.vectorstore.pinecone_client import NAMESPACE_GENERAL

logger = logging.getLogger(__name__)


@dataclass
class PipelineStats:
    """Statistics from a pipeline run."""
    source: str
    total_discovered: int = 0
    total_scraped: int = 0
    duplicates_skipped: int = 0
    low_quality_skipped: int = 0
    successfully_ingested: int = 0
    failed: int = 0
    total_chunks: int = 0

    def summary(self) -> str:
        return (
            f"[{self.source}] Discovered: {self.total_discovered}, "
            f"Scraped: {self.total_scraped}, Duplicates: {self.duplicates_skipped}, "
            f"Low Quality: {self.low_quality_skipped}, Ingested: {self.successfully_ingested}, "
            f"Failed: {self.failed}, Chunks: {self.total_chunks}"
        )


# Map categories to Pinecone namespaces
CATEGORY_TO_NAMESPACE = {
    "crop_cultivation": "crops",
    "pest_control": "pests",
    "disease_management": "diseases",
    "climate_adaptation": "weather",
    "policy": "policy",
    "market_price": "market",
}


class DocumentIngestionPipeline:
    """
    Production ingestion pipeline that:
    1. Scrapes documents from configured sources
    2. Extracts text from PDFs and HTML
    3. Cleans and normalizes text
    4. Deduplicates against existing documents
    5. Auto-tags with metadata (crop, disease, category)
    6. Chunks, embeds, and stores in Pinecone + Neon PostgreSQL
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self.pdf_extractor = PDFExtractor()
        self.text_cleaner = TextCleaner()
        self.metadata_tagger = MetadataTagger()
        self.dedup = DeduplicationService(db)
        self.vector_ingestion = VectorIngestion(db)

    async def run_source(self, source_org: SourceOrg, max_pages: int = 10) -> PipelineStats:
        """Run full pipeline for a single source."""
        stats = PipelineStats(source=source_org.value)
        scraper = get_scraper(source_org)

        try:
            # 1. Discover and scrape
            documents = await scraper.scrape_all(max_pages=max_pages)
            stats.total_discovered = len(documents)
            stats.total_scraped = len(documents)

            # 2. Process each document
            for doc in documents:
                try:
                    result = await self._process_document(doc)
                    if result == "duplicate":
                        stats.duplicates_skipped += 1
                    elif result == "low_quality":
                        stats.low_quality_skipped += 1
                    elif result == "success":
                        stats.successfully_ingested += 1
                    else:
                        stats.failed += 1
                except Exception as e:
                    logger.error(f"[{source_org}] Document failed: {doc.url} - {e}")
                    stats.failed += 1

        finally:
            await scraper.close()

        logger.info(stats.summary())
        return stats

    async def run_all_sources(self, max_pages: int = 10) -> list[PipelineStats]:
        """Run pipeline for all registered sources."""
        all_stats = []
        for source_org in SCRAPER_REGISTRY.keys():
            stats = await self.run_source(source_org, max_pages=max_pages)
            all_stats.append(stats)
        return all_stats

    async def ingest_uploaded_pdf(
        self,
        pdf_bytes: bytes,
        title: str,
        source_org: str = "manual",
        language: str = "bn",
    ) -> str:
        """Ingest a user-uploaded PDF directly."""
        # Extract text
        text = self.pdf_extractor.extract(pdf_bytes)
        text = self.text_cleaner.clean(text)

        if not self.text_cleaner.is_quality_content(text):
            raise ValueError("PDF content too short or low quality after extraction")

        # Create document record
        doc_id = str(uuid.uuid4())
        content_hash = DeduplicationService.compute_hash(text)

        # Check dedup
        if await self.dedup.is_duplicate_hash(text):
            raise ValueError("Document already exists (duplicate content)")

        # Tag
        tags = self.metadata_tagger.tag(text, language=language)
        namespace = self._resolve_namespace(tags)

        # Save document to Neon
        db_doc = Document(
            id=doc_id,
            title=title,
            source_type="pdf",
            language=language,
            file_hash=content_hash,
            status="processing",
            metadata_=tags.to_dict(),
        )
        self.db.add(db_doc)
        await self.db.flush()

        # Chunk + embed + upsert
        result = await self.vector_ingestion.ingest_document(
            document_id=doc_id,
            text=text,
            namespace=namespace,
            topic=tags.primary_topic,
            language=language,
            source_org=source_org,
        )

        if not result.success:
            raise RuntimeError(f"Ingestion failed: {result.error}")

        return doc_id

    async def _process_document(self, doc: ScrapedDocument) -> str:
        """Process a single scraped document through the full pipeline."""

        # 1. Extract text
        if doc.content_type == "pdf" and doc.file_bytes:
            text = self.pdf_extractor.extract(doc.file_bytes)
        elif doc.raw_content:
            text = doc.raw_content
        else:
            return "failed"

        # 2. Clean
        text = self.text_cleaner.clean(text)

        # 3. Quality check
        if not self.text_cleaner.is_quality_content(text):
            return "low_quality"

        # 4. Dedup
        if await self.dedup.is_duplicate(doc.url, text):
            return "duplicate"

        # 5. Tag metadata
        detected_lang = self.metadata_tagger.detect_language(text)
        language = detected_lang or doc.language
        tags = self.metadata_tagger.tag(text, language=language)

        # 6. Determine namespace
        namespace = self._resolve_namespace(tags)

        # 7. Create document record in Neon PostgreSQL
        doc_id = str(uuid.uuid4())
        content_hash = DeduplicationService.compute_hash(text)

        db_doc = Document(
            id=doc_id,
            title=doc.title,
            source_url=doc.url,
            source_type=doc.content_type,
            language=language,
            file_hash=content_hash,
            status="processing",
            metadata_=tags.to_dict(),
        )
        self.db.add(db_doc)
        await self.db.flush()

        # 8. Chunk → Embed → Upsert to Pinecone + save chunks to Neon
        result = await self.vector_ingestion.ingest_document(
            document_id=doc_id,
            text=text,
            namespace=namespace,
            topic=tags.primary_topic,
            language=language,
            source_org=doc.source_org.value,
            source_url=doc.url,
        )

        return "success" if result.success else "failed"

    def _resolve_namespace(self, tags: DocumentTags) -> str:
        """Map document tags to Pinecone namespace."""
        if tags.primary_topic and tags.primary_topic in CATEGORY_TO_NAMESPACE:
            return CATEGORY_TO_NAMESPACE[tags.primary_topic]
        if tags.diseases:
            return "diseases"
        if tags.crops:
            return "crops"
        return NAMESPACE_GENERAL
