"""Tests for the catalog-driven telecom analyst node (fake LLM and database)."""

import json
from unittest.mock import MagicMock

import pytest

from src.agents.telecom_analyst import (
    create_telecom_analyst_node,
    summarize_rows,
    ungrounded_numbers,
)
from src.graph.state import AnalystState, Intent
from src.semantic.telecom import load_telecom_catalog

ROWS = [
    {"sector": "TH0001A", "vendor": "Ericsson", "dl_mbps": 1.25, "prb_pct": 91.5},
    {"sector": "TH0002B", "vendor": "Ericsson", "dl_mbps": 2.5, "prb_pct": 64.0},
    {"sector": "TH0003C", "vendor": "Nokia", "dl_mbps": 3.75, "prb_pct": 12.0},
]
GOOD_SQL = (
    "SELECT TOP (30) [sector], 'Ericsson' AS [vendor], "
    "[average_ue_dl_throughput_mbps_ericsson_lte_sector] AS [dl_mbps] "
    "FROM telecom.ericsson_4g_sector_daily ORDER BY [dl_mbps]"
)


def _plan(sql=GOOD_SQL, **extra):
    plan = {
        "understanding": "Worst Tehran 4G sectors by DL throughput",
        "assumptions": ["latest date"],
        "clarification": None,
        "queries": [{"id": "q1", "purpose": "worst sectors", "sql": sql}],
        "primary": "q1",
        "chart": None,
    }
    plan.update(extra)
    return json.dumps(plan)


def _llm(*replies):
    llm = MagicMock()
    llm.invoke.side_effect = [MagicMock(content=r) for r in replies]
    return llm


def _pool(rows=ROWS):
    pool = MagicMock()
    pool.execute_query.return_value = (rows, list(rows[0]) if rows else [])
    return pool


def _state(question="Which 4G sectors in Tehran have the worst download throughput?"):
    return AnalystState(question=question, language="en", intent=Intent(method="analyst"))


@pytest.fixture(scope="module")
def catalog():
    return load_telecom_catalog()


class TestGrounding:
    def test_numbers_from_rows_and_stats_are_grounded(self):
        assert ungrounded_numbers("TH0001A runs at 1.25 Mbps with 91.5% PRB", [1.25, 91.5]) == []

    def test_rounded_values_are_grounded(self):
        assert ungrounded_numbers("about 91% PRB and 1.3 Mbps", [91.46, 1.254]) == []

    def test_invented_numbers_are_reported(self):
        assert ungrounded_numbers("throughput fell 37.4% to 1.25", [1.25]) == ["37.4"]

    def test_dates_technologies_and_question_numbers_ignored(self):
        text = "On 2026-06-08 the 4G and L1800 layers of the top 25 sectors"
        assert ungrounded_numbers(text, [], question="top 25 sectors") == []

    def test_persian_digits_are_checked(self):
        assert ungrounded_numbers("سرعت ۱٫۲۵ مگابیت", [1.25]) == []
        assert ungrounded_numbers("سرعت ۹۹٫۵ مگابیت", [1.25]) == ["99.5"]

    def test_summary_includes_stats_and_category_counts(self):
        facts = summarize_rows(list(ROWS[0]), ROWS)
        assert facts["stats"]["dl_mbps"]["min"] == 1.25
        assert facts["stats"]["dl_mbps"]["min_at"] == "TH0001A"
        assert facts["value_counts"]["vendor"] == {"Ericsson": 2, "Nokia": 1}


class TestAnalystNode:
    def test_plans_runs_and_explains(self, catalog):
        narrative = "**Answer:** TH0001A is worst at 1.25 Mbps with 91.5% PRB; 2 of the sectors are Ericsson."
        llm = _llm(_plan(), narrative)
        pool = _pool()
        node = create_telecom_analyst_node(pool, llm, catalog)
        out = node(_state())
        assert out["intent"].method == "analyst"
        assert out["query_result"].row_count == 3
        assert narrative in out["report"]
        assert "```sql" in out["report"] and "TH0003C" in out["report"]
        assert "numbers grounded in query results" in out["checks"]
        assert "Tables: ericsson_4g_sector_daily" in out["intent"].analyst_context
        _, kwargs = pool.execute_query.call_args
        assert kwargs["timeout"] and kwargs["max_rows"]

    def test_unsafe_sql_is_replanned_not_executed(self, catalog):
        llm = _llm(
            _plan(sql="SELECT * FROM dbo.TH_E_LTE_Sec_Counter_Hourly"), _plan(), "**Answer:** 1.25 Mbps"
        )
        pool = _pool()
        out = create_telecom_analyst_node(pool, llm, catalog)(_state())
        assert pool.execute_query.call_count == 1  # only the corrected plan ran
        assert any("re-planned" in c for c in out["checks"])
        replan_prompt = llm.invoke.call_args_list[1].args[0][1].content
        assert "dbo" in replan_prompt

    def test_database_error_feeds_back_into_replan(self, catalog):
        pool = MagicMock()
        pool.execute_query.side_effect = [
            Exception("Invalid column name 'x'"),
            (ROWS, list(ROWS[0])),
        ]
        llm = _llm(_plan(), _plan(), "**Answer:** 1.25")
        out = create_telecom_analyst_node(pool, llm, catalog)(_state())
        assert out["query_result"].row_count == 3
        assert "Invalid column name" in llm.invoke.call_args_list[1].args[0][1].content

    def test_ungrounded_narrative_is_retried_then_flagged(self, catalog):
        llm = _llm(_plan(), "Throughput dropped 42.7%", "Still 42.7% lower")
        out = create_telecom_analyst_node(pool := _pool(), llm, catalog)(_state())
        assert pool.execute_query.call_count == 1
        assert "unverified numbers: ['42.7']" in out["checks"]
        assert "42.7" in out["report"].split("### Evidence")[0]  # warning shown above evidence

    def test_clarification_is_returned_without_querying(self, catalog):
        plan = _plan(
            clarification={
                "question": "Voice (CS) or data (PS) drops?",
                "options": ["Voice", "Data"],
            }
        )
        pool = _pool()
        out = create_telecom_analyst_node(pool, _llm(plan), catalog)(_state("3G drop in Esfahan"))
        assert out["clarification"].options[0].label == "Voice"
        assert out["intent"].method == "clarification"
        pool.execute_query.assert_not_called()

    def test_planner_garbage_returns_friendly_failure(self, catalog):
        out = create_telecom_analyst_node(_pool(), _llm("not json"), catalog)(_state())
        assert out["query_result"].error
        assert "could not build a valid analysis" in out["report"]


def test_inventory_question_answers_without_llm(catalog):
    rows = [
        {"technology": "4G", "vendor": "Huawei", "cells": 22178, "date": "2026-06-08"},
    ]
    pool = MagicMock()
    pool.execute_query.return_value = (rows, list(rows[0]))
    llm = MagicMock()
    out = create_telecom_analyst_node(pool, llm, catalog)(
        AnalystState(question="تعداد cell های اصفهان 4G", language="fa", intent=Intent())
    )
    llm.invoke.assert_not_called()
    assert "22,178" in out["report"]
    assert "Ericsson" in out["report"] and "Nokia" in out["report"]  # named as not serving
    assert out["intent"].shape == "entity_count"
