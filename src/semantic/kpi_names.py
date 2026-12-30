"""Readable KPI names for result columns (``dl_user_throughput_mbps`` -> "سرعت دانلود کاربر (Mbps)").

The analyst's SQL aliases are snake_case column names chosen by the planner. People should never
have to read them inside a Persian (or English) sentence, so the narrator receives these labels and
any column name that still appears in the text is replaced afterwards.
"""

from __future__ import annotations

import re

_UNITS = {
    "mbps": "Mbps", "kbps": "kbps", "gbps": "Gbps", "pct": "%", "percent": "%", "perc": "%",
    "gb": "GB", "tb": "TB", "mb": "MB", "pb": "PB", "erl": "Erlang", "erlang": "Erlang",
    "ms": "ms", "dbm": "dBm", "db": "dB",
}

# Multi-word phrases first (English word order -> label); Persian puts the head noun first.
_PHRASES: dict[tuple[str, ...], tuple[str, str]] = {
    ("dl", "user", "throughput"): ("سرعت دانلود کاربر", "DL user throughput"),
    ("ul", "user", "throughput"): ("سرعت آپلود کاربر", "UL user throughput"),
    ("user", "dl", "throughput"): ("سرعت دانلود کاربر", "DL user throughput"),
    ("dl", "throughput"): ("سرعت دانلود", "DL throughput"),
    ("ul", "throughput"): ("سرعت آپلود", "UL throughput"),
    ("hsdpa", "cell", "throughput"): ("تروپوت سلول HSDPA", "HSDPA cell throughput"),
    ("hsupa", "cell", "throughput"): ("تروپوت سلول HSUPA", "HSUPA cell throughput"),
    ("cell", "throughput"): ("تروپوت سلول", "cell throughput"),
    ("hsdpa", "drop", "rate"): ("نرخ قطع HSDPA", "HSDPA drop rate"),
    ("ps", "drop", "rate"): ("نرخ قطع دیتا", "PS drop rate"),
    ("cs", "drop", "rate"): ("نرخ قطع تماس", "CS drop rate"),
    ("call", "drop", "rate"): ("نرخ قطع تماس", "call drop rate"),
    ("voice", "drop", "rate"): ("نرخ قطع تماس صوتی", "voice drop rate"),
    ("erab", "drop", "rate"): ("نرخ قطع E-RAB", "E-RAB drop rate"),
    ("drop", "rate"): ("نرخ قطع", "drop rate"),
    ("nack", "ratio"): ("نسبت NACK", "NACK ratio"),
    ("ps", "volume"): ("حجم ترافیک دیتا", "PS volume"),
    ("data", "volume"): ("حجم ترافیک دیتا", "data volume"),
    ("data", "traffic"): ("ترافیک دیتا", "data traffic"),
    ("voice", "traffic"): ("ترافیک صوتی", "voice traffic"),
    ("cs", "traffic"): ("ترافیک صوتی", "CS traffic"),
    ("dl", "prb", "utilization"): ("بهره‌وری PRB دانلود", "DL PRB utilization"),
    ("dl", "prb", "util"): ("بهره‌وری PRB دانلود", "DL PRB utilization"),
    ("ul", "prb", "utilization"): ("بهره‌وری PRB آپلود", "UL PRB utilization"),
    ("ul", "prb", "util"): ("بهره‌وری PRB آپلود", "UL PRB utilization"),
    ("prb", "utilization"): ("بهره‌وری PRB", "PRB utilization"),
    ("prb", "util"): ("بهره‌وری PRB", "PRB utilization"),
    ("connected", "users"): ("کاربران متصل", "connected users"),
    ("rrc", "users"): ("کاربران RRC", "RRC users"),
    ("rrc", "connected", "users"): ("کاربران متصل RRC", "RRC connected users"),
    ("call", "setup", "success", "rate"): ("نرخ موفقیت برقراری تماس", "call setup success rate"),
    ("handover", "success", "rate"): ("نرخ موفقیت هندوور", "handover success rate"),
    ("ho", "success", "rate"): ("نرخ موفقیت هندوور", "handover success rate"),
    ("success", "rate"): ("نرخ موفقیت", "success rate"),
    ("share", "of", "place"): ("سهم از کل منطقه", "share of place"),
    ("weighted", "throughput"): ("سرعت وزنی", "weighted throughput"),
    ("cells", "excluded", "idle"): ("سلول‌های بی‌ترافیک حذف‌شده", "idle cells excluded"),
    ("cells", "included"): ("سلول‌های لحاظ‌شده", "cells included"),
    ("cells", "excluded"): ("سلول‌های حذف‌شده", "cells excluded"),
    ("idle", "cells"): ("سلول‌های بی‌ترافیک", "idle cells"),
    ("cell", "name"): ("نام سلول", "cell name"),
    ("cell", "count"): ("تعداد سلول", "cell count"),
    ("site", "count"): ("تعداد سایت", "site count"),
}
_WORDS: dict[str, tuple[str, str]] = {
    "throughput": ("سرعت", "throughput"), "thr": ("سرعت", "throughput"),
    "traffic": ("ترافیک", "traffic"), "volume": ("حجم", "volume"), "payload": ("پیلود", "payload"),
    "availability": ("دسترس‌پذیری", "availability"), "avail": ("دسترس‌پذیری", "availability"),
    "drop": ("قطع", "drop"), "rate": ("نرخ", "rate"), "ratio": ("نسبت", "ratio"),
    "success": ("موفقیت", "success"), "failure": ("خرابی", "failure"), "fail": ("خرابی", "failure"),
    "users": ("کاربران", "users"), "user": ("کاربر", "user"), "ues": ("کاربران", "UEs"),
    "cell": ("سلول", "cell"), "cells": ("سلول‌ها", "cells"), "sector": ("سکتور", "sector"),
    "sectors": ("سکتورها", "sectors"), "site": ("سایت", "site"), "sites": ("سایت‌ها", "sites"),
    "dl": ("دانلود", "DL"), "ul": ("آپلود", "UL"), "data": ("دیتا", "data"), "voice": ("صوتی", "voice"),
    "avg": ("میانگین", "average"), "average": ("میانگین", "average"), "mean": ("میانگین", "mean"),
    "max": ("بیشینه", "max"), "min": ("کمینه", "min"), "total": ("کل", "total"), "sum": ("مجموع", "sum"),
    "share": ("سهم", "share"), "utilization": ("بهره‌وری", "utilization"), "util": ("بهره‌وری", "utilization"),
    "congestion": ("ازدحام", "congestion"), "blocking": ("بلاکینگ", "blocking"),
    "interference": ("تداخل", "interference"), "quality": ("کیفیت", "quality"),
    "latency": ("تأخیر", "latency"), "count": ("تعداد", "count"), "rank": ("رتبه", "rank"),
    "vendor": ("وندور", "vendor"), "city": ("شهر", "city"), "province": ("استان", "province"),
    "region": ("منطقه", "region"), "date": ("تاریخ", "date"), "day": ("روز", "day"),
    "hour": ("ساعت", "hour"), "weighted": ("وزنی", "weighted"), "network": ("شبکه", "network"),
    "technology": ("تکنولوژی", "technology"), "band": ("باند", "band"), "layer": ("لایه", "layer"),
    "carrier": ("کریر", "carrier"), "place": ("منطقه", "place"), "name": ("نام", "name"),
    "call": ("تماس", "call"), "handover": ("هندوور", "handover"),
    "coverage": ("پوشش", "coverage"), "of": ("", "of"),
    "ranked": ("رتبه‌بندی‌شده", "ranked"), "null": ("بدون مقدار", "null"), "or": ("یا", "or"),
    "code": ("کد", "code"), "valid": ("معتبر", "valid"), "missing": ("بدون داده", "missing"),
    "net": ("خالص", "net"), "active": ("فعال", "active"), "busy": ("پرترافیک", "busy"),
    "tp": ("تروپوت", "throughput"), "included": ("لحاظ‌شده", "included"),
    "excluded": ("حذف‌شده", "excluded"), "idle": ("بی‌ترافیک", "idle"),
    "scheduled": ("زمان‌بندی‌شده", "scheduled"), "setup": ("برقراری", "setup"),
}
# Acronyms stay Latin in both languages
_UPPER = {
    "ps", "cs", "hsdpa", "hsupa", "prb", "rrc", "cqi", "cssr", "erab", "rab", "volte", "lte", "umts",
    "gsm", "nr", "tch", "sdcch", "nack", "bler", "rscp", "ecno", "rsrp", "rsrq", "sinr", "rxqual",
    "rxlev", "ho", "hs", "eul", "ihsr", "ohsr", "tbf", "rnc", "bsc", "rtwp", "kpi", "ue",
}
_LEADING = {"avg", "average", "mean", "max", "min", "total", "sum"}
_TECH = re.compile(r"^[2-5]g$")


def _token_label(token: str, fa: bool) -> str:
    if token in _WORDS:
        return _WORDS[token][0 if fa else 1]
    if _TECH.match(token):
        return token.upper()
    if token in _UPPER or re.search(r"\d", token):
        return token.upper()
    return token


def kpi_label(column: str, language: str) -> str:
    """Readable name of a result column; returns the column unchanged when it is not snake_case-like."""
    raw = str(column or "")
    tokens = [t for t in re.split(r"[_\s]+", raw.strip().lower()) if t]
    if not tokens:
        return raw
    fa = language == "fa"
    unit = ""
    if len(tokens) > 1 and tokens[-1] in _UNITS:
        unit = _UNITS[tokens.pop()]
    lead: list[str] = []  # avg/max/min/total stay in front in both languages
    while len(tokens) > 1 and tokens[0] in _LEADING:
        lead.append(_token_label(tokens.pop(0), fa))
    chunks: list[str] = []
    i = 0
    while i < len(tokens):
        for size in (4, 3, 2):
            phrase = tuple(tokens[i:i + size])
            if len(phrase) == size and phrase in _PHRASES:
                chunks.append(_PHRASES[phrase][0 if fa else 1])
                i += size
                break
        else:
            chunks.append(_token_label(tokens[i], fa))
            i += 1
    chunks = [c for c in chunks if c]
    if fa:
        # English modifiers come before the head noun; Persian puts the head first
        techs = [c for c in chunks if re.fullmatch(r"[2-5]G", c)]
        rest = [c for c in chunks if c not in techs]
        chunks = (list(reversed(rest)) if len(rest) > 1 else rest) + techs
    chunks = lead + chunks
    label = " ".join(chunks)
    if not fa and label:
        label = label[0].upper() + label[1:]
    return f"{label} ({unit})" if unit else label


def column_labels(columns, language: str) -> dict[str, str]:
    return {str(c): kpi_label(str(c), language) for c in columns}


def humanize_text(text: str, columns, language: str) -> str:
    """Replace raw column names in narrative text with readable labels; drop code backticks."""
    if not text:
        return text
    labels = {c: kpi_label(c, language) for c in {str(c) for c in columns} if "_" in str(c)}
    for column in sorted(labels, key=len, reverse=True):
        label = labels[column]
        if label and label != column:
            text = re.sub(
                rf"`?(?<![A-Za-z0-9_]){re.escape(column)}(?![A-Za-z0-9_])`?",
                lambda _m, label=label: label, text, flags=re.IGNORECASE,
            )
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    if language == "fa":
        # stray English grain words inside Persian sentences
        text = re.sub(r"(?<![A-Za-z0-9_])cells?(?![A-Za-z0-9_])", "سلول", text)
        text = re.sub(r"(?<![A-Za-z0-9_])sectors?(?![A-Za-z0-9_])", "سکتور", text)
        text = re.sub(r"(?<![A-Za-z0-9_])sites?(?![A-Za-z0-9_])", "سایت", text)
    return text
