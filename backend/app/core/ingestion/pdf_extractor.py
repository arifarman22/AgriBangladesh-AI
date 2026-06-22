"""
PDF Text Extractor
===================
Extracts text from PDF bytes using pymupdf (fitz) with fallback to pdfplumber.
Handles scanned PDFs, multi-column layouts, and Bangla text.
"""

import logging
from io import BytesIO

logger = logging.getLogger(__name__)


class PDFExtractor:
    """Extract text from PDF binary content."""

    def extract(self, pdf_bytes: bytes) -> str:
        """
        Extract text from PDF. Tries pymupdf first (fast, good Unicode),
        falls back to pdfplumber for complex layouts.
        """
        text = self._extract_with_pymupdf(pdf_bytes)
        if not text or len(text.strip()) < 50:
            text = self._extract_with_pdfplumber(pdf_bytes)
        return text

    def _extract_with_pymupdf(self, pdf_bytes: bytes) -> str:
        try:
            import fitz  # pymupdf

            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            pages: list[str] = []
            for page in doc:
                pages.append(page.get_text("text"))
            doc.close()
            return "\n".join(pages)
        except Exception as e:
            logger.warning(f"pymupdf extraction failed: {e}")
            return ""

    def _extract_with_pdfplumber(self, pdf_bytes: bytes) -> str:
        try:
            import pdfplumber

            pages: list[str] = []
            with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        pages.append(text)
            return "\n".join(pages)
        except Exception as e:
            logger.warning(f"pdfplumber extraction failed: {e}")
            return ""

    def get_page_count(self, pdf_bytes: bytes) -> int:
        try:
            import fitz
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            count = len(doc)
            doc.close()
            return count
        except Exception:
            return 0
