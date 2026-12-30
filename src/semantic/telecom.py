"""Index of the validated telecom KPI catalog (semantic/telecom_kpi_catalog.yaml).

The catalog describes 45 vendor/technology tables in the SQL Server ``telecom`` schema
and ~1,200 KPIs. The analyst never sends all of it to the LLM: ``select()`` picks the
tables and metrics a question needs and ``render_context()`` turns them into a compact
description with units, aggregation rules, data coverage, and quality flags.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.engine.text import find_term, has_any, is_persian, mask, normalize, term_pattern

try:
    from yaml import CSafeLoader as _Loader
except ImportError:  # pragma: no cover - libyaml is optional
    from yaml import SafeLoader as _Loader

CATALOG_PATH = Path(__file__).resolve().parents[2] / "semantic" / "telecom_kpi_catalog.yaml"

FAMILY_TERMS: dict[str, tuple[str, ...]] = {
    "traffic_volume": ("traffic", "payload", "volume", "data usage", "busiest", "high traffic", "top traffic",
                       "most loaded", "least loaded", "heavily loaded",
                       "ترافیک", "پیلود", "حجم", "پرترافیک", "پر ترافیک", "کم ترافیک", "کم‌ترافیک", "شلوغ",
                       "erlang", "erlangs", "ارلنگ", "ارلانگ"),
    "user_throughput": (
        "throughput",
        "speed",
        "data rate",
        "download speed",
        "upload speed",
        "سرعت",
        "تروپوت",
        "توان عملیاتی",
    ),
    "cell_throughput": ("cell throughput", "scheduling throughput", "تروپوت سلول"),
    "radio_resource_utilization": (
        "prb",
        "utilization",
        "utilisation",
        "resource block",
        "radio load",
        "بهره وری",
        "اشغال",
        "لود",
    ),
    "accessibility": (
        "cssr",
        "setup success",
        "call setup",
        "accessibility",
        "access success",
        "establishment",
        "attach",
        "rrc setup",
        "erab setup",
        "اکسسیبیلیتی",
        "برقراری",
        "موفقیت برقراری",
    ),
    "retainability": (
        "drop",
        "drops",
        "cdr",
        "dcr",
        "retainability",
        "abnormal release",
        "call drop",
        "دراپ",
        "قطع تماس",
        "افت تماس",
        "قطعی تماس",
        "ریتینبیلیتی",
    ),
    "mobility": (
        "handover",
        "hand over",
        "hosr",
        "ho success",
        "csfb",
        "irat",
        "mobility",
        "هندآور",
        "هندوور",
        "هند اور",
        "جابجایی",
    ),
    "cell_availability": (
        "availability",
        "outage",
        "downtime",
        "unavailability",
        "دسترس پذیری",
        "در دسترس",
        "قطعی سایت",
        "خاموشی",
    ),
    "congestion": ("congestion", "blocking", "blocked", "ازدحام", "کانجشن", "بلاکینگ", "بلاک"),
    "channel_quality": ("cqi", "mcs", "channel quality", "کیفیت کانال"),
    "radio_quality": (
        "interference",
        "noise",
        "rtwp",
        "rssi",
        "sinr",
        "bler",
        "rxqual",
        "radio quality",
        "تداخل",
        "نویز",
        "کیفیت رادیویی",
    ),
    "users": (
        "users",
        "user count",
        "subscribers",
        "rrc connected",
        "connected users",
        "کاربر",
        "کاربران",
        "مشترک",
    ),
    "coverage": ("timing advance", "coverage", "distance", "پوشش", "فاصله"),
    "latency": ("latency", "delay", "ping", "تاخیر"),
    "packet_loss": ("packet loss", "پکت لاس"),
    "traffic_mix": ("share", "سهم"),
    "inventory": (
        "site count",
        "sector count",
        "number of sites",
        "how many sites",
        "تعداد سایت",
        "تعداد سکتور",
    ),
    "spectral_efficiency": ("spectral efficiency", "بازدهی طیفی"),
    "codec_usage": ("amr", "half rate", "codec", "کدک"),
}
VOICE_TERMS = (
    "voice",
    "erlang",
    "call",
    "calls",
    "speech",
    "volte",
    "صوتی",
    "صوت",
    "تماس",
    "مکالمه",
    "ارلنگ",
    "ارلانگ",
    "ولت",
    "cc2",  # CC2/CC3 report families are circuit-switched (voice) KPIs
    "cc3",
    "cs",
)
# RD2/RD3/RD4 and CC2/CC3 are the operator's report (sheet/table) names per technology;
# U900/U2100 and L1800... are layer names that also identify the technology.
TECH_TERMS: dict[str, tuple[str, ...]] = {
    "2G": ("2g", "gsm", "edge", "gprs", "rd2", "cc2", "g900", "g1800", "نسل دو", "دو جی", "تو جی", "۲جی"),
    "3G": ("3g", "umts", "wcdma", "hsdpa", "hsupa", "hspa", "rd3", "cc3", "u900", "u2100",
           "نسل سه", "سه جی", "تری جی", "تریجی", "۳جی"),
    "4G": ("4g", "lte", "volte", "rd4", "l900", "l1800", "l2100", "l2300", "l2600",
           "نسل چهار", "چهار جی", "فور جی", "فورجی", "۴جی"),
    "5G": ("5g", "nr", "nsa", "endc", "en-dc", "نسل پنج", "پنج جی", "فایو جی", "فایوجی", "۵جی"),
}
VENDOR_TERMS: dict[str, tuple[str, ...]] = {
    "Ericsson": ("ericsson", "eric", "اریکسون", "اریکسن"),
    "Huawei": ("huawei", "هواوی", "هوآوی"),
    "Nokia": ("nokia", "نوکیا"),
}
GRAIN_TERMS: dict[str, tuple[str, ...]] = {
    "cell": ("cell", "cells", "سلول", "سل"),
    "sector": ("sector", "sectors", "سکتور"),
    "site": ("site", "sites", "سایت", "سات"),  # "ساتهای" is a common typo of سایت‌های
    "city": ("city", "cities", "شهر", "شهرها"),
    "province": ("province", "provinces", "استان", "استانها"),
    "bsc": ("bsc",),
    "rnc": ("rnc",),
}
BUSY_HOUR_TERMS = ("busy hour", "bh", "peak hour", "ساعت پرترافیک", "ساعت شلوغ", "ساعت اوج", "پیک")
DAILY_TERMS = ("daily", "per day", "روزانه")
BAND_TERMS = ("band", "bands", "layer", "layers", "frequency", "باند", "لایه", "فرکانس")
CARRIER_TERMS = ("carrier", "carriers", "کریر", "کریرها")
VENDOR_QUESTION_TERMS = ("which vendor", "which vendors", "what vendors", "vendors in", "vendor mix",
                         "کدام vendor", "چه vendor", "وندور", "وندورها", "کدام وندور", "سازنده", "تامین کننده")
# 3G RNC (R171E, Huawei stored as Ahwaz_R612H) and 2G BSC (B044H) codes: letter + number + vendor letter
CONTROLLER_CODE = re.compile(r"(?<![A-Z0-9])([RB]\d{2,5}[EHN])(?![A-Z0-9])")
# "Which dates does the database hold?" (users write both آخرین and اخرین)
COVERAGE_DATA_TERMS = ("دیتا", "داده", "دیتابیس", "پایگاه داده", "data", "database", "dataset")
COVERAGE_ASK_TERMS = (
    "چه تاریخ", "چه تاریخی", "کدام تاریخ", "چه روز", "چه روزی", "چه روزهایی", "تا کی", "از کی", "بازه",
    "آخرین", "اخرین", "جدیدترین", "به روز", "بروز", "آپدیت", "اپدیت", "موجود", "بارگذاری",
    "latest", "last", "most recent", "newest", "what date", "which date", "which dates", "date range",
    "coverage", "available", "up to date", "updated", "loaded",
)
# Provincial capital per province (Persian), used only to resolve city names found in two provinces
_CAPITALS_FA = {normalize(city): province for city, province in (
    ("تبریز", "East Azarbaijan"), ("ارومیه", "West Azarbaijan"), ("اردبیل", "Ardebil"), ("اصفهان", "Esfahan"),
    ("کرج", "Alborz"), ("ایلام", "Ilam"), ("بوشهر", "Bushehr"), ("تهران", "Tehran"),
    ("شهرکرد", "Chahar Mahal Va Bakhtiari"), ("بیرجند", "South Khorasan"), ("مشهد", "Khorasan Razavi"),
    ("بجنورد", "North Khorasan"), ("اهواز", "Khuzestan"), ("زنجان", "Zanjan"), ("سمنان", "Semnan"),
    ("زاهدان", "Sistan Va Baluchestan"), ("شیراز", "Fars"), ("قزوین", "Qazvin"), ("قم", "Qom"),
    ("سنندج", "Kordestan"), ("کرمان", "Kerman"), ("کرمانشاه", "Kermanshah"),
    ("یاسوج", "Kohgiluyeh Va Boyer Ahmad"), ("گرگان", "Golestan"), ("رشت", "Gilan"), ("خرم‌آباد", "Lorestan"),
    ("ساری", "Mazandaran"), ("اراک", "Markazi"), ("بندرعباس", "Hormozgan"), ("همدان", "Hamedan"), ("یزد", "Yazd"),
)}
TOP_TERMS = ("top", "highest", "most", "busiest", "largest", "biggest", "high traffic", "بیشترین", "بالاترین",
             "پرترافیک", "پر ترافیک", "پرترافیک‌ترین", "شلوغ", "برترین")
BOTTOM_TERMS = ("lowest", "least", "least loaded", "bottom", "smallest", "low traffic", "کمترین", "پایین‌ترین", "کم ترافیک",
                "کم‌ترافیک")
HOURLY_TERMS = ("hourly", "per hour", "hour by hour", "ساعتی", "ساعت به ساعت")
COUNT_TERMS = ("how many", "number of", "count", "count of", "تعداد", "چند", "چندتا", "چنتا", "چه تعداد")
DIAGNOSTIC_TERMS = (
    "why",
    "reason",
    "cause",
    "root cause",
    "diagnose",
    "diagnosis",
    "investigate",
    "worst",
    "poor",
    "bad",
    "problem",
    "problems",
    "issue",
    "issues",
    "degraded",
    "degradation",
    "anomaly",
    "anomalies",
    "outlier",
    "correlation",
    "correlate",
    "health",
    "چرا",
    "علت",
    "دلیل",
    "بدترین",
    "ضعیف",
    "مشکل",
    "مشکلات",
    "مشکل دار",
    "افت",
    "ناهنجار",
    "سلامت",
    "عیب یابی",
)

# Province daily history (dbo): payload per technology and 4G/5G user throughput for every
# province over months. The telecom schema holds cell/sector detail for few days only, so the
# analyst uses this table for province-level trends and history.
HISTORY_TABLE = "dbo.IRAN_PS_Province_Daily"
HISTORY_COLUMNS = (
    ("Date", "day"),
    ("NE", "province, English name (Tehran, Esfahan, Khorasan Razavi, ...)"),
    ("2G_Payload_Total_Prov", "2G data payload, GB, additive"),
    ("3G_data_traffic_GB_Porv", "3G data payload, GB, additive"),
    ("4G_Total_Data_Traffic_GB_Province", "4G data payload, GB, additive"),
    ("5G_Total_Data_Traffic_GB_Province", "5G data payload, GB, additive"),
    ("4G_User_Throughput_DL_Mbps_Province", "4G DL user throughput, Mbps, never sum"),
    ("5G_Downlink_User_Throughput_Mbps_Province", "5G DL user throughput, Mbps, never sum"),
)
TREND_TERMS = ("trend", "history", "over time", "last week", "last month", "daily", "per day", "growth",
               "change", "drop", "increase", "decrease", "روند", "تاریخچه", "هفته", "ماه", "روزانه", "رشد",
               "افت", "کاهش", "افزایش", "تغییر")

# What the deterministic dbo templates already answer well (province PS traffic/throughput
# and Tehran LTE sector hourly KPIs). Everything else goes to the catalog-driven analyst.
LEGACY_FAMILIES = {
    "traffic_volume",
    "user_throughput",
    "radio_resource_utilization",
    "users",
    "traffic_mix",
}


@dataclass(frozen=True)
class Metric:
    table: str
    column: str
    source: str
    family: str
    unit: str
    aggregation: str
    better: str
    weight: str
    flags: tuple[str, ...]
    aliases: tuple[str, ...]
    storage: str
    valid_range: tuple[float, float] | None
    profile: dict[str, Any]

    @property
    def usable(self) -> bool:
        return "all_null" not in self.flags


@dataclass
class Table:
    id: str
    physical: str
    technology: str
    vendor: str
    domain: str
    entity: str
    time_grain: str
    description: str
    dimensions: list[tuple[str, str]]
    metrics: list[Metric]
    coverage: dict[str, Any]
    entity_key: list[str] = field(default_factory=list)
    inventory_role: dict[str, Any] = field(default_factory=dict)
    operator: str = ""  # MTN Irancell / MCI / "MTN Irancell vs MCI"; empty = the MCI vendor tables
    notes: list[str] = field(default_factory=list)  # analysis rules shown with the table

    @property
    def busy_hour(self) -> bool:
        return self.time_grain == "daily_busy_hour"


@dataclass
class Signals:
    """What a question mentions, resolved against the catalog vocabulary."""

    families: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    vendors: list[str] = field(default_factory=list)
    grains: list[str] = field(default_factory=list)
    provinces: list[str] = field(default_factory=list)
    cities: list[str] = field(default_factory=list)
    controllers: list[str] = field(default_factory=list)  # RNC/BSC codes named in the question
    voice: bool = False
    busy_hour: bool = False
    daily: bool = False
    diagnostic: bool = False
    count: bool = False
    hourly: bool = False

    def analyst_reasons(self) -> list[str]:
        """Why the deterministic templates cannot answer this question."""
        reasons = [f"family:{f}" for f in self.families if f not in LEGACY_FAMILIES]
        if self.voice:
            reasons.append("voice")
        if self.busy_hour:
            reasons.append("busy_hour")
        reasons += [f"grain:{g}" for g in self.grains if g in ("cell", "city", "bsc", "rnc", "site")]
        if "sector" in self.grains and not self.hourly:
            reasons.append("grain:sector")
        reasons += [f"technology:{t}" for t in self.technologies if t in ("2G", "3G")]
        if "Nokia" in self.vendors:
            reasons.append("vendor:Nokia")
        if self.cities:
            reasons.append("city")
        if self.controllers:
            reasons.append("controller")
        if self.diagnostic:
            reasons.append("diagnostic")
        return reasons


class TelecomCatalog:
    """Searchable view of the telecom semantic catalog."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = raw
        self.header = raw.get("catalog", {})
        self.tables: dict[str, Table] = {}
        for t in raw.get("tables", []):
            metrics = [
                Metric(
                    table=t["id"],
                    column=m["physical_column"],
                    source=m["source_column"],
                    family=m.get("family", "other"),
                    unit=m.get("unit", "unknown"),
                    aggregation=m.get("default_aggregation", ""),
                    better=m.get("better_when", "context_dependent"),
                    weight=m.get("weight_column", "") or "",
                    flags=tuple(m.get("quality_flags", []) or []),
                    aliases=tuple(m.get("aliases", []) or []),
                    storage=m.get("storage_type", "") or "",
                    valid_range=tuple(m["valid_range"]) if m.get("valid_range") else None,
                    profile=m.get("profile", {}) or {},
                )
                for m in t.get("metrics", [])
            ]
            self.tables[t["id"]] = Table(
                id=t["id"],
                physical=t.get("physical_table", f"telecom.{t['id']}"),
                technology=t.get("technology", ""),
                vendor=t.get("vendor", ""),
                domain=t.get("domain", ""),
                entity=t.get("entity_grain", ""),
                time_grain=t.get("time_grain", ""),
                description=t.get("description", ""),
                dimensions=[
                    (d["physical_column"], d.get("semantic_role", ""))
                    for d in t.get("dimensions", [])
                ],
                metrics=metrics,
                coverage=t.get("coverage", {}) or {},
                entity_key=list(t.get("entity_key", []) or []),
                inventory_role=t.get("inventory_role", {}) or {},
                operator=t.get("operator", "") or "",
                notes=list(t.get("analysis_notes", []) or []),
            )
        geo = raw.get("geography_values", {}) or {}
        self.provinces: list[dict[str, Any]] = geo.get("provinces", []) or []
        self.naming: dict[str, Any] = raw.get("naming_convention", {}) or {}
        # RNC / BSC codes ("R171E", "B044H") with their stored spellings, vendor, cells, provinces
        self.controllers: dict[str, dict[str, Any]] = {
            str(c["code"]).upper(): c for c in raw.get("controllers", []) or []
        }

    # -- question analysis --------------------------------------------------

    def signals(self, question: str) -> Signals:
        text = normalize(question)
        s = Signals()
        s.families = [f for f, terms in FAMILY_TERMS.items() if has_any(text, terms)]
        if (
            "cell_throughput" in s.families
            and "user_throughput" in s.families
            and not has_any(text, ("user", "کاربر"))
        ):
            s.families.remove("user_throughput")
        s.technologies = [t for t, terms in TECH_TERMS.items() if has_any(text, terms)]
        s.vendors = [v for v, terms in VENDOR_TERMS.items() if has_any(text, terms)]
        s.grains = [g for g, terms in GRAIN_TERMS.items() if has_any(text, terms)]
        s.voice = has_any(text, VOICE_TERMS)
        s.busy_hour = has_any(text, BUSY_HOUR_TERMS)
        s.diagnostic = has_any(text, DIAGNOSTIC_TERMS)
        s.daily = has_any(text, DAILY_TERMS)
        s.count = has_any(text, COUNT_TERMS)
        s.hourly = has_any(text, HOURLY_TERMS)
        self._match_places(text, s)
        for code in CONTROLLER_CODE.findall(question.upper()):
            controller = self.controllers.get(code)
            if not controller or code in s.controllers:
                continue
            s.controllers.append(code)
            # a controller fixes technology and vendor (R171E is 3G Ericsson)
            if controller.get("technology") and controller["technology"] not in s.technologies:
                s.technologies.append(controller["technology"])
            if controller.get("vendor") and controller["vendor"] not in s.vendors:
                s.vendors.append(controller["vendor"])
            grain = str(controller.get("type", "")).lower()
            if grain and grain not in s.grains:
                s.grains.append(grain)
        return s

    def _place_names(self) -> list[tuple[str, str, str, str]]:
        """(normalized name, kind, province, city) for every province/city name, longest first."""
        if getattr(self, "_place_index", None) is not None:
            return self._place_index
        from src.engine.catalog import PROVINCE_ALIASES

        def ok(name: str) -> bool:
            # 2-letter Persian names are real ("قم"); 2-letter Latin strings are province codes
            return bool(name) and (len(name) > 2 or (is_persian(name) and len(name) >= 2))

        city_keys = {
            normalize(n) for p in self.provinces for c in p.get("cities", [])
            for n in (c.get("name", ""), c.get("name_fa", "")) if n
        }
        entries: dict[str, tuple[str, str, str]] = {}
        for p in self.provinces:
            own = {p["name"], p.get("name_fa", ""), *p.get("spellings", [])}
            # rule-engine aliases add short forms ("سیستان", "کهگیلویه"); capitals in that list
            # ("شیراز", "کرج") stay cities, so a city question is not widened to its province
            extra = {a for a in PROVINCE_ALIASES.get(p["name"], ()) if normalize(a) not in city_keys}
            for n in own | extra:
                if ok(n):
                    entries[normalize(n)] = ("province", p["name"], "")
        cities: list[tuple[str, str, str, str]] = []
        for p in self.provinces:
            for city in p.get("cities", []):
                for n in (city.get("name", ""), city.get("name_fa", "")):
                    key = normalize(n)
                    # a city named like a province ("Tehran") is resolved as the province
                    if ok(n) and key not in entries:
                        cities.append((key, "city", p["name"], city["name"]))
        index = [(k, kind, prov, "") for k, (kind, prov, _) in entries.items()] + cities
        index.sort(key=lambda e: len(e[0]), reverse=True)
        self._place_index = index
        return index

    def _match_places(self, text: str, s: Signals) -> None:
        """Provinces and cities in the question; longest names win and mask their span, so
        "خرم آباد" is not also read as the city "آباد"."""
        city_hits: dict[tuple[int, int], list[tuple[str, str]]] = {}
        masked = text
        for key, kind, province, city in self._place_names():
            m = term_pattern(key).search(masked)
            if not m:
                continue
            if kind == "province":
                if province not in s.provinces:
                    s.provinces.append(province)
                masked = mask(masked, m.start(), m.end())
                continue
            span = (m.start(), m.end())
            if any(a <= span[0] and span[1] <= b and span != (a, b) for a, b in city_hits):
                continue
            city_hits.setdefault(span, []).append((province, city))
        for span in sorted(city_hits):
            options = city_hits[span]
            if len(options) > 1:
                # same name in several provinces: a province named in the question, else the capital
                named = [o for o in options if o[0] in s.provinces]
                capital = [o for o in options if self._is_capital(o)]
                options = named or capital or options[:1]
            for province, city in options:
                label = f"{city} ({province})"
                if label not in s.cities:
                    s.cities.append(label)

    def _is_capital(self, option: tuple[str, str]) -> bool:
        province, city = option
        for p in self.provinces:
            if p["name"] != province:
                continue
            for c in p.get("cities", []):
                if c.get("name") == city and _CAPITALS_FA.get(normalize(c.get("name_fa", ""))) == province:
                    return True
        return False

    # -- selection ------------------------------------------------------------

    def _metric_score(self, metric: Metric, table: Table, s: Signals, text: str) -> float:
        if not metric.usable:
            return -1
        score = 0.0
        if metric.family in s.families:
            score += 6
        if s.voice and (metric.unit == "erlang" or table.domain == "voice"):
            score += 3
        for alias in metric.aliases:
            if len(alias) > 3 and normalize(alias) in text:
                score += 4
                break
        if metric.better in ("higher", "lower"):
            score += 0.5
        if "unit_unconfirmed" in metric.flags:
            score -= 0.5
        return score

    def _table_score(self, table: Table, s: Signals) -> float:
        score = 0.0
        if s.technologies:
            tech_ok = table.technology in s.technologies or (table.technology == "multi_technology")
            if not tech_ok:
                return -100
            score += 3 if table.technology in s.technologies else 1
        if s.vendors:
            if table.vendor in s.vendors:
                score += 3
            elif table.vendor != "multi_vendor":
                return -100
        if s.voice:
            score += (
                3 if table.domain == "voice" or table.technology in ("multi_technology",) else 0
            )
        elif table.domain == "voice" and not (
            {"retainability", "accessibility", "mobility", "congestion"} & set(s.families)
        ):
            score -= 2
        if s.busy_hour:
            score += 2 if table.busy_hour else -3
        elif table.busy_hour:
            score -= 3 if s.daily else 1.5
        if not s.technologies and not s.voice and table.technology == "4G":
            score += 0.5  # LTE carries most data traffic; the usual default
        for grain in s.grains:
            if table.entity == grain or (grain == "cell" and table.entity in ("cell", "segment")):
                score += 2
        if s.cities and any(role == "city" for _, role in table.dimensions):
            score += 1
        return score

    def select(
        self, question: str, max_tables: int = 6, max_metrics: int = 14
    ) -> tuple[Signals, list[tuple[Table, list[Metric]]]]:
        """Pick the tables and metrics most relevant to the question."""
        s = self.signals(question)
        text = normalize(question)
        scored: list[tuple[float, Table, list[Metric]]] = []
        for table in self.tables.values():
            base = self._table_score(table, s)
            if base <= -50:
                continue
            ranked = sorted(
                ((self._metric_score(m, table, s, text), m) for m in table.metrics),
                key=lambda pair: pair[0],
                reverse=True,
            )
            ranked = [(sc, m) for sc, m in ranked if sc > 0]
            if not ranked:
                continue
            best = ranked[0][0] + sum(sc for sc, _ in ranked[1:4]) * 0.15
            picked = [m for _, m in ranked[:max_metrics]]
            picked += self._companions(table, picked, s)
            scored.append((base + best, table, picked))
        scored.sort(key=lambda item: item[0], reverse=True)
        return s, [(table, metrics) for _, table, metrics in scored[:max_tables]]

    @staticmethod
    def _companions(table: Table, picked: list[Metric], s: Signals) -> list[Metric]:
        """Add weight columns and (for diagnostic questions) volume/quality context."""
        have = {m.column for m in picked}
        extra: list[Metric] = []
        wanted = {m.weight for m in picked if m.weight}
        if s.diagnostic:
            families = {
                "traffic_volume",
                "radio_resource_utilization",
                "users",
                "cell_availability",
                "channel_quality",
            }
            wanted.update(m.column for m in table.metrics if m.usable and m.family in families)
        for m in table.metrics:
            if m.column in wanted and m.column not in have and m.usable:
                extra.append(m)
                have.add(m.column)
        return extra[:8]

    # -- prompt context -------------------------------------------------------

    def render_context(self, question: str, max_tables: int = 6) -> tuple[str, list[str]]:
        """Return (prompt context, selected physical tables)."""
        s, selection = self.select(question, max_tables=max_tables)
        lines: list[str] = []
        rules = self.header.get("default_sql_rules", [])
        if rules:
            lines.append("GLOBAL SQL RULES:")
            lines += [f"- {r}" for r in rules]
        lines.append("")
        lines.append(
            "QUESTION SIGNALS: "
            f"families={s.families or '-'} technologies={s.technologies or '-'} vendors={s.vendors or '-'} "
            f"entity={s.grains or '-'} voice={s.voice} busy_hour={s.busy_hour} diagnostic={s.diagnostic}"
        )
        place_lines = self._place_lines(s, [t for t, _ in selection])
        if place_lines:
            lines.append("PLACES (use the spelling each table stores):")
            lines += place_lines
        naming = self.naming_lines()
        if naming:
            lines.append("NAMING CONVENTION (derive site/sector/band from cell names):")
            lines += naming
        controller_lines = self.controller_lines(s)
        if controller_lines:
            lines.append("CONTROLLERS (RNC = [elementid] in 3G tables, BSC = [bsc] in 2G tables):")
            lines += controller_lines
        footprint = self.footprint_lines(s.provinces)
        if footprint:
            lines.append("NETWORK FOOTPRINT (vendors per technology, distinct cells/sectors on the latest day):")
            lines += footprint
        lines.append("")
        lines.append("CANDIDATE TABLES (best first):")
        for table, metrics in selection:
            cov = table.coverage
            lines.append(
                f"\n## {table.physical}  [{table.technology} | vendor={table.vendor} | grain={table.entity} | "
                f"time={table.time_grain} | domain={table.domain}]"
            )
            lines.append(
                f"coverage: dates {cov.get('date_from')}..{cov.get('date_to')} ({cov.get('distinct_days')} day), "
                f"rows={cov.get('row_count')}"
                + (
                    f", vendor values={cov.get('vendor_values')}"
                    if cov.get("vendor_values")
                    else ""
                )
                + (
                    f", provinces={len(cov.get('province_values', []))}"
                    if cov.get("province_values")
                    else ""
                )
                + (
                    f", city null share={cov.get('city_null_share')}"
                    if "city_null_share" in cov
                    else ""
                )
                + (
                    f", distinct sectors={cov.get('distinct_sectors')}"
                    if cov.get("distinct_sectors")
                    else ""
                )
                + (
                    f", distinct cells={cov.get('distinct_cells')}"
                    if cov.get("distinct_cells")
                    else ""
                )
            )
            lines.append("dimensions: " + ", ".join(f"[{c}]:{r}" for c, r in table.dimensions))
            if table.entity_key:
                lines.append(
                    "entity key (one row per entity per day; COUNT DISTINCT these together): "
                    + ", ".join(f"[{k}]" for k in table.entity_key)
                )
            lines.append(
                "metrics (column | family | unit | aggregation | better_when | weight | observed min..max | flags):"
            )
            for m in metrics:
                p = m.profile
                lines.append(
                    f"- [{m.column}] | {m.family} | {m.unit} | {m.aggregation} | {m.better} | "
                    f"{m.weight or '-'} | {p.get('min')}..{p.get('max')} (mean {p.get('mean')})"
                    + (f" | valid {list(m.valid_range)}" if m.valid_range else "")
                    + (f" | {m.storage}: TRY_CAST" if m.storage and m.usable else "")
                    + (
                        f" | {', '.join(f for f in m.flags if f != 'counter_glitch_values_outside_0_100')}"
                        if m.flags
                        else ""
                    )
                    + (
                        f" | {p.get('rows_outside_0_100')} glitch rows"
                        if p.get("rows_outside_0_100")
                        else ""
                    )
                )
        return "\n".join(lines), [t.physical for t, _ in selection]

    def _place_lines(self, s: Signals, tables: list[Table]) -> list[str]:
        lines = []
        for name in s.provinces:
            province = next(p for p in self.provinces if p["name"] == name)
            spellings = set(province.get("spellings", []))
            codes = province.get("codes", [])
            per_table = []
            for table in tables:
                values = set(table.coverage.get("province_values", []))
                hit = sorted(values & spellings)
                prefix = table.coverage.get("province_code_prefix") or {}
                if hit:
                    per_table.append(f"{table.id}=[province] '{hit[0]}'")
                elif values:
                    per_table.append(f"{table.id}=NOT SERVED (this vendor has no rows there)")
                elif codes and prefix.get("share_of_rows_with_province_code", 0) >= 0.9:
                    # site naming convention: names start with the province code
                    per_table.append(f"{table.id}=LEFT([{prefix['column']}],2)='{codes[0]}'")
                else:
                    per_table.append(f"{table.id}=NOT COVERED")
            lines.append(f"- province {name} ({province.get('name_fa')}): " + ", ".join(per_table))
        for city in s.cities:
            lines.append(
                f"- city {city}: filter [city] (English name) where the table has a city column"
            )
        return lines

    def unknown_controllers(self, question: str) -> list[str]:
        """RNC/BSC-looking codes in the question that the database does not contain."""
        return [c for c in dict.fromkeys(CONTROLLER_CODE.findall(question.upper())) if c not in self.controllers]

    def similar_controllers(self, code: str, limit: int = 5) -> list[str]:
        """Existing codes of the same type and vendor letter, closest number first."""
        digits = int(re.sub(r"\D", "", code) or 0)
        same = [c for c in self.controllers if c[0] == code[0] and c[-1] == code[-1]]
        return sorted(same, key=lambda c: abs(int(re.sub(r"\D", "", c) or 0) - digits))[:limit]

    def controller_lines(self, s: Signals) -> list[str]:
        """Planner facts for RNC/BSC questions: stored spelling, vendor, tables, provinces."""
        lines = []
        for code in s.controllers:
            c = self.controllers[code]
            stored = ", ".join(f"'{v}'" for v in c.get("stored_values", []))
            places = ", ".join(f"{p['name']} {p['cells']} cells" for p in c.get("provinces", [])) or "-"
            tables = ", ".join(f"telecom.{t['table']}.[{t['column']}]" for t in c.get("tables", []))
            lines.append(
                f"- {c['type']} {code}: {c['technology']} {c['vendor']}, {c.get('cells')} cells ({places}); "
                f"filter [{c['tables'][0]['column'] if c.get('tables') else 'elementid'}] IN ({stored}) in {tables}"
            )
        if (s.controllers or {"rnc", "bsc"} & set(s.grains)):
            lines += [f"- {r}" for r in (self.naming.get("rules") or []) if r.startswith("Controllers:")]
        return lines

    # -- data coverage ----------------------------------------------------------

    def is_coverage_question(self, question: str) -> bool:
        """'Up to which date is data available?' — about the database itself, not a KPI value."""
        text = normalize(question)
        if not (has_any(text, COVERAGE_DATA_TERMS) and has_any(text, COVERAGE_ASK_TERMS)):
            return False
        # "latest data of Tehran 4G traffic" asks for KPI values unless it asks for a date
        asks_date = has_any(text, ("تاریخ", "روز", "date", "dates", "day", "days", "when", "کی", "بازه", "range",
                                   "coverage", "موجود", "available", "loaded", "بارگذاری"))
        return asks_date

    def coverage_summary(self) -> list[dict[str, Any]]:
        """Loaded days per telecom table, newest first (from the catalog profile)."""
        out = []
        for t in self.tables.values():
            cov = t.coverage
            if not cov.get("date_to"):
                continue
            out.append({
                "table": t.id, "technology": t.technology, "vendor": t.vendor, "grain": t.entity,
                "time": t.time_grain, "date_from": cov.get("date_from"), "date_to": cov.get("date_to"),
                "days": cov.get("distinct_days"), "loaded_days": list(cov.get("loaded_days") or []),
            })
        return sorted(out, key=lambda r: (r["date_to"], r["table"]), reverse=True)

    # -- network inventory ------------------------------------------------------

    def footprint_lines(self, provinces: list[str]) -> list[str]:
        """Which vendors serve each province per technology (from the catalog inventory)."""
        lines = []
        for name in provinces or []:
            province = next((p for p in self.provinces if p["name"] == name), None)
            inventory = (province or {}).get("inventory") or {}
            parts = []
            for tech in ("2G", "3G", "4G", "5G"):
                vendors = inventory.get(tech, {})
                if not vendors:
                    parts.append(f"{tech}: no data")
                    continue
                parts.append(f"{tech}: " + ", ".join(
                    f"{v} " + "/".join(f"{n} {kind}" for kind, n in counts.items())
                    for v, counts in sorted(vendors.items())
                ))
            lines.append(f"- {name}: " + "; ".join(parts))
        return lines

    def inventory_plan(self, question: str) -> dict[str, Any] | None:
        """Deterministic SQL for 'how many cells/sectors' questions, or None.

        Counts distinct entity keys on the latest day in the canonical inventory table of each
        technology and vendor, filtered by province (stored spelling or site-code prefix).
        """
        s = self.signals(question)
        text = normalize(question)
        kind = (
            "sites" if "site" in s.grains
            else "sectors" if "sector" in s.grains
            else "cells" if "cell" in s.grains
            else None
        )
        bands = [b for b in self.all_bands() if re.search(rf"(?<![a-z0-9]){b.lower()}(?![0-9])", text)]
        layer = (
            "carrier" if has_any(text, CARRIER_TERMS)
            else "band" if bands or has_any(text, BAND_TERMS)
            else ""
        )
        if layer and kind:
            s.count = True  # "3G cells per carrier" is a breakdown count
        if has_any(text, VENDOR_QUESTION_TERMS) and s.provinces and not s.families:
            # "which vendors serve Tehran?" -> cells per technology and vendor
            s.count, kind, vendor_question = True, kind or "cells", True
        else:
            vendor_question = False
        if not s.count or not kind or s.cities or len(s.provinces) > 1:
            return None
        if set(s.families) - {"inventory"}:
            return None  # a KPI question ("how many cells have drop > x") needs the planner
        if layer and not s.technologies:
            # a named band picks its technology (U2100 -> 3G); otherwise LTE, the layered network
            s.technologies = sorted({self.band_technology(b) for b in bands}) or ["4G"]
        source = "cells" if kind == "sites" or layer else kind
        tables = [
            t for t in self.tables.values()
            if t.inventory_role.get("entity") == source
            and (not s.technologies or t.technology in s.technologies)
            and (not s.vendors or t.vendor in s.vendors)
        ]
        if not tables:
            return None
        province = next((p for p in self.provinces if p["name"] in s.provinces), None)
        parts = []
        for t in sorted(tables, key=lambda t: (t.technology, t.vendor)):
            roles = dict((r, c) for c, r in t.dimensions)
            time_col = roles.get("time", "date")
            cell = f"[{roles['cell']}]" if "cell" in roles else ""
            if kind == "sites":
                if not cell:
                    continue
                key = self.name_sql("site", cell)
            else:
                key = (
                    "CONCAT(" + ", '|', ".join(f"[{k}]" for k in t.entity_key) + ")"
                    if len(t.entity_key) > 1 else f"[{t.entity_key[0]}]"
                )
            layer_sql = ""
            if layer and cell:
                layer_sql = self.layer_sql(cell, t.technology, layer)
            where = [f"[{time_col}] = (SELECT MAX([{time_col}]) FROM {t.physical})"]
            if bands and cell:
                where.append(
                    f"{self.layer_sql(cell, t.technology, 'band')} IN ("
                    + ", ".join(f"'{b}'" for b in bands) + ")"
                )
            if province:
                expr = t.inventory_role.get("province_expression", "")
                if expr.startswith("LEFT("):
                    values = province.get("codes", [])
                else:
                    stored = set(t.coverage.get("province_values", []))
                    values = sorted(stored & set(province.get("spellings", []) + province.get("codes", [])))
                if not values:
                    continue  # this vendor does not serve the province
                where.append(f"{expr} IN (" + ", ".join("'" + v.replace("'", "''") + "'" for v in values) + ")")
            layer_col = f"{layer_sql} AS [layer], " if layer else ""
            if layer and not layer_sql:
                layer_col = "'all' AS [layer], "
            parts.append(
                f"SELECT '{t.technology}' AS [technology], '{t.vendor}' AS [vendor], {layer_col}"
                f"COUNT(DISTINCT {key}) AS [{kind}], MAX(CAST([{time_col}] AS date)) AS [date] "
                f"FROM {t.physical} WHERE " + " AND ".join(where)
                + (f" GROUP BY {layer_sql}" if layer_sql else "")
            )
        if not parts:
            return None
        order = " ORDER BY [technology], [vendor]" + (", [layer]" if layer else "")
        return {
            "sql": " UNION ALL ".join(parts) + order,
            "entity": kind,
            "layer": layer,
            "vendor_question": vendor_question,
            "province": province,
            "signals": s,
        }

    def network_overview(self) -> dict[str, Any]:
        """Cells/sectors per technology, vendor, and province from the catalog inventory."""
        techs, vendors = ("2G", "3G", "4G", "5G"), ("Ericsson", "Huawei", "Nokia")
        by_tech = {t: {"technology": t, "cells": 0, "sectors": 0, "vendors": {}} for t in techs}
        provinces = []
        for p in self.provinces:
            entry = {"name": p["name"], "name_fa": p.get("name_fa", ""), "cells": 0,
                     "vendors": {}, "technologies": {}}
            for tech, per_vendor in (p.get("inventory") or {}).items():
                for vendor, counts in per_vendor.items():
                    cells, sectors = counts.get("cells", 0), counts.get("sectors", 0)
                    row = by_tech.setdefault(tech, {"technology": tech, "cells": 0, "sectors": 0, "vendors": {}})
                    row["cells"] += cells
                    row["sectors"] += sectors
                    row["vendors"][vendor] = row["vendors"].get(vendor, 0) + cells
                    entry["cells"] += cells
                    entry["vendors"][vendor] = entry["vendors"].get(vendor, 0) + cells
                    entry["technologies"][tech] = entry["technologies"].get(tech, 0) + cells
            provinces.append(entry)
        provinces.sort(key=lambda e: e["cells"], reverse=True)
        dates = [t.coverage.get("date_to") for t in self.tables.values() if t.coverage.get("date_to")]
        return {
            "as_of": max(dates) if dates else None,
            "totals": {
                "cells": sum(r["cells"] for r in by_tech.values()),
                "sectors_4g": by_tech.get("4G", {}).get("sectors", 0),
                "provinces": sum(1 for e in provinces if e["cells"]),
                "vendors": [v for v in vendors if any(v in r["vendors"] for r in by_tech.values())],
            },
            "technologies": [by_tech[t] for t in techs if t in by_tech],
            "provinces": provinces,
            "catalog": self.summary(),
        }

    def total_traffic_metric(self, table: Table) -> Metric | None:
        """The UL+DL data-volume column (GB) of a table, if it has one."""
        candidates = [
            m for m in table.metrics
            if m.usable and m.family == "traffic_volume" and m.unit in ("GB", "TB")
            and "volte" not in m.column and "erlang" not in m.column
        ]
        def combined(m: Metric) -> bool:
            words = set(re.split(r"[^a-z0-9]+", m.column))
            return ("ul" in words) == ("dl" in words)
        totals = [m for m in candidates if combined(m)]
        return (totals or candidates or [None])[0]

    def resolve_day(self, question: str, table: Table) -> tuple[str, str]:
        """Requested day for a single-day question and a note when it is not loaded.

        Relative words are anchored on the data: the latest loaded day is "yesterday"
        (files arrive the day after measurement), so "the day before yesterday" is one day earlier.
        """
        from datetime import date, timedelta

        from src.engine.dates import extract_dates

        latest = table.coverage.get("date_to") or ""
        first = table.coverage.get("date_from") or latest
        if not latest:
            return "", ""
        anchor = date.fromisoformat(latest) + timedelta(days=1)
        spec = extract_dates(normalize(question), anchor)
        wanted = spec.dates[-1].isoformat() if spec.dates else ""
        loaded = table.coverage.get("loaded_days") or []
        if not wanted:
            return latest, ""
        if (wanted in loaded) if loaded else (first <= wanted <= latest):
            return wanted, ""
        return latest, f"requested {wanted} is not loaded; latest available day {latest} is used"

    def ranking_plan(self, question: str) -> dict[str, Any] | None:
        """Deterministic 'busiest / least loaded sites, sectors, cells' ranking by data traffic.

        Uses the daily 4G tables of every vendor serving the place (sector tables for sites and
        sectors, cell-info tables for cells), sums UL+DL GB per entity, and returns the top N.
        """
        s = self.signals(question)
        text = normalize(question)
        if s.diagnostic or s.count or "traffic_volume" not in s.families:
            return None
        if set(s.families) - {"traffic_volume", "traffic_mix"}:
            return None
        entity = next((g for g in ("site", "sector", "cell") if g in s.grains), None)
        top, bottom = has_any(text, TOP_TERMS), has_any(text, BOTTOM_TERMS)
        if not entity or not (top or bottom) or len(s.provinces) > 1 or s.hourly:
            return None
        if s.voice or s.controllers:
            return self._voice_ranking_plan(question, s, text, entity, bottom and not top)
        if s.technologies and s.technologies != ["4G"]:
            return None  # 2G/3G/5G traffic rankings go to the planner
        source = "cells" if entity == "cell" else "sectors"
        tables = [
            t for t in self.tables.values()
            if t.inventory_role.get("entity") == source and t.technology == "4G"
            and (not s.vendors or t.vendor in s.vendors)
        ]
        province = next((p for p in self.provinces if p["name"] in s.provinces), None)
        m = re.search(r"(?<![\d.])(\d{1,3})(?![\d.])", text.replace("4g", ""))
        limit = max(1, min(100, int(m.group(1)))) if m else 10
        parts, day, notes = [], "", []
        for t in sorted(tables, key=lambda t: t.vendor):
            metric = self.total_traffic_metric(t)
            roles = dict((r, c) for c, r in t.dimensions)
            idcol = roles.get("sector") or roles.get("cell")
            if not metric or not idcol:
                continue
            where = []
            if province:
                stored = set(t.coverage.get("province_values", []))
                values = sorted(stored & set(province.get("spellings", []) + province.get("codes", [])))
                if not values:
                    continue  # vendor does not serve the province
                where.append(f"[{roles['province']}] IN (" + ", ".join(f"'{v}'" for v in values) + ")")
            if s.cities:
                if "city" not in roles:
                    return None
                names = [c.split(" (")[0].replace("'", "''") for c in s.cities]
                where.append(f"[{roles['city']}] IN (" + ", ".join(f"'{n}'" for n in names) + ")")
            day, note = self.resolve_day(question, t)
            if note and note not in notes:
                notes.append(note)
            time_col = roles.get("time", "date")
            where.append(f"CAST([{time_col}] AS date) = '{day}'")
            name_sql = f"LEFT([{idcol}], 6)" if entity == "site" and source == "sectors" else f"[{idcol}]"
            city = f"[{roles['city']}]" if "city" in roles else "CAST(NULL AS nvarchar(100))"
            parts.append(
                f"SELECT {name_sql} AS [{entity}], '{t.vendor}' AS [vendor], {city} AS [city], "
                f"[{idcol}] AS [member], CAST([{metric.column}] AS float) AS [traffic_gb] "
                f"FROM {t.physical} WHERE " + " AND ".join(where)
            )
        if not parts:
            return None
        order = "ASC" if bottom and not top else "DESC"
        members = "sectors" if source == "sectors" else "cells"
        # Zero-traffic entities are idle or down, not "least loaded": they are counted, not ranked.
        keep = "" if order == "DESC" else "WHERE [traffic_gb] > 0 "
        sql = (
            f"WITH u AS ({' UNION ALL '.join(parts)}), "
            f"g AS (SELECT [{entity}], MAX([vendor]) AS [vendor], MAX([city]) AS [city], "
            f"COUNT(DISTINCT [member]) AS [{members}], SUM([traffic_gb]) AS [traffic_gb] "
            f"FROM u WHERE [traffic_gb] IS NOT NULL GROUP BY [{entity}]), "
            f"t AS (SELECT SUM([traffic_gb]) AS [place_gb], COUNT(*) AS [entities_in_place], "
            f"SUM(CASE WHEN [traffic_gb] = 0 THEN 1 ELSE 0 END) AS [zero_traffic_entities] FROM g), "
            f"r AS (SELECT ROW_NUMBER() OVER (ORDER BY g.[traffic_gb] {order}, g.[{entity}]) AS [rank], g.* "
            f"FROM g {keep}) "
            f"SELECT TOP ({limit}) r.[rank], r.[{entity}], r.[vendor], r.[city], r.[{members}], "
            f"ROUND(r.[traffic_gb], 2) AS [traffic_gb], "
            f"ROUND(100.0 * r.[traffic_gb] / NULLIF(t.[place_gb], 0), 3) AS [share_of_place_pct], "
            f"ROUND(t.[place_gb], 1) AS [place_traffic_gb], t.[entities_in_place], t.[zero_traffic_entities] "
            f"FROM r CROSS JOIN t ORDER BY r.[rank]"
        )
        return {
            "sql": sql, "entity": entity, "order": order, "limit": limit, "day": day,
            "notes": notes, "province": province, "signals": s,
            "measure": "data", "unit": "GB", "technologies": ["4G"], "controllers": [],
            "value": "traffic_gb", "place_value": "place_traffic_gb",
        }

    def _province_expression(self, table: Table) -> str:
        """How a table locates rows in a province: its province column, else the cell-name prefix."""
        roles = dict((r, c) for c, r in table.dimensions)
        if "province" in roles:
            return f"[{roles['province']}]"
        prefix = table.coverage.get("province_code_prefix") or {}
        if prefix.get("share_of_rows_with_province_code", 0) >= 0.9:
            return f"LEFT([{prefix['column']}], 2)"
        return table.inventory_role.get("province_expression") or ""

    def voice_traffic_metric(self, table: Table) -> Metric | None:
        """The daily CS voice traffic column (Erlang) of a 2G/3G cell table."""
        candidates = [
            m for m in table.metrics
            if m.usable and str(m.unit).lower().startswith("erl")
            and not re.search(r"htch|24h|bh$|_bh|volte", m.column)
        ]
        preferred = ("cs_traffic", "cs_erlang", "tch_traffic")
        candidates.sort(key=lambda m: (m.column not in preferred, m.column))
        return (candidates or [None])[0]

    def _voice_ranking_plan(
        self, question: str, s: Signals, text: str, entity: str, ascending: bool,
    ) -> dict[str, Any] | None:
        """Busiest / least-loaded sites, sectors or cells by CS voice traffic (Erlang), in code.

        Filters by RNC/BSC (stored spellings from the catalog) or province; 2G and 3G cell tables
        of every vendor; site and sector come from the cell name (naming convention)."""
        controllers = [self.controllers[c] for c in s.controllers if c in self.controllers]
        if s.technologies and set(s.technologies) - {"2G", "3G"}:
            return None  # 4G/5G voice (VoLTE) is not in the CS cell tables
        techs = sorted({c["technology"] for c in controllers}) or [
            t for t in s.technologies if t in ("2G", "3G")
        ] or ["2G", "3G"]
        province = next((p for p in self.provinces if p["name"] in s.provinces), None)
        notes: list[str] = []
        notes_fa: list[str] = []
        if s.cities and not province and not controllers:
            if len({c.split(" (")[1].rstrip(")") for c in s.cities}) > 1:
                return None
            # the 2G/3G voice cell tables have no city column: rank the city's province, and say so
            city, name = s.cities[0].split(" (")[0], s.cities[0].split(" (")[1].rstrip(")")
            province = next((p for p in self.provinces if p["name"] == name), None)
            notes.append(f"{city} is a city; 2G/3G voice tables have no city column, so the ranking covers all of {name}")
            city_fa = min(
                (c["name_fa"] for c in (province or {}).get("cities", []) if c.get("name") == city and c.get("name_fa")),
                key=len, default=city,
            )
            notes_fa.append(
                f"{city_fa} یک شهر است؛ جداول صوتی 2G/3G ستون شهر ندارند، بنابراین رتبه‌بندی برای کل استان "
                f"{(province or {}).get('name_fa', name)} است"
            )
        m = re.search(r"(?<![\d.a-z])(\d{1,3})(?![\d.])", re.sub(r"[rb]\d{2,5}[ehn]|[2-5]g", " ", text))
        limit = max(1, min(100, int(m.group(1)))) if m else 10
        # one daily cell table with a CS Erlang column per (technology, vendor); voice-domain first
        chosen: dict[tuple[str, str], Table] = {}
        for t in sorted(self.tables.values(), key=lambda t: (t.domain != "voice", t.id)):
            if (t.time_grain == "day" and t.entity in ("cell", "segment") and t.technology in techs
                    and (not s.vendors or t.vendor in s.vendors) and self.voice_traffic_metric(t)):
                chosen.setdefault((t.technology, t.vendor), t)
        tables = list(chosen.values())
        parts, day = [], ""
        for t in sorted(tables, key=lambda t: (t.technology, t.vendor)):
            metric = self.voice_traffic_metric(t)
            roles = dict((r, c) for c, r in t.dimensions)
            cell = roles.get("cell")
            if not metric or not cell or "time" not in roles:
                continue
            where = []
            if controllers:
                stored = [
                    v for c in controllers
                    if any(x["table"] == t.id for x in c.get("tables", []))
                    for v in c.get("stored_values", [])
                ]
                ctrl_col = roles.get("rnc") or roles.get("bsc")
                if not stored or not ctrl_col:
                    continue  # this table does not carry the requested controller
                quoted = ", ".join("'" + v.replace("'", "''") + "'" for v in stored)
                where.append(f"[{ctrl_col}] IN ({quoted})")
            if province:
                expression = self._province_expression(t)
                if expression.startswith("LEFT("):
                    values = province.get("codes", [])
                else:
                    stored_places = set(t.coverage.get("province_values", []))
                    values = sorted(stored_places & set(province.get("spellings", []) + province.get("codes", [])))
                if not expression or not values:
                    continue  # vendor does not serve the province
                where.append(f"{expression} IN (" + ", ".join(f"'{v}'" for v in values) + ")")
            day, note = self.resolve_day(question, t)
            if note and note not in notes:
                notes.append(note)
            where.append(f"CAST([{roles['time']}] AS date) = '{day}'")
            col = f"[{cell}]"
            name_sql = self.name_sql(entity, col) if entity in ("site", "sector") else col
            value = f"TRY_CAST([{metric.column}] AS float)" if metric.storage else f"CAST([{metric.column}] AS float)"
            parts.append(
                f"SELECT {name_sql} AS [{entity}], '{t.vendor}' AS [vendor], '{t.technology}' AS [technology], "
                f"{col} AS [member], {value} AS [traffic_erl] FROM {t.physical} WHERE " + " AND ".join(where)
            )
        if not parts:
            return None
        order = "ASC" if ascending else "DESC"
        keep = "WHERE [traffic_erl] > 0 " if order == "ASC" else ""
        sql = (
            f"WITH u AS ({' UNION ALL '.join(parts)}), "
            f"g AS (SELECT [{entity}], MAX([vendor]) AS [vendor], "
            f"COUNT(DISTINCT [member]) AS [cells], SUM([traffic_erl]) AS [traffic_erl] "
            f"FROM u WHERE [traffic_erl] IS NOT NULL AND [{entity}] IS NOT NULL GROUP BY [{entity}]), "
            f"t AS (SELECT SUM([traffic_erl]) AS [place_traffic_erl], COUNT(*) AS [entities_in_place], "
            f"SUM(CASE WHEN [traffic_erl] = 0 THEN 1 ELSE 0 END) AS [zero_traffic_entities] FROM g), "
            f"r AS (SELECT ROW_NUMBER() OVER (ORDER BY g.[traffic_erl] {order}, g.[{entity}]) AS [rank], g.* "
            f"FROM g {keep}) "
            f"SELECT TOP ({limit}) r.[rank], r.[{entity}], r.[vendor], r.[cells], "
            f"ROUND(r.[traffic_erl], 2) AS [traffic_erl], "
            f"ROUND(100.0 * r.[traffic_erl] / NULLIF(t.[place_traffic_erl], 0), 3) AS [share_of_place_pct], "
            f"ROUND(t.[place_traffic_erl], 1) AS [place_traffic_erl], t.[entities_in_place], t.[zero_traffic_entities] "
            f"FROM r CROSS JOIN t ORDER BY r.[rank]"
        )
        return {
            "sql": sql, "entity": entity, "order": order, "limit": limit, "day": day,
            "notes": notes, "province": province, "signals": s,
            "notes_fa": notes_fa,
            "measure": "voice", "unit": "Erlang", "technologies": techs,
            "controllers": [c["code"] for c in controllers],
            "value": "traffic_erl", "place_value": "place_traffic_erl",
        }

    # -- naming convention (site / sector / band / carrier from cell names) -------

    def name_sql(self, part: str, column: str) -> str:
        """SQL expression deriving site/sector/layer_code from a cell-name column."""
        template = (self.naming.get("templates") or {}).get(part)
        if not template:
            raise KeyError(f"naming convention has no '{part}' template")
        return template.format(col=column)

    def lte_bands(self) -> list[str]:
        return sorted(set((self.naming.get("lte_band_by_layer_code") or {}).values()))

    def band_sql(self, column: str) -> str:
        """CASE expression mapping an LTE cell name to its band (L1800, L2600, ...)."""
        codes = self.naming.get("lte_band_by_layer_code") or {}
        whens = " ".join(
            f"WHEN '{code}' THEN '{band}'" for code, band in sorted(codes.items())
        )
        return f"CASE SUBSTRING({column},3,2) {whens} END"

    def carrier_sql(self, column: str) -> str:
        """Band plus carrier digit (TH1L0001A1 -> L2600F1)."""
        return f"{self.band_sql(column)} + 'F' + SUBSTRING({column},10,1)"

    def _band_map(self, technology: str) -> dict[str, str]:
        key = {"4G": "lte_band_by_layer_code", "3G": "umts_band_by_layer_code"}.get(technology, "")
        return (self.naming.get(key) or {}) if key else {}

    def all_bands(self) -> list[str]:
        return sorted(set(self._band_map("4G").values()) | set(self._band_map("3G").values()))

    def band_technology(self, band: str) -> str:
        return "3G" if band in self._band_map("3G").values() else "4G"

    def layer_sql(self, column: str, technology: str, layer: str) -> str:
        """Band or carrier of a cell name for any technology.

        LTE (and 3G once its mapping is supplied) maps the layer code to a band name; without a
        mapping the raw layer code is used (TH2U6622B2 -> 2U, carrier 2U-F2). 5G names carry two
        carrier digits (AG1N0004A01).
        """
        codes = self._band_map(technology)
        code = f"SUBSTRING({column},3,2)"
        if codes:
            whens = " ".join(f"WHEN '{c}' THEN '{b}'" for c, b in sorted(codes.items()))
            band = f"ISNULL(CASE {code} {whens} END, {code})"
        else:
            band = code
        if layer == "band":
            return band
        digits = f"SUBSTRING({column},10,2)" if technology == "5G" else f"SUBSTRING({column},10,1)"
        return f"{band} + 'F' + {digits}"

    def naming_lines(self) -> list[str]:
        if not self.naming:
            return []
        codes = self.naming.get("lte_band_by_layer_code") or {}
        return [
            f"- {self.naming.get('description', '')}",
            "- site from cell column c: " + self.name_sql("site", "[c]"),
            "- sector from cell column c: " + self.name_sql("sector", "[c]"),
            "- LTE band from layer code SUBSTRING([c],3,2): "
            + ", ".join(f"{k}={v}" for k, v in sorted(codes.items())),
            f"- {self.naming.get('lte_carrier_rule', '')}",
            "- 3G cell names use U layer codes (1U, 2U, 7U, 8U; e.g. TH2U6622B2, carrier = 10th character)"
            + (
                ": " + ", ".join(f"{k}={v}" for k, v in sorted(self._band_map("3G").items()))
                if self._band_map("3G")
                else "; their band names are not confirmed yet, so report the layer code (2U), not a band"
            ),
            "- Report families: RD2/CC2 = 2G data/voice, RD3/CC3 = 3G data/voice, RD4/Cell Info = 4G.",
            "- In 4G cell-info tables the [enodeb] column holds the CELL name and [index] holds the "
            "province code; never count [index] as cells.",
        ]

    # -- validation -----------------------------------------------------------

    def physical_tables(self) -> set[str]:
        return {t.physical.lower() for t in self.tables.values()} | {HISTORY_TABLE.lower()}

    def history_lines(self, s: Signals, question: str, coverage: str = "") -> list[str]:
        """Describe the province history table when a question is about province traffic or
        throughput over time (the telecom tables hold only a few days)."""
        text = normalize(question)
        about = {"traffic_volume", "user_throughput", "traffic_mix"} & set(s.families)
        cell_level = {"cell", "sector", "site", "bsc", "rnc"} & set(s.grains)
        if not about or cell_level or s.vendors:
            return []
        if not (has_any(text, TREND_TERMS) or s.diagnostic or "province" in s.grains):
            return []
        lines = [
            f"PROVINCE HISTORY TABLE {HISTORY_TABLE} (one row per province per day"
            + (f", {coverage}" if coverage else "") + "). Use it for province/national payload and "
            "4G/5G throughput trends, comparisons between days, and history. It has no vendor, cell or "
            "voice data. Column names start with digits: always bracket them. Sum payload across "
            "provinces for national totals; never sum throughput (average it, or weight by payload).",
        ]
        lines += [f"- [{c}]: {d}" for c, d in HISTORY_COLUMNS]
        return lines

    def validate_against(self, live: dict[str, set[str]]) -> list[str]:
        """Compare catalog tables/columns with live ``telecom`` schema columns."""
        errors = []
        for table in self.tables.values():
            columns = live.get(table.id)
            if columns is None:
                errors.append(f"Missing table: {table.physical}")
                continue
            for column, _ in table.dimensions:
                if column not in columns:
                    errors.append(f"Missing column: {table.physical}.{column}")
            for m in table.metrics:
                if m.column not in columns:
                    errors.append(f"Missing column: {table.physical}.{m.column}")
        return errors

    def summary(self) -> dict[str, Any]:
        return {
            "version": self.header.get("version"),
            "tables": len(self.tables),
            "metrics": sum(len(t.metrics) for t in self.tables.values()),
            "usable_metrics": sum(1 for t in self.tables.values() for m in t.metrics if m.usable),
            "provinces": len(self.provinces),
        }


_TABLE_REF = re.compile(
    r"\b(?:FROM|JOIN)\s+((?:\[[^\]]+\]|[A-Za-z_][\w$#@]*)(?:\s*\.\s*(?:\[[^\]]+\]|[A-Za-z_][\w$#@]*)){0,2})",
    re.IGNORECASE,
)
_CTE_NAME = re.compile(
    r"(?:\bWITH|,)\s*\[?([A-Za-z_]\w*)\]?\s*(?:\([^)]*\))?\s+AS\s*\(", re.IGNORECASE
)


def check_tables(sql: str, allowed: set[str]) -> str:
    """Return an error when the SQL reads anything except catalog tables (or its own CTEs)."""
    lowered = sql.lower()
    # the province history table is the one dbo table the analyst may read
    for history in ("[dbo].[iran_ps_province_daily]", "dbo.[iran_ps_province_daily]", "dbo.iran_ps_province_daily"):
        lowered = lowered.replace(history, "history_table")
    for banned in (
        "sys.",
        "information_schema",
        "dbo.",
        "[dbo]",
        "master.",
        "msdb.",
        "tempdb.",
        "openquery",
        "openxml",
    ):
        if banned in lowered:
            return f"Only telecom catalog tables may be read (found '{banned.strip('.')}')"
    if re.search(r"\binto\b", lowered):
        return "SELECT ... INTO is not allowed"
    ctes = {m.lower() for m in _CTE_NAME.findall(sql)}
    for ref in _TABLE_REF.findall(sql):
        name = re.sub(r"[\[\]\s]", "", ref).lower()
        if "." not in name:
            if name in ctes:
                continue
            return f"Table '{name}' must be schema-qualified as telecom.[table]"
        if name not in allowed:
            return f"Table '{name}' is not in the telecom catalog"
    return ""


# Catalogs produced outside the D:\20260609 pipeline (merged into the telecom catalog's tables)
SUPPLEMENT_CATALOGS = ("operator_catalog.yaml",)


# DATA_MODE=demo: the synthetic tables of scripts/make_demo_data.py replace every real table
DEMO_CATALOG = CATALOG_PATH.parent / "demo" / "operator_catalog.yaml"


def demo_mode() -> bool:
    """True when .env sets DATA_MODE=demo (the app then reads only DEMO_DB_NAME)."""
    return os.environ.get("DATA_MODE", "real").strip().lower() == "demo"


@lru_cache
def load_telecom_catalog(path: str | None = None, demo: bool | None = None) -> TelecomCatalog:
    """The KPI catalog. ``demo`` (default: DATA_MODE) keeps the header (provinces, naming, rules) but
    lists only the demo tables, so neither the search nor the SQL guard can reach a real table."""
    source = Path(path or os.environ.get("TELECOM_CATALOG_PATH") or CATALOG_PATH)
    with source.open("r", encoding="utf-8") as stream:
        raw = yaml.load(stream, Loader=_Loader)
    if not raw or not raw.get("tables"):
        raise ValueError(f"Telecom catalog {source} has no tables")
    if demo_mode() if demo is None else demo:
        if not DEMO_CATALOG.exists():
            raise FileNotFoundError(f"DATA_MODE=demo but {DEMO_CATALOG} is missing: run scripts/make_demo_data.py")
        with DEMO_CATALOG.open("r", encoding="utf-8") as stream:
            raw["tables"] = list((yaml.load(stream, Loader=_Loader) or {}).get("tables", []))
        raw["catalog"] = {**(raw.get("catalog") or {}), "data_mode": "demo"}
        return TelecomCatalog(raw)
    for name in SUPPLEMENT_CATALOGS:
        extra = source.parent / name
        if extra.exists():
            with extra.open("r", encoding="utf-8") as stream:
                raw["tables"] = list(raw["tables"]) + list((yaml.load(stream, Loader=_Loader) or {}).get("tables", []))
    return TelecomCatalog(raw)
