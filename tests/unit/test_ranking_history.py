"""Tests for traffic rankings, the province history table, and entity-labelled charts."""

from unittest.mock import MagicMock

import pytest

from src.agents.telecom_analyst import _entity_column, create_telecom_analyst_node
from src.graph.state import AnalystState, Intent
from src.semantic.telecom import check_tables, load_telecom_catalog


@pytest.fixture(scope="module")
def catalog():
    return load_telecom_catalog()


class TestRanking:
    def test_busiest_sites_persian_with_relative_day(self, catalog):
        plan = catalog.ranking_plan("سایت های پرترافیک تهران پریروز")
        assert plan["entity"] == "site" and plan["order"] == "DESC"
        assert "LEFT([sector], 6)" in plan["sql"]
        for vendor in ("ericsson", "huawei", "nokia"):
            assert f"{vendor}_4g_sector_daily" in plan["sql"]
        # the loaded day counts as "yesterday", so the day before is not loaded -> explicit note
        assert plan["notes"] and "not loaded" in plan["notes"][0]

    def test_top_n_and_vendor_filter(self, catalog):
        plan = catalog.ranking_plan("top 5 busiest Nokia sectors in Fars")
        assert plan["limit"] == 5 and "nokia_4g_sector_daily" in plan["sql"]
        assert "huawei" not in plan["sql"]

    def test_least_loaded_cells_exclude_zero_traffic(self, catalog):
        plan = catalog.ranking_plan("least loaded cells in Fars")
        assert plan["order"] == "ASC" and "WHERE [traffic_gb] > 0" in plan["sql"]
        assert "zero_traffic_entities" in plan["sql"]

    def test_diagnostic_and_kpi_questions_are_not_rankings(self, catalog):
        assert catalog.ranking_plan("Which 4G sectors in Tehran have the worst download throughput, and why?") is None
        assert catalog.ranking_plan("busiest sites in Tehran and why are they slow") is None


    def test_ranking_answer_without_llm(self, catalog):
        rows = [
            {"rank": 1, "site": "TH2924", "vendor": "Huawei", "city": "Rudehen", "sectors": 3,
             "traffic_gb": 5334.57, "share_of_place_pct": 0.077, "place_traffic_gb": 6953695.2,
             "entities_in_place": 3547, "zero_traffic_entities": 6},
        ]
        pool = MagicMock()
        pool.execute_query.return_value = (rows, list(rows[0]))
        llm = MagicMock()
        out = create_telecom_analyst_node(pool, llm, catalog)(
            AnalystState(question="busiest sites in Tehran", language="en", intent=Intent())
        )
        llm.invoke.assert_not_called()
        insight = out["insight"]
        assert insight["mode"] == "ranking" and insight["chart"]["type"] == "ranking"
        assert insight["chart"]["rows"][0]["label"] == "TH2924"  # bars are labelled by site name
        assert insight["tables"][0]["columns"][:3] == ["rank", "site", "vendor"]


class TestHistory:
    def test_history_table_offered_for_province_trends(self, catalog):
        s = catalog.signals("why did Esfahan traffic drop last week?")
        lines = catalog.history_lines(s, "why did Esfahan traffic drop last week?", "dates 2026-05-01..2026-08-17")
        assert lines and "dbo.IRAN_PS_Province_Daily" in lines[0]
        assert any("[4G_Total_Data_Traffic_GB_Province]" in line for line in lines)

    def test_history_not_offered_for_cell_level_questions(self, catalog):
        q = "worst cells in Esfahan last week"
        assert catalog.history_lines(catalog.signals(q), q) == []

    def test_history_table_allowed_other_dbo_blocked(self, catalog):
        allowed = catalog.physical_tables()
        assert check_tables("SELECT [Date] FROM dbo.IRAN_PS_Province_Daily", allowed) == ""
        assert check_tables("SELECT [Date] FROM [dbo].[IRAN_PS_Province_Daily]", allowed) == ""
        assert check_tables("SELECT * FROM dbo.TH_E_LTE_Sec_Counter_Hourly", allowed)


def test_chart_uses_entity_name_not_vendor():
    assert _entity_column(["vendor", "sector", "dl_mbps"]) == "sector"
    assert _entity_column(["vendor", "elementid1", "drop_rate"]) == "elementid1"
    assert _entity_column(["vendor", "dl_mbps"]) is None
