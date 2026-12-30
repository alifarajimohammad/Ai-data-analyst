"""Tests for the telecom catalog index, SQL table guard, and analyst routing."""

import pytest

from src.graph.state import Intent
from src.semantic.telecom import check_tables, load_telecom_catalog

ALLOWED = {"telecom.ericsson_4g_sector_daily", "telecom.huawei_4g_sector_daily"}


@pytest.fixture(scope="module")
def catalog():
    return load_telecom_catalog()


class TestCatalog:
    def test_loads_validated_catalog(self, catalog):
        summary = catalog.summary()
        assert summary["tables"] == 47  # 45 MCI vendor tables + 2 operator tables (semantic/operator_catalog.yaml)
        assert summary["usable_metrics"] < summary["metrics"]  # all-null KPIs are excluded
        assert summary["provinces"] == 31

    def test_drop_rate_is_lower_is_better_retainability(self, catalog):
        metric = next(
            m
            for m in catalog.tables["cc2_eric_cell_daily"].metrics
            if m.column.startswith("cdr_not_affected")
        )
        assert metric.family == "retainability"
        assert metric.better == "lower"
        assert metric.valid_range == (0, 100)

    def test_throughput_weighted_by_same_direction_traffic(self, catalog):
        metric = next(
            m
            for m in catalog.tables["ericsson_4g_sector_daily"].metrics
            if m.column == "average_ue_dl_throughput_mbps_ericsson_lte_sector"
        )
        assert metric.family == "user_throughput"
        assert metric.weight == "dl_traffic_gb_ericsson_lte_sector"

    def test_digit_prefixed_columns_use_database_names(self, catalog):
        columns = {m.column for m in catalog.tables["kpi_4g_city_daily_report"].metrics}
        assert "kpi_4g_total_payload_gb_city" in columns
        assert "4g_total_payload_gb_city" not in columns

    def test_province_codes_resolved(self, catalog):
        alborz = next(p for p in catalog.provinces if p["name"] == "Alborz")
        assert "KJ" in alborz["codes"]
        assert "البرز" in alborz["spellings"]


class TestSignals:
    def test_persian_city_and_diagnostic(self, catalog):
        s = catalog.signals("چرا سرعت دانلود 4G در کرج پایین است؟")
        assert "user_throughput" in s.families
        assert s.technologies == ["4G"]
        assert any(c.startswith("Karaj") for c in s.cities)
        assert s.diagnostic

    def test_province_named_city_is_province(self, catalog):
        s = catalog.signals("worst 2G CSSR cells busy hour Tehran")
        assert s.provinces == ["Tehran"]
        assert not any(c.startswith("Tehran") for c in s.cities)
        assert s.busy_hour

    def test_3g_voice_drop_selects_cc3_tables(self, catalog):
        _, selection = catalog.select(
            "In 3G, which cells in Esfahan have the highest call drop rate?"
        )
        ids = [t.id for t, _ in selection[:3]]
        assert all("cc3" in i for i in ids)

    def test_context_lists_place_spelling_per_table(self, catalog):
        context, tables = catalog.render_context("Huawei 4G busy hour sector throughput in Esfahan")
        assert "telecom.huawei_4g_sector_bh" in tables
        assert "huawei_4g_sector_bh=[province] 'ES'" in context  # busy-hour tables store codes


class TestCheckTables:
    def test_allows_catalog_tables_and_ctes(self):
        sql = (
            "WITH u AS (SELECT [sector] FROM telecom.[ericsson_4g_sector_daily] "
            "UNION ALL SELECT [sector] FROM telecom.huawei_4g_sector_daily) SELECT * FROM u"
        )
        assert check_tables(sql, ALLOWED) == ""

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT * FROM dbo.IRAN_PS_Province_Daily",
            "SELECT name FROM sys.tables",
            "SELECT * FROM INFORMATION_SCHEMA.COLUMNS",
            "SELECT * FROM telecom.secret_table",
            "SELECT * FROM ericsson_4g_sector_daily",
            "SELECT * INTO telecom.copy FROM telecom.ericsson_4g_sector_daily",
        ],
    )
    def test_rejects_other_sources(self, sql):
        assert check_tables(sql, ALLOWED)

    def test_validate_against_reports_missing_columns(self, catalog):
        live = {
            t.id: {c for c, _ in t.dimensions} | {m.column for m in t.metrics}
            for t in catalog.tables.values()
        }
        assert catalog.validate_against(live) == []
        live["ericsson_4g_sector_daily"].discard("sector")
        assert catalog.validate_against(live) == [
            "Missing column: telecom.ericsson_4g_sector_daily.sector"
        ]


def test_tables_without_province_filter_by_site_code_prefix(catalog):
    context, _ = catalog.render_context(
        "In 3G, which cells in Esfahan have the highest call drop rate?"
    )
    assert "huawei_cc3_cell_daily=LEFT([elementid1],2)='ES'" in context


class TestInventory:
    def test_4g_cells_use_cell_name_not_province_code_column(self, catalog):
        plan = catalog.inventory_plan("تعداد cell های اصفهان 4G")
        assert "COUNT(DISTINCT [enodeb])" in plan["sql"]  # [enodeb] holds the cell name
        assert "[index]" not in plan["sql"]  # [index] holds the province code
        assert "huawei_cell_info_daily" in plan["sql"]
        assert "ericsson_cell_info_daily" not in plan["sql"]  # Ericsson does not serve Esfahan

    def test_all_technologies_without_filter(self, catalog):
        sql = catalog.inventory_plan("تعداد cell های اصفهان")["sql"]
        for tech in ("'2G'", "'3G'", "'4G'", "'5G'"):
            assert tech in sql
        assert "CONCAT([bsc], '|', [cell])" in sql  # 2G cells are unique per BSC
        assert "LEFT([elementid1], 2) IN ('ES')" in sql  # 3G voice tables use the site prefix

    def test_vendor_and_sector_filters(self, catalog):
        sql = catalog.inventory_plan("how many Nokia 4G sectors in Fars")["sql"]
        assert sql.count("SELECT '4G'") == 1 and "nokia_4g_sector_daily" in sql

    def test_kpi_questions_are_not_inventory(self, catalog):
        assert catalog.inventory_plan("how many cells in Tehran have high drop rate") is None
        assert catalog.inventory_plan("worst cells in Tehran") is None

    def test_footprint_names_serving_vendors(self, catalog):
        line = catalog.footprint_lines(["Esfahan"])[0]
        # Esfahan is Huawei territory; other vendors appear only as a handful of border cells
        assert "4G: Huawei" in line and "Ericsson" not in line


class TestNamingConvention:
    def test_site_and_sector_from_cell_name(self, catalog):
        assert catalog.name_sql("site", "[c]").count("SUBSTRING([c],5,4)") == 1
        assert "SUBSTRING([c],5,5)" in catalog.name_sql("sector", "[c]")

    def test_band_and_carrier_mapping(self, catalog):
        band = catalog.band_sql("[c]")
        assert "WHEN '2L' THEN 'L1800'" in band and "WHEN 'AL' THEN 'L900'" in band
        assert catalog.carrier_sql("[c]").endswith("+ 'F' + SUBSTRING([c],10,1)")

    def test_band_question_filters_lte_band(self, catalog):
        plan = catalog.inventory_plan("تعداد سلول های L1800 تهران")
        assert plan["layer"] == "band"
        assert "IN ('L1800')" in plan["sql"] and "'3G'" not in plan["sql"]

    def test_site_count_uses_site_expression(self, catalog):
        plan = catalog.inventory_plan("تعداد سایت های اصفهان")
        assert plan["entity"] == "sites" and "SUBSTRING([cell],5,4)" in plan["sql"]

    def test_planner_context_explains_naming(self, catalog):
        context, _ = catalog.render_context("worst 4G cells in Tehran")
        assert "never count [index] as cells" in context


class TestMultiVendor:
    def test_tehran_counts_include_all_three_vendors(self, catalog):
        sql = catalog.inventory_plan("تعداد cell های تهران 4G")["sql"]
        for table in ("ericsson_cell_info_daily", "huawei_cell_info_daily", "nokia_cell_info_daily"):
            assert table in sql
        assert sql.count("[province] IN ('Tehran')") == 3

    def test_footprint_lists_tehran_vendors(self, catalog):
        line = catalog.footprint_lines(["Tehran"])[0]
        assert "4G: Ericsson" in line and "Huawei" in line and "Nokia" in line

    def test_which_vendors_question_is_answered_from_inventory(self, catalog):
        plan = catalog.inventory_plan("کدام vendor ها در تهران هستند؟")
        assert plan and plan["entity"] == "cells"
        assert "'Nokia'" in plan["sql"] and "'Ericsson'" in plan["sql"]

    def test_single_vendor_filter_still_applies(self, catalog):
        sql = catalog.inventory_plan("how many Nokia 4G cells in Tehran")["sql"]
        assert "nokia_cell_info_daily" in sql and "ericsson" not in sql


class TestThreeG:
    @pytest.mark.parametrize("question", [
        "تعداد سلول های 3G تهران", "تعداد سل های تری جی تهران", "تعداد سلول های سه جی تهران",
        "RD3 cells count in Tehran",
    ])
    def test_3g_synonyms_select_3g_tables_only(self, catalog, question):
        plan = catalog.inventory_plan(question)
        assert plan and "'3G'" in plan["sql"] and "'4G'" not in plan["sql"]

    def test_cc3_means_3g_voice(self, catalog):
        s = catalog.signals("CC3 drop rate Tehran")
        assert s.technologies == ["3G"] and s.voice

    def test_3g_carrier_uses_u_layer_code(self, catalog):
        plan = catalog.inventory_plan("3G cells per carrier in Tehran")
        assert plan["layer"] == "carrier"
        assert "SUBSTRING([elementid1],3,2) + 'F' + SUBSTRING([elementid1],10,1)" in plan["sql"]
