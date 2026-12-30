"""Text normalization and term matching for Persian / English questions."""

from __future__ import annotations

import re
from functools import lru_cache

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHARS = str.maketrans(
    {
        "ي": "ی",
        "ى": "ی",
        "ك": "ک",
        "ة": "ه",
        "ۀ": "ه",
        "ؤ": "و",
        "إ": "ا",
        "أ": "ا",
        "ٱ": "ا",
        "آ": "ا",  # users often drop the madda ("اذربایجان", "اخرین"); match both forms
        "\u200c": " ",  # ZWNJ -> space ("روزانه‌اش" -> "روزانه اش")
        "\u200f": "",
        "\u200e": "",
        "ـ": "",
        "،": ",",
        "؟": "?",
        "٫": ".",
        "٬": ",",
    }
)
_DIACRITICS = re.compile("[\u064b-\u065f\u0670]")
_FA = "\u0600-\u06ff"
_PERSIAN_RE = re.compile(f"[{_FA}]")
# Persian suffixes that may stick to a matched word ("تهرانه", "استانها", "روزانه اش")
_FA_SUFFIX = r"(?:ی|ها|های|هایی|ه|اش|ش|رو|را)?"


def normalize(text: str) -> str:
    """Lowercase, unify Persian/Arabic letters and digits, collapse spaces."""
    if not text:
        return ""
    t = text.translate(_DIGITS).translate(_CHARS)
    t = _DIACRITICS.sub("", t)
    t = t.lower()
    return re.sub(r"\s+", " ", t).strip()


def is_persian(text: str) -> bool:
    return bool(_PERSIAN_RE.search(text))


@lru_cache(maxsize=4096)
def term_pattern(term: str, suffixes: bool = True) -> re.Pattern[str]:
    """Regex matching ``term`` as a whole word (spaces inside the term optional)."""
    body = re.escape(normalize(term)).replace(r"\ ", r"\s?")
    if is_persian(term) and len(term) > 3:
        # Persian compounds are split or joined freely ("اذر بایجان", "کرمان شاه", "خرم آباد"):
        # an optional space may sit between any two letters of a longer name
        body = r"\s?".join(re.escape(ch) for ch in normalize(term).replace(" ", ""))
    if is_persian(term):
        suffix = _FA_SUFFIX if suffixes else ""
        return re.compile(rf"(?<![{_FA}]){body}{suffix}(?![{_FA}])")
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z])")


def find_term(text: str, terms) -> re.Match[str] | None:
    """First match of any term in the (already normalized) text, longest terms first."""
    for term in sorted(terms, key=len, reverse=True):
        m = term_pattern(term).search(text)
        if m:
            return m
    return None


def has_any(text: str, terms) -> bool:
    return find_term(text, terms) is not None


def mask(text: str, start: int, end: int) -> str:
    """Blank out a matched span so it is not matched again."""
    return text[:start] + " " * (end - start) + text[end:]
