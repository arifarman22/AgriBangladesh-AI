"""
Base Scraper & Source Registry
===============================
Abstract base for all source-specific scrapers.
Each source (FAO, BRRI, BARI, DAE, IRRI) implements its own scraper.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

logger = logging.getLogger(__name__)


class SourceOrg(str, Enum):
    FAO = "fao"
    BRRI = "brri"
    BARI = "bari"
    DAE = "dae"
    IRRI = "irri"


@dataclass
class ScrapedDocument:
    """Raw scraped document before processing."""
    title: str
    url: str
    source_org: SourceOrg
    content_type: str  # "html" or "pdf"
    raw_content: str | None = None  # extracted text for HTML
    file_bytes: bytes | None = None  # raw bytes for PDFs
    language: str = "bn"
    metadata: dict = field(default_factory=dict)


class BaseScraper(ABC):
    """Abstract scraper with shared HTTP client, retry, and rate limiting."""

    def __init__(self, source_org: SourceOrg, base_url: str):
        self.source_org = source_org
        self.base_url = base_url
        self.client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True,
            headers={"User-Agent": "AgriBangladeshAI/1.0 (Research Bot)"},
        )

    async def close(self):
        await self.client.aclose()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=3, max=30),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
    )
    async def fetch_page(self, url: str) -> str:
        """Fetch HTML content with retry on network errors."""
        logger.debug(f"[{self.source_org}] Fetching: {url}")
        response = await self.client.get(url)
        response.raise_for_status()
        return response.text

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=3, max=30),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
    )
    async def download_pdf(self, url: str) -> bytes:
        """Download PDF binary with retry."""
        logger.debug(f"[{self.source_org}] Downloading PDF: {url}")
        response = await self.client.get(url)
        response.raise_for_status()
        if "application/pdf" not in response.headers.get("content-type", ""):
            logger.warning(f"[{self.source_org}] Non-PDF content type from: {url}")
        return response.content

    @abstractmethod
    async def discover_documents(self, max_pages: int = 10) -> list[str]:
        """Discover document URLs from the source. Returns list of URLs."""
        ...

    @abstractmethod
    async def scrape_document(self, url: str) -> ScrapedDocument | None:
        """Scrape a single document. Returns None if not parseable."""
        ...

    async def scrape_all(self, max_pages: int = 10) -> list[ScrapedDocument]:
        """Discover and scrape all documents from this source."""
        urls = await self.discover_documents(max_pages=max_pages)
        logger.info(f"[{self.source_org}] Discovered {len(urls)} document URLs")

        documents: list[ScrapedDocument] = []
        for url in urls:
            try:
                doc = await self.scrape_document(url)
                if doc:
                    documents.append(doc)
            except Exception as e:
                logger.error(f"[{self.source_org}] Failed to scrape {url}: {e}")
                continue

        logger.info(f"[{self.source_org}] Successfully scraped {len(documents)}/{len(urls)} documents")
        return documents
