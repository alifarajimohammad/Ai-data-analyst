"""Telecom catalog + database tools shared by the ReAct analyst and the MCP server.

Every tool returns compact text an LLM can read. ``run_sql`` also returns the full
``QueryResult`` so the graph can keep the evidence (tables, Excel, number grounding).
"""

from __future__ import annotations

import json
import re
from typing import Any

from loguru import logger

from src.db.connection import DatabasePool
from src.engine.text import has_any, normalize
from src.graph.state import QueryResult
from src.semantic.glossary import GlossaryEntry, infer_technology, normalize_name
from src.semantic.retriever import RELEVANT, KpiRetriever, shared_retriever
from src.semantic.routing import Route, load_routing
from src.semantic.telecom import (
    FAMILY_TERMS,
    HISTORY_COLUMNS,
    HISTORY_TABLE,
    Metric,
    Signals,
    Table,
    TelecomCatalog,
    check_tables,
)
from src.tools.db_query import validate_readonly_sql

# KPIs people ask for that are ratios of catalog columns, not stored columns.
DERIVED_KPIS: dict[str, dict[str, Any]] = {
    "payload_per_mhz": {
        "aliases": (
            "ppm", "payload per mhz", "payload per bandwidth", "payload/mhz", "gb/mhz", "gb per mhz",
            "traffic per mhz", "traffic per bandwidth", "payload per band width",
            "پیلود به ازای پهنای باند", "پیلود بر پهنای باند", "ترافیک به ازای پهنای باند",
            "ترافیک بر پهنای باند", "پیلود به ازای مگاهرتز", "ترافیک به ازای مگاهرتز",
        ),
        "needs": ("traffic_volume", "bandwidth"),
        "terms": ("traffic", "gb", "bandwidth", "mhz"),
        "definition": (
            "Payload per MHz (PPM) = data payload (GB) / sector bandwidth (MHz). Use 4G sector daily or "
            "busy-hour tables (one row per sector per day): per sector use [total_traffic GB]/NULLIF([bandwidth MHz],0); "
            "for a group (province, vendor, network) use SUM(GB)/NULLIF(SUM(MHz),0) over the same rows, never "
            "an average of per-sector ratios. Exclude rows with NULL or 0 bandwidth. Unit: GB/MHz."
        ),
    },
    "operator_market_share": {
        "aliases": (
            "market share", "operator share", "share of irancell", "share of mci", "irancell share", "mci share",
            "سهم بازار", "سهم ایرانسل", "سهم همراه اول", "سهم اپراتور", "سهم هر اپراتور",
        ),
        "needs": ("traffic_volume",),
        "terms": ("mtn", "mci", "irancell", "ایرانسل", "همراه"),
        "definition": (
            "Two-operator share (%) in telecom.operator_compare_daily = 100*SUM(mtn_x)/NULLIF(SUM(mtn_x)+SUM(mci_x),0) "
            "for payload (mtn_payload_total_pb vs mci_payload_total_pb) or voice (mtn_cs_traffic_merl vs "
            "mci_cs_traffic_merl). Sum over the period/region first, then divide. Not defined for throughput."
        ),
    },
    "traffic_share": {
        "aliases": ("share", "traffic share", "سهم", "سهم ترافیک", "درصد ترافیک"),
        "needs": ("traffic_volume",),
        "terms": ("traffic", "gb"),
        "definition": (
            "Share (%) = 100 * SUM(part) / NULLIF(SUM(total), 0) over the same rows; aggregate before dividing."
        ),
    },
}

# A question naming an operator is about the operator tables (MTN Irancell / comparison), not vendor counters
OPERATOR_TERMS = ("irancell", "ایرانسل", "ایران سل", "mtn", "mci", "همراه اول", "hamrah", "اپراتور", "operator",
                  "operators", "اپراتورها", "رقیب", "competitor")

RAG_WEIGHT = 8.0  # KPI-index relevance (0..1) added to the rule score; 0.5 relevance ~ two matched words

_TOKEN = re.compile(r"[a-z0-9]+|[؀-ۿ]+")
_STOP = {"the", "of", "in", "and", "for", "per", "by", "on", "at", "to", "a", "an", "is", "what", "which",
         "از", "در", "به", "و", "را", "با", "که", "این", "برای"}


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(normalize(text)) if len(t) > 1 and t not in _STOP]


class TelecomToolkit:
    """Read-only tools over the telecom catalog and SQL Server."""

    def __init__(
        self,
        pool: DatabasePool | None,
        catalog: TelecomCatalog,
        max_rows: int = 500,
        query_timeout: int = 90,
    ) -> None:
        self.pool = pool
        self.catalog = catalog
        self.max_rows = max_rows
        self.query_timeout = query_timeout
        self.allowed = catalog.physical_tables()
        self._haystack: dict[tuple[str, str], str] = {}
        self._history_coverage: str | None = None
        self._last_value: dict[tuple[str, str], str] = {}
        self.routing = load_routing()
        self._retriever: KpiRetriever | None = None

    @property
    def retriever(self) -> KpiRetriever:
        """KPI search index over the catalog + glossary (built on first use, ~2 s)."""
        if self._retriever is None:
            self._retriever = shared_retriever(self.catalog)
        return self._retriever

    def _entry(self, table: Table, m: Metric) -> GlossaryEntry | None:
        return self.retriever.glossary.classify(m.source, m.column, table.technology)

    # -- search ------------------------------------------------------------

    def _text(self, metric: Metric) -> str:
        key = (metric.table, metric.column)
        if key not in self._haystack:
            parts = [metric.column.replace("_", " "), metric.source, metric.family.replace("_", " "), metric.unit]
            parts += list(metric.aliases)
            self._haystack[key] = normalize(" ".join(parts))
        return self._haystack[key]

    @staticmethod
    def _table_ok(table: Table, technology: str, vendor: str, grain: str, time_grain: str) -> bool:
        if technology and table.technology.lower() not in (technology.lower(), "multi_technology"):
            return False
        if vendor and table.vendor.lower() not in (vendor.lower(), "multi_vendor"):
            return False
        if grain and grain.lower() not in (table.entity.lower(), "cell" if table.entity == "segment" else ""):
            return False
        if time_grain:
            busy = "busy" in time_grain.lower() or time_grain.lower() in ("bh", "peak")
            if busy != table.busy_hour:
                return False
        return True

    def _derived(self, text: str) -> list[tuple[str, dict[str, Any]]]:
        return [(k, d) for k, d in DERIVED_KPIS.items() if has_any(text, d["aliases"])]

    def search_kpis(
        self,
        query: str,
        technology: str = "",
        vendor: str = "",
        grain: str = "",
        time_grain: str = "",
        places: str = "",
        limit: int = 24,
    ) -> str:
        """Find catalog KPIs (table + column) matching the query; optional filters narrow tables."""
        text = normalize(query)
        derived = self._derived(text)
        families = {f for f, terms in FAMILY_TERMS.items() if has_any(text, terms)}
        tokens = _tokens(query)
        operator_question = has_any(text, OPERATOR_TERMS)
        for _, d in derived:
            families.update(d["needs"])
            tokens += list(d["terms"])
        # province/national question with a reported province KPI -> province tables, not sector/cell counters
        place = Signals()
        self.catalog._match_places(text, place)
        routes = [] if grain in ("cell", "sector", "site", "bsc", "rnc") or vendor else (
            self.routing.match(query, families, technology, province_named=bool(place.provinces and not place.cities)))
        asked_ops = self.routing.operators_in(query)
        relevance = self.retriever.score_map(query)
        # one technology named in the text (e.g. "افت تماس 3G") ranks that technology's columns first
        named_tech = {t for t in ("2G", "3G", "4G", "5G") if re.search(rf"(?<![a-z0-9]){t.lower()}(?![a-z0-9])", text)}
        asked_tech = next(iter(named_tech)) if len(named_tech) == 1 and not technology else ""
        scored: list[tuple[float, Table, Metric]] = []
        for table in self.catalog.tables.values():
            if not self._table_ok(table, technology, vendor, grain, time_grain):
                continue
            for m in table.metrics:
                if not m.usable:
                    continue
                hay = self._text(m)
                score = sum(2.0 for t in set(tokens) if t in hay)
                if m.family in families:
                    score += 5
                rag = relevance.get((table.id, m.column), 0.0)
                # a column found only by the KPI index (meaning, Persian, abbreviation) must be clearly relevant
                if score <= 0 and rag < RELEVANT:
                    continue
                score += RAG_WEIGHT * rag
                if asked_tech:
                    col_tech = infer_technology(normalize_name(m.source, m.column), table.technology)
                    score += 4 if col_tech == asked_tech else (-3 if col_tech else 0)
                if operator_question:
                    score += 6 if table.operator else -3
                elif table.operator:
                    score -= 4  # no operator named -> the MCI tables answer; MTN tables only further down
                if routes and table.entity != "province":
                    score -= 8
                if table.operator == "MTN Irancell" and "MTN Irancell" not in asked_ops:
                    score -= 4  # an MCI-only question (e.g. "همراه") does not need the Irancell-only table
                if "unit_unconfirmed" in m.flags:
                    score -= 0.5
                scored.append((score, table, m))
        scored.sort(key=lambda item: (-item[0], item[1].id, item[2].column))
        if derived:
            # a ratio needs every component: keep the best hits of each needed family
            picked: list[tuple[float, Table, Metric]] = []
            for _, d in derived:
                for fam in d["needs"]:
                    picked += [s for s in scored if s[2].family == fam][: limit // len(d["needs"])]
            rest = [s for s in scored if s not in picked]
            scored = picked + rest
        scored = scored[:limit]

        by_table: dict[str, list[Metric]] = {}
        for _, table, m in scored:
            by_table.setdefault(table.id, []).append(m)
        lines: list[str] = []
        lines += self._route_block(routes)
        for key, d in derived:
            lines.append(f"DERIVED KPI {key}: {d['definition']}")
        if not by_table:
            lines.append("NO MATCHING KPI in the catalog for this query and filters.")
        explained: set[str] = set()
        entries: list[GlossaryEntry] = []
        for table_id, metrics in by_table.items():
            table = self.catalog.tables[table_id]
            lines.append(self._table_header(table))
            for m in metrics:
                entry = self._entry(table, m)
                lines.append(self._metric_line(m, entry, explain=bool(entry) and entry.id not in explained))
                if entry and entry.id not in explained:
                    explained.add(entry.id)
                    entries.append(entry)
        lines += self._diagnostic_block(entries[:3])
        history = "" if routes else self._history_hint(families, technology, vendor, grain)
        if history:
            lines.append(history)
        if places:
            lines += self._place_block(places, [self.catalog.tables[t] for t in by_table])
        return "\n".join(lines)

    def _coverage(self, table: str) -> str:
        if table == HISTORY_TABLE:
            return self.history_coverage()
        t = self.catalog.tables.get(table.replace("telecom.", ""))
        if not t:
            return ""
        return f"dates {t.coverage.get('date_from')}..{t.coverage.get('date_to')}"

    def _last_value_date(self, table: str, column: str) -> str:
        """Newest date where a routed KPI column is not NULL, when it is older than the table's newest date
        (e.g. MCI throughput is empty on the compare table's last day while payload is filled)."""
        key = (table, column)
        if key in self._last_value:
            return self._last_value[key]
        self._last_value[key] = ""
        if self.pool is None or not re.fullmatch(r"\w+", column):
            return ""
        time_col = "Date" if table == HISTORY_TABLE else "date"
        try:
            rows, _ = self.pool.execute_query(
                f"SELECT MAX([{time_col}]) AS t, MAX(CASE WHEN [{column}] IS NOT NULL THEN [{time_col}] END) AS v "
                f"FROM {table}",
                max_rows=1,
            )
            if rows and rows[0].get("v") and rows[0]["v"] != rows[0].get("t"):
                self._last_value[key] = str(rows[0]["v"])
        except Exception as exc:  # optional context
            logger.warning("Last-value date unavailable for {}.{}: {}", table, column, exc)
        return self._last_value[key]

    def _route_block(self, routes: list[Route]) -> list[str]:
        """Semantic routing (semantic/kpi_routing.yaml) for province / national questions."""
        if not routes:
            return []
        lines = ["SOURCE ROUTING — province/national question. Use these province tables (first = preferred). "
                 "Do NOT rebuild province values from sector/cell vendor tables: those are per-vendor counters "
                 "and give a different number than the reported province KPI."]
        for r in routes:
            lines.append(f"- {r.kpi}:")
            for i, s in enumerate(r.sources, 1):
                parts = [f"{s.table} [{s.column}] {s.unit}".rstrip()]
                if s.weight:
                    parts.append(f"weight [{s.weight}]")
                cov = self._coverage(s.table)
                if cov:
                    parts.append(cov)
                last = self._last_value_date(s.table, s.column)
                if last:
                    parts.append(f"LATEST DAY WITH VALUES {last} (newer days are empty for this KPI)")
                if s.filter:
                    parts.append(s.filter)
                if s.note:
                    parts.append(s.note)
                lines.append(f"   {i}. " + "; ".join(parts))
        tables = list(dict.fromkeys(src.table for r in routes for src in r.sources))
        for table in tables:
            card = self.routing.cards.get(table)
            if not card:
                continue
            lines.append(f"TABLE CARD {table}:")
            lines += [f"   * {n}" for n in card.notes]
            lines += [f"   SQL {r}" for r in card.recipes]
        return lines

    def _table_header(self, table: Table) -> str:
        cov = table.coverage
        dims = ", ".join(f"[{c}]:{r}" for c, r in table.dimensions)
        key = f" | entity key: {', '.join(f'[{k}]' for k in table.entity_key)}" if table.entity_key else ""
        header = (
            f"\n## {table.physical} [operator={table.operator or 'MCI'} | {table.technology} | {table.vendor} | "
            f"grain={table.entity} | time={table.time_grain}] dates {cov.get('date_from')}..{cov.get('date_to')} "
            f"({cov.get('distinct_days')} days, {cov.get('row_count')} rows)\n   dims: {dims}{key}"
        )
        if cov.get("missing_days"):
            header += f"\n   missing days: {len(cov['missing_days'])} ({', '.join(cov['missing_days'][:6])}, ...)"
        return header + "".join(f"\n   NOTE: {n}" for n in table.notes)

    @staticmethod
    def _metric_line(m: Metric, entry: GlossaryEntry | None = None, explain: bool = False) -> str:
        p = m.profile
        extra = []
        if m.weight:
            extra.append(f"weight=[{m.weight}]")
        if m.valid_range:
            extra.append(f"valid {list(m.valid_range)}")
        if m.storage == "nvarchar":
            extra.append("TRY_CAST")
        if p.get("min") is not None:
            extra.append(f"observed {p.get('min')}..{p.get('max')}")
        line = (
            f" - [{m.column}] {m.family} | {m.unit} | {m.aggregation} | better={m.better}"
            + (f" | {' | '.join(extra)}" if extra else "")
        )
        if entry:
            # the KPI's meaning, its first sentence only the first time it appears in this result
            line += f"\n     = {entry.label()}" + (f": {entry.definition.split('; ')[0].split('. ')[0]}" if explain else "")
        return line

    def _diagnostic_block(self, entries: list[GlossaryEntry]) -> list[str]:
        """KPIs to check next for 'why' questions (glossary `related`), named as the catalog names them."""
        lines = []
        for entry in entries:
            related = self.retriever.glossary.related(entry)
            if related:
                lines.append(f"   {entry.name} -> check: " + "; ".join(r.label() for r in related))
        return ["\nDIAGNOSTIC COMPANIONS (for 'why' / root-cause questions; search_kpis them by name):", *lines] if lines else []

    def _history_hint(self, families: set[str], technology: str, vendor: str, grain: str) -> str:
        if vendor or grain in ("cell", "sector", "site", "bsc", "rnc"):
            return ""
        if not families & {"traffic_volume", "user_throughput", "traffic_mix"}:
            return ""
        if technology and technology.upper() not in ("2G", "3G", "4G", "5G"):
            return ""
        cols = "; ".join(f"[{c}] {d}" for c, d in HISTORY_COLUMNS)
        return (
            f"\n## {HISTORY_TABLE} [operator=MCI | province daily HISTORY, all vendors, "
            f"{self.history_coverage() or 'months'}] "
            f"use for province/national payload and 4G/5G throughput trends.\n   columns: {cols}"
        )

    def history_coverage(self) -> str:
        if self._history_coverage is None:
            self._history_coverage = ""
            if self.pool is not None:
                try:
                    rows, _ = self.pool.execute_query(
                        f"SELECT MIN([Date]) AS f, MAX([Date]) AS t, COUNT(DISTINCT [Date]) AS d FROM {HISTORY_TABLE}",
                        max_rows=1,
                    )
                    if rows and rows[0].get("t"):
                        self._history_coverage = f"dates {rows[0]['f']}..{rows[0]['t']}, {rows[0]['d']} days"
                except Exception as exc:  # history is optional context
                    logger.warning("History coverage unavailable: {}", exc)
        return self._history_coverage

    # -- tables --------------------------------------------------------------

    def list_tables(self, technology: str = "", vendor: str = "", grain: str = "", time_grain: str = "") -> str:
        """One line per catalog table: technology, vendor, grain, time grain, dates, KPI families."""
        lines = []
        for table in self.catalog.tables.values():
            if not self._table_ok(table, technology, vendor, grain, time_grain):
                continue
            cov = table.coverage
            fams = sorted({m.family for m in table.metrics if m.usable})
            lines.append(
                f"{table.physical} | {table.technology} | {table.vendor} | {table.entity} | {table.time_grain} | "
                f"{cov.get('date_from')}..{cov.get('date_to')} | {', '.join(fams)}"
            )
        return "\n".join(lines) or "No table matches these filters."

    def describe_table(self, table: str) -> str:
        """Every usable column of one table with coverage and place spellings."""
        key = table.lower().replace("telecom.", "").strip("[] ")
        found = self.catalog.tables.get(key)
        if not found:
            return f"Unknown table '{table}'. Use list_tables or search_kpis."
        cov = found.coverage
        lines = [self._table_header(found), f"   {found.description}"]
        if cov.get("province_values"):
            lines.append(f"   province values: {', '.join(map(str, cov['province_values'][:40]))}")
        prefix = cov.get("province_code_prefix") or {}
        if prefix.get("column"):
            lines.append(f"   province code = LEFT([{prefix['column']}],2) (two-letter code)")
        if cov.get("vendor_values"):
            lines.append(f"   vendor values: {cov['vendor_values']}")
        lines += [self._metric_line(m) for m in found.metrics if m.usable]
        unusable = [m.column for m in found.metrics if not m.usable]
        if unusable:
            lines.append(f"   all-NULL (do not use): {len(unusable)} columns")
        return "\n".join(lines)

    # -- places ----------------------------------------------------------------

    def find_places(self, names: str, tables: str = "") -> str:
        """Resolve provinces, cities and RNC/BSC codes to the spellings each table stores."""
        chosen = [
            self.catalog.tables[t]
            for t in (x.strip().lower().replace("telecom.", "").strip("[]") for x in tables.split(","))
            if t in self.catalog.tables
        ]
        return "\n".join(self._place_block(names, chosen)) or "No province, city or controller recognised."

    def _place_block(self, names: str, tables: list[Table]) -> list[str]:
        s = Signals()
        self.catalog._match_places(normalize(names), s)
        sig = self.catalog.signals(names)
        s.controllers = sig.controllers
        lines: list[str] = []
        unknown = self.catalog.unknown_controllers(names)
        for code in unknown:
            similar = ", ".join(self.catalog.similar_controllers(code))
            lines.append(f"CONTROLLER {code} is NOT in the database (similar: {similar or '-'})")
        if s.provinces or s.cities:
            lines.append("PLACES (use the spelling each table stores):")
            cities, s.cities = s.cities, []  # city lines are written below, per table
            if tables:
                lines += self.catalog._place_lines(s, tables)
            else:
                for name in s.provinces:
                    p = next(p for p in self.catalog.provinces if p["name"] == name)
                    lines.append(
                        f"- province {name} ({p.get('name_fa')}): spellings {sorted(p.get('spellings', []))[:6]}, "
                        f"codes {p.get('codes', [])}"
                    )
            s.cities = cities
            lines += [self._city_line(label, tables) for label in cities]
            footprint = self.catalog.footprint_lines(s.provinces)
            if footprint:
                lines.append("NETWORK FOOTPRINT (vendors per technology):")
                lines += footprint
        controllers = self.catalog.controller_lines(s)
        if controllers:
            lines.append("CONTROLLERS:")
            lines += controllers
        return lines

    @staticmethod
    def _city_line(label: str, tables: list[Table]) -> str:
        """A city is NOT its province: filter [city], and say which tables cannot do that."""
        city, _, province = label.partition(" (")
        province = province.rstrip(")")
        line = (
            f"- CITY {city} (a city inside province {province}): filter [city] = '{city}' only. Do NOT filter "
            f"by [province] or the province code: that returns sectors of other cities of {province}."
        )
        if tables:
            with_city = [t.id for t in tables if any(role == "city" for _, role in t.dimensions)]
            without = [t.id for t in tables if t.id not in with_city]
            if with_city:
                line += f" Has [city]: {', '.join(with_city)}."
            if without:
                line += f" NO city column (cannot answer for {city}; use the daily table instead): {', '.join(without)}."
        else:
            line += " Busy-hour tables have no [city] column: use daily tables for a city."
        return line

    # -- coverage --------------------------------------------------------------

    def data_coverage(self) -> str:
        """Loaded dates per table (newest first) and the province history range."""
        lines = [
            f"{r['table']} | {r['technology']} | {r['vendor']} | {r['grain']} | {r['time']} | "
            f"{r['date_from']}..{r['date_to']} ({r['days']} days)"
            for r in self.catalog.coverage_summary()
        ]
        history = self.history_coverage()
        if history:
            lines.append(f"{HISTORY_TABLE} | province daily history | {history}")
        return "\n".join(lines)

    # -- SQL -------------------------------------------------------------------

    def execute(self, sql: str) -> QueryResult:
        sql = (sql or "").strip().rstrip(";").strip()
        sql = re.sub(r"^```(?:sql)?|```$", "", sql, flags=re.MULTILINE).strip().lstrip(";").strip()
        error = validate_readonly_sql(sql) or check_tables(sql, self.allowed)
        if error:
            hint = " Start with SELECT or WITH; no DECLARE/variables/temp tables (use a CTE or subquery)."
            return QueryResult(sql=sql, error=error + (hint if "SELECT and WITH" in error else ""))
        if self.pool is None:
            return QueryResult(sql=sql, error="No database connection")
        try:
            rows, columns = self.pool.execute_query(sql, max_rows=self.max_rows, timeout=self.query_timeout)
            return QueryResult(sql=sql, columns=columns, rows=rows, row_count=len(rows))
        except Exception as exc:
            return QueryResult(sql=sql, error=str(exc)[:600])

    def run_sql(self, sql: str) -> tuple[str, QueryResult]:
        """Run one read-only query; returns (summary text for the LLM, full result)."""
        from src.agents.telecom_analyst import null_ranking_problems, summarize_rows

        result = self.execute(sql)
        if result.error:
            return f"ERROR: {result.error}", result
        summary = summarize_rows(result.columns, result.rows, sample=15)
        notes = null_ranking_problems([({"id": "this query"}, result)])
        if not result.rows:
            notes.append("0 rows: check the place spelling for this table, the date coverage, and NULL filters")
        if result.row_count >= self.max_rows:
            notes.append(f"result truncated at {self.max_rows} rows: aggregate or use TOP (n)")
        payload = {k: summary[k] for k in ("row_count", "columns", "stats") if summary.get(k)}
        # rows as compact arrays (column names once), not one dict per row
        payload["rows"] = [[r.get(c) for c in result.columns] for r in summary["rows"]]
        if result.row_count > len(summary["rows"]):
            payload["rows_shown"] = f"first {len(summary['rows'])} of {result.row_count}"
        if summary.get("value_counts"):
            payload["value_counts"] = summary["value_counts"]
        if notes:
            payload["warnings"] = notes
        return json.dumps(payload, ensure_ascii=False, default=str), result
