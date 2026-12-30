"""Pydantic state models for the LangGraph pipeline."""

from __future__ import annotations

import operator
from typing import Annotated, Any

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class AnalysisPlan(BaseModel):
    """Decomposed analysis plan from the planner agent."""

    question: str = ""
    sub_questions: list[str] = Field(default_factory=list)
    required_tables: list[str] = Field(default_factory=list)
    analysis_type: str = ""  # e.g. "trend", "comparison", "distribution", "ranking"
    suggested_visualizations: list[str] = Field(default_factory=list)


class QueryResult(BaseModel):
    """Result from SQL execution."""

    sql: str = ""
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    error: str = ""


class AnalysisResult(BaseModel):
    """Statistical analysis output."""

    summary_stats: dict[str, Any] = Field(default_factory=dict)
    correlations: dict[str, float] = Field(default_factory=dict)
    tests: list[dict[str, Any]] = Field(default_factory=list)
    trends: dict[str, Any] = Field(default_factory=dict)
    insights: list[str] = Field(default_factory=list)


class ChartArtifact(BaseModel):
    """Reference to a generated chart file."""

    path: str = ""
    chart_type: str = ""
    title: str = ""
    description: str = ""
    # value column(s) the interactive chart should draw (empty = choose from the KPI aliases)
    series: list[str] = Field(default_factory=list)
    # the chart's own data (x column first) and series colours; empty = use the primary query result
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    colors: dict[str, str] = Field(default_factory=dict)


class ClarificationOption(BaseModel):
    """One deterministic option offered for an ambiguous question."""

    label: str = ""
    value: str = ""


class Clarification(BaseModel):
    """Structured follow-up request returned before querying the database."""

    question: str = ""
    options: list[ClarificationOption] = Field(default_factory=list)


class TableRange(BaseModel):
    """Date coverage of one table (ISO strings)."""

    date_from: str = ""
    date_to: str = ""
    last_data: str = ""  # last date that actually has KPI values


class SchemaInfo(BaseModel):
    """Parsed schema facts used by the deterministic intent engine."""

    tables: dict[str, list[str]] = Field(default_factory=dict)
    ne_values: list[str] = Field(default_factory=list)
    ranges: dict[str, TableRange] = Field(default_factory=dict)


class Intent(BaseModel):
    """What the user asked for, resolved from the question (+ previous turn)."""

    # template | llm | analyst | unavailable | help | no_data | clarification
    method: str = ""
    scope: str = ""  # province | sector
    kpis: list[str] = Field(default_factory=list)  # catalog keys
    places: list[str] = Field(default_factory=list)  # exact NE values
    national: bool = False
    by_province: bool = False
    sectors: list[str] = Field(default_factory=list)  # sector / site codes
    vendors: list[str] = Field(default_factory=list)  # Huawei / Ericsson
    dates: list[str] = Field(default_factory=list)  # specific days (ISO)
    date_from: str = ""
    date_to: str = ""
    shape: str = ""  # series | rank | extreme | aggregate | latest | network | vendor | sector_rank | sector_series
    agg: str = ""  # max | min | avg | sum | latest | ""
    order: str = "desc"
    top_n: int = 0
    hourly: bool = False
    chart: bool = False
    compare: bool = False  # two or more places side by side
    output_unit: str = ""  # requested traffic display unit: GB | TB | PB
    unavailable: list[str] = Field(default_factory=list)  # labels of KPIs not in the database
    follow_up: bool = False
    notes: list[str] = Field(default_factory=list)
    sql: str = ""
    # Short summary of an analyst turn (question, interpretation, tables) for follow-ups
    analyst_context: str = ""


class Evidence(BaseModel):
    """One SQL query the ReAct analyst ran, with its full result."""

    id: str = ""
    purpose: str = ""
    result: QueryResult = Field(default_factory=QueryResult)


class AnalystState(BaseModel):
    """Main state flowing through the LangGraph pipeline."""

    # ReAct loop: conversation with the tool-calling analyst, queries it ran, its final call
    messages: Annotated[list[AnyMessage], add_messages] = Field(default_factory=list)
    evidence: Annotated[list[Evidence], operator.add] = Field(default_factory=list)
    final: dict[str, Any] = Field(default_factory=dict)
    agent_steps: int = 0
    critique_rounds: int = 0

    # Input
    question: str = ""
    schema_summary: str = ""
    language: str = "en"  # 'fa' (Persian) or 'en' (English)
    mode: str = "standard"  # answer mode chosen by the user: quick | standard | deep
    previous_intent: Intent | None = None  # last answered intent (follow-up questions)

    # Intent engine output
    schema_info: SchemaInfo = Field(default_factory=SchemaInfo)
    intent: Intent = Field(default_factory=Intent)
    checks: list[str] = Field(default_factory=list)

    # Planner output
    plan: AnalysisPlan = Field(default_factory=AnalysisPlan)

    # SQL Agent output
    query_result: QueryResult = Field(default_factory=QueryResult)
    sql_retry_count: int = 0

    # Analyst output
    analysis: AnalysisResult = Field(default_factory=AnalysisResult)

    # Visualizer output
    charts: list[ChartArtifact] = Field(default_factory=list)

    # Optional question returned when the intent is ambiguous
    clarification: Clarification | None = None

    # Reporter output
    report: str = ""
    # Structured answer for the UI (headline, tiles, findings, tables, method); analyst only
    insight: dict[str, Any] = Field(default_factory=dict)
    # Next questions on the same topic (rule answers; analyst answers use insight.next_steps)
    follow_ups: list[str] = Field(default_factory=list)

    # Excel exporter output
    excel_path: str = ""

    # Error tracking (uses operator.add reducer pattern for LangGraph)
    errors: Annotated[list[str], operator.add] = Field(default_factory=list)
