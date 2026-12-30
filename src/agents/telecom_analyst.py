"""Telecom analyst node: plans SQL over the telecom catalog, then explains the results.

    question -> catalog context -> plan (LLM, JSON) -> validated read-only SQL
             -> rows -> computed facts -> expert narrative (LLM) -> number grounding check

Numbers in the narrative must come from the query results; any that do not are sent back
to the LLM once and, if still unmatched, reported in the checks and under the answer.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from loguru import logger

from src.db.connection import DatabasePool
from src.engine.text import normalize
from src.graph.state import (
    AnalystState,
    ChartArtifact,
    Clarification,
    ClarificationOption,
    QueryResult,
)
from src.semantic.kpi_names import column_labels, humanize_text, kpi_label
from src.semantic.telecom import TelecomCatalog, check_tables
from src.tools.db_query import validate_readonly_sql
from src.utils.language import instruction

PLANNER_SYSTEM = """You are a senior radio-network performance engineer (2G/3G/4G/5G; Ericsson, Huawei, Nokia)
and a Microsoft SQL Server expert. You plan the SQL that answers a manager's or engineer's question
from the telecom KPI database described in CONTEXT.

Rules:
- Use ONLY tables and columns listed in CONTEXT. Write telecom.[table] and [column] with brackets.
- Read-only T-SQL: SELECT or WITH ... SELECT, one statement per query, no comments, no SELECT INTO.
- Pick the table whose grain matches the question (cell/sector/city/province, daily vs busy hour).
  Daily is the default; use busy-hour tables only when the user asks for busy hour/peak.
- No vendor named -> include every vendor table of the same technology, grain and time grain with
  UNION ALL and a literal vendor column, then aggregate. A vendor named -> only that vendor's table.
- Provinces are multi-vendor (Tehran has Ericsson, Huawei and Nokia). NETWORK FOOTPRINT lists which
  vendors serve each mentioned province; query every listed vendor and none of the others. Each cell,
  sector and site belongs to exactly one vendor (verified), so per-vendor counts and additive totals
  add up; report the per-vendor split and the total. Never compare one vendor's count to another
  vendor's table filtered by a different column.
- Count entities with COUNT(DISTINCT entity key) on one day; never count province-code columns.
- Additive metrics (GB, Erlang, counts): SUM. Rates, throughput, CQI, utilization: never SUM; use
  SUM(metric*weight)/NULLIF(SUM(weight),0) with the metric's weight column when listed, else AVG and
  say "simple mean" in the assumptions.
- Ranking or filtering a KPI that has a valid range: keep rows inside the range and also count the
  excluded rows. For rate KPIs exclude idle entities (weight/traffic > 0) so empty cells do not top the list.
- "worst"/"poor"/"problem" follow better_when (higher-is-better -> ascending). Never invent a pass/fail
  threshold; rank relatively (bottom N, below network average).
- Diagnostic questions (why, cause, problem): return the primary KPI together with companion KPIs
  (traffic, PRB utilization, users, CQI, availability, quality) for the same entities so causes can be judged.
- Places: filter with the spelling CONTEXT lists for that table. Province names differ per table.
- Dates: data coverage is listed per table. Without a date in the question use the latest date:
  [date] = (SELECT MAX([date]) FROM telecom.[same_table]).
- Rankings of cells, sectors or sites must return the entity name column (sector/cell/site) FIRST,
  then vendor and city, so people can find the object in their own tools. A chart for a ranking
  uses the entity name as x, never the vendor.
- Ascending rankings (worst/lowest/least) must exclude NULLs of the ranked KPI
  (WHERE kpi IS NOT NULL, or HAVING <aggregate> IS NOT NULL): SQL Server sorts NULL first, so
  otherwise the "worst" rows are cells with no measurement.
- Row-level results use TOP (n) with n <= 30. Use at most {max_queries} queries; prefer ONE query that
  returns the primary KPI with its companions, plus at most one summary query (for example network or
  vendor averages for comparison).
- Be brief: understanding <= 30 words, at most 4 short assumptions, compact SQL (alias each vendor's
  columns to common names inside a UNION ALL CTE, then aggregate once).
- Ask for clarification only when the answer would change materially and no sensible default exists
  (for example "drop" with no hint of voice vs data when both matter). Otherwise choose and state the assumption.

Return ONLY a JSON object:
{{
  "understanding": "one sentence: what will be measured, where, when, at what grain",
  "assumptions": ["..."],
  "clarification": null or {{"question": "...", "options": ["...", "..."]}},
  "queries": [
    {{"id": "q1", "purpose": "...", "sql": "SELECT ...",
      "columns": {{"output_column": {{"unit": "%", "better_when": "higher|lower|context_dependent"}}}}}}
  ],
  "primary": "q1",
  "chart": null or {{"query": "q1", "type": "bar|line", "x": "column", "y": "column", "title": "..."}}
}}"""

NARRATOR_SYSTEM = """You are a senior telecom performance analyst writing for executives and RAN engineers.
Write the answer to the user's question from FACTS only.

Rules:
- Every number you write must appear in FACTS (you may round it to fewer decimals). Do not calculate
  new numbers such as differences, ratios or growth unless FACTS already contains them.
- Do not invent thresholds or targets. Describe performance relatively (worst N, above/below the
  average in FACTS).
- Use telecom expertise to interpret: which KPIs move together, which causes the evidence supports
  (congestion, interference, coverage, availability, capacity), and what to check next. Label causes
  as hypotheses unless the data proves them.
- Mention data caveats that matter (data date, vendors or provinces not covered, excluded glitch rows).
- Do not include SQL or full tables; they are attached automatically.
- Name every KPI or column by its entry in KPI_NAMES (already in the answer language), never by the
  column name: no snake_case, no backticks. In Persian write سلول / سکتور / سایت, not cell / sector / site.
  Cell, sector and site IDs (for example GN2U1698A1) are written as they are, without backticks.

Format (markdown):
**{answer}** one or two sentences that directly answer the question.
### {findings}
3-6 bullets with the key numbers.
### {interpretation}
short expert explanation and hypotheses.
### {next}
2-3 follow-up questions the user can click to ask next. Each one is a complete question in the
user's language, about the same place(s), technology and KPI family as the current question (or the
direct driver of the finding, e.g. PRB/users behind low throughput), and answerable from the same
data. No generic advice, no other provinces or KPIs the user did not mention, no thresholds."""

_HEADINGS = {
    "en": {
        "answer": "Answer:",
        "findings": "Key findings",
        "interpretation": "Expert interpretation",
        "next": "Recommended next checks",
        "evidence": "Evidence",
        "method": "Method and sources",
        "assumptions": "Assumptions",
        "rows": "rows",
        "unverified": "Unverified numbers",
    },
    "fa": {
        "answer": "پاسخ:",
        "findings": "یافته‌های کلیدی",
        "interpretation": "تفسیر کارشناسی",
        "next": "بررسی‌های پیشنهادی بعدی",
        "evidence": "شواهد",
        "method": "روش و منابع",
        "assumptions": "فرض‌ها",
        "rows": "ردیف",
        "unverified": "اعداد تأییدنشده",
    },
}
_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?![A-Za-z])")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?\b")
_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٬", "01234567890123456789.,")
_USED_TABLE = re.compile(r"telecom\.\[?(\w+)", re.IGNORECASE)


MIN_CHART_POINTS = 3  # one or two values read better as text than as a chart

_ENTITY_COLUMNS = ("sector", "site", "cell", "cell_name", "elementid1", "enodeb", "seg", "bsc", "rnc")


def _entity_column(columns: list[str]) -> str | None:
    """The network-object name column of a result (sector, site, cell...), if present."""
    lowered = {c.lower(): c for c in columns}
    for name in _ENTITY_COLUMNS:
        if name in lowered:
            return lowered[name]
    return next((c for c in columns if any(k in c.lower() for k in ("sector", "site", "cell"))), None)


def _json_block(text: str) -> dict[str, Any]:
    """Parse the first JSON object in an LLM reply (tolerates code fences and prose)."""
    body = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.MULTILINE).strip()
    start = body.find("{")
    end = body.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("No JSON object in planner reply")
    return json.loads(body[start : end + 1])


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:19].replace("T", " ").removesuffix(" 00:00:00")
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 3) if abs(value) < 1000 else round(value, 1)
    return value


def summarize_rows(
    columns: list[str], rows: list[dict[str, Any]], sample: int = 25
) -> dict[str, Any]:
    """Facts the narrator may quote: sample rows plus min/max/mean per numeric column."""
    clean = [{c: _plain(r.get(c)) for c in columns} for r in rows]
    label_col = next((c for c in columns if any(isinstance(r[c], str) for r in clean)), None)
    stats = {}
    for col in columns:
        values = [
            (r[col], r)
            for r in clean
            if isinstance(r[col], (int, float)) and not isinstance(r[col], bool)
        ]
        if not values:
            continue
        nums = [v for v, _ in values]
        lo = min(values, key=lambda pair: pair[0])
        hi = max(values, key=lambda pair: pair[0])
        stats[col] = {
            "count": len(nums),
            "min": _round(lo[0]),
            "max": _round(hi[0]),
            "mean": _round(sum(nums) / len(nums)),
        }
        if label_col:
            stats[col]["min_at"] = lo[1][label_col]
            stats[col]["max_at"] = hi[1][label_col]
    counts = {}
    for col in columns:
        labels = [r[col] for r in clean if isinstance(r[col], str)]
        distinct = set(labels)
        if labels and 1 < len(distinct) <= 12 and len(distinct) < len(labels):
            counts[col] = {v: labels.count(v) for v in sorted(distinct)}
    return {
        "row_count": len(clean),
        "columns": columns,
        "rows": [{c: _round(v) for c, v in r.items()} for r in clean[:sample]],
        "stats": stats,
        "value_counts": counts,
    }


def _fact_numbers(facts: list[dict[str, Any]], results: list[QueryResult]) -> list[float]:
    numbers: list[float] = []
    for result in results:
        for row in result.rows:
            for value in row.values():
                value = _plain(value)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    numbers.append(float(value))
        numbers.append(float(result.row_count))
    for fact in facts:
        for stat in fact.get("stats", {}).values():
            numbers += [
                float(stat[k]) for k in ("min", "max", "mean", "count") if stat.get(k) is not None
            ]
        for counts in fact.get("value_counts", {}).values():
            numbers += [float(n) for n in counts.values()]
    return numbers


def ungrounded_numbers(text: str, allowed: list[float], question: str = "") -> list[str]:
    """Numbers in ``text`` that match no query value (at the precision they are written)."""
    body = _DATE.sub(" ", (text or "").translate(_FA_DIGITS))
    asked = {
        m.replace(",", "") for m in _NUMBER.findall(_DATE.sub(" ", question.translate(_FA_DIGITS)))
    }
    missing = []
    for raw in _NUMBER.findall(body):
        token = raw.replace(",", "")
        try:
            value = float(token)
        except ValueError:
            continue
        if token in asked or (value.is_integer() and 0 <= value <= 10):
            continue
        decimals = len(token.split(".")[1]) if "." in token else 0
        tolerance = 0.5 * 10 ** (-decimals)
        if any(abs(v - value) <= max(tolerance, abs(v) * 0.005) for v in allowed):
            continue
        if any(
            abs(v * 100 - value) <= max(tolerance, abs(v) * 0.5) for v in allowed if 0 < abs(v) <= 1
        ):
            continue  # a 0..1 share written as a percentage
        missing.append(raw)
    return list(dict.fromkeys(missing))


def _markdown_table(result: QueryResult, limit: int = 15) -> str:
    if not result.rows:
        return "_no rows_"
    cols = result.columns
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in result.rows[:limit]:
        cells = []
        for c in cols:
            v = _plain(row.get(c))
            if isinstance(v, float):
                v = f"{v:,.2f}" if abs(v) >= 1 else f"{v:.4g}"
            cells.append("" if v is None else str(v).replace("|", "/"))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_chart(
    spec: dict[str, Any], by_id: dict[str, QueryResult], language: str, output_dir: str
) -> list[ChartArtifact]:
    """Chart of one query result; [] when it does not fit.

    spec: {query, type: bar|line, x, y: "col" or "col1,col2", hue: optional long-format series column, title}.
    Several y columns (or a hue column) give grouped bars per category or one line per series over time;
    MTN Irancell series are yellow and MCI series blue. The artifact carries its own rows and colours.
    """
    from src.tools.chart_style import series_colors

    result = by_id.get(str(spec.get("query", "")))
    if not result or result.row_count < MIN_CHART_POINTS:
        return []
    x = spec.get("x")
    ys = [c.strip() for c in str(spec.get("y") or "").split(",") if c.strip() in (result.columns or [])]
    hue = spec.get("hue") if spec.get("hue") in (result.columns or []) else ""
    if not ys:
        return []
    entity = _entity_column(result.columns)
    if entity and not hue and (x not in result.columns or str(x).lower() in ("vendor", "technology", "province", "city")):
        x = entity  # people look objects up by name, not by vendor
    if x not in result.columns:
        return []
    try:
        import pandas as pd

        from src.tools.chart_builder import ChartBuilder

        df = pd.DataFrame([{c: _plain(r.get(c)) for c in result.columns} for r in result.rows])
        for y in ys:
            df[y] = pd.to_numeric(df[y], errors="coerce")
        if hue:  # long format (date/province, operator, value) -> one column per series
            df = df.pivot_table(index=x, columns=hue, values=ys[0], aggfunc="first", sort=False).reset_index()
            df.columns = [str(c) for c in df.columns]
            ys = [c for c in df.columns if c != x]
        df = df[[x, *ys]].dropna(subset=ys, how="all")
        kind = "line" if spec.get("type") == "line" or str(x).lower() in ("date", "datetime", "day", "month", "week") else "bar"
        df = df.head(400 if kind == "line" else 40)
        if len(df) < MIN_CHART_POINTS:
            return []
        labels = {y: kpi_label(y, language) for y in ys}
        colors = series_colors(ys)
        title = spec.get("title") or ", ".join(labels.values())
        name = f"analyst_{datetime.now():%Y%m%d_%H%M%S_%f}"
        unit_label = labels[ys[0]] if len(ys) == 1 else ""
        art = ChartBuilder(output_dir).series_chart(df, x, ys, kind, colors, labels, title, name, ylabel=unit_label)
        return [
            ChartArtifact(
                path=art.path,
                chart_type=art.chart_type,
                title=art.title,
                description=art.description,
                series=ys,
                columns=[x, *ys],
                rows=[{c: _round(_plain(v)) for c, v in row.items()} for row in df.to_dict("records")],
                colors=colors,
            )
        ]
    except Exception as exc:  # charts are optional
        logger.warning("Analyst chart failed: {}", exc)
        return []


def create_telecom_analyst_node(
    pool: DatabasePool,
    llm: Any,
    catalog: TelecomCatalog,
    output_dir: str = "output",
    max_queries: int = 4,
    max_rows: int = 500,
    query_timeout: int = 90,
):
    """Create the analyst node bound to the database, LLM and catalog."""
    allowed = catalog.physical_tables()
    history_cache: dict[str, str] = {}

    def _history_coverage() -> str:
        """Date range of the province history table, read once on first use."""
        if "coverage" not in history_cache:
            history_cache["coverage"] = ""
            try:
                rows, _ = pool.execute_query(
                    "SELECT MIN([Date]) AS f, MAX([Date]) AS t, COUNT(DISTINCT [Date]) AS d "
                    "FROM dbo.IRAN_PS_Province_Daily",
                    max_rows=1,
                )
                if rows and rows[0].get("t"):
                    history_cache["coverage"] = f"dates {rows[0]['f']}..{rows[0]['t']}, {rows[0]['d']} days"
            except Exception as exc:  # history is optional context
                logger.warning("Province history coverage unavailable: {}", exc)
        return history_cache["coverage"]

    def _invoke(messages: list, config: RunnableConfig | None) -> str:
        response = llm.invoke(messages, config=config)
        return (getattr(response, "content", "") or "").strip()

    def _plan(state: AnalystState, context: str, config, feedback: str = "") -> dict[str, Any]:
        previous = state.previous_intent.analyst_context if state.previous_intent else ""
        prompt = (
            f"CONTEXT:\n{context}\n\n"
            + (
                f"PREVIOUS TURN (the question may be a follow-up):\n{previous}\n\n"
                if previous
                else ""
            )
            + f"QUESTION ({'Persian' if state.language == 'fa' else 'English'}): {state.question}\n"
            + (
                f"\nYour previous plan failed: {feedback}\nReturn a corrected JSON plan.\n"
                if feedback
                else ""
            )
        )
        system = PLANNER_SYSTEM.format(max_queries=max_queries)
        return _json_block(
            _invoke([SystemMessage(content=system), HumanMessage(content=prompt)], config)
        )

    def _run(query: dict[str, Any]) -> QueryResult:
        sql = (query.get("sql") or "").strip().rstrip(";")
        error = validate_readonly_sql(sql) or check_tables(sql, allowed)
        if error:
            return QueryResult(sql=sql, error=error)
        try:
            rows, columns = pool.execute_query(sql, max_rows=max_rows, timeout=query_timeout)
            return QueryResult(sql=sql, columns=columns, rows=rows, row_count=len(rows))
        except Exception as exc:  # database errors go back to the planner
            return QueryResult(sql=sql, error=str(exc)[:600])

    def _execute(plan: dict[str, Any]) -> list[tuple[dict[str, Any], QueryResult]]:
        return [(q, _run(q)) for q in (plan.get("queries") or [])[:max_queries]]

    def _narrate(state, plan, facts, config, feedback: str = "") -> str:
        h = _HEADINGS["fa" if state.language == "fa" else "en"]
        system = NARRATOR_SYSTEM.format(**h)
        payload = {
            "question": state.question,
            "understanding": plan.get("understanding", ""),
            "assumptions": plan.get("assumptions", []),
            "network_footprint": catalog.footprint_lines(catalog.signals(state.question).provinces),
            "facts": facts,
            "KPI_NAMES": column_labels(
                {c for f in facts for c in (f.get("columns") or [])} | set(_fact_columns(facts)),
                state.language,
            ),
        }
        prompt = (
            f"{instruction(state.language)}\n\nFACTS:\n{json.dumps(payload, ensure_ascii=False, default=str)}\n"
            + (
                f"\nThese numbers are not in FACTS; remove or correct them: {feedback}\n"
                if feedback
                else ""
            )
        )
        return _invoke([SystemMessage(content=system), HumanMessage(content=prompt)], config)

    def _chart(plan, by_id: dict[str, QueryResult], language: str) -> list[ChartArtifact]:
        return render_chart(plan.get("chart") or {}, by_id, language, output_dir)

    def telecom_analyst_node(
        state: AnalystState, config: RunnableConfig | None = None
    ) -> dict[str, Any]:
        h = _HEADINGS["fa" if state.language == "fa" else "en"]
        unknown = catalog.unknown_controllers(state.question)
        if unknown:
            return _unknown_controller_answer(state, unknown)
        if catalog.is_coverage_question(state.question):
            return _coverage_answer(state)
        inventory = catalog.inventory_plan(state.question)
        if inventory:
            answered = _inventory_answer(state, inventory)
            if answered:
                return answered
        ranking = catalog.ranking_plan(state.question)
        if ranking:
            answered = _ranking_answer(state, ranking)
            if answered:
                return answered
        context, tables = catalog.render_context(state.question)
        signals = catalog.signals(state.question)
        history = catalog.history_lines(signals, state.question)
        if history:
            history = catalog.history_lines(signals, state.question, _history_coverage())
            context += "\n\n" + "\n".join(history)
        checks = ["mode: telecom analyst", f"catalog tables offered: {len(tables)}"]
        try:
            plan = _plan(state, context, config)
        except Exception as exc:
            logger.error("Planner failed: {}", exc)
            return _failure(state, f"planner: {exc}", checks)

        clar = plan.get("clarification")
        if clar and clar.get("question") and clar.get("options"):
            clarification = Clarification(
                question=clar["question"],
                options=[
                    ClarificationOption(label=str(o), value=str(o)) for o in clar["options"][:6]
                ],
            )
            intent = state.intent.model_copy(
                update={"method": "clarification", "analyst_context": f"Q: {state.question}"}
            )
            return {
                "report": clarification.question,
                "clarification": clarification,
                "intent": intent,
                "checks": checks + ["planner asked for clarification"],
            }

        executed = _execute(plan)
        failures = [f"{q.get('id')}: {r.error}" for q, r in executed if r.error]
        failures += null_ranking_problems(executed)
        if failures or not executed:
            checks.append(f"re-planned after: {'; '.join(failures) or 'no queries'}")
            try:
                plan = _plan(
                    state,
                    context,
                    config,
                    feedback="; ".join(failures) or "the plan had no queries",
                )
                executed = _execute(plan)
            except Exception as exc:
                logger.error("Re-plan failed: {}", exc)
        ok = [(q, r) for q, r in executed if not r.error]
        if not ok:
            errors = (
                "; ".join(f"{q.get('id')}: {r.error}" for q, r in executed) or "no executable query"
            )
            return _failure(state, errors, checks, sql="\n\n".join(r.sql for _, r in executed))

        by_id = {str(q.get("id")): r for q, r in ok}
        facts = []
        for q, r in ok:
            fact = summarize_rows(r.columns, r.rows)
            fact.update(
                {
                    "id": q.get("id"),
                    "purpose": q.get("purpose", ""),
                    "column_meta": q.get("columns", {}),
                }
            )
            facts.append(fact)
        allowed_numbers = _fact_numbers(facts, [r for _, r in ok])

        try:
            narrative = _narrate(state, plan, facts, config)
            missing = ungrounded_numbers(narrative, allowed_numbers, state.question)
            if missing:
                checks.append(f"narrative retry, ungrounded numbers: {missing[:8]}")
                narrative = _narrate(state, plan, facts, config, feedback=", ".join(missing[:15]))
                missing = ungrounded_numbers(narrative, allowed_numbers, state.question)
        except Exception as exc:
            logger.error("Narrator failed: {}", exc)
            narrative, missing = "", []
            checks.append(f"narrator failed: {exc}")

        result_columns = [c for _, r in ok for c in r.columns]
        narrative = humanize_text(narrative, result_columns, state.language)
        plan = {
            **plan,
            "understanding": humanize_text(str(plan.get("understanding", "")), result_columns, state.language),
            "assumptions": [
                humanize_text(str(a), result_columns, state.language) for a in plan.get("assumptions") or []
            ],
        }
        primary = by_id.get(str(plan.get("primary"))) or max(
            (r for _, r in ok), key=lambda r: r.row_count
        )
        report = _report(h, narrative, plan, ok, missing)
        checks += [f"{q.get('id')}: {r.row_count} rows" for q, r in ok]
        checks.append(
            "numbers grounded in query results" if not missing else f"unverified numbers: {missing}"
        )
        all_sql = "\n\n".join(f"-- {q.get('id')}: {q.get('purpose', '')}\n{r.sql}" for q, r in ok)
        used = ", ".join(sorted(set(_USED_TABLE.findall(all_sql))))
        intent = state.intent.model_copy(
            update={
                "method": "analyst",
                "sql": all_sql,
                "chart": bool(plan.get("chart")),
                "analyst_context": (
                    f"Q: {state.question}\nInterpretation: {plan.get('understanding', '')}\nTables: {used}"
                )[:1200],
            }
        )
        logger.info(
            "Analyst answered with {} queries ({} rows primary)", len(ok), primary.row_count
        )
        return {
            "report": report,
            "checks": checks,
            "intent": intent,
            "query_result": primary,
            "charts": _chart(plan, by_id, state.language),
            "insight": _analyst_insight(narrative, plan, ok, facts, missing, state.language),
        }

    def _inventory_answer(state: AnalystState, plan: dict[str, Any]) -> dict[str, Any] | None:
        """Answer 'how many cells/sectors' in code: one query, no LLM, about a second."""
        sql = plan["sql"]
        result = _run({"sql": sql})
        if result.error:
            logger.warning("Inventory query failed, falling back to planner: {}", result.error)
            return None
        kind = plan["entity"]
        rows = [r for r in result.rows if r.get(kind)]
        result = result.model_copy(update={"rows": rows, "row_count": len(rows)})
        persian = state.language == "fa"
        province = plan["province"]
        if province:
            place = province.get("name_fa") if persian else province["name"]
        else:
            place = "کل شبکه" if persian else "The network"
        day = next((_plain(r["date"]) for r in rows if r.get("date")), "")
        total = sum(int(r[kind]) for r in rows)
        by_tech: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_tech.setdefault(r["technology"], []).append(r)
        missing = [
            v for v in ("Ericsson", "Huawei", "Nokia")
            if province and all(r["vendor"] != v for r in rows)
        ]
        # one physical site carries several technologies, so site counts are not added across them
        additive = kind != "sites" or len(by_tech) == 1
        sep = "، " if persian else ", "

        def tech_line(tech: str, items: list[dict[str, Any]]) -> str:
            vendors: dict[str, int] = {}
            layers: dict[str, int] = {}
            for r in items:
                vendors[r["vendor"]] = vendors.get(r["vendor"], 0) + int(r[kind])
                if r.get("layer"):
                    layers[r["layer"]] = layers.get(r["layer"], 0) + int(r[kind])
            line = f"- {tech}: {sum(vendors.values()):,} ({sep.join(f'{v}: {n:,}' for v, n in vendors.items())})"
            if layers:
                line += "\n" + "\n".join(f"  - {name}: {n:,}" for name, n in sorted(layers.items()))
            return line

        if persian:
            word = {"cells": "سلول", "sectors": "سکتور", "sites": "سایت"}[kind]
            if additive:
                combined = " (جمع همه فناوری‌ها)" if len(by_tech) > 1 else ""
                lines = [f"**پاسخ:** تعداد {word}‌های {place} در تاریخ {day}: **{total:,}**{combined}"]
            else:
                lines = [
                    f"**پاسخ:** تعداد {word}‌های {place} در تاریخ {day} به تفکیک فناوری "
                    "(یک سایت چند فناوری دارد، پس این اعداد جمع زده نمی‌شوند):"
                ]
            lines += [tech_line(tech, items) for tech, items in sorted(by_tech.items())]
            if missing:
                lines.append(
                    f"\nاز تجهیزات {'، '.join(missing)} در این استان داده‌ای ثبت نشده است "
                    "(این vendorها در این استان سرویس نمی‌دهند)."
                )
        else:
            if additive:
                combined = " (all technologies combined)" if len(by_tech) > 1 else ""
                lines = [f"**Answer:** {place} has **{total:,}** {kind} on {day}{combined}."]
            else:
                lines = [
                    f"**Answer:** {kind.capitalize()} in {place} on {day} by technology "
                    "(one site carries several technologies, so these are not added):"
                ]
            lines += [tech_line(tech, items) for tech, items in sorted(by_tech.items())]
            if missing:
                lines.append(
                    f"\nNo {', '.join(missing)} equipment reports in this province "
                    "(those vendors do not serve it)."
                )
        if plan.get("vendor_question"):
            serving = sorted({r["vendor"] for r in rows})
            lines.insert(0, (
                f"**vendorهای فعال در {place}:** {'، '.join(serving)}" if persian
                else f"**Vendors serving {place}:** {', '.join(serving)}"
            ))
        insight = _inventory_insight(
            state.question, rows, kind, plan, province, place, total, additive, persian, sql, day
        )
        lines += ["", f"### {_HEADINGS['fa' if persian else 'en']['evidence']}",
                  _markdown_table(result), f"\n```sql\n{sql}\n```"]
        intent = state.intent.model_copy(update={
            "method": "analyst",
            "shape": "entity_count",
            "sql": sql,
            "analyst_context": f"Q: {state.question}\nInventory count of {kind}; total {total}",
        })
        return {
            "report": "\n".join(lines),
            "checks": [
                "mode: inventory (deterministic, no LLM)",
                f"{kind} total: {total}",
                f"rows: {result.row_count}",
            ],
            "intent": intent,
            "query_result": result,
            "charts": [],
            "insight": insight,
        }

    def _unknown_controller_answer(state: AnalystState, codes: list[str]) -> dict[str, Any]:
        """A named RNC/BSC that is not in the data: say so and offer the closest existing codes."""
        persian = state.language == "fa"
        lines = []
        for code in codes:
            kind = "RNC" if code.startswith("R") else "BSC"
            near = ", ".join(catalog.similar_controllers(code)) or "-"
            lines.append(
                f"{kind} {code} در دیتابیس وجود ندارد. نزدیک‌ترین کدهای موجود: {near}" if persian
                else f"{kind} {code} does not exist in the database. Closest existing codes: {near}"
            )
        headline = lines[0]
        insight = {
            "mode": "inventory", "llm_used": False, "verified": True, "unverified": [],
            "headline": headline, "findings": lines[1:], "interpretation": "", "next_steps": [],
            "tiles": [], "understanding": "", "assumptions": [], "tables": [], "sql": [],
        }
        return {
            "report": "\n\n".join(lines), "checks": ["mode: unknown controller"],
            "intent": state.intent.model_copy(update={"method": "analyst"}),
            "query_result": QueryResult(), "charts": [], "insight": insight,
        }

    def _coverage_answer(state: AnalystState) -> dict[str, Any]:
        """'Up to which date is data loaded?' over every table, from the catalog and the live dbo ranges."""
        persian = state.language == "fa"
        telecom = catalog.coverage_summary()
        dbo = [
            {"table": name, "date_from": r.date_from, "date_to": r.last_data or r.date_to,
             "loaded_to": r.date_to}
            for name, r in sorted((state.schema_info.ranges or {}).items()) if r.date_from or r.date_to
        ]
        latest = max([r["date_to"] for r in telecom] + [r["date_to"] for r in dbo if r["date_to"]], default="")
        days = sorted({d for r in telecom for d in r["loaded_days"]})
        at_latest = [r for r in telecom if r["date_to"] == latest]
        behind = [r for r in telecom if r["date_to"] != latest]
        if persian:
            headline = f"آخرین داده موجود در دیتابیس مربوط به تاریخ {latest} است."
            findings = [
                f"جداول KPI شبکه (schema telecom، {len(telecom)} جدول): روزهای بارگذاری‌شده {'، '.join(days)}"
                " — داده روزانه پیوسته نیست و فقط این روزها موجودند.",
                f"{len(at_latest)} جدول تا {latest} به‌روز هستند.",
            ]
            if behind:
                findings.append(
                    f"{len(behind)} جدول عقب‌ترند: " + "، ".join(f"{r['table']} (تا {r['date_to']})" for r in behind[:6])
                )
            for r in dbo:
                extra = f" (روز {r['loaded_to']} بدون مقدار است)" if r["loaded_to"] and r["loaded_to"] != r["date_to"] else ""
                findings.append(f"{r['table']}: از {r['date_from']} تا {r['date_to']}{extra}")
        else:
            headline = f"The latest data in the database is from {latest}."
            findings = [
                f"Network KPI tables (telecom schema, {len(telecom)} tables): loaded days {', '.join(days)}"
                " — daily data is not continuous; only these days exist.",
                f"{len(at_latest)} tables are current up to {latest}.",
            ]
            if behind:
                findings.append(
                    f"{len(behind)} tables lag behind: " + ", ".join(f"{r['table']} (to {r['date_to']})" for r in behind[:6])
                )
            for r in dbo:
                extra = f" ({r['loaded_to']} has no values)" if r["loaded_to"] and r["loaded_to"] != r["date_to"] else ""
                findings.append(f"{r['table']}: {r['date_from']} to {r['date_to']}{extra}")
        columns = ["table", "technology", "vendor", "grain", "date_from", "date_to", "days"]
        rows = [{c: r.get(c) for c in columns} for r in telecom] + [
            {"table": f"dbo.{r['table']}", "technology": "", "vendor": "", "grain": "",
             "date_from": r["date_from"], "date_to": r["date_to"], "days": None} for r in dbo
        ]
        labels = _TILE_LABELS["fa" if persian else "en"]
        tiles = [
            {"label": "آخرین تاریخ داده" if persian else "Latest data date", "value": latest},
            {"label": "روزهای بارگذاری‌شده (telecom)" if persian else "Loaded days (telecom)", "value": len(days)},
            {"label": "جداول" if persian else "Tables", "value": len(rows)},
        ]
        next_steps = (
            [f"پرترافیک‌ترین سایت‌های تهران در تاریخ {latest}",
             "ترافیک روزانه کل کشور در 30 روز اخیر با نمودار",
             f"تعداد سلول‌های هر استان در تاریخ {latest}"]
            if persian else
            [f"Busiest sites in Tehran on {latest}",
             "Daily traffic of Iran over the last 30 days with a chart",
             f"Number of cells per province on {latest}"]
        )
        insight = {
            "mode": "inventory", "llm_used": False, "verified": True, "unverified": [],
            "headline": headline, "findings": findings, "interpretation": "", "next_steps": next_steps,
            "tiles": tiles, "understanding": "", "assumptions": [],
            "tables": [{"title": "coverage", "columns": columns, "rows": rows, "row_count": len(rows)}],
            "sql": [],
        }
        report = "\n".join([f"**{headline}**", *[f"- {f}" for f in findings]])
        result = QueryResult(columns=columns, rows=rows, row_count=len(rows))
        intent = state.intent.model_copy(update={
            "method": "analyst", "shape": "coverage",
            "analyst_context": f"Q: {state.question}\nData coverage: latest {latest}; telecom days {', '.join(days)}",
        })
        return {
            "report": report, "checks": ["mode: data coverage (catalog + live dbo ranges, no LLM)"],
            "intent": intent, "query_result": result, "charts": [], "insight": insight,
        }

    def _ranking_answer(state: AnalystState, plan: dict[str, Any]) -> dict[str, Any] | None:
        """Busiest / least-loaded sites, sectors or cells by 4G data (GB) or 2G/3G voice (Erlang), in code."""
        result = _run({"sql": plan["sql"]})
        if result.error or not result.rows:
            logger.warning("Ranking query failed or empty, falling back to planner: {}", result.error)
            return None
        persian = state.language == "fa"
        entity, rows, day = plan["entity"], result.rows, plan["day"]
        value, place_value, unit = plan.get("value", "traffic_gb"), plan.get("place_value", "place_traffic_gb"), plan.get("unit", "GB")
        voice = plan.get("measure") == "voice"
        techs = "+".join(plan.get("technologies") or ["4G"])
        province = plan["province"]
        controllers = plan.get("controllers") or []
        if controllers:
            kind = "RNC" if controllers[0].startswith("R") else "BSC"
            place = f"{kind} {', '.join(controllers)}"
        else:
            place = (province.get("name_fa") if persian else province["name"]) if province else (
                "کل شبکه" if persian else "the network")
        top = plan["order"] == "DESC"
        first = rows[0]
        place_total = float(first.get(place_value) or 0)
        shown = sum(float(r[value] or 0) for r in rows)
        zero = int(first.get("zero_traffic_entities") or 0)
        word_fa = {"site": "سایت", "sector": "سکتور", "cell": "سلول"}[entity]
        if voice:
            measure_fa, measure_en = f"ترافیک صوتی {techs}", f"{techs} voice traffic"
            scope_fa = f"فقط ترافیک صوتی CS {techs} (Erlang، روزانه) در تاریخ {day}"
            scope_en = f"{techs} CS voice traffic only (Erlang, daily) on {day}"
        else:
            measure_fa, measure_en = "ترافیک 4G", "4G traffic"
            scope_fa = f"فقط ترافیک داده 4G (UL+DL، GB) در تاریخ {day}"
            scope_en = f"4G data traffic only (UL+DL, GB) on {day}"
        v1 = f"{first[value]:,} {unit}"
        if persian:
            headline = (f"پرترافیک‌ترین {word_fa} {place}: {first[entity]} با {v1}"
                        if top else f"کم‌ترافیک‌ترین {word_fa} فعال {place}: {first[entity]} با {v1}")
            findings = [
                f"{len(rows)} {word_fa} {'پرترافیک' if top else 'کم‌ترافیک'} مجموعاً {shown:,.1f} {unit} حمل کرده‌اند "
                f"({100 * shown / place_total:.1f}% از {place_total:,.1f} {unit} {measure_fa} {place})" if place_total else "",
                f"تعداد {word_fa}های {place} در این روز: {int(first['entities_in_place']):,}",
            ]
            if zero:
                findings.append(f"{zero:,} {word_fa} بدون ترافیک بوده‌اند (خاموش یا بیکار) و رتبه‌بندی نشده‌اند")
            notes_fa = list(plan.get("notes_fa") or []) + [
                re.sub(r"requested (\S+) is not loaded; latest available day (\S+) is used",
                       r"داده تاریخ \1 بارگذاری نشده است؛ آخرین روز موجود (\2) نمایش داده شده است", n)
                for n in plan["notes"] if "is a city;" not in n
            ]
            findings += [scope_fa] + notes_fa
        else:
            noun = entity
            headline = (f"Busiest {noun} in {place}: {first[entity]} with {v1}"
                        if top else f"Least-loaded active {noun} in {place}: {first[entity]} with {v1}")
            findings = [
                f"The {len(rows)} ranked {noun}s carried {shown:,.1f} {unit}, {100 * shown / place_total:.1f}% of "
                f"{place}'s {place_total:,.1f} {unit} of {measure_en}" if place_total else "",
                f"{int(first['entities_in_place']):,} {noun}s reported traffic in {place} that day",
            ]
            if zero:
                findings.append(f"{zero:,} {noun}s carried zero traffic (down or idle) and are not ranked")
            findings += [scope_en] + list(plan["notes"])
        findings = [f for f in findings if f]
        member_col = next((c for c in ("sectors", "cells") if c in result.columns), None)
        table_cols = ["rank", entity, "vendor"] + (["city"] if "city" in result.columns else []) + (
            [member_col] if member_col and entity == "site" else []) + [value, "share_of_place_pct"]
        table_rows = [{c: _plain(r.get(c)) for c in table_cols} for r in rows]
        labels = _TILE_LABELS["fa" if persian else "en"]
        tiles = [
            {"label": ("#1 " + word_fa) if persian else f"#1 {entity}", "value": str(first[entity]), "unit": v1},
            {"label": "ترافیک رتبه‌بندی‌شده" if persian else "Ranked traffic", "value": round(shown, 1), "unit": unit},
            {"label": f"{measure_fa} {place}" if persian else f"{place} {measure_en}", "value": round(place_total, 1), "unit": unit},
            {"label": labels["date"], "value": str(day)},
        ]
        name = first[entity]
        if voice:
            next_steps = (
                [f"نرخ قطع تماس سلول‌های {name} چقدر است؟",
                 f"کدام سلول‌های {techs} {place} بیشترین نرخ قطع تماس را دارند؟",
                 f"کم ترافیک ترین {word_fa}های {place} از نظر ترافیک ارلانگ" if top
                 else f"پرترافیک ترین {word_fa}های {place} از نظر ترافیک ارلانگ"]
                if persian else
                [f"What is the call drop rate of the cells of {entity} {name}?",
                 f"Which {techs} cells in {place} have the highest call drop rate?",
                 f"Least loaded {entity}s in {place} by Erlang traffic" if top
                 else f"Busiest {entity}s in {place} by Erlang traffic"]
            )
        else:
            next_steps = (
                [f"چرا {word_fa} {name} این‌قدر پرترافیک است؟ PRB، کاربران و سرعت دانلود آن را بررسی کن",
                 f"بدترین سکتورهای 4G {place} از نظر سرعت دانلود کدام‌اند و چرا؟",
                 f"کم ترافیک ترین {word_fa}های {place}" if top else f"پرترافیک ترین {word_fa}های {place}"]
                if persian else
                [f"Why is {entity} {name} so heavily loaded? Check its PRB utilization, users and download throughput",
                 f"Which 4G sectors in {place} have the worst download throughput, and why?",
                 f"Least loaded {entity}s in {place}" if top else f"Busiest {entity}s in {place}"]
            )
        insight = {
            "mode": "ranking", "llm_used": False, "verified": True, "unverified": [],
            "headline": headline, "findings": findings, "interpretation": "", "next_steps": next_steps,
            "tiles": tiles,
            "chart": {"type": "ranking", "entity": entity, "unit": unit,
                      "rows": [{"label": str(r[entity]), "vendor": r["vendor"], "value": float(r[value] or 0),
                                "detail": r.get("city") or ""} for r in rows]},
            "understanding": "", "assumptions": list(plan["notes"]),
            "tables": [{"title": entity, "columns": table_cols, "rows": table_rows, "row_count": len(rows)}],
            "sql": [{"title": entity, "sql": plan["sql"]}],
        }
        report = "\n".join([f"**{headline}**", *[f"- {f}" for f in findings], "", _markdown_table(result),
                             f"\n```sql\n{plan['sql']}\n```"])
        intent = state.intent.model_copy(update={
            "method": "analyst", "shape": "rank", "sql": plan["sql"],
            "analyst_context": f"Q: {state.question}\nRanking of {entity}s by {measure_en} ({unit}) in {place} on {day}; #1 {name}",
        })
        return {
            "report": report,
            "checks": ["mode: ranking (deterministic, no LLM)", f"rows: {len(rows)}", *plan["notes"]],
            "intent": intent, "query_result": result, "charts": [], "insight": insight,
        }

    def _failure(
        state: AnalystState, error: str, checks: list[str], sql: str = ""
    ) -> dict[str, Any]:
        persian = state.language == "fa"
        message = (
            "نتوانستم برای این پرسش یک تحلیل معتبر از داده‌ها بسازم. لطفاً KPI، فناوری، مکان یا تاریخ را دقیق‌تر بگویید."
            if persian
            else "I could not build a valid analysis for this question from the telecom data. "
            "Please name the KPI, technology, place, or date more precisely."
        )
        return {
            "report": message,
            "checks": checks + [f"analyst failed: {error[:400]}"],
            "query_result": QueryResult(sql=sql, error=error[:600]),
            "intent": state.intent.model_copy(update={"method": "analyst"}),
        }

    return telecom_analyst_node


_TILE_LABELS = {
    "en": {"total": "Total", "records": "Records analysed", "queries": "Queries run",
           "date": "Data date", "vendors": "Vendors in result"},
    "fa": {"total": "مجموع", "records": "رکوردهای تحلیل‌شده", "queries": "پرس‌وجوها",
           "date": "تاریخ داده", "vendors": "vendorهای نتیجه"},
}
_ENTITY_FA = {"cells": "سلول", "sectors": "سکتور", "sites": "سایت"}


_ORDER_BY = re.compile(r"ORDER\s+BY\s+\[?([A-Za-z0-9_]+)\]?\s*(ASC|DESC)?", re.IGNORECASE)


def null_ranking_problems(executed) -> list[str]:
    """Ascending rankings whose first rows have a NULL ranked value (SQL Server sorts NULL first)."""
    problems: list[str] = []
    for query, result in executed:
        if result.error or not result.rows:
            continue
        orders = _ORDER_BY.findall(result.sql or "")
        if not orders:
            continue
        column, direction = orders[-1]  # the outer query's ORDER BY
        if direction.upper() == "DESC":
            continue
        actual = next((c for c in result.columns if c.lower() == column.lower()), None)
        if actual and result.rows[0].get(actual) is None:
            nulls = sum(1 for r in result.rows if r.get(actual) is None)
            problems.append(
                f"{query.get('id')}: ORDER BY [{actual}] ASC returned {nulls} of {len(result.rows)} rows "
                f"with NULL [{actual}] first; exclude NULLs of the ranked KPI (WHERE/HAVING ... IS NOT NULL)"
            )
    return problems


def _clean_md(text: str) -> str:
    return re.sub(r"\*\*|__", "", text).strip()


def split_narrative(narrative: str) -> dict[str, Any]:
    """Split the narrator markdown into headline, findings, interpretation, and next steps.

    The narrator writes an answer paragraph, then three ### sections in a fixed order
    (findings, interpretation, next checks); headings are localized, so order is used.
    """
    blocks = re.split(r"^###\s+.*$", narrative or "", flags=re.MULTILINE)
    head = _clean_md(blocks[0].strip())
    head = re.sub(r"^(Answer|پاسخ)\s*:\s*", "", head)

    def bullets(text: str) -> list[str]:
        items = [m.group(1).strip() for m in re.finditer(r"^\s*(?:[-*]|\d+[.)])\s+(.+)$", text, re.MULTILINE)]
        return [_clean_md(i) for i in items] or ([_clean_md(text)] if text.strip() else [])

    sections = [b.strip() for b in blocks[1:]]
    return {
        "headline": head,
        "findings": bullets(sections[0]) if len(sections) > 0 else [],
        "interpretation": sections[1] if len(sections) > 1 else "",
        "next_steps": bullets(sections[2]) if len(sections) > 2 else [],
    }


def _fact_columns(facts: list[dict[str, Any]]) -> list[str]:
    """Column names mentioned in the facts (stats keys and planner column metadata)."""
    out: list[str] = []
    for f in facts:
        for key in ("stats", "column_meta", "value_counts"):
            value = f.get(key)
            if isinstance(value, dict):
                out.extend(str(k) for k in value)
    return out


def _table_payload(title: str, result: QueryResult, limit: int = 50, language: str = "en") -> dict[str, Any]:
    return {
        "title": title,
        "columns": result.columns,
        "column_labels": column_labels(result.columns, language),
        "rows": [{c: _round(_plain(r.get(c))) for c in result.columns} for r in result.rows[:limit]],
        "row_count": result.row_count,
    }


def _analyst_insight(narrative, plan, ok, facts, missing, language) -> dict[str, Any]:
    labels = _TILE_LABELS["fa" if language == "fa" else "en"]
    parts = split_narrative(narrative)
    vendors = sorted({v for f in facts for v in (f.get("value_counts", {}).get("vendor") or {})})
    dates = sorted({
        str(_plain(r.get(c)))[:10]
        for _, res in ok for r in res.rows[:200] for c in res.columns
        if c.lower() in ("date", "datetime") and r.get(c)
    })
    tiles = [
        {"label": labels["records"], "value": sum(r.row_count for _, r in ok)},
        {"label": labels["queries"], "value": len(ok)},
    ]
    if dates:
        tiles.append({"label": labels["date"], "value": dates[-1]})
    if vendors:
        tiles.append({"label": labels["vendors"], "value": ", ".join(vendors)})
    return {
        "mode": "analyst",
        "llm_used": True,
        "verified": not missing,
        "unverified": missing,
        **parts,
        "tiles": tiles,
        "understanding": plan.get("understanding", ""),
        "assumptions": [str(a) for a in plan.get("assumptions") or []],
        "tables": [_table_payload(q.get("purpose") or q.get("id", ""), r, language=language) for q, r in ok],
        "sql": [{"title": q.get("purpose") or q.get("id", ""), "sql": r.sql} for q, r in ok],
    }


def _inventory_insight(question, rows, kind, plan, province, place, total, additive, persian, sql, day):
    """Structured inventory answer: short headline (the date lives in a tile, which keeps
    right-to-left headlines readable), one tile per vendor, one finding per technology/layer."""
    labels = _TILE_LABELS["fa" if persian else "en"]
    word = _ENTITY_FA[kind] if persian else kind
    by_tech: dict[str, int] = {}
    by_vendor: dict[str, int] = {}
    by_layer: dict[str, int] = {}
    for r in rows:
        n = int(r[kind])
        by_tech[r["technology"]] = by_tech.get(r["technology"], 0) + n
        by_vendor[r["vendor"]] = by_vendor.get(r["vendor"], 0) + n
        if r.get("layer"):
            by_layer[r["layer"]] = by_layer.get(r["layer"], 0) + n

    if persian:
        headline = (f"{place} {total:,} {word} دارد" if additive
                    else f"تعداد {word}‌های {place} به تفکیک فناوری")
    else:
        headline = (f"{place} has {total:,} {kind}" if additive
                    else f"{kind.capitalize()} in {place} by technology")

    tiles = [{"label": labels["total"], "value": total, "unit": word}] if additive else []
    if len(by_tech) > 1 or not additive:
        tiles += [{"label": tech, "value": n, "unit": word} for tech, n in sorted(by_tech.items())]
    if additive and len(by_vendor) > 1:
        tiles += [{"label": v, "value": n, "unit": f"{n / total:.1%}"} for v, n in sorted(by_vendor.items())]
    tiles.append({"label": labels["date"], "value": str(day)})

    sep = "، " if persian else ", "
    findings = []
    for tech, n in sorted(by_tech.items()):
        parts = sep.join(
            f"{v}: {int(sum(int(r[kind]) for r in rows if r['technology'] == tech and r['vendor'] == v)):,}"
            for v in sorted({r["vendor"] for r in rows if r["technology"] == tech})
        )
        findings.append(f"{tech}: {n:,} ({parts})")
    findings += [f"{layer}: {n:,}" for layer, n in sorted(by_layer.items())]
    serving = {r["vendor"] for r in rows}
    missing = [v for v in ("Ericsson", "Huawei", "Nokia") if province and v not in serving]
    if missing:
        findings.append(
            f"{sep.join(missing)} در این استان سرویس نمی‌دهد" if persian
            else f"{', '.join(missing)} do not serve this province"
        )

    group = "layer" if plan.get("layer") else "technology"
    chart = {
        "type": "vendor_mix",
        "group_by": group,
        "unit": word,
        "rows": [
            {"group": r.get(group) or r["technology"], "vendor": r["vendor"], "value": int(r[kind])}
            for r in rows
        ],
    }
    where = place if province else ("تهران" if persian else "Tehran")
    candidates = (
        [f"بدترین سکتورهای 4G {where} از نظر سرعت دانلود کدام‌اند و چرا؟",
         f"تعداد سلول‌های {where} به تفکیک باند",
         f"تعداد سایت‌های {where}",
         f"کدام سلول‌های 3G {where} بیشترین نرخ قطع تماس را دارند؟"]
        if persian else
        [f"Which 4G sectors in {where} have the worst download throughput, and why?",
         f"How many cells in {where} per band?",
         f"How many sites in {where}?",
         f"Which 3G cells in {where} have the highest voice call drop rate?"]
    )
    asked = normalize(question)
    asked_layer = bool(plan.get("layer"))
    next_steps = [
        q for q in candidates
        if normalize(q) != asked
        and not (asked_layer and ("باند" in q or "per band" in q))
        and not (kind == "sites" and ("سایت" in q or "sites" in q))
    ][:3]
    columns = ["technology", "vendor"] + (["layer"] if plan.get("layer") else []) + [kind, "date"]
    return {
        "mode": "inventory",
        "llm_used": False,
        "verified": True,
        "unverified": [],
        "headline": headline,
        "findings": findings,
        "interpretation": "",
        "next_steps": next_steps,
        "tiles": tiles,
        "chart": chart,
        "understanding": "",
        "assumptions": [],
        "tables": [{"title": word, "columns": columns,
                    "rows": [{k: _plain(v) for k, v in r.items()} for r in rows], "row_count": len(rows)}],
        "sql": [{"title": word, "sql": sql}],
    }


def _report(
    h: dict[str, str],
    narrative: str,
    plan: dict[str, Any],
    ok: list[tuple[dict[str, Any], QueryResult]],
    missing: list[str],
) -> str:
    parts = [narrative.strip()] if narrative.strip() else []
    if missing:
        parts.append(f"> {h['unverified']}: {', '.join(missing)}")
    parts.append(f"### {h['evidence']}")
    for q, r in ok:
        parts.append(f"**{q.get('purpose') or q.get('id')}** ({r.row_count} {h['rows']})")
        parts.append(_markdown_table(r))
    method = [f"### {h['method']}", f"- {plan.get('understanding', '')}"]
    if plan.get("assumptions"):
        method.append(f"- {h['assumptions']}: " + "; ".join(str(a) for a in plan["assumptions"]))
    for q, r in ok:
        method.append(f"\n```sql\n-- {q.get('id')}: {q.get('purpose', '')}\n{r.sql}\n```")
    parts.append("\n".join(method))
    return "\n\n".join(parts)
