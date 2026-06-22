"""
Deduplication Service
======================
Prevents ingesting the same document twice using:
1. URL-based dedup (exact match on source_url)
2. Content-hash dedup (SHA-256 of normalized text)
"""

import hashlib
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document

logger = logging.getLogger(__name__)


class DeduplicationService:
    """Check for duplicate documents before ingestion."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def is_duplicate_url(self, url: str) -> bool:
        """Check if a document with this URL already exists."""
        stmt = select(Document.id).where(Document.source_url == url).limit(1)
        result = await self.db.execute(stmt)
        exists = result.scalar_one_or_none() is not None
        if exists:
            logger.debug(f"Duplicate URL found: {url}")
        return exists

    async def is_duplicate_hash(self, text: str) -> bool:
        """Check if a document with this content hash already exists."""
        content_hash = self.compute_hash(text)
        stmt = select(Document.id).where(Document.file_hash == content_hash).limit(1)
        result = await self.db.execute(stmt)
        exists = result.scalar_one_or_none() is not None
        if exists:
            logger.debug(f"Duplicate content hash found: {content_hash[:16]}...")
        return exists

    async def is_duplicate(self, url: str | None, text: str) -> bool:
        """Check both URL and content hash."""
        if url and await self.is_duplicate_url(url):
            return True
        return await self.is_duplicate_hash(text)

    @staticmethod
    def compute_hash(text: str) -> str:
        """SHA-256 hash of normalized text (lowercase, stripped whitespace)."""
        normalized = " ".join(text.lower().split())
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
