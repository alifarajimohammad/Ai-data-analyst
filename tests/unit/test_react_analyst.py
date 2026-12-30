"""ReAct analyst: toolkit search/guards, tool node, self-critique and the compiled graph."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END, StateGraph

from src.agents.react_analyst import (
    MAX_CALLS_PER_TURN,
    PREFETCH_ID,
    _ungrounded,
    create_react_nodes,
    invoke_capped,
    route_after_agent,
    route_after_critic,
    route_after_finalize,
    route_after_tools,
    rule_issues,
)
from src.graph.state import AnalystState, Evidence, QueryResult
from src.semantic.telecom import load_telecom_catalog
from src.tools.telecom_toolkit import TelecomToolkit


@pytest.fixture(scope="module")
def catalog():
    return load_telecom_catalog()


@pytest.fixture
def pool():
    pool = MagicMock()
    pool.execute_query.return_value = (
        [{"vendor": "Huawei", "ppm": 6.38}, {"vendor": "Ericsson", "ppm": 5.43}],
        ["vendor", "ppm"],
    )
    return pool


@pytest.fixture
def toolkit(pool, catalog):
    return TelecomToolkit(pool, catalog)


class FakeLLM:
    """Scripted tool-calling model: returns the queued AIMessages in order."""

    def __init__(self, replies: list[AIMessage]) -> None:
        self.replies = list(replies)
        self.calls: list[list[Any]] = []

    def bind_tools(self, tools, **_: Any) -> "FakeLLM":
        return self

    def invoke(self, messages, config=None) -> AIMessage:
        self.calls.append(list(messages))
        return self.replies.pop(0)


def _call(name: str, args: dict[str, Any], cid: str) -> dict[str, Any]:
    return {"name": name, "args": args, "id": cid, "type": "tool_call"}


def _graph(toolkit, llm, critic_mode="rules", critic_llm=None):
    nodes = create_react_nodes(toolkit, llm, critic_llm, output_dir="output", max_steps=6,
                               critic_mode=critic_mode, max_critiques=1)
    g = StateGraph(AnalystState)
    for name in ("agent", "tools", "critic", "finalize"):
        g.add_node(name, nodes[name])
    g.set_entry_point("agent")
    g.add_conditional_edges("agent", route_after_agent, {"tools": "tools", "critic": "critic"})
    g.add_conditional_edges("tools", route_after_tools, {"agent": "agent", "critic": "critic"})
    g.add_conditional_edges("critic", route_after_critic, {"agent": "agent", "finalize": "finalize"})
    g.add_conditional_edges("finalize", route_after_finalize, {"excel_exporter": END, "end": END})
    return g.compile()


# -- toolkit ------------------------------------------------------------------------


def test_ppm_search_returns_payload_and_bandwidth_columns(toolkit):
    text = toolkit.search_kpis("PPM payload per bandwidth", grain="sector", places="Tehran")
    assert "DERIVED KPI payload_per_mhz" in text
    for vendor in ("ericsson", "huawei", "nokia"):
        assert f"sector_bandwidth_mhz_{vendor}_lte_sector" in text
    assert "traffic_volume" in text
    assert "province Tehran" in text  # place spellings come with the same call


def test_persian_ppm_alias_is_recognised(toolkit):
    text = toolkit.search_kpis("پیلود به ازای پهنای باند", time_grain="busy hour")
    assert "payload_per_mhz" in text
    assert "_bh [" in text and "_daily [" not in text


def test_search_reports_missing_kpi(toolkit):
    assert "NO MATCHING KPI" in toolkit.search_kpis("vswr alarm", technology="5G", vendor="Nokia")


@pytest.mark.parametrize(
    "sql, fragment",
    [
        ("DECLARE @d date = '2026-10-19'; SELECT 1", "no DECLARE"),
        ("SELECT * FROM dbo.users", "Only telecom catalog tables"),
        ("SELECT * FROM telecom.not_a_table", "not in the telecom catalog"),
    ],
)
def test_run_sql_guards(toolkit, sql, fragment):
    text, result = toolkit.run_sql(sql)
    assert text.startswith("ERROR") and fragment in result.error


def test_run_sql_accepts_leading_semicolon_cte(toolkit, pool):
    text, result = toolkit.run_sql(";WITH a AS (SELECT 1 AS x) SELECT * FROM a")
    assert not result.error and result.row_count == 2
    assert '"rows": [["Huawei", 6.38], ["Ericsson", 5.43]]' in text


# -- tool node ----------------------------------------------------------------------


def test_tool_node_numbers_queries_and_skips_duplicates(toolkit):
    nodes = create_react_nodes(toolkit, FakeLLM([]), critic_mode="off")
    sql = {"sql": "SELECT 1 AS x", "purpose": "p"}
    calls = [_call("run_sql", sql, "a"), _call("run_sql", sql, "b")]
    calls += [_call("search_kpis", {"query": f"traffic {i}"}, f"s{i}") for i in range(MAX_CALLS_PER_TURN + 2)]
    state = AnalystState(question="q", messages=[HumanMessage(content="q"), AIMessage(content="", tool_calls=calls)])
    out = nodes["tools"](state)
    assert [m.tool_call_id for m in out["messages"]] == [c["id"] for c in calls]  # every call answered
    assert [e.id for e in out["evidence"]] == ["q1"]
    assert "Skipped" in out["messages"][1].content
    assert sum("Skipped" in m.content for m in out["messages"]) == 1 + 3
    assert out["messages"][0].content.startswith("query_id=q1")


def test_terminal_call_is_recorded(toolkit):
    nodes = create_react_nodes(toolkit, FakeLLM([]), critic_mode="off")
    call = _call("no_data", {"reason": "r"}, "z")
    out = nodes["tools"](AnalystState(messages=[AIMessage(content="", tool_calls=[call])]))
    assert out["final"] == {"kind": "no_data", "args": {"reason": "r"}}


# -- self-critique rules ------------------------------------------------------------


def _evidence(value: float = 6.38) -> Evidence:
    return Evidence(id="q1", purpose="ppm", result=QueryResult(
        sql="SELECT ...", columns=["vendor", "ppm"], rows=[{"vendor": "Huawei", "ppm": value}], row_count=1))


def test_rule_issues_flags_numbers_not_in_results():
    state = AnalystState(question="ppm?", evidence=[_evidence()], final={
        "kind": "final_answer", "args": {"headline": "Huawei PPM is 6.38 GB/MHz, up 17.4% from 5.43"}})
    issues = rule_issues(state)
    assert len(issues) == 1 and "17.4" in issues[0] and "5.43" in issues[0] and "6.38" not in issues[0]


def test_rule_issues_requires_rows_and_a_search_before_no_data():
    state = AnalystState(question="q", final={"kind": "final_answer", "args": {"headline": "x"}})
    assert "not backed by data" in rule_issues(state)[0]
    state = AnalystState(question="q", final={"kind": "no_data", "args": {"reason": "r"}})
    assert "without searching" in rule_issues(state)[0]


# -- graph --------------------------------------------------------------------------


def test_graph_answers_with_critique_round(toolkit):
    llm = FakeLLM([
        AIMessage(content="", tool_calls=[_call("search_kpis", {"query": "ppm", "places": "Tehran"}, "c1")]),
        AIMessage(content="", tool_calls=[_call("run_sql", {"sql": "SELECT 1", "purpose": "PPM by vendor"}, "c2")]),
        AIMessage(content="", tool_calls=[_call("final_answer", {
            "headline": "Huawei leads with 6.38 GB/MHz, 7.75 in Nokia.", "findings": ["Ericsson 5.43"],
            "primary_query": "q1"}, "c3")]),
        AIMessage(content="", tool_calls=[_call("final_answer", {
            "headline": "Huawei leads with 6.38 GB/MHz; Ericsson has 5.43.", "findings": ["Ericsson 5.43"],
            "next_steps": ["Lowest PPM sectors in Tehran?"], "primary_query": "q1"}, "c4")]),
    ])
    out = _graph(toolkit, llm).invoke(AnalystState(question="Tehran 4G PPM by vendor", language="en"))
    assert out["critique_rounds"] == 1
    assert any("7.75" in c for c in out["checks"] if c.startswith("self-critique round"))
    assert "6.38" in out["report"] and "numbers grounded in query results" in out["checks"]
    assert out["insight"]["next_steps"] == ["Lowest PPM sectors in Tehran?"]
    assert out["query_result"].row_count == 2 and out["intent"].method == "analyst"
    # the reviewer's feedback reached the model as a user turn
    assert isinstance(llm.calls[-1][-1], HumanMessage) and "SELF-CHECK" in llm.calls[-1][-1].content


@pytest.mark.parametrize("language, phrase", [("fa", "داده‌ای برای پاسخ"), ("en", "we can't find any data")])
def test_graph_no_data_message_is_bilingual(toolkit, language, phrase):
    llm = FakeLLM([
        AIMessage(content="", tool_calls=[_call("search_kpis", {"query": "vswr alarm"}, "c1")]),
        AIMessage(content="", tool_calls=[_call("no_data", {
            "reason": "No VSWR KPI.", "closest_available": ["5G cell availability"]}, "c2")]),
    ])
    out = _graph(toolkit, llm).invoke(AnalystState(question="VSWR alarms of Yazd 5G", language=language))
    assert phrase in out["report"] and "5G cell availability" in out["report"]
    assert out["intent"].method == "no_data"
    assert route_after_finalize(AnalystState(**{"query_result": out["query_result"]})) == "end"


def test_llm_critic_revise_sends_issues_back(toolkit):
    critic = MagicMock()
    critic.invoke.return_value = AIMessage(content='{"verdict": "revise", "issues": ["Include Nokia."]}')
    llm = FakeLLM([
        AIMessage(content="", tool_calls=[_call("run_sql", {"sql": "SELECT 1"}, "c1")]),
        AIMessage(content="", tool_calls=[_call("final_answer", {"headline": "Huawei 6.38", "findings": []}, "c2")]),
        AIMessage(content="", tool_calls=[_call("final_answer", {"headline": "Huawei 6.38", "findings": []}, "c3")]),
    ])
    out = _graph(toolkit, llm, critic_mode="llm", critic_llm=critic).invoke(AnalystState(question="q"))
    assert critic.invoke.call_count == 1  # the LLM review runs once; the revised answer is re-checked by rules
    assert out["critique_rounds"] == 1
    assert any("self-critique round 1 (llm review): Include Nokia." in c for c in out["checks"])
    assert "self-critique: passed (rules)" in out["checks"]
    assert any(isinstance(m, ToolMessage) for m in out["messages"])


def test_city_is_not_its_province(toolkit):
    text = toolkit.find_places("مشهد", "telecom.nokia_4g_sector_daily,telecom.nokia_4g_sector_bh")
    assert "filter [city] = 'Mashhad' only" in text and "Do NOT filter by [province]" in text
    assert "Has [city]: nokia_4g_sector_daily" in text and "NO city column" in text and "nokia_4g_sector_bh" in text


def test_repeated_call_from_an_earlier_turn_is_skipped(toolkit):
    nodes = create_react_nodes(toolkit, FakeLLM([]), critic_mode="off")
    first = _call("search_kpis", {"query": "payload"}, "a")
    again = _call("search_kpis", {"query": "payload"}, "b")
    state = AnalystState(messages=[AIMessage(content="", tool_calls=[first]),
                                   ToolMessage(content="...", tool_call_id="a", name="search_kpis"),
                                   AIMessage(content="", tool_calls=[again])])
    out = nodes["tools"](state)
    assert "already made this exact call" in out["messages"][0].content


def test_llm_review_can_drop_an_uninformative_chart(toolkit):
    critic = MagicMock()
    critic.invoke.return_value = AIMessage(content='{"verdict": "pass", "issues": [], "chart": "drop"}')
    llm = FakeLLM([
        AIMessage(content="", tool_calls=[_call("run_sql", {"sql": "SELECT 1"}, "c1")]),
        AIMessage(content="", tool_calls=[_call("final_answer", {
            "headline": "Huawei 6.38", "findings": [], "chart_query": "q1", "chart_x": "vendor", "chart_y": "ppm"}, "c2")]),
    ])
    out = _graph(toolkit, llm, critic_mode="llm", critic_llm=critic).invoke(AnalystState(question="PPM by vendor"))
    assert out["charts"] == [] and "chart dropped by review: it would not add information" in out["checks"]


# -- operators: catalog, search, charts --------------------------------------------


def test_operator_tables_are_in_the_catalog(catalog):
    mtn, cmp = catalog.tables["mtn_province_daily"], catalog.tables["operator_compare_daily"]
    assert mtn.operator == "MTN Irancell" and cmp.operator == "MTN Irancell vs MCI"
    assert {"telecom.mtn_province_daily", "telecom.operator_compare_daily"} <= catalog.physical_tables()
    assert {"Tehran", "Esfahan", "South Khorasan", "Iran"} <= set(cmp.coverage["province_values"])
    assert any("is_national = 1" in n for n in cmp.notes)


def test_operator_question_ranks_operator_tables_first(toolkit):
    text = toolkit.search_kpis("مقایسه پیلود ایرانسل و همراه اول")
    first = next(line for line in text.splitlines() if line.startswith("## "))
    assert "telecom.operator_compare_daily" in first and "operator=MTN Irancell vs MCI" in first
    assert "NOTE: Like-for-like" in text


def test_market_share_is_a_derived_kpi(toolkit):
    assert "DERIVED KPI operator_market_share" in toolkit.search_kpis("سهم بازار ایرانسل")


def test_existing_tables_are_labelled_mci(toolkit):
    assert "operator=MCI" in toolkit.describe_table("telecom.huawei_4g_sector_daily")


def test_operator_series_colors():
    from src.tools.chart_style import MCI_COLOR, MTN_COLOR, series_colors

    colors = series_colors(["mtn_payload_total_pb", "mci_payload_total_pb", "other"])
    assert colors["mtn_payload_total_pb"] == MTN_COLOR and colors["mci_payload_total_pb"] == MCI_COLOR
    assert colors["other"] not in (MTN_COLOR, MCI_COLOR)
    assert series_colors(["ایرانسل", "همراه اول"]) == {"ایرانسل": MTN_COLOR, "همراه اول": MCI_COLOR}


def test_operator_chart_is_grouped_and_coloured(tmp_path):
    from src.agents.telecom_analyst import render_chart

    rows = [{"province": p, "mtn_payload_total_pb": a, "mci_payload_total_pb": b}
            for p, a, b in (("Tehran", 4.8, 5.9), ("Esfahan", 1.6, 2.0), ("Fars", 1.4, 1.5))]
    result = QueryResult(columns=list(rows[0]), rows=rows, row_count=3)
    spec = {"query": "q1", "x": "province", "y": "mtn_payload_total_pb,mci_payload_total_pb"}
    chart = render_chart(spec, {"q1": result}, "en", str(tmp_path))[0]
    assert chart.chart_type == "bar" and chart.columns == ["province", "mtn_payload_total_pb", "mci_payload_total_pb"]
    assert chart.colors == {"mtn_payload_total_pb": "#F2C200", "mci_payload_total_pb": "#1F5AA6"}
    assert len(chart.rows) == 3


def test_two_rows_never_get_a_chart(tmp_path):
    from src.agents.telecom_analyst import render_chart

    result = QueryResult(columns=["province", "v"], rows=[{"province": "A", "v": 1}, {"province": "B", "v": 2}], row_count=2)
    assert render_chart({"query": "q1", "x": "province", "y": "v"}, {"q1": result}, "en", str(tmp_path)) == []


def test_loader_cleans_and_maps_provinces():
    import sys as _sys
    from pathlib import Path

    import pandas as pd

    _sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import load_operator_data as loader

    info = {"Tehran": {"name_fa": "تهران", "codes": ["TH"]}, "South Khorasan": {"name_fa": "خراسان جنوبی", "codes": ["SK"]}}
    raw = pd.DataFrame({
        "Date": pd.to_datetime(["2026-01-01"] * 4), "Province": ["TEHRAN", "TEHRAN", "KHORASAN JONOBI", "Country"],
        **{c: [1.0, 1.0, 2.0, 3.0] for c in list(loader.CMP_COLUMNS)[2:]},
    })
    raw.loc[1, "MCI Throughput(Mb/s)"] = None
    raw.loc[0, "MTN Modem Throughput(Mb/s)"] = None  # the duplicate fills the other's gap
    raw.loc[1, "MTN Modem Throughput(Mb/s)"] = 7.0
    df, merged = loader.clean_compare(raw, info)
    assert merged == 1 and len(df) == 3
    tehran = df[df.province == "Tehran"].iloc[0]
    assert tehran.mtn_modem_dl_thr_mbps == 7.0 and tehran.mci_dl_thr_mbps == 1.0 and tehran.province_code == "TH"
    assert set(df.province) == {"Tehran", "South Khorasan", "Iran"}
    assert df[df.province == "Iran"].is_national.iloc[0] == 1


def test_simple_arithmetic_on_results_counts_as_grounded():
    ev = [Evidence(id="q1", result=QueryResult(
        sql="SELECT 1", columns=["province", "mtn", "mci"], row_count=2,
        rows=[{"province": "Tehran", "mtn": 37.1, "mci": 59.1}, {"province": "Isfahan", "mtn": 8.9, "mci": 21.8}]))]
    # 59.1 - 37.1 = 22.0 (same row), 37.1 - 8.9 = 28.2 (same column), 37.1 / 59.1 = 62.8 %
    assert _ungrounded({"headline": "Gap 22.0 PB, Tehran leads Isfahan by 28.2, share 62.8%"}, ev, "") == []
    assert _ungrounded({"headline": "MTN grew 913.4 PB"}, ev, "") == ["913.4"]


class _Chunk:
    """Minimal AIMessageChunk stand-in: tool_call_chunks merge by index when added."""

    def __init__(self, chunks):
        self.tool_call_chunks, self.content, self.id = chunks, "", "r1"

    def __add__(self, other):
        merged = {c["index"]: dict(c) for c in self.tool_call_chunks}
        for c in other.tool_call_chunks:
            if c["index"] in merged:
                merged[c["index"]]["args"] += c["args"]
            else:
                merged[c["index"]] = dict(c)
        return _Chunk(list(merged.values()))


def test_invoke_capped_stops_a_repeating_turn():
    call = '{"table": "telecom.x"}'
    stream = [_Chunk([{"index": i, "name": "describe_table", "args": call, "id": f"c{i}"}]) for i in range(200)]
    seen = []

    class Streamer:
        def stream(self, messages, config=None):
            for chunk in stream:
                seen.append(chunk)
                yield chunk

    msg = invoke_capped(Streamer(), [])
    assert len(seen) < 5  # stopped at the first repeat instead of reading all 200 calls
    assert [c["name"] for c in msg.tool_calls] == ["describe_table"]


def test_first_turn_carries_a_prefetched_search(toolkit):
    llm = FakeLLM([AIMessage(content="", tool_calls=[_call("no_data", {"reason": "x"}, "c1")])])
    nodes = create_react_nodes(toolkit, llm, critic_mode="off")
    out = nodes["agent"](AnalystState(question="Tehran 4G PPM", language="en"))
    tool_msgs = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert tool_msgs and tool_msgs[0].tool_call_id == PREFETCH_ID and "PPM" in tool_msgs[0].content.upper()


@pytest.mark.parametrize("question, dropped", [
    ("کمترین throughput دانلود 4G استان ها", True),
    ("which province has the lowest 4G throughput?", True),
    ("سکتور های تهران و مشهد با بیشترین PPM", True),
    ("نمودار کمترین throughput استان ها", False),
    ("روند روزانه بیشترین پیلود تهران", False),
    ("مقایسه پیلود ایرانسل و همراه اول در استان‌ها", False),
])
def test_best_worst_questions_get_no_chart(question, dropped):
    from src.agents.react_analyst import chart_not_wanted
    assert chart_not_wanted(question) is dropped


def test_no_operator_named_puts_mci_tables_first(toolkit):
    text = toolkit.search_kpis("کمترین throughput دانلود 4G استان ها")
    assert "operator=MCI" in text
    assert "telecom.mtn_province_daily" not in text or (
        text.index("operator=MCI") < text.index("telecom.mtn_province_daily"))


def test_unit_conversions_and_two_way_shares_count_as_grounded():
    ev = [Evidence(id="q1", result=QueryResult(
        sql="SELECT 1", columns=["payload_gb", "thr_kbps", "mci_merl", "mtn_merl"], row_count=1,
        rows=[{"payload_gb": 5305509.0, "thr_kbps": 7751.6, "mci_merl": 32.202, "mtn_merl": 13.98}]))]
    text = {"headline": "5.31 PB, 7.75 Mbps; MCI share 70% vs MTN 30%"}
    assert _ungrounded(text, ev, "") == []
    assert _ungrounded({"headline": "8.9 Mbps"}, ev, "") == ["8.9"]  # not a conversion of any value


@pytest.mark.parametrize("question", ["Tehran 4G payload last 30 days", "پیلود تهران ۳۰ روز گذشته", "هفته اخیر"])
def test_period_question_needs_a_date_range(question):
    from datetime import date

    top_rows = Evidence(id="q1", purpose="payload", result=QueryResult(
        sql="SELECT TOP (30) [province], [payload_gb] FROM t WHERE [date] = (SELECT MAX([date]) FROM t)",
        columns=["date", "payload_gb"], rows=[{"date": date(2026, 10, 24), "payload_gb": 5.0}], row_count=1))
    state = AnalystState(question=question, evidence=[top_rows],
                         final={"kind": "final_answer", "args": {"headline": "payload 5 GB"}})
    assert any("date range" in i for i in rule_issues(state))
    top_rows.result.sql = "SELECT SUM([payload_gb]) FROM t WHERE [date] > DATEADD(day, -30, (SELECT MAX([date]) FROM t))"
    assert not any("date range" in i for i in rule_issues(state))
