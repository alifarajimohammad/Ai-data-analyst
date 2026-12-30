"""Tests for the structured answer (insight) and the network overview."""

from unittest.mock import MagicMock

import pytest

from src.agents.telecom_analyst import create_telecom_analyst_node, split_narrative
from src.graph.state import AnalystState, Intent
from src.semantic.telecom import load_telecom_catalog


@pytest.fixture(scope="module")
def catalog():
    return load_telecom_catalog()


def test_split_narrative_sections():
    text = (
        "**Answer:** Karaj is slower than the network.\n\n### Key findings\n- 16.8 vs 18.3 Mbps\n"
        "- KJ0635C worst\n\n### Expert interpretation\nCongestion hypothesis.\n\n"
        "### Recommended next checks\n- Check busy hour\n- Pull alarms\n"
    )
    parts = split_narrative(text)
    assert parts["headline"] == "Karaj is slower than the network."
    assert parts["findings"] == ["16.8 vs 18.3 Mbps", "KJ0635C worst"]
    assert parts["interpretation"] == "Congestion hypothesis."
    assert parts["next_steps"] == ["Check busy hour", "Pull alarms"]


def test_split_persian_narrative():
    text = "**پاسخ:** کرج کندتر است.\n\n### یافته‌ها\n- مورد اول\n\n### تفسیر\nفرضیه.\n\n### بعدی\n- بررسی\n"
    parts = split_narrative(text)
    assert parts["headline"] == "کرج کندتر است."
    assert parts["findings"] == ["مورد اول"] and parts["next_steps"] == ["بررسی"]


def test_inventory_insight_has_tiles_and_vendor_chart(catalog):
    rows = [
        {"technology": "4G", "vendor": "Ericsson", "cells": 51806, "date": "2026-06-08"},
        {"technology": "4G", "vendor": "Nokia", "cells": 450, "date": "2026-06-08"},
    ]
    pool = MagicMock()
    pool.execute_query.return_value = (rows, list(rows[0]))
    out = create_telecom_analyst_node(pool, MagicMock(), catalog)(
        AnalystState(question="how many 4G cells in Tehran", language="en", intent=Intent())
    )
    insight = out["insight"]
    assert insight["mode"] == "inventory" and insight["llm_used"] is False
    assert insight["tiles"][0]["value"] == 52256
    assert {r["vendor"] for r in insight["chart"]["rows"]} == {"Ericsson", "Nokia"}
    assert len(insight["next_steps"]) == 3


def test_analyst_insight_from_narrative(catalog):
    import json

    plan = json.dumps({
        "understanding": "u", "assumptions": ["a"], "clarification": None, "primary": "q1", "chart": None,
        "queries": [{"id": "q1", "purpose": "worst", "sql":
                     "SELECT TOP (5) [sector] FROM telecom.ericsson_4g_sector_daily"}],
    })
    narrative = "**Answer:** TH1 is worst at 1.25.\n\n### F\n- 1.25 Mbps\n\n### I\nHyp.\n\n### N\n- Next?\n"
    llm = MagicMock()
    llm.invoke.side_effect = [MagicMock(content=plan), MagicMock(content=narrative)]
    pool = MagicMock()
    rows = [{"sector": "TH1", "vendor": "Ericsson", "dl": 1.25}]
    pool.execute_query.return_value = (rows, list(rows[0]))
    out = create_telecom_analyst_node(pool, llm, catalog)(
        AnalystState(question="worst sectors", language="en", intent=Intent())
    )
    insight = out["insight"]
    assert insight["headline"] == "TH1 is worst at 1.25."
    assert insight["verified"] and insight["next_steps"] == ["Next?"]
    assert insight["tables"][0]["rows"][0]["sector"] == "TH1"


def test_network_overview_totals_add_up(catalog):
    overview = catalog.network_overview()
    assert overview["totals"]["cells"] == sum(t["cells"] for t in overview["technologies"])
    assert overview["provinces"][0]["name"] == "Tehran"
    assert set(overview["totals"]["vendors"]) == {"Ericsson", "Huawei", "Nokia"}
