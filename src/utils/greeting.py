"""Greeting / small-talk detection with friendly replies."""

from __future__ import annotations

import re

from src.utils.language import EN, FA

_GREETING_PATTERNS = {
    EN: re.compile(
        r"^\s*(hi|hello|hey|yo|salam|salaam|good\s+(morning|afternoon|evening)"
        r"|how\s+(are\s+you|ru\s+doing|is\s+it\s+going)"
        r"|what\s+('?s| is)?\s*up|thanks|thank\s+you|bye|goodbye)\b[\s!?.]*$",
        re.IGNORECASE,
    ),
    FA: re.compile(
        r"^\s*(سلام|سلام\s+علیکم|درود|شب\s+بخیر|صبح\s+بخیر|وقت\s+بخیر"
        r"|خوبی|خوب\s+هستی|حال\s+شما|حالِ?ت\s+چطوره|حالت\s+چطوره|چطوری"
        r"|ممنون|مرسی|خسته\s+نشدید|خداحافظ)*\s*[!؟.]*\s*$"
    ),
}

_REPLY = {
    EN: "Hi! How can I help you with your question?\n\n"
        "Ask me anything about the data — for example:\n"
        "- What was the total DL payload on 2026-06-08?\n"
        "- Top 10 sectors by throughput",
    FA: "سلام! چطور می‌تونم بهتون کمک کنم؟\n\n"
        "هر سوالی درباره‌ی داده‌های شبکه بپرسید، مثلاً:\n"
        "- میزان کل ترافیک دانلود در روز ۲۰۲۶-۰۶-۰۸ چقدر بود؟\n"
        "- ۱۰ سکتور برتر از نظر توان دانلود",
}


def is_greeting(text: str, language: str = EN) -> bool:
    """True if the text is only a greeting/small-talk, not a data question."""
    if not text or len(text) > 60:
        return False
    pattern = _GREETING_PATTERNS.get(language) or _GREETING_PATTERNS[EN]
    return bool(pattern.match(text.strip()))


def greeting_reply(language: str = EN) -> str:
    """Friendly reply in the given language."""
    return _REPLY.get(language, _REPLY[EN])
