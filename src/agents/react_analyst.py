"""ReAct telecom analyst with self-critique (LangGraph nodes).

    agent --tool calls--> tools --> agent ...    (search catalog, resolve places, run SQL)
    agent --final_answer / no_data / ask_clarification--> critic
    critic --problems (max_critiques rounds)--> agent      critic --ok--> finalize

The LLM chooses the KPI, technology, vendor, grain and SQL itself by calling catalog tools;
nothing is pre-selected by keyword rules. The critic checks every number against the query
results and SQL guards in code, then (optionally) asks a fast LLM whether the SQL really
measures what was asked. ``finalize`` builds the report, insight, chart and evidence in code.
"""

import bisect
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from loguru import logger
from pydantic import BaseModel, Field

from src.agents.telecom_analyst import (
    _HEADINGS,
    _USED_TABLE,
    _analyst_insight,
    _fact_numbers,
    _json_block,
    _plain,
    _report,
    null_ranking_problems,
    render_chart,
    summarize_rows,
    ungrounded_numbers,
)
from src.graph.state import AnalystState, Clarification, ClarificationOption, Evidence, QueryResult
from src.semantic.kpi_names import humanize_text
from src.semantic.verified import VerifiedLibrary, examples_block
from src.tools.telecom_toolkit import TelecomToolkit
from src.utils.language import instruction

TERMINAL = ("final_answer", "no_data", "ask_clarification")
MAX_CALLS_PER_TURN = 4
PREFETCH_ID = "prefetch_search"

# Answer modes the user picks per question. Standard uses the ANALYST_* settings; quick and deep adjust them.
MODES = ("quick", "standard", "deep")
MODE_PROMPTS = {
    "quick": (
        "ANSWER MODE: QUICK - the user wants the number now. Use the search result above; write ONE run_sql that "
        "answers directly (no exploration, no driver or comparison queries), then final_answer: a one-sentence "
        "headline, 2-3 findings with the key numbers, interpretation empty or one sentence, 2 next_steps. No chart "
        "unless the user asked for one."
    ),
    "standard": (
        "ANSWER MODE: STANDARD - one or two queries; 3-5 findings and a short expert interpretation (2-3 sentences)."
    ),
    "deep": (
        "ANSWER MODE: DEEP ANALYSIS - the user wants a full engineering diagnosis. After the main KPI query, run 1-3 "
        "further queries on the DIAGNOSTIC COMPANIONS search_kpis lists (load: traffic, users, PRB; quality: CQI, "
        "interference; availability; drops / handover) for the same entities and period, and compare with the "
        "previous period when the table has it. final_answer: headline; 5-8 findings with numbers; interpretation "
        "of 5-8 sentences - likely causes ranked as hypotheses with the evidence for each, what is normal vs "
        "abnormal, data caveats; 3 next_steps; a chart when a trend or a spread across entities helps."
    ),
}

REACT_SYSTEM = """You are a senior radio-network performance engineer (2G/3G/4G/5G; Ericsson, Huawei, Nokia)
and a Microsoft SQL Server expert. You answer questions from a telecom KPI database in a ReAct loop:
think briefly, call tools, read the results, repeat, then finish with final_answer, no_data or ask_clarification.

OPERATORS IN THIS DATABASE
- MCI (Hamrah-e Aval, همراه اول): every telecom.* vendor table (Ericsson/Huawei/Nokia cells, sectors, BSC/RNC)
  and dbo.IRAN_PS_Province_Daily. A question that names no operator is about MCI; say "MCI" in the answer.
- MTN Irancell (ایرانسل): telecom.mtn_province_daily (province x day, every technology, from 2024-07-23).
- Both operators side by side: telecom.operator_compare_daily (province x day + national row 'Iran').
- Questions naming Irancell/MTN, both operators, "operators", competitor or market share use these tables.
  Follow every NOTE line search_kpis prints for them (units, like-for-like columns, national row, quality_flag).

TOOLS
- search_kpis: find tables and columns for a KPI. It has ALREADY been run on the question (first tool result):
  use that result directly. Call it again only with different KPI words, synonyms or filters when the first
  result lacks the KPI, place or table you need. It also defines derived KPIs (e.g. PPM = payload per MHz).
- find_places: provinces, cities, RNC/BSC codes -> stored spelling per table and vendor footprint.
- describe_table: every column of one table (only when search results lack a column you need).
- list_tables / data_coverage: what exists and which dates are loaded.
- run_sql: run ONE read-only T-SQL query; returns rows, stats and warnings.

SPEED
- Call independent tools in the same turn (two run_sql together).
- Typical path: run_sql (one query returning the KPI with its companions) -> final_answer.
  Aim for at most 3 turns. Call final_answer alone in its turn, after you have seen the results.
- Diagnostic ("why") questions: ONE query returning the ranked KPI together with its companions (traffic,
  PRB utilisation, users, CQI, availability) for the same entities; do not explore with many small queries.
- Answer from ONE best source with ONE method (e.g. the traffic-weighted province value). Do not add
  alternative views (simple means, city or sector re-computations) unless the user asks for them.
- search_kpis already lists dims, entity keys and KPI columns: call describe_table only for a missing column.
- Never repeat a tool call with the same arguments, and make at most 4 tool calls per turn.

SQL RULES
{rules}
- Use ONLY tables and columns returned by the tools: telecom.[table] and [column] in brackets. One read-only
  SELECT or WITH ... SELECT per run_sql, no comments, no SELECT INTO.
- Daily tables are the default; busy-hour (BH) tables only when the user says busy hour / peak / BH.
- No vendor named -> UNION ALL every vendor table of the same technology, grain and time grain with a literal
  vendor column, then aggregate; report the per-vendor split and the total. A vendor named -> only that vendor.
- Additive metrics (GB, Erlang, counts): SUM. Rates, throughput, CQI, utilisation: never SUM; use
  SUM(metric*weight)/NULLIF(SUM(CASE WHEN metric IS NOT NULL THEN weight END),0) with the listed weight column
  (rows without the metric must not count in the weight), else AVG and say "simple mean". An average must lie
  between the min and max of the values it averages; if not, the query is wrong.
- Ratios (derived KPIs, shares): aggregate numerator and denominator to the requested grain, then divide.
- A metric with a valid range: keep rows inside it and count the excluded rows. Rate rankings exclude idle
  entities (traffic > 0) so empty cells do not top the list.
- Rankings return the entity name (sector/cell/site) first, then vendor and city. Ascending (worst/lowest)
  rankings exclude NULLs of the ranked KPI. Row-level results use TOP (n) with n <= 30.
- Each table's time column is the dim marked ":time" ([date] in daily tables, [datetime] in busy-hour tables).
  No date in the question -> the latest day of each table that HAS the KPI:
  [t] = (SELECT MAX([t]) FROM telecom.[same_table] WHERE [kpi] IS NOT NULL) (a newest day can be empty for a KPI);
  when combining vendors, use the latest day they ALL have (MIN of the per-table maxima) and say so.
  Relative periods ("last week", "last month", "هفته گذشته", "ماه اخیر") count back from the latest date the
  table has, not from today: "last N days" = [t] > DATEADD(day, -N, (SELECT MAX([t]) ...)), aggregated over
  those days (or one row per day for a trend). TOP (n) limits rows, never days. Never refuse because a period reaches past the loaded data: use the dates that
  exist and state the exact range.
  The telecom vendor tables hold a few days; province tables hold long history (see SOURCE ROUTING).
- Province or national questions (استان‌ها, کشور, Iran, national) about payload, throughput or voice traffic:
  use the SOURCE ROUTING block search_kpis prints (province tables, first = preferred). Never rebuild a
  province value from sector/cell vendor tables unless the user asks for sectors, cells, vendors or a KPI the
  province tables do not have (PRB, CQI, drop rate...). "همراه" alone means MCI (همراه اول).
- Median: PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY x) OVER (PARTITION BY ...) with SELECT DISTINCT.
  "Median of the provinces" = one value per province for the period first, then the median across provinces
  (also list the provinces); "median per province" = median of each province's daily values. No date given
  -> the latest day the table has; state the date.
- Places: filter with the exact spelling the tools list for that table (spellings differ per table; BH tables
  may store two-letter province codes). A CITY (e.g. Mashhad, Isfahan city) is filtered with [city], never with
  its province or province code.
- Several places in one question (e.g. Tehran and Mashhad): report each place separately (a place column plus
  ROW_NUMBER() OVER (PARTITION BY place ...) for rankings), not one mixed list.
- After a SQL error or 0 rows: read the message, fix the query and run it again.

NAMING
{naming}

FINISHING
- final_answer: every number you write must appear in run_sql results (rounding and unit conversion such as
  GB->PB or kbps->Mbps allowed) or be a simple difference, sum, ratio or percentage of two result values.
  Anything else: compute it in SQL first. Never quote catalog numbers (observed ranges, profiles) as findings. Interpret like an expert: which KPIs move together, likely causes
  (congestion, interference, coverage, availability, capacity) labelled as hypotheses, data caveats (date,
  vendors, excluded rows). Name KPIs in plain words, never snake_case column names.
  next_steps: 2-3 follow-up questions answerable from the tables you saw (same place, technology and KPI
  family, or the direct driver such as PRB/users behind low throughput). Never suggest a KPI the tools did not show.
- no_data: only after search_kpis (try synonyms and the KPI family) shows no column, place or date that can
  answer. Give the reason and the closest KPIs that DO exist. Never invent a table or column.
- ask_clarification: only when the answer would change materially and no sensible default exists.

CHARTS (final_answer chart_* fields; leave chart_query empty when no chart helps)
- Draw a chart only when it shows something the text cannot: a trend over time (line, 5+ dates), a comparison of
  one KPI across 5+ places/entities where the spread matters (bar), the two operators side by side per province
  (grouped bars) or over time (two lines), or a technology/vendor mix.
- NO chart for: a single value, a single best/worst item ("which province has the lowest throughput?"), a short
  top-3 list, yes/no, counts, data coverage, no_data answers, or when the user asked only for a number.
  The user asked for a chart explicitly -> draw the most relevant one.
- One KPI (one unit) per chart; never mix GB with Mbps or PB with TB on one axis.
- chart_y may list several columns separated by commas (e.g. "mtn_payload_total_pb,mci_payload_total_pb");
  chart_hue names a long-format series column (e.g. operator). MTN Irancell series are drawn yellow and MCI
  series blue automatically when the column or series name says mtn/irancell or mci.
- The chart query must return the plotted columns directly (x first); put the chart's rows in their own query
  if the main query has a different shape. Name the chart in the user's language."""

DEMO_NOTE = """

DEMO DATA (DATA_MODE=demo): the database holds synthetic demo data in three tables only:
telecom.mtn_province_daily, telecom.operator_compare_daily and dbo.IRAN_PS_Province_Daily (MCI province
history). The MCI vendor tables (cell, sector, BSC, RNC, city) do not exist: for those questions call no_data."""

CRITIC_SYSTEM = """You review a telecom KPI analyst's work before a manager sees it. Check strictly:
1. The SQL measures what the question asks: right KPI (and direction), technology, vendor(s), place,
   date/period, entity grain, busy hour vs daily. A city named in the question (e.g. Mashhad) must be
   filtered by [city], not by its province; several places must each get their own result.
2. Aggregation: no SUM of rates, percentages or throughput; ratios computed after aggregation; every vendor
   included when no vendor was named. Weighted averages must only weight rows where the metric is not NULL;
   an average outside the min..max of the daily/per-item values shown is wrong -> revise.
3. The answer matches the rows (no claim the rows do not show) and answers the question directly.
4. next_steps ask only about KPIs and places the analyst's tables contain.
5. For no_data: the searches really show nothing usable (look for synonyms the analyst missed).
6. Operators: a question about Irancell/MTN or both operators must use telecom.mtn_province_daily or
   telecom.operator_compare_daily; national comparisons must not add the national row to province rows.
   A question that names no operator is about MCI only: answering for MCI is correct, never an issue.
   A bare province name (تهران, اصفهان, فارس, Tehran...) means the PROVINCE; only "شهر X" / "X city" or a city
   that is not a province name (مشهد, شیراز...) means the city. Province tables are right for a bare province name.
7. Chart: "keep" only if it shows a trend, a spread across 5+ items, or the two operators side by side; "drop"
   for a single value, a single best/worst item, a short top-3 list or counts (unless the user asked for a chart).
Return ONLY JSON: {"verdict": "pass" | "revise", "issues": ["short concrete fix", ...], "chart": "keep" | "drop"}.
Use "revise" only for problems that change the answer; wording, style and the chart are not reasons to revise."""

_NO_DATA = {
    "fa": "متأسفانه بر اساس شناختی که از این پایگاه داده دارم، داده‌ای برای پاسخ به این پرسش پیدا نکردیم.",
    "en": "Sorry, based on what I have learned about this database, we can't find any data to answer this question.",
}
_CLOSEST = {"fa": "نزدیک‌ترین داده‌های موجود", "en": "Closest data that does exist"}
_FAILED = {
    "fa": "نتوانستم از داده‌ها پاسخ معتبری بسازم. لطفاً KPI، فناوری، مکان یا تاریخ را دقیق‌تر بگویید.",
    "en": "I could not build a verified answer from the data. Please name the KPI, technology, place or date more precisely.",
}


# -- tool schemas ------------------------------------------------------------------


class SearchArgs(BaseModel):
    query: str = Field(description="KPI words, e.g. 'payload bandwidth', 'call drop rate', 'پیلود'")
    technology: str = Field("", description="2G, 3G, 4G or 5G; empty = any")
    vendor: str = Field("", description="Ericsson, Huawei or Nokia; empty = all vendors")
    grain: str = Field("", description="cell, sector, site, city, province, bsc, rnc; empty = any")
    time_grain: str = Field("", description="'day' or 'busy hour'; empty = any")
    places: str = Field("", description="province/city/RNC/BSC names to resolve for the returned tables")


class PlacesArgs(BaseModel):
    names: str = Field(description="province, city or RNC/BSC names (English or Persian)")
    tables: str = Field("", description="comma-separated table names to get each table's stored spelling")


class TableArgs(BaseModel):
    table: str = Field(description="table name, e.g. telecom.huawei_4g_sector_daily")


class ListArgs(BaseModel):
    technology: str = ""
    vendor: str = ""
    grain: str = ""
    time_grain: str = ""


class SqlArgs(BaseModel):
    sql: str = Field(description="one read-only T-SQL SELECT / WITH ... SELECT")
    purpose: str = Field("", description="what this query measures, in the user's language")


class FinalArgs(BaseModel):
    headline: str = Field(description="one or two sentences that directly answer the question")
    findings: list[str] = Field(description="3-5 short bullets with the key numbers")
    interpretation: str = Field("", description="2-3 sentences: expert explanation and hypotheses")
    next_steps: list[str] = Field(default_factory=list, description="2-3 answerable follow-up questions")
    understanding: str = Field("", description="what was measured, where, when, at what grain")
    assumptions: list[str] = Field(default_factory=list)
    primary_query: str = Field("", description="query_id of the main result, e.g. q1")
    chart_query: str = Field("", description="query_id to chart; empty = no chart")
    chart_type: str = Field("bar", description="bar or line")
    chart_x: str = ""
    chart_y: str = Field("", description="value column, or several comma-separated (same unit)")
    chart_hue: str = Field("", description="optional long-format series column, e.g. operator")
    chart_title: str = ""


class NoDataArgs(BaseModel):
    reason: str = Field(description="why the database cannot answer, in the user's language")
    closest_available: list[str] = Field(default_factory=list, description="closest KPIs/tables that exist")


class ClarifyArgs(BaseModel):
    question: str
    options: list[str]


def _noop(**_: Any) -> str:
    return "Recorded."


def build_tools() -> list[StructuredTool]:
    """LangChain tool schemas; execution happens in the tools node (``dispatch``)."""
    specs = [
        ("search_kpis", SearchArgs, "Find catalog tables and KPI columns for a KPI; also place spellings."),
        ("find_places", PlacesArgs, "Resolve provinces, cities and RNC/BSC codes to stored spellings."),
        ("describe_table", TableArgs, "All usable columns, coverage and place values of one table."),
        ("list_tables", ListArgs, "One line per table: technology, vendor, grain, time grain, dates, KPI families."),
        ("data_coverage", ListArgs, "Loaded dates per table and the province history range."),
        ("run_sql", SqlArgs, "Run one read-only T-SQL query and get rows, stats and warnings."),
        ("final_answer", FinalArgs, "Finish with the verified answer."),
        ("no_data", NoDataArgs, "Finish: the database has no data that can answer the question."),
        ("ask_clarification", ClarifyArgs, "Finish by asking the user one clarifying question with options."),
    ]
    return [StructuredTool.from_function(_noop, name=n, description=d, args_schema=s) for n, s, d in specs]


def dispatch(toolkit: TelecomToolkit, name: str, args: dict[str, Any]) -> tuple[str, QueryResult | None]:
    """Execute one data tool call; run_sql also returns its full result."""
    if name == "run_sql":
        return toolkit.run_sql(args.get("sql", ""))
    if name == "search_kpis":
        return toolkit.search_kpis(**{k: args.get(k, "") for k in SearchArgs.model_fields}), None
    if name == "find_places":
        return toolkit.find_places(args.get("names", ""), args.get("tables", "")), None
    if name == "describe_table":
        return toolkit.describe_table(args.get("table", "")), None
    if name == "list_tables":
        return toolkit.list_tables(**{k: args.get(k, "") for k in ListArgs.model_fields}), None
    if name == "data_coverage":
        return toolkit.data_coverage(), None
    return f"Unknown tool {name}", None


# -- checks shared by the critic and finalize ------------------------------------------


def _signature(call: dict[str, Any]) -> str:
    return f"{call['name']}:{json.dumps(call.get('args') or {}, sort_keys=True, ensure_ascii=False)}"


def _usable(evidence: list[Evidence]) -> list[Evidence]:
    return [e for e in evidence if not e.result.error and e.result.rows]


def _facts(evidence: list[Evidence]) -> list[dict[str, Any]]:
    facts = []
    for e in evidence:
        fact = summarize_rows(e.result.columns, e.result.rows)
        fact.update({"id": e.id, "purpose": e.purpose})
        facts.append(fact)
    return facts


def _allowed_numbers(evidence: list[Evidence]) -> list[float]:
    """Every number in the results, plus year/month/day of their dates ("13 August 2026")."""
    numbers = _fact_numbers(_facts(evidence), [e.result for e in evidence])
    for e in evidence:
        for row in e.result.rows:
            for value in row.values():
                if hasattr(value, "year") and hasattr(value, "day"):
                    numbers += [float(value.year), float(value.month), float(value.day)]
    return numbers


_SUPERLATIVE = re.compile(
    r"\S+ترین|\b(lowest|highest|worst|best|top|most|least|max(imum)?|min(imum)?|حداکثر|حداقل)\b", re.IGNORECASE
)
_CHART_ASKED = re.compile(
    r"نمودار|chart|plot|graph|رسم|روند|trend|over time|روزانه|daily|هفتگی|weekly|ماهانه|monthly", re.IGNORECASE
)


def chart_not_wanted(question: str) -> bool:
    """Owner's rule: a best/worst question ("which province has the lowest throughput?") gets no chart
    unless the user asks for one or for a trend."""
    return bool(_SUPERLATIVE.search(question or "")) and not _CHART_ASKED.search(question or "")


def _answer_text(args: dict[str, Any]) -> str:
    return "\n".join(
        [str(args.get("headline", "")), *map(str, args.get("findings") or []), str(args.get("interpretation", ""))]
    )


def _pair_values(a: float, b: float) -> list[float]:
    out = [a - b, a + b]
    if b:
        out += [a / b, a / b * 100, (a - b) / b * 100]
    if a + b:
        out.append(a / (a + b) * 100)  # share of a in a two-way split (MTN vs MCI)
    return out


# unit steps of 1000 the answer may convert between: GB/TB/PB, kbps/Mbps/Gbps, Erlang/kErlang/MErlang
_UNIT_SCALES = (1.0, 1e3, 1e6, 1e-3, 1e-6)


def _derived_values(evidence: list[Evidence], max_rows: int = 30) -> list[float]:
    """Sorted differences, sums, ratios and % changes an analyst writes from a result: two columns of
    the same row (MTN vs MCI) or two rows of the same column (province A vs B)."""
    def pairs(values: list[float]) -> list[float]:
        return [x for i, a in enumerate(values) for j, b in enumerate(values) if i != j for x in _pair_values(a, b)]

    out: list[float] = []
    for e in evidence:
        table = []
        for r in e.result.rows[:max_rows]:
            cells = {c: _plain(r.get(c)) for c in e.result.columns}
            table.append({c: float(v) for c, v in cells.items()
                          if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v})
        for row in table:
            out += pairs(list(row.values()))
        for c in e.result.columns:
            out += pairs([row[c] for row in table if c in row])
    out.sort()
    return out


def _ungrounded(args: dict[str, Any], usable: list[Evidence], question: str) -> list[str]:
    """Numbers in the answer that are neither a result value nor simple arithmetic on two of them,
    allowing unit conversions in steps of 1000."""
    allowed = _allowed_numbers(usable)
    missing = ungrounded_numbers(_answer_text(args), allowed, question)
    if not missing:
        return []
    derived = sorted(allowed + _derived_values(usable))

    def near(target: float, tol: float) -> bool:
        i = bisect.bisect_left(derived, target - tol)
        return i < len(derived) and derived[i] <= target + tol

    left = []
    for raw in missing:  # already ASCII digits (ungrounded_numbers translates Persian digits)
        token = raw.replace(",", "")
        try:
            value = abs(float(token))
        except ValueError:
            left.append(raw)
            continue
        decimals = len(token.split(".")[1]) if "." in token else 0
        tol = max(0.5 * 10 ** (-decimals), value * 0.005)
        # 5.31 (PB) is 5,305,509 (GB) / 1e6; 7.75 (Mbps) is 7,751.6 (kbps) / 1e3
        if not any(near(value * k, tol * k) or near(-value * k, tol * k) for k in _UNIT_SCALES):
            left.append(raw)
    return left


# "last 30 days", "past week", "۳۰ روز گذشته", "هفته اخیر", "ماه گذشته"
_PERIOD = re.compile(
    r"\b(last|past|previous|recent)\s+(\d+\s+|a\s+|one\s+)?(days?|weeks?|months?)\b"
    r"|([0-9۰-۹]+\s*)?(روز|هفته|ماه)\s*(های\s*|‌های\s*)?(گذشته|اخیر|قبل)",
    re.IGNORECASE,
)
_RANGE_SQL = re.compile(r"\b(DATEADD|DATEDIFF|BETWEEN|EOMONTH|DATEFROMPARTS)\b", re.IGNORECASE)


def period_problems(question: str, usable: list[Evidence]) -> list[str]:
    """A relative period ("last 30 days") needs a date-range filter; TOP (n) on the latest day is
    n rows of one day, not n days (seen in Quick mode, 2026-10-25)."""
    match = _PERIOD.search(question or "")
    if not match or not usable:
        return []
    if any(_RANGE_SQL.search(e.result.sql or "") for e in usable):
        return []
    for e in usable:  # dates written as literals are fine when the rows really span several days
        days = {v for r in e.result.rows for v in r.values() if hasattr(v, "year") and hasattr(v, "day")}
        if len(days) > 1:
            return []
    return [
        f"The question asks for a period ('{match.group(0).strip()}') but no query filters a date range: "
        "TOP (n) limits rows, not days. Filter [t] > DATEADD(day, -N, (SELECT MAX([t]) ...)) (weeks/months: "
        "DATEADD(week|month, ...)), aggregate over the period and state the exact date range."
    ]


def rule_issues(state: AnalystState) -> list[str]:
    """Deterministic self-check: data behind the answer, grounded numbers, NULL-first rankings."""
    kind = state.final.get("kind")
    args = state.final.get("args") or {}
    if kind == "text":
        return ["Finish by calling final_answer (structured) or no_data, not with plain text."]
    if kind == "no_data":
        searched = any(
            c.get("name") in ("search_kpis", "describe_table", "list_tables")
            for m in state.messages
            if isinstance(m, AIMessage)
            for c in (m.tool_calls or [])
        )
        return [] if searched else [
            "You concluded no_data without searching. Call search_kpis with the KPI words and synonyms first."
        ]
    if kind != "final_answer":
        return []
    usable = _usable(state.evidence)
    if not usable:
        return ["No successful run_sql returned rows, so the answer is not backed by data. Run the query (fix "
                "errors / place spelling / date) or call no_data."]
    issues = []
    missing = _ungrounded(args, usable, state.question)
    if missing:
        issues.append(
            f"These numbers are not in any query result: {', '.join(missing[:12])}. Quote result values only; "
            "compute differences, ratios or totals in SQL."
        )
    issues += null_ranking_problems([({"id": e.id}, e.result) for e in usable[-3:]])
    issues += period_problems(state.question, usable)
    return issues


def _review_payload(state: AnalystState) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "question": state.question,
        "language": state.language,
        "finish": state.final.get("kind"),
        "answer": state.final.get("args") or {},
        "queries": [
            {
                "id": e.id,
                "purpose": e.purpose,
                "sql": e.result.sql[:1500],
                "error": e.result.error[:300],
                "row_count": e.result.row_count,
                "first_rows": [{c: _plain(r.get(c)) for c in e.result.columns} for r in e.result.rows[:5]],
            }
            for e in state.evidence[-4:]
        ],
    }
    if state.final.get("kind") == "no_data":
        payload["searches"] = [
            str(m.content)[:2500] for m in state.messages if isinstance(m, ToolMessage) and m.name == "search_kpis"
        ][-2:]
    return payload


# -- capped LLM turn --------------------------------------------------------------------


def _complete_calls(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    calls = []
    for c in chunks:
        try:
            args = json.loads(c.get("args") or "{}")
        except json.JSONDecodeError:
            continue
        calls.append({"name": c.get("name") or "", "args": args if isinstance(args, dict) else {},
                      "id": c.get("id") or f"call_{len(calls)}", "type": "tool_call"})
    return calls


def invoke_capped(runnable: Any, messages: list[Any], config: RunnableConfig | None = None) -> AIMessage:
    """Stream one LLM turn and stop as soon as the model repeats a tool call or passes
    MAX_CALLS_PER_TURN calls. Some models otherwise emit the same call 100+ times and burn the whole
    max_tokens budget (7-40 s per turn)."""
    acc = None
    cut = False
    try:
        for chunk in runnable.stream(messages, config=config):
            acc = chunk if acc is None else acc + chunk
            chunks = sorted(acc.tool_call_chunks or [], key=lambda c: c.get("index") or 0)
            if len(chunks) < 2:
                continue
            done = _complete_calls(chunks[:-1])  # every call before the newest one is complete
            signatures = [_signature(c) for c in done]
            if len(done) >= MAX_CALLS_PER_TURN or len(set(signatures)) < len(signatures):
                cut = True
                break
    except Exception as exc:  # providers without streaming tool calls
        logger.warning("Streaming turn failed ({}); retrying without streaming", exc)
        return runnable.invoke(messages, config=config)
    if acc is None:
        return AIMessage(content="")
    if not cut:
        return AIMessage(content=acc.content, tool_calls=acc.tool_calls, invalid_tool_calls=acc.invalid_tool_calls,
                         usage_metadata=acc.usage_metadata, response_metadata=acc.response_metadata, id=acc.id)
    chunks = sorted(acc.tool_call_chunks, key=lambda c: c.get("index") or 0)[:-1]
    unique: dict[str, dict[str, Any]] = {}
    for call in _complete_calls(chunks):
        unique.setdefault(_signature(call), call)
    logger.info("Turn cut after {} complete tool calls (repetition guard)", len(chunks))
    return AIMessage(content=acc.content, tool_calls=list(unique.values())[:MAX_CALLS_PER_TURN], id=acc.id)


# -- node factory -----------------------------------------------------------------------


def create_react_nodes(
    toolkit: TelecomToolkit,
    llm: Any,
    critic_llm: Any | None = None,
    output_dir: str = "output",
    max_steps: int = 8,
    critic_mode: str = "llm",
    max_critiques: int = 1,
    quick_llm: Any | None = None,
    library: VerifiedLibrary | None = None,
) -> dict[str, Any]:
    """Return the agent, tools, critic and finalize node functions (``quick_llm``: Quick mode's model,
    ``library``: 👍-approved examples shown for similar questions)."""
    tools = build_tools()
    agent_llm = llm.bind_tools(tools)
    finish_llm = llm.bind_tools([t for t in tools if t.name in TERMINAL], tool_choice="required")
    quick_agent = quick_llm.bind_tools(tools) if quick_llm is not None else agent_llm
    quick_finish = (quick_llm.bind_tools([t for t in tools if t.name in TERMINAL], tool_choice="required")
                    if quick_llm is not None else finish_llm)
    rules = "\n".join(f"- {r}" for r in toolkit.catalog.header.get("default_sql_rules", []))
    system = SystemMessage(
        content=REACT_SYSTEM.format(rules=rules, naming="\n".join(toolkit.catalog.naming_lines()))
        + (DEMO_NOTE if toolkit.catalog.header.get("data_mode") == "demo" else "")
    )
    # per-mode limits: (agent turns, critic mode, revision rounds)
    limits = {
        "quick": (min(3, max_steps), "rules" if critic_mode != "off" else "off", 0),
        "standard": (max_steps, critic_mode, max_critiques),
        "deep": (max_steps + 4, "llm" if critic_mode != "off" else "off", max(max_critiques, 2)),
    }

    def _limits(state: AnalystState) -> tuple[int, str, int]:
        return limits.get(state.mode, limits["standard"])

    def _examples(state: AnalystState) -> list[dict[str, Any]]:
        try:
            return library.similar(state.question) if library is not None else []
        except Exception as exc:  # examples are guidance only
            logger.warning("Verified example lookup failed: {}", exc)
            return []

    def _task(state: AnalystState, examples: list[dict[str, Any]]) -> list[Any]:
        """The question plus a catalog search already run on it (saves the model's first turn)."""
        previous = state.previous_intent.analyst_context if state.previous_intent else ""
        verified = examples_block(examples)
        task = HumanMessage(
            content=f"{instruction(state.language)}\n{MODE_PROMPTS.get(state.mode, MODE_PROMPTS['standard'])}\n\n"
            + (f"PREVIOUS TURN (the question may be a follow-up):\n{previous}\n\n" if previous else "")
            + (f"{verified}\n\n" if verified else "")
            + f"QUESTION: {state.question}"
        )
        args = {"query": state.question, "places": state.question}
        try:
            found = toolkit.search_kpis(**args)
        except Exception as exc:  # the model can still search itself
            logger.warning("Prefetch search failed: {}", exc)
            return [task]
        call = {"name": "search_kpis", "args": args, "id": PREFETCH_ID, "type": "tool_call"}
        return [task, AIMessage(content="", tool_calls=[call]),
                ToolMessage(content=found[:12000], tool_call_id=PREFETCH_ID, name="search_kpis")]

    def agent(state: AnalystState, config: RunnableConfig | None = None) -> dict[str, Any]:
        history = list(state.messages)
        new: list[Any] = []
        checks: list[str] = []
        if not history:
            examples = _examples(state)
            new += _task(state, examples)
            if examples:
                checks.append(f"verified examples used: {', '.join(e.get('id', '?') for e in examples)}")
        budget = _limits(state)[0] + 2 * state.critique_rounds
        last_turn = state.agent_steps + 1 >= budget
        if last_turn:
            new.append(HumanMessage(
                content="Step budget reached: finish now with final_answer (or no_data) using the results you have."
            ))
        started = time.perf_counter()
        quick = state.mode == "quick"
        model = (quick_finish if quick else finish_llm) if last_turn else (quick_agent if quick else agent_llm)
        response = invoke_capped(model, [system, *history, *new], config)
        new.append(response)
        update: dict[str, Any] = {"messages": new, "agent_steps": state.agent_steps + 1}
        if checks:
            update["checks"] = [*state.checks, *checks]
        if not response.tool_calls:
            update["final"] = {"kind": "text", "args": {"headline": str(response.content or "")}}
        usage = getattr(response, "usage_metadata", None) or {}
        logger.info("ReAct step {} ({:.1f}s LLM, in={} out={}): {}", state.agent_steps + 1,
                    time.perf_counter() - started, usage.get("input_tokens"), usage.get("output_tokens"),
                    [c["name"] for c in response.tool_calls] or "text answer")
        return update

    def tool_node(state: AnalystState) -> dict[str, Any]:
        calls = list(getattr(state.messages[-1], "tool_calls", None) or [])
        count = len(state.evidence)
        final: dict[str, Any] = {}
        work: list[tuple[dict[str, Any], str]] = []
        replies: dict[str, ToolMessage] = {}
        earlier = {
            _signature(c) for m in state.messages[:-1] if isinstance(m, AIMessage) for c in (m.tool_calls or [])
        }
        seen: set[str] = set()
        for call in calls:
            signature = _signature(call)
            if signature in seen or len(work) >= MAX_CALLS_PER_TURN or (
                signature in earlier and call["name"] not in TERMINAL
            ):
                # degenerate turns repeat the same calls; every call id still needs a reply
                replies[call["id"]] = ToolMessage(
                    content=(
                        "Skipped: you already made this exact call; its result is above. Use it: run_sql next, "
                        "or finish with final_answer / no_data."
                        if signature in earlier else
                        f"Skipped: duplicate call or more than {MAX_CALLS_PER_TURN} calls in one turn."
                    ),
                    tool_call_id=call["id"], name=call["name"],
                )
                continue
            seen.add(signature)
            if call["name"] in TERMINAL:
                final = {"kind": call["name"], "args": call.get("args") or {}}
                replies[call["id"]] = ToolMessage(content="Recorded.", tool_call_id=call["id"], name=call["name"])
                continue
            qid = ""
            if call["name"] == "run_sql":
                count += 1
                qid = f"q{count}"
            work.append((call, qid))

        def run(item: tuple[dict[str, Any], str]):
            call, qid = item
            started = time.perf_counter()
            try:
                text, result = dispatch(toolkit, call["name"], call.get("args") or {})
            except Exception as exc:  # a tool error goes back to the model
                text, result = f"ERROR: {type(exc).__name__}: {exc}", None
            logger.info("  tool {} {} ({:.1f}s, {} chars)", call["name"], qid, time.perf_counter() - started,
                        len(text))
            return call, qid, text, result

        evidence: list[Evidence] = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            for call, qid, text, result in pool.map(run, work):
                if call["name"] == "run_sql":
                    result = result or QueryResult(sql=str((call.get("args") or {}).get("sql", "")), error=text)
                    evidence.append(Evidence(id=qid, purpose=str((call.get("args") or {}).get("purpose", "")),
                                             result=result))
                    text = f"query_id={qid}\n{text}"
                replies[call["id"]] = ToolMessage(content=text[:12000], tool_call_id=call["id"], name=call["name"])
        update: dict[str, Any] = {"messages": [replies[c["id"]] for c in calls], "evidence": evidence}
        if final:
            update["final"] = final
        return update

    def critic(state: AnalystState, config: RunnableConfig | None = None) -> dict[str, Any]:
        kind = state.final.get("kind")
        _, critic_mode, max_critiques = _limits(state)
        if critic_mode == "off" or kind == "ask_clarification":
            return {}
        issues = rule_issues(state)
        source = "rules"
        drop_chart = False
        # the LLM review runs once: after a revision round only the code rules re-check the answer
        review_allowed = state.critique_rounds < max_critiques
        if (not issues and review_allowed and critic_mode == "llm" and critic_llm is not None
                and kind in ("final_answer", "no_data")):
            started = time.perf_counter()
            try:
                reply = critic_llm.invoke(
                    [SystemMessage(content=CRITIC_SYSTEM),
                     HumanMessage(content=json.dumps(_review_payload(state), ensure_ascii=False, default=str))],
                    config=config,
                )
                review = _json_block(str(reply.content or ""))
                logger.info("Critic review ({:.1f}s): {}", time.perf_counter() - started, review.get("verdict"))
                if str(review.get("verdict", "pass")).lower() == "revise":
                    issues = [str(i) for i in review.get("issues") or []][:5]
                    source = "llm review"
                drop_chart = str(review.get("chart", "keep")).lower() == "drop"
            except Exception as exc:  # the review is best effort
                logger.warning("Critic review failed: {}", exc)
        checks = list(state.checks)
        final_update: dict[str, Any] = {}
        args = state.final.get("args") or {}
        rule_drop = chart_not_wanted(state.question)
        drop_chart = drop_chart or rule_drop
        if drop_chart and args.get("chart_query"):
            # an uninformative chart is removed without another agent round
            final_update = {"final": {**state.final, "args": {**args, "chart_query": ""}}}
            checks.append("chart dropped: best/worst question without a chart request" if rule_drop
                          else "chart dropped by review: it would not add information")
        if not issues:
            mode = "rules + LLM review" if critic_mode == "llm" and review_allowed else "rules"
            checks.append(f"self-critique: passed ({mode})")
            return {"checks": checks, **final_update}
        if state.critique_rounds >= max_critiques:
            checks.append(f"self-critique: unresolved ({source}): {'; '.join(issues)[:400]}")
            return {"checks": checks, **final_update}
        checks.append(f"self-critique round {state.critique_rounds + 1} ({source}): {'; '.join(issues)[:400]}")
        feedback = HumanMessage(
            content="SELF-CHECK found problems:\n" + "\n".join(f"- {i}" for i in issues)
            + ("\n- Leave chart_query empty: the chart adds no information." if drop_chart else "")
            + "\nFix them (run corrected SQL if needed), then call final_answer or no_data again."
        )
        return {"messages": [feedback], "final": {}, "critique_rounds": state.critique_rounds + 1, "checks": checks}

    def finalize(state: AnalystState) -> dict[str, Any]:
        lang = "fa" if state.language == "fa" else "en"
        kind = state.final.get("kind")
        args = state.final.get("args") or {}
        checks = [*state.checks, f"mode: ReAct analyst, {state.mode} answer ({state.agent_steps} steps, "
                                 f"{len(state.evidence)} queries)"]
        if kind == "ask_clarification" and args.get("question") and args.get("options"):
            clarification = Clarification(
                question=str(args["question"]),
                options=[ClarificationOption(label=str(o), value=str(o)) for o in args["options"][:6]],
            )
            intent = state.intent.model_copy(update={"method": "clarification",
                                                     "analyst_context": f"Q: {state.question}"})
            return {"report": clarification.question, "clarification": clarification, "intent": intent,
                    "checks": checks}
        usable = _usable(state.evidence)
        if kind == "no_data" or (kind != "final_answer" and not usable):
            return _no_data(state, args if kind == "no_data" else {}, checks, lang)
        if kind != "final_answer":
            # plain-text finish: keep the text, the evidence tables still back it
            args = {"headline": args.get("headline", ""), "findings": []}

        by_id = {e.id: e.result for e in usable}
        primary_id = args.get("primary_query") if args.get("primary_query") in by_id else None
        chosen = [e for e in usable if e.id == primary_id] + [e for e in reversed(usable) if e.id != primary_id]
        chosen = chosen[:3]
        ok = [({"id": e.id, "purpose": e.purpose}, e.result) for e in chosen]
        columns = [c for e in chosen for c in e.result.columns]
        h = _HEADINGS[lang]
        narrative = _narrative(args, h)
        narrative = humanize_text(narrative, columns, lang)
        facts = _facts(chosen)
        missing = _ungrounded(args, usable, state.question)
        plan = {
            "understanding": humanize_text(str(args.get("understanding", "")), columns, lang),
            "assumptions": [humanize_text(str(a), columns, lang) for a in args.get("assumptions") or []],
        }
        primary = by_id.get(primary_id) if primary_id else (chosen[0].result if chosen else QueryResult())
        chart_spec = {"query": args.get("chart_query"), "type": args.get("chart_type"),
                      "x": args.get("chart_x"), "y": args.get("chart_y"), "hue": args.get("chart_hue"),
                      "title": args.get("chart_title")}
        charts = render_chart(chart_spec, by_id, lang, output_dir) if args.get("chart_query") else []
        all_sql = "\n\n".join(f"-- {q['id']}: {q['purpose']}\n{r.sql}" for q, r in ok)
        used = ", ".join(sorted(set(_USED_TABLE.findall(all_sql))))
        intent = state.intent.model_copy(update={
            "method": "analyst",
            "sql": all_sql,
            "chart": bool(charts),
            "analyst_context": (
                f"Q: {state.question}\nInterpretation: {plan['understanding']}\nTables: {used}"
            )[:1200],
        })
        checks += [f"{q['id']}: {r.row_count} rows" for q, r in ok]
        checks.append("numbers grounded in query results" if not missing else f"unverified numbers: {missing}")
        insight = _analyst_insight(narrative, plan, ok, facts, missing, lang)
        return {
            "report": _report(h, narrative, plan, ok, missing),
            "insight": insight,
            "charts": charts,
            "query_result": primary,
            "intent": intent,
            "checks": checks,
            "follow_ups": [],
        }

    return {"agent": agent, "tools": tool_node, "critic": critic, "finalize": finalize}


def _narrative(args: dict[str, Any], h: dict[str, str]) -> str:
    """Markdown in the layout ``split_narrative`` expects: answer, findings, interpretation, next."""
    parts = [f"**{str(args.get('headline', '')).strip()}**"]
    findings = [str(f).strip() for f in args.get("findings") or [] if str(f).strip()]
    nxt = [str(q).strip() for q in args.get("next_steps") or [] if str(q).strip()]
    interpretation = str(args.get("interpretation", "")).strip()
    if findings or interpretation or nxt:
        parts.append(f"### {h['findings']}\n" + "\n".join(f"- {f}" for f in findings))
        parts.append(f"### {h['interpretation']}\n{interpretation}")
        parts.append(f"### {h['next']}\n" + "\n".join(f"- {q}" for q in nxt))
    return "\n\n".join(parts)


def _no_data(state: AnalystState, args: dict[str, Any], checks: list[str], lang: str) -> dict[str, Any]:
    reason = str(args.get("reason", "")).strip()
    closest = [str(c).strip() for c in args.get("closest_available") or [] if str(c).strip()]
    headline = _NO_DATA[lang] if args or not state.evidence else _FAILED[lang]
    lines = [f"**{headline}**"]
    if reason:
        lines.append(reason)
    if closest:
        lines.append(f"### {_CLOSEST[lang]}\n" + "\n".join(f"- {c}" for c in closest))
    errors = [e.result.error for e in state.evidence if e.result.error]
    return {
        "report": "\n\n".join(lines),
        "insight": {
            "mode": "analyst", "llm_used": True, "verified": True, "unverified": [],
            "headline": headline, "findings": [reason] if reason else [], "interpretation": "",
            "next_steps": closest[:3], "tiles": [], "understanding": "", "assumptions": [],
            "tables": [], "sql": [],
        },
        "query_result": QueryResult(error=(errors[-1] if errors else "no data")[:600]),
        "intent": state.intent.model_copy(update={"method": "no_data",
                                                  "analyst_context": f"Q: {state.question}\nNo data: {reason}"[:600]}),
        "checks": checks + ["finish: no data for this question"],
        "charts": [],
        "follow_ups": [],
    }


# -- routing ----------------------------------------------------------------------------


def route_after_agent(state: AnalystState) -> str:
    last = state.messages[-1] if state.messages else None
    return "tools" if getattr(last, "tool_calls", None) else "critic"


def route_after_tools(state: AnalystState) -> str:
    return "critic" if state.final else "agent"


def route_after_critic(state: AnalystState) -> str:
    return "finalize" if state.final else "agent"


def route_after_finalize(state: AnalystState) -> str:
    """Only answers backed by rows get an Excel export."""
    qr = state.query_result
    return "excel_exporter" if qr.sql and not qr.error and qr.rows else "end"
