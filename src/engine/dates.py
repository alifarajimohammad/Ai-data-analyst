"""Date extraction for questions: ISO / Jalali dates, ranges, months, "last N days"."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from src.engine.text import find_term, mask

JALALI_MONTHS = {
    "فروردین": 1, "اردیبهشت": 2, "خرداد": 3, "تیر": 4, "مرداد": 5, "امرداد": 5, "شهریور": 6,
    "مهر": 7, "آبان": 8, "آذر": 9, "دی": 10, "بهمن": 11, "اسفند": 12,
}
GREGORIAN_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
    "ژانویه": 1, "فوریه": 2, "مارس": 3, "آوریل": 4, "ژوئن": 6, "جون": 6, "ژوئیه": 7, "جولای": 7,
    "اوت": 8, "آگوست": 8, "اگوست": 8, "سپتامبر": 9, "اکتبر": 10, "نوامبر": 11, "دسامبر": 12,
}

_ISO = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_COMPACT = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")
_LAST_N = [
    re.compile(r"(?:last|past|previous)\s+(\d{1,3})\s+days?"),
    re.compile(r"(\d{1,3})\s*روز\s*(?:اخیر|گذشته|آخر|قبل)"),
    re.compile(r"(?:آخرین|اخیر)\s*(\d{1,3})\s*روز"),
]
_LAST_WEEK = ("last week", "past week", "this week", "هفته گذشته", "هفته اخیر", "هفته آخر", "یک هفته اخیر",
              "یک هفته گذشته", "این هفته")
_LAST_MONTH = ("last month", "past month", "this month", "ماه گذشته", "ماه اخیر", "ماه آخر", "یک ماه اخیر",
               "یک ماه گذشته", "این ماه")
_YESTERDAY = ("yesterday", "دیروز")
_DAY_BEFORE_YESTERDAY = ("day before yesterday", "the day before yesterday", "پریروز", "پری روز")
_RANGE_WORDS = ("to", "until", "till", "through", "and", "تا", "الی", "لغایت", "و", "-")


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> date:
    """Convert a Jalali (Solar Hijri) date to a Gregorian date."""
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd
    days += (jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    month_days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 12 and gd > month_days[gm]:
        gd -= month_days[gm]
        gm += 1
    return date(gy, gm + 1, gd)


def gregorian_to_jalali_year(d: date) -> int:
    """Jalali year containing the Gregorian date (good enough for month lookups)."""
    return d.year - 621 if (d.month, d.day) >= (3, 21) else d.year - 622


def _jalali_month_range(jy: int, jm: int) -> tuple[date, date]:
    start = jalali_to_gregorian(jy, jm, 1)
    length = 31 if jm <= 6 else (30 if jm <= 11 else 29)
    return start, start + timedelta(days=length - 1)


def _gregorian_month_range(gy: int, gm: int) -> tuple[date, date]:
    start = date(gy, gm, 1)
    nxt = date(gy + (gm == 12), gm % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def _make_date(y: int, m: int, d: int) -> date | None:
    try:
        if 1300 <= y <= 1500:
            return jalali_to_gregorian(y, m, d)
        return date(y, m, d)
    except (ValueError, IndexError):
        return None


@dataclass
class DateSpec:
    dates: list[date] = field(default_factory=list)  # specific days
    date_from: date | None = None
    date_to: date | None = None
    latest: bool = False
    text: str = ""  # question text with date expressions removed

    @property
    def found(self) -> bool:
        return bool(self.dates or self.date_from or self.date_to or self.latest)


def extract_dates(text: str, anchor: date | None = None) -> DateSpec:
    """Find dates in normalized text. Relative ranges are anchored on the latest data day."""
    spec = DateSpec(text=text)
    anchor = anchor or date.today()
    t = text

    found: list[tuple[int, int, date]] = []
    for rx in (_ISO, _COMPACT):
        for m in rx.finditer(t):
            d = _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if d:
                found.append((m.start(), m.end(), d))
    for start, end, _ in found:
        t = mask(t, start, end)

    # "18 خرداد 1405", "8 june 2026", "june 8"
    month_hits: list[tuple[int, int, date, date]] = []
    for name, num in {**JALALI_MONTHS, **GREGORIAN_MONTHS}.items():
        jalali = name in JALALI_MONTHS
        for m in re.finditer(rf"(?:(\d{{1,2}})\s*)?(?<![\w]){re.escape(name)}(?![\w])(?:\s*(\d{{1,2}})(?!\d))?(?:\s*(\d{{4}}))?", t):
            if name in ("مه", "می", "may") and not m.group(3):
                continue  # too ambiguous without a year
            day = m.group(1) or m.group(2)
            if jalali:
                year = int(m.group(3)) if m.group(3) else gregorian_to_jalali_year(anchor)
                month_start, month_end = _jalali_month_range(year, num)
                if day:
                    d = jalali_to_gregorian(year, num, int(day))
                    month_start = month_end = d
            else:
                year = int(m.group(3)) if m.group(3) else anchor.year
                try:
                    month_start, month_end = _gregorian_month_range(year, num)
                    if day:
                        month_start = month_end = date(year, num, int(day))
                except ValueError:
                    continue
            month_hits.append((m.start(), m.end(), month_start, month_end))
    for start, end, _, _ in month_hits:
        t = mask(t, start, end)

    # Relative ranges
    rel_from: date | None = None
    for rx in _LAST_N:
        m = rx.search(t)
        if m:
            n = max(1, int(m.group(1)))
            rel_from = anchor - timedelta(days=n - 1)
            t = mask(t, m.start(), m.end())
            break
    if rel_from is None:
        for terms, days in ((_LAST_WEEK, 7), (_LAST_MONTH, 30)):
            m = find_term(t, terms)
            if m:
                rel_from = anchor - timedelta(days=days - 1)
                t = mask(t, m.start(), m.end())
                break
    m = find_term(t, _DAY_BEFORE_YESTERDAY)
    if m:
        found.append((m.start(), m.end(), anchor - timedelta(days=2)))
        t = mask(t, m.start(), m.end())
    m = find_term(t, _YESTERDAY)
    if m:
        found.append((m.start(), m.end(), anchor - timedelta(days=1)))
        t = mask(t, m.start(), m.end())

    spec.text = t
    days = sorted({d for _, _, d in found})

    if rel_from is not None:
        spec.date_from, spec.date_to = rel_from, anchor
    elif month_hits and not days:
        spec.date_from = min(h[2] for h in month_hits)
        spec.date_to = max(h[3] for h in month_hits)
        if spec.date_from == spec.date_to:
            spec.dates, spec.date_from, spec.date_to = [spec.date_from], None, None
    elif len(days) >= 2 and _is_range(text):
        spec.date_from, spec.date_to = days[0], days[-1]
    elif days:
        spec.dates = days
    return spec


def _is_range(text: str) -> bool:
    """Two dates joined by a range word ("from X to Y", "X تا Y")."""
    return bool(re.search(r"(?:from|between|از|بین)\b|(?:\sto\s|\suntil\s|\still\s|تا|الی|لغایت)", text))
