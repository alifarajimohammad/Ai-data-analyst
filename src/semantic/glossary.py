"""KPI glossary: canonical telecom KPI knowledge mapped onto catalog columns.

``semantic/kpi_glossary.yaml`` (hand-maintained) describes ~85 canonical KPIs (CSSR, E-RAB drop, PRB
utilisation, ...) with EN/FA names, abbreviations, definitions, formulas and related diagnostic KPIs.
``KpiGlossary.classify`` maps each generated catalog column to one entry by ordered regex rules, so the
search index and the agent see what a column means, not only its vendor name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

GLOSSARY_PATH = Path(__file__).resolve().parents[2] / "semantic" / "kpi_glossary.yaml"
TECHNOLOGIES = ("2G", "3G", "4G", "5G")

# technology of city / operator columns (table technology "multi_technology") read from the name
_TECH_HINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("5G", re.compile(r"(^|_)5g($|_)|gnodeb|endc|(^|_)nr_|nsadc|sgnb")),
    ("4G", re.compile(r"(^|_)4g($|_)|^l(700|800|900|1800|2100|2300|2600)|e_rab|volte|qci|(^|_)fdd($|_)|(^|_)tdd($|_)|lte")),
    ("3G", re.compile(r"(^|_)3g($|_)|^u(900|2100)|hsdpa|hsupa|amr_call|cs_rab|ps_cssr|ps_call|(^|_)hs_")),
    ("2G", re.compile(r"(^|_)2g($|_)|(^|_)tch|sdcch|amr_half|amrhr|amrfr")),
)


def normalize_name(*parts: str) -> str:
    """'TBF_Establishment_SR(UL+DL)' -> 'tbf_establishment_sr_ul_dl' (several parts joined by '_')."""
    text = "_".join(p for p in parts if p)
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", text.lower())).strip("_")


def infer_technology(name: str, table_technology: str = "") -> str:
    """Technology of a column: the table's when it has one, else from the column name ('' = unknown)."""
    if table_technology.upper() in TECHNOLOGIES:
        return table_technology.upper()
    for tech, pattern in _TECH_HINTS:
        if pattern.search(name):
            return tech
    return ""


@dataclass(frozen=True)
class GlossaryEntry:
    id: str
    name: str
    name_fa: str = ""
    abbr: tuple[str, ...] = ()
    tech: tuple[str, ...] = ()
    patterns: tuple[re.Pattern[str], ...] = ()
    better: str = ""
    definition: str = ""
    formula: str = ""
    related: tuple[str, ...] = ()
    phrases: tuple[str, ...] = ()
    primary: bool = False  # headline KPI: preferred when a question does not say which variant

    def label(self) -> str:
        abbr = f" ({', '.join(self.abbr)})" if self.abbr else ""
        return f"{self.name}{abbr}"

    def search_text(self) -> str:
        """Words the search index uses for this KPI (names, abbreviations, definition, user phrasings)."""
        return " ".join([self.name, self.name_fa, *self.abbr, self.definition, self.formula, *self.phrases])


@dataclass
class KpiGlossary:
    entries: list[GlossaryEntry] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.by_id = {e.id: e for e in self.entries}
        self._generic = [e for e in self.entries if not e.tech]

    def classify(self, source: str, column: str, table_technology: str = "") -> GlossaryEntry | None:
        """First entry whose patterns match the column (and whose technology fits), else None."""
        name = normalize_name(source, column)
        tech = infer_technology(name, table_technology)
        # unknown technology (city / operator totals): network-level entries first, then any technology
        candidates = [*self._generic, *self.entries] if not tech else self.entries
        for entry in candidates:
            if entry.tech and tech and tech not in entry.tech:
                continue
            if any(p.search(name) for p in entry.patterns):
                return entry
        return None

    def related(self, entry: GlossaryEntry) -> list[GlossaryEntry]:
        return [self.by_id[r] for r in entry.related if r in self.by_id]


def _entry(raw: dict[str, Any]) -> GlossaryEntry:
    return GlossaryEntry(
        id=str(raw["id"]),
        name=str(raw.get("name", raw["id"])),
        name_fa=str(raw.get("name_fa", "")),
        abbr=tuple(str(a) for a in raw.get("abbr") or ()),
        tech=tuple(str(t).upper() for t in raw.get("tech") or ()),
        patterns=tuple(re.compile(str(p)) for p in raw.get("match") or ()),
        better=str(raw.get("better", "")),
        definition=" ".join(str(raw.get("definition", "")).split()),
        formula=str(raw.get("formula", "")),
        related=tuple(str(r) for r in raw.get("related") or ()),
        phrases=tuple(str(p) for p in raw.get("phrases") or ()),
        primary=bool(raw.get("primary", False)),
    )


@lru_cache(maxsize=4)
def load_glossary(path: str | None = None) -> KpiGlossary:
    """Load ``semantic/kpi_glossary.yaml``; an unreadable file gives an empty glossary (search still works)."""
    file = Path(path) if path else GLOSSARY_PATH
    try:
        raw = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        entries = [_entry(e) for e in raw.get("entries") or []]
    except Exception as exc:  # the glossary enriches search; never block startup
        logger.warning("KPI glossary not loaded from {}: {}", file, exc)
        return KpiGlossary()
    glossary = KpiGlossary(entries)
    missing = sorted({r for e in entries for r in e.related if r not in glossary.by_id})
    if missing:
        logger.warning("KPI glossary: unknown related ids {}", missing)
    return glossary
