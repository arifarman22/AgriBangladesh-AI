"""
Text Cleaner
==============
Cleans and normalizes extracted text for optimal chunking and embedding.
Handles both Bangla and English text patterns.
"""

import re
import logging

logger = logging.getLogger(__name__)

# Common boilerplate patterns to remove
BOILERPLATE_PATTERNS = [
    r"(?i)all rights reserved.*",
    r"(?i)copyright\s*©.*",
    r"(?i)published by.*",
    r"(?i)printed by.*",
    r"(?i)table of contents",
    r"(?i)references\s*\n",
    r"(?i)acknowledgements?\s*\n",
    r"(?i)disclaimer.*",
    r"page\s*\d+\s*of\s*\d+",
    r"\b(www\.|http[s]?://)\S+",  # URLs
]

# Bangla-specific noise patterns
BANGLA_NOISE = [
    r"সর্বস্বত্ব সংরক্ষিত.*",
    r"প্রকাশনা.*নম্বর.*",
    r"মুদ্রণ.*",
]


class TextCleaner:
    """
    Multi-stage text cleaning pipeline:
    1. Normalize unicode and whitespace
    2. Remove boilerplate (headers, footers, copyright)
    3. Fix Bangla text artifacts
    4. Remove very short lines (noise)
    5. Merge fragmented paragraphs
    """

    def __init__(self, min_line_length: int = 20, min_paragraph_length: int = 50):
        self.min_line_length = min_line_length
        self.min_paragraph_length = min_paragraph_length

    def clean(self, text: str) -> str:
        if not text:
            return ""

        text = self._normalize_whitespace(text)
        text = self._remove_boilerplate(text)
        text = self._remove_noise_lines(text)
        text = self._merge_paragraphs(text)
        text = self._final_trim(text)

        return text

    def _normalize_whitespace(self, text: str) -> str:
        # Normalize various unicode spaces to standard space
        text = re.sub(r"[\u00a0\u200b\u200c\u200d\ufeff]", " ", text)
        # Collapse multiple spaces into one
        text = re.sub(r"[ \t]+", " ", text)
        # Normalize line endings
        text = re.sub(r"\r\n?", "\n", text)
        # Collapse 3+ newlines into 2
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def _remove_boilerplate(self, text: str) -> str:
        for pattern in BOILERPLATE_PATTERNS + BANGLA_NOISE:
            text = re.sub(pattern, "", text, flags=re.MULTILINE)
        return text

    def _remove_noise_lines(self, text: str) -> str:
        """Remove lines that are too short (likely page numbers, headers)."""
        lines = text.split("\n")
        cleaned = []
        for line in lines:
            stripped = line.strip()
            # Keep empty lines (paragraph separators) or meaningful content
            if not stripped:
                cleaned.append("")
            elif len(stripped) >= self.min_line_length:
                cleaned.append(stripped)
            elif re.match(r"^[\d\.\-\s]+$", stripped):
                # Skip pure number/dash lines (page numbers, list markers alone)
                continue
            else:
                cleaned.append(stripped)
        return "\n".join(cleaned)

    def _merge_paragraphs(self, text: str) -> str:
        """
        Merge broken lines within paragraphs.
        Keeps paragraph boundaries (double newline) intact.
        """
        paragraphs = text.split("\n\n")
        merged = []
        for para in paragraphs:
            # Replace single newlines within a paragraph with space
            lines = para.split("\n")
            combined = " ".join(line.strip() for line in lines if line.strip())
            if len(combined) >= self.min_paragraph_length:
                merged.append(combined)
        return "\n\n".join(merged)

    def _final_trim(self, text: str) -> str:
        # Remove leading/trailing whitespace per line
        lines = [line.strip() for line in text.split("\n")]
        return "\n".join(lines).strip()

    def is_quality_content(self, text: str, min_length: int = 200) -> bool:
        """Check if text has enough substance to be worth indexing."""
        if len(text) < min_length:
            return False
        # Check for minimum word diversity (not just repeated text)
        words = text.split()
        if len(words) < 30:
            return False
        unique_ratio = len(set(words)) / len(words)
        return unique_ratio > 0.3
