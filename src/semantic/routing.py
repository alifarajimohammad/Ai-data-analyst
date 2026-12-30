"""KPI source routing: which table answers a province / national question (``semantic/kpi_routing.yaml``).

Province KPIs (payload, throughput, voice traffic) exist as reported values in the province tables.
Re-aggregating per-vendor sector/cell counters gives a different number, so for province-level
questions the matching route is printed first by ``search_kpis`` and sector/cell tables rank down.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.engine.text import has_any, normalize

ROUTING_PATH = Path(__file__).resolve().parents[2] / "semantic" / "kpi_routing.yaml"

_TECH = (
    ("5G", re.compile(r"(?<![a-z0-9])(5g|nr)(?![a-z0-9])")),
    ("4G", re.compile(r"(?<![a-z0-9])(4g|lte)(?![a-z0-9])")),
    ("3G", re.compile(r"(?<![a-z0-9])(3g|umts|wcdma|hspa)(?![a-z0-9])")),
    ("2G", re.compile(r"(?<![a-z0-9])(2g|gsm)(?![a-z0-9])")),
)


@dataclass(frozen=True)
class Source:
    table: str
    column: str
    unit: str = ""
    weight: str = ""
    filter: str = ""
    note: str = ""


@dataclass(frozen=True)
class Route:
    kpi: str
    operator: str
    families: tuple[str, ...]
    technologies: tuple[str, ...]
    sources: tuple[Source, ...]
    terms: tuple[str, ...] = ()
    exclude_terms: tuple[str, ...] = ()


@dataclass(frozen=True)
class TableCard:
    notes: tuple[str, ...] = ()
    recipes: tuple[str, ...] = ()


@dataclass
class KpiRouting:
    province_terms: tuple[str, ...] = ()
    detail_terms: tuple[str, ...] = ()
    operators: dict[str, tuple[str, ...]] = field(default_factory=dict)
    default_operator: str = "MCI"
    false_friends: tuple[str, ...] = ()
    routes: tuple[Route, ...] = ()
    cards: dict[str, TableCard] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "KpiRouting":
        levels = raw.get("levels") or {}
        routes = tuple(
            Route(
                kpi=str(r["kpi"]),
                operator=str(r["operator"]),
                families=tuple(r.get("families") or ()),
                technologies=tuple(str(t) for t in r.get("technologies") or ("",)),
                sources=tuple(Source(**{k: str(v) for k, v in s.items()}) for s in r.get("sources") or ()),
                terms=tuple(r.get("terms") or ()),
                exclude_terms=tuple(r.get("exclude_terms") or ()),
            )
            for r in raw.get("routes") or ()
        )
        return cls(
            province_terms=tuple(levels.get("province") or ()),
            detail_terms=tuple(levels.get("detail") or ()),
            operators={k: tuple(v) for k, v in (raw.get("operators") or {}).items()},
            default_operator=str(raw.get("default_operator") or "MCI"),
            false_friends=tuple(raw.get("operator_false_friends") or ()),
            routes=routes,
            cards={
                str(name): TableCard(tuple(map(str, c.get("notes") or ())), tuple(map(str, c.get("recipes") or ())))
                for name, c in (raw.get("tables") or {}).items()
            },
        )

    # -- question analysis ---------------------------------------------------

    def is_province_level(self, text: str, province_named: bool = False) -> bool:
        """Provinces / the country asked ("استان‌ها", "کشور", or a province name such as فارس),
        and no finer level (sector, cell, city, vendor...)."""
        t = normalize(text)
        return (province_named or has_any(t, self.province_terms)) and not has_any(t, self.detail_terms)

    def operators_in(self, text: str) -> set[str]:
        t = normalize(text)
        for phrase in self.false_friends:
            t = t.replace(normalize(phrase), " ")
        named = {op for op, terms in self.operators.items() if has_any(t, terms)}
        return named or {self.default_operator}

    @staticmethod
    def technology_in(text: str) -> str:
        t = normalize(text)
        return next((tech for tech, pattern in _TECH if pattern.search(t)), "")

    def match(self, text: str, families: set[str], technology: str = "", province_named: bool = False) -> list[Route]:
        """Routes for a province/national question; [] when the question is at a finer level."""
        if not self.is_province_level(text, province_named):
            return []
        t = normalize(text)
        tech = (technology or self.technology_in(text)).upper()
        ops = self.operators_in(text)
        return [
            r for r in self.routes
            if r.operator in ops
            and set(r.families) & families
            and tech in r.technologies
            and (not r.terms or has_any(t, r.terms))
            and not (r.exclude_terms and has_any(t, r.exclude_terms))
        ]


@lru_cache
def load_routing(path: str | None = None) -> KpiRouting:
    source = Path(path) if path else ROUTING_PATH
    if not source.exists():
        return KpiRouting()
    with source.open("r", encoding="utf-8") as stream:
        return KpiRouting.from_dict(yaml.safe_load(stream) or {})
