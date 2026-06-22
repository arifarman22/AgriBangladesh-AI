"""
Metadata Tagger
================
Automatically tags documents with crop, disease, category, and topic
using keyword matching for both Bangla and English text.
"""

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# Keyword databases for auto-tagging
# ─────────────────────────────────────────────
CROP_KEYWORDS = {
    "rice": ["rice", "paddy", "ধান", "চাল", "boro", "aman", "aus"],
    "wheat": ["wheat", "গম"],
    "jute": ["jute", "পাট"],
    "potato": ["potato", "আলু"],
    "maize": ["maize", "corn", "ভুট্টা"],
    "vegetable": ["vegetable", "সবজি", "tomato", "টমেটো", "brinjal", "বেগুন", "onion", "পেঁয়াজ"],
    "fruit": ["mango", "আম", "banana", "কলা", "jackfruit", "কাঁঠাল", "litchi", "লিচু"],
    "pulse": ["lentil", "মসুর", "dal", "ডাল", "chickpea", "ছোলা"],
    "oilseed": ["mustard", "সরিষা", "sesame", "তিল", "groundnut"],
    "spice": ["chili", "মরিচ", "turmeric", "হলুদ", "ginger", "আদা", "garlic", "রসুন"],
    "sugarcane": ["sugarcane", "আখ"],
    "tea": ["tea", "চা"],
}

DISEASE_KEYWORDS = {
    "blast": ["blast", "ব্লাস্ট"],
    "blight": ["blight", "ঝলসানো", "late blight", "early blight"],
    "rust": ["rust", "মরিচা"],
    "wilt": ["wilt", "ঢলে পড়া"],
    "rot": ["rot", "পচন", "stem rot", "root rot"],
    "leaf_spot": ["leaf spot", "পাতায় দাগ"],
    "mosaic": ["mosaic", "মোজাইক"],
    "bacterial": ["bacterial", "ব্যাকটেরিয়া"],
    "fungal": ["fungal", "ছত্রাক"],
    "virus": ["virus", "ভাইরাস"],
}

CATEGORY_KEYWORDS = {
    "crop_cultivation": ["cultivation", "চাষ", "planting", "রোপণ", "sowing", "বীজ বপন", "harvesting", "ফসল কাটা"],
    "pest_control": ["pest", "পোকা", "insect", "কীটনাশক", "pesticide", "IPM"],
    "disease_management": ["disease", "রোগ", "treatment", "চিকিৎসা", "fungicide", "ছত্রাকনাশক"],
    "soil_management": ["soil", "মাটি", "fertilizer", "সার", "compost", "কম্পোস্ট", "organic"],
    "irrigation": ["irrigation", "সেচ", "water management", "পানি ব্যবস্থাপনা"],
    "seed_technology": ["seed", "বীজ", "variety", "জাত", "hybrid", "হাইব্রিড"],
    "post_harvest": ["post harvest", "storage", "সংরক্ষণ", "drying", "শুকানো"],
    "climate_adaptation": ["climate", "জলবায়ু", "flood", "বন্যা", "drought", "খরা", "salinity", "লবণাক্ততা"],
    "market_price": ["market", "বাজার", "price", "দাম", "trading", "বিক্রি"],
    "policy": ["policy", "নীতি", "subsidy", "ভর্তুকি", "scheme", "প্রকল্প", "government", "সরকার"],
}


@dataclass
class DocumentTags:
    """Auto-generated tags for a document."""
    crops: list[str]
    diseases: list[str]
    categories: list[str]
    primary_topic: str | None = None
    language: str = "bn"

    def to_dict(self) -> dict:
        return {
            "crops": self.crops,
            "diseases": self.diseases,
            "categories": self.categories,
            "primary_topic": self.primary_topic,
            "language": self.language,
        }


class MetadataTagger:
    """
    Extracts structured metadata from document text using keyword matching.
    Works for both Bangla and English content.
    """

    def tag(self, text: str, language: str = "bn") -> DocumentTags:
        text_lower = text.lower()

        crops = self._match_keywords(text_lower, CROP_KEYWORDS)
        diseases = self._match_keywords(text_lower, DISEASE_KEYWORDS)
        categories = self._match_keywords(text_lower, CATEGORY_KEYWORDS)

        # Determine primary topic from highest-confidence category
        primary_topic = categories[0] if categories else None

        return DocumentTags(
            crops=crops,
            diseases=diseases,
            categories=categories,
            primary_topic=primary_topic,
            language=language,
        )

    def _match_keywords(self, text: str, keyword_db: dict[str, list[str]]) -> list[str]:
        """Match text against keyword database. Returns matching keys sorted by hit count."""
        scores: dict[str, int] = {}
        for key, keywords in keyword_db.items():
            count = sum(1 for kw in keywords if kw.lower() in text)
            if count > 0:
                scores[key] = count

        # Sort by match count, return top matches
        sorted_keys = sorted(scores.keys(), key=lambda k: scores[k], reverse=True)
        return sorted_keys

    def detect_language(self, text: str) -> str:
        """Simple heuristic: if text has significant Bangla Unicode, it's Bangla."""
        bangla_chars = len(re.findall(r"[\u0980-\u09FF]", text))
        total_alpha = len(re.findall(r"[a-zA-Z\u0980-\u09FF]", text))
        if total_alpha == 0:
            return "bn"
        return "bn" if bangla_chars / total_alpha > 0.3 else "en"
