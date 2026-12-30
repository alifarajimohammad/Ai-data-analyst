"""MCP server exposing the telecom catalog and read-only SQL tools.

The LangGraph analyst calls the same ``TelecomToolkit`` in-process (no IPC per tool call);
this server makes the tools available to any MCP-compatible client with identical behaviour and
SQL guards.

    python -m src.mcp_server                 # stdio
    python -m src.mcp_server --http 8765     # streamable HTTP on 127.0.0.1:8765
"""

from __future__ import annotations

from functools import lru_cache

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

from src.config.settings import Settings
from src.db.connection import DatabasePool
from src.semantic.telecom import load_telecom_catalog
from src.tools.telecom_toolkit import TelecomToolkit

INSTRUCTIONS = """Telecom RAN KPI database (SQL Server, schema telecom; 2G/3G/4G/5G; Ericsson, Huawei, Nokia).
Workflow: search_kpis (KPI words + places) -> run_sql (one read-only SELECT) -> answer from the rows.
Use only tables/columns the tools return; aggregate ratios after summing numerator and denominator;
never SUM rates or throughput; include every vendor unless one is named."""

server = MCPServer(name="telecom-kpi", instructions=INSTRUCTIONS)


@lru_cache
def toolkit() -> TelecomToolkit:
    load_dotenv()
    settings = Settings()
    pool = DatabasePool(settings.database)
    pool.open()
    return TelecomToolkit(
        pool,
        load_telecom_catalog(settings.analyst.catalog_path or None),
        max_rows=settings.analyst.max_rows,
        query_timeout=settings.analyst.query_timeout,
    )


@server.tool()
def search_kpis(
    query: str, technology: str = "", vendor: str = "", grain: str = "", time_grain: str = "", places: str = ""
) -> str:
    """Find catalog tables and KPI columns for a KPI (English or Persian words), with optional
    technology (2G..5G), vendor, grain (cell/sector/city/...), time_grain ('day'/'busy hour') filters
    and places whose stored spelling per table should be resolved."""
    return toolkit().search_kpis(query, technology, vendor, grain, time_grain, places)


@server.tool()
def find_places(names: str, tables: str = "") -> str:
    """Resolve provinces, cities and RNC/BSC codes to the spelling each table stores."""
    return toolkit().find_places(names, tables)


@server.tool()
def describe_table(table: str) -> str:
    """All usable KPI columns, dimensions, coverage and place values of one telecom table."""
    return toolkit().describe_table(table)


@server.tool()
def list_tables(technology: str = "", vendor: str = "", grain: str = "", time_grain: str = "") -> str:
    """One line per table: technology, vendor, grain, time grain, loaded dates, KPI families."""
    return toolkit().list_tables(technology, vendor, grain, time_grain)


@server.tool()
def data_coverage() -> str:
    """Loaded dates per table and the province history range."""
    return toolkit().data_coverage()


@server.tool()
def run_sql(sql: str) -> str:
    """Run one read-only T-SQL SELECT over catalog tables; returns rows, stats and warnings (JSON)."""
    return toolkit().run_sql(sql)[0]
