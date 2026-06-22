"""
Source-Specific Scrapers
=========================
Each scraper knows how to navigate its respective website,
discover document links, and extract content.
"""

import logging
import re
from bs4 import BeautifulSoup

from app.core.ingestion.scrapers import BaseScraper, ScrapedDocument, SourceOrg

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# FAO (Food and Agriculture Organization)
# ─────────────────────────────────────────────
class FAOScraper(BaseScraper):
    """Scrapes FAO Bangladesh agricultural publications."""

    def __init__(self):
        super().__init__(
            source_org=SourceOrg.FAO,
            base_url="https://www.fao.org",
        )

    async def discover_documents(self, max_pages: int = 10) -> list[str]:
        urls = []
        search_url = f"{self.base_url}/search/en/?q=bangladesh%20agriculture&page="
        for page in range(1, max_pages + 1):
            try:
                html = await self.fetch_page(f"{search_url}{page}")
                soup = BeautifulSoup(html, "html.parser")
                for link in soup.select("a[href*='/documents/']"):
                    href = link.get("href", "")
                    if href.startswith("/"):
                        href = self.base_url + href
                    if href not in urls:
                        urls.append(href)
            except Exception as e:
                logger.warning(f"[FAO] Page {page} failed: {e}")
                break
        return urls

    async def scrape_document(self, url: str) -> ScrapedDocument | None:
        html = await self.fetch_page(url)
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("h1")
        title_text = title.get_text(strip=True) if title else "FAO Document"

        # Check for PDF link
        pdf_link = soup.find("a", href=re.compile(r"\.pdf$", re.IGNORECASE))
        if pdf_link:
            pdf_url = pdf_link.get("href", "")
            if pdf_url.startswith("/"):
                pdf_url = self.base_url + pdf_url
            pdf_bytes = await self.download_pdf(pdf_url)
            return ScrapedDocument(
                title=title_text, url=url, source_org=SourceOrg.FAO,
                content_type="pdf", file_bytes=pdf_bytes, language="en",
                metadata={"pdf_url": pdf_url},
            )

        # Extract page text
        content_div = soup.find("article") or soup.find("div", class_="content")
        if not content_div:
            return None
        text = content_div.get_text(separator="\n", strip=True)
        if len(text) < 100:
            return None

        return ScrapedDocument(
            title=title_text, url=url, source_org=SourceOrg.FAO,
            content_type="html", raw_content=text, language="en",
        )


# ─────────────────────────────────────────────
# BRRI (Bangladesh Rice Research Institute)
# ─────────────────────────────────────────────
class BRRIScraper(BaseScraper):
    """Scrapes BRRI publications on rice research."""

    def __init__(self):
        super().__init__(
            source_org=SourceOrg.BRRI,
            base_url="https://www.brri.gov.bd",
        )

    async def discover_documents(self, max_pages: int = 10) -> list[str]:
        urls = []
        sections = ["/publication", "/technology", "/research"]
        for section in sections:
            try:
                html = await self.fetch_page(f"{self.base_url}{section}")
                soup = BeautifulSoup(html, "html.parser")
                for link in soup.find_all("a", href=True):
                    href = link["href"]
                    if href.endswith(".pdf") or "/publication/" in href:
                        if href.startswith("/"):
                            href = self.base_url + href
                        if href not in urls:
                            urls.append(href)
            except Exception as e:
                logger.warning(f"[BRRI] Section {section} failed: {e}")
        return urls[:max_pages * 10]

    async def scrape_document(self, url: str) -> ScrapedDocument | None:
        if url.endswith(".pdf"):
            pdf_bytes = await self.download_pdf(url)
            title = url.split("/")[-1].replace(".pdf", "").replace("-", " ").title()
            return ScrapedDocument(
                title=title, url=url, source_org=SourceOrg.BRRI,
                content_type="pdf", file_bytes=pdf_bytes, language="bn",
                metadata={"topic": "rice_cultivation"},
            )

        html = await self.fetch_page(url)
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("h1") or soup.find("h2")
        title_text = title.get_text(strip=True) if title else "BRRI Publication"
        body = soup.find("div", class_="entry-content") or soup.find("article")
        if not body:
            return None
        text = body.get_text(separator="\n", strip=True)
        if len(text) < 100:
            return None

        return ScrapedDocument(
            title=title_text, url=url, source_org=SourceOrg.BRRI,
            content_type="html", raw_content=text, language="bn",
            metadata={"topic": "rice_cultivation"},
        )


# ─────────────────────────────────────────────
# BARI (Bangladesh Agricultural Research Institute)
# ─────────────────────────────────────────────
class BARIScraper(BaseScraper):
    """Scrapes BARI crop research and technology manuals."""

    def __init__(self):
        super().__init__(
            source_org=SourceOrg.BARI,
            base_url="https://www.bari.gov.bd",
        )

    async def discover_documents(self, max_pages: int = 10) -> list[str]:
        urls = []
        sections = ["/publication", "/technology-developed", "/research-achievement"]
        for section in sections:
            try:
                html = await self.fetch_page(f"{self.base_url}{section}")
                soup = BeautifulSoup(html, "html.parser")
                for link in soup.find_all("a", href=True):
                    href = link["href"]
                    if href.endswith(".pdf") or "publication" in href:
                        if href.startswith("/"):
                            href = self.base_url + href
                        if href not in urls:
                            urls.append(href)
            except Exception as e:
                logger.warning(f"[BARI] Section {section} failed: {e}")
        return urls[:max_pages * 10]

    async def scrape_document(self, url: str) -> ScrapedDocument | None:
        if url.endswith(".pdf"):
            pdf_bytes = await self.download_pdf(url)
            title = url.split("/")[-1].replace(".pdf", "").replace("-", " ").title()
            return ScrapedDocument(
                title=title, url=url, source_org=SourceOrg.BARI,
                content_type="pdf", file_bytes=pdf_bytes, language="bn",
                metadata={"topic": "crop_research"},
            )

        html = await self.fetch_page(url)
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("h1")
        title_text = title.get_text(strip=True) if title else "BARI Document"
        body = soup.find("div", class_="entry-content") or soup.find("main")
        if not body:
            return None
        text = body.get_text(separator="\n", strip=True)
        if len(text) < 100:
            return None

        return ScrapedDocument(
            title=title_text, url=url, source_org=SourceOrg.BARI,
            content_type="html", raw_content=text, language="bn",
        )


# ─────────────────────────────────────────────
# DAE (Department of Agricultural Extension)
# ─────────────────────────────────────────────
class DAEScraper(BaseScraper):
    """Scrapes DAE Bangladesh farmer guidelines and extension materials."""

    def __init__(self):
        super().__init__(
            source_org=SourceOrg.DAE,
            base_url="https://dae.gov.bd",
        )

    async def discover_documents(self, max_pages: int = 10) -> list[str]:
        urls = []
        try:
            html = await self.fetch_page(f"{self.base_url}/site/page/crop-info")
            soup = BeautifulSoup(html, "html.parser")
            for link in soup.find_all("a", href=True):
                href = link["href"]
                if href.endswith(".pdf") or "crop" in href or "technology" in href:
                    if href.startswith("/"):
                        href = self.base_url + href
                    if href not in urls:
                        urls.append(href)
        except Exception as e:
            logger.warning(f"[DAE] Discovery failed: {e}")
        return urls[:max_pages * 10]

    async def scrape_document(self, url: str) -> ScrapedDocument | None:
        if url.endswith(".pdf"):
            pdf_bytes = await self.download_pdf(url)
            title = url.split("/")[-1].replace(".pdf", "").replace("-", " ").title()
            return ScrapedDocument(
                title=title, url=url, source_org=SourceOrg.DAE,
                content_type="pdf", file_bytes=pdf_bytes, language="bn",
                metadata={"topic": "farming_guidelines"},
            )

        html = await self.fetch_page(url)
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("h1") or soup.find("h2")
        title_text = title.get_text(strip=True) if title else "DAE Guideline"
        body = soup.find("div", class_="content") or soup.find("article")
        if not body:
            return None
        text = body.get_text(separator="\n", strip=True)
        if len(text) < 100:
            return None

        return ScrapedDocument(
            title=title_text, url=url, source_org=SourceOrg.DAE,
            content_type="html", raw_content=text, language="bn",
        )


# ─────────────────────────────────────────────
# IRRI (International Rice Research Institute)
# ─────────────────────────────────────────────
class IRRIScraper(BaseScraper):
    """Scrapes IRRI research papers relevant to Bangladesh."""

    def __init__(self):
        super().__init__(
            source_org=SourceOrg.IRRI,
            base_url="https://www.irri.org",
        )

    async def discover_documents(self, max_pages: int = 10) -> list[str]:
        urls = []
        search_url = f"{self.base_url}/resources-and-tools/publications/?country=bangladesh&page="
        for page in range(1, max_pages + 1):
            try:
                html = await self.fetch_page(f"{search_url}{page}")
                soup = BeautifulSoup(html, "html.parser")
                for link in soup.find_all("a", href=True):
                    href = link["href"]
                    if "/publications/" in href or href.endswith(".pdf"):
                        if href.startswith("/"):
                            href = self.base_url + href
                        if href not in urls:
                            urls.append(href)
            except Exception as e:
                logger.warning(f"[IRRI] Page {page} failed: {e}")
                break
        return urls

    async def scrape_document(self, url: str) -> ScrapedDocument | None:
        if url.endswith(".pdf"):
            pdf_bytes = await self.download_pdf(url)
            title = url.split("/")[-1].replace(".pdf", "").replace("-", " ").title()
            return ScrapedDocument(
                title=title, url=url, source_org=SourceOrg.IRRI,
                content_type="pdf", file_bytes=pdf_bytes, language="en",
                metadata={"topic": "rice_research"},
            )

        html = await self.fetch_page(url)
        soup = BeautifulSoup(html, "html.parser")
        title = soup.find("h1")
        title_text = title.get_text(strip=True) if title else "IRRI Paper"
        body = soup.find("article") or soup.find("div", class_="entry-content")
        if not body:
            return None
        text = body.get_text(separator="\n", strip=True)
        if len(text) < 100:
            return None

        return ScrapedDocument(
            title=title_text, url=url, source_org=SourceOrg.IRRI,
            content_type="html", raw_content=text, language="en",
        )


# ─────────────────────────────────────────────
# Scraper Registry
# ─────────────────────────────────────────────
SCRAPER_REGISTRY: dict[SourceOrg, type[BaseScraper]] = {
    SourceOrg.FAO: FAOScraper,
    SourceOrg.BRRI: BRRIScraper,
    SourceOrg.BARI: BARIScraper,
    SourceOrg.DAE: DAEScraper,
    SourceOrg.IRRI: IRRIScraper,
}


def get_scraper(source: SourceOrg) -> BaseScraper:
    """Factory to get scraper by source org."""
    cls = SCRAPER_REGISTRY[source]
    return cls()
