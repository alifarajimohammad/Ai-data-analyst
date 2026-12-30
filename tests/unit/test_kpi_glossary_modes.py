"""KPI glossary + retrieval index (semantic layer RAG) and the user-selectable answer modes."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import ValidationError

from src.agents.react_analyst import MODE_PROMPTS, create_react_nodes
from src.api.app import AnalysisRequest, app
from src.graph.state import AnalystState
from src.semantic.glossary import infer_technology, load_glossary, normalize_name
from src.semantic.retriever import RELEVANT, KpiRetriever, tokens
from src.semantic.telecom import load_telecom_catalog
from src.tools.telecom_toolkit import TelecomToolkit


@pytest.fixture(scope="module")
def catalog():
    return load_telecom_catalog()


@pytest.fixture(scope="module")
def retriever(catalog):
    return KpiRetriever(catalog)


@pytest.fixture(scope="module")
def toolkit(catalog, retriever):
    tk = TelecomToolkit(None, catalog)
    tk._retriever = retriever  # share the index between tests (built once)
    return tk


# -- glossary ---------------------------------------------------------------------------


def test_normalize_and_technology_from_name():
    assert normalize_name("TBF_Establishment_SR(UL+DL)") == "tbf_establishment_sr_ul_dl"
    assert infer_technology("l1800_user_throughput_dl_mbps_city") == "4G"
    assert infer_technology("u2100_cs_traffic_city") == "3G"
    assert infer_technology("x", "3G") == "3G"


@pytest.mark.parametrize("source, technology, expected", [
    ("CDR3", "2G", "cdr_2g"),
    ("E-RAB_Drop_Ratio_RAN_View_NEW", "4G", "erab_drop"),
    ("DL_PRB_Utilization_Rate(Ericsson_LTE_Sector)", "4G", "prb_util_dl"),
    ("Average_RRC_Connected_Users(EUCell_Eric)", "4G", "users_4g"),  # users, not RRC setup success
    ("pmPucchSrCqiResCongSr_Ericsson4G_EUCell", "4G", "pucch_congestion"),  # congestion, not CQI
    ("PS_RAB_Congestion_rate(All_PS_Services)(UCell_Eric)", "3G", "rab_congestion_3g"),
    ("Average_UPlink_User_Throughput(Mbit/s)", "4G", "user_thr_ul_4g"),
    ("Available_Downlink_Resource_Block_Symbols", "5G", "prb_available"),
    ("AMR_Call_Drop_Ratio_CITY", "multi_technology", "amr_cdr_3g"),
    ("Erlang_Total", "multi_technology", "voice_traffic_total"),
])
def test_glossary_classifies_catalog_columns(source, technology, expected):
    entry = load_glossary().classify(source, "", technology)
    assert entry is not None and entry.id == expected


def test_glossary_covers_the_catalog(retriever):
    mapped = sum(1 for _, _, e in retriever.docs if e)
    assert mapped / len(retriever.docs) > 0.97
    glossary = load_glossary()
    assert all(r in glossary.by_id for e in glossary.entries for r in e.related)


# -- retrieval -----------------------------------------------------------------------------


def test_tokens_stem_plurals_and_keep_technology():
    assert tokens("availability of cells 4G") == ["availability", "cell", "4g"]


@pytest.mark.parametrize("query, expected", [
    ("call drop rate 3G voice", "amr_cdr_3g"),
    ("نرخ افت تماس", "cdr_2g"),
    ("سرعت دانلود 4G", "user_thr_dl_4g"),
    ("PRB utilization", "prb_util_dl"),
    ("تداخل آپلینک", "rssi_ul_4g"),
    ("throghput lte", None),  # misspelling still finds LTE throughput
    ("rtwp", "rtwp"),
    ("ترافیک صوتی همراه اول", "voice_traffic_total"),
])
def test_retriever_finds_kpis_in_english_and_persian(retriever, query, expected):
    hits = retriever.search(query, limit=3)
    assert hits and hits[0].score >= RELEVANT
    if expected:
        assert hits[0].entry is not None and hits[0].entry.id == expected
    else:
        assert "throghput" in hits[0].metric.source.lower() or "throughput" in hits[0].metric.source.lower()


@pytest.mark.parametrize("query", ["vswr alarm", "weather in tehran", "salary"])
def test_unrelated_text_stays_below_relevance(retriever, query):
    assert all(h.score < RELEVANT for h in retriever.search(query, limit=3))


def test_operator_question_reaches_operator_table(retriever):
    hits = retriever.search("پیلود ایرانسل", limit=3)
    assert hits[0].table.operator == "MTN Irancell"


# -- search_kpis output ----------------------------------------------------------------------


def test_search_explains_kpis_and_lists_diagnostic_companions(toolkit):
    text = toolkit.search_kpis("why is 4G download throughput low in Tehran sectors")
    assert "= LTE downlink user throughput (DL UE THR, User THR DL): Average downlink speed" in text
    assert "DIAGNOSTIC COMPANIONS" in text and "Downlink PRB utilisation" in text


def test_technology_named_in_text_ranks_first(toolkit):
    text = toolkit.search_kpis("نرخ افت تماس 3G در اصفهان")
    first = next(line for line in text.splitlines() if line.startswith("## "))
    assert "| 3G |" in first


def test_unrelated_query_still_has_no_match(toolkit):
    assert "NO MATCHING KPI" in toolkit.search_kpis("vswr alarm", technology="5G", vendor="Nokia")


# -- answer modes ------------------------------------------------------------------------------


class FakeLLM:
    def __init__(self, replies: list[AIMessage]) -> None:
        self.replies = list(replies)
        self.calls: list[list[Any]] = []

    def bind_tools(self, tools, **_: Any) -> "FakeLLM":
        return self

    def invoke(self, messages, config=None) -> AIMessage:
        self.calls.append(list(messages))
        return self.replies.pop(0)


def _sql(cid: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": "run_sql", "args": {"sql": "SELECT 1"}, "id": cid,
                                              "type": "tool_call"}])


@pytest.mark.parametrize("mode", ["quick", "standard", "deep"])
def test_mode_instruction_reaches_the_model(toolkit, mode):
    llm = FakeLLM([_sql("a")])
    nodes = create_react_nodes(toolkit, llm, critic_mode="off", max_steps=6)
    nodes["agent"](AnalystState(question="4G throughput Tehran", mode=mode))
    task = next(m for m in llm.calls[0] if isinstance(m, HumanMessage))
    assert MODE_PROMPTS[mode] in task.content


@pytest.mark.parametrize("mode, last_turn", [("quick", 3), ("standard", 6), ("deep", 10)])
def test_mode_sets_the_step_budget(toolkit, mode, last_turn):
    llm = FakeLLM([_sql(str(i)) for i in range(12)])
    nodes = create_react_nodes(toolkit, llm, critic_mode="off", max_steps=6)
    state = AnalystState(question="q", mode=mode, agent_steps=last_turn - 1, messages=[HumanMessage("q")])
    nodes["agent"](state)
    assert "Step budget reached" in llm.calls[-1][-1].content
    if last_turn > 1:
        llm.calls.clear()
        nodes["agent"](state.model_copy(update={"agent_steps": last_turn - 2}))
        assert "Step budget reached" not in str(llm.calls[-1][-1].content)


def test_quick_mode_uses_its_own_model_when_configured(toolkit):
    main, quick = FakeLLM([_sql("m")]), FakeLLM([_sql("q")])
    nodes = create_react_nodes(toolkit, main, critic_mode="off", quick_llm=quick)
    nodes["agent"](AnalystState(question="q", mode="quick"))
    assert len(quick.calls) == 1 and not main.calls
    nodes["agent"](AnalystState(question="q", mode="standard"))
    assert len(main.calls) == 1


def test_quick_mode_skips_llm_review_and_revisions(toolkit):
    class Critic:
        calls = 0

        def invoke(self, *_: Any, **__: Any) -> AIMessage:
            Critic.calls += 1
            return AIMessage(content='{"verdict": "revise", "issues": ["x"]}')

    nodes = create_react_nodes(toolkit, FakeLLM([]), Critic(), critic_mode="llm", max_critiques=1)
    final = {"kind": "final_answer", "args": {"headline": "Throughput is 99.9 Mbps", "findings": []}}
    out = nodes["critic"](AnalystState(question="q", mode="quick", final=final))
    assert Critic.calls == 0 and "final" not in out  # no LLM review, no revision round
    out = nodes["critic"](AnalystState(question="q", mode="deep", final={"kind": "no_data", "args": {}}))
    assert out["critique_rounds"] == 1  # deep mode does revise on rule problems


def test_api_mode_field():
    assert AnalysisRequest(question="q").mode == "standard"
    assert AnalysisRequest(question="q", mode="deep").mode == "deep"
    with pytest.raises(ValidationError):
        AnalysisRequest(question="q", mode="turbo")


def test_kpi_dictionary_endpoint_groups_by_kpi(retriever):
    app.state.kpi_retriever = retriever
    response = TestClient(app).get("/api/kpis/search", params={"q": "افت تماس 3G", "limit": 3})
    assert response.status_code == 200
    kpis = response.json()["kpis"]
    assert kpis and kpis[0]["name"] and kpis[0]["definition"] and kpis[0]["columns"]
    assert len({k["id"] for k in kpis}) == len(kpis) <= 3
