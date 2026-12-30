"""Language detection and localization helpers (English / Persian)."""

from __future__ import annotations

import re

FA = "fa"
EN = "en"

_PERSIAN_RE = re.compile(
    "[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]"
)
# Common Persian stopwords used to boost detection on short inputs
_PERSIAN_WORDS = re.compile(
    r"\b(که|را|از|برای|با|در|به|این|آن|چه|چند|میزان|مجموع|مجموعه|تحلیل|گزارش|داده|ها|های)\b"
)


def detect_language(text: str) -> str:
    """Return 'fa' if the text is Persian, otherwise 'en'."""
    if not text:
        return EN
    persian_chars = len(_PERSIAN_RE.findall(text))
    if persian_chars >= 2:
        return FA
    if persian_chars >= 1 and _PERSIAN_WORDS.search(text):
        return FA
    return EN


def language_name(lang: str) -> str:
    """Human-readable name of the language for prompts."""
    return "Persian (Farsi)" if lang == FA else "English"


def instruction(lang: str) -> str:
    """Prompt fragment telling an LLM which language to answer in."""
    if lang == FA:
        return (
            "IMPORTANT: The user's question is in Persian (Farsi). "
            "Write ALL of your output in Persian (Farsi), using Persian script. "
            "Keep technical terms, table names, column names and SQL keywords in English."
        )
    return "IMPORTANT: Write ALL of your output in English."
