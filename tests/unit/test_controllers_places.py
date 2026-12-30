"""RNC/BSC controllers, voice (Erlang) rankings, data-coverage questions, Persian place names."""

import pytest

from src.graph.state import Intent
from src.semantic.telecom import load_telecom_catalog

RNC_QUESTION = "در R171E کدام ساتهای بیشترین ترافیک ارلانگ را دارند"


@pytest.fixture(scope="module")
def catalog():
    return load_telecom_catalog()


class TestControllers:
    def test_catalog_lists_rncs_and_bscs_with_stored_spellings(self, catalog):
        assert catalog.controllers["R171E"]["technology"] == "3G"
        assert catalog.controllers["R171E"]["vendor"] == "Ericsson"
        # Huawei stores RNCs with a city prefix
        assert catalog.controllers["R612H"]["stored_values"] == ["Ahwaz_R612H"]
        assert catalog.controllers["B044H"]["type"] == "BSC"

    def test_question_signals_controller_voice_and_site_typo(self, catalog):
        s = catalog.signals(RNC_QUESTION)
        assert s.controllers == ["R171E"]
        assert s.technologies == ["3G"] and s.vendors == ["Ericsson"]
        assert "site" in s.grains and s.voice

    def test_rnc_erlang_site_ranking_is_deterministic(self, catalog):
        plan = catalog.ranking_plan(RNC_QUESTION)
        assert plan["measure"] == "voice" and plan["unit"] == "Erlang"
        assert plan["controllers"] == ["R171E"] and plan["technologies"] == ["3G"]
        assert "[elementid] IN ('R171E')" in plan["sql"]
        assert "ericsson_cc3_cell_daily" in plan["sql"] and "[cs_traffic]" in plan["sql"]
        assert "huawei" not in plan["sql"] and "nokia" not in plan["sql"]
        assert "SUBSTRING([elementid1],5,4)" in plan["sql"]  # site from the cell name

    def test_huawei_rnc_filters_with_stored_value(self, catalog):
        plan = catalog.ranking_plan("پرترافیک ترین سلول های R612H از نظر ارلانگ")
        assert "[elementid] IN ('Ahwaz_R612H')" in plan["sql"]


    def test_planner_context_has_controller_filter(self, catalog):
        context, _ = catalog.render_context("نرخ قطع تماس سلول های R612H")
        assert "filter [elementid] IN ('Ahwaz_R612H')" in context


class TestCoverageQuestion:
    @pytest.mark.parametrize("question", [
        "اخرین دیتای موجود در دیتابیس مربوط به چه تاریخی است",
        "آخرین داده‌ها تا چه تاریخی است؟",
        "what is the latest data date in the database",
    ])
    def test_detected(self, catalog, question):
        assert catalog.is_coverage_question(question)

    @pytest.mark.parametrize("question", ["آخرین مقدار ترافیک تهران", "latest traffic of Tehran", RNC_QUESTION])
    def test_kpi_questions_are_not_coverage(self, catalog, question):
        assert not catalog.is_coverage_question(question)

    def test_summary_lists_loaded_days(self, catalog):
        rows = catalog.coverage_summary()
        assert rows and all(r["date_to"] for r in rows)
        assert rows[0]["date_to"] >= rows[-1]["date_to"]


class TestPersianPlaces:
    @pytest.mark.parametrize("name, province", [
        ("قم", "Qom"),
        ("اذربایجان شرقی", "East Azarbaijan"),  # without madda
        ("سیستان", "Sistan Va Baluchestan"),
        ("کهگیلویه", "Kohgiluyeh Va Boyer Ahmad"),
        ("چهارمحال", "Chahar Mahal Va Bakhtiari"),
        ("كرمان", "Kerman"),  # Arabic kaf
    ])
    def test_province_forms(self, catalog, name, province):
        assert catalog.signals(f"ترافیک 4G {name}").provinces == [province]

    @pytest.mark.parametrize("name, city", [
        ("شیراز", "Shiraz (Fars)"),
        ("کرج", "Karaj (Alborz)"),
        ("خرم آباد", "Khoramabad (Lorestan)"),
        ("کاشان", "Kashan (Esfahan)"),
    ])
    def test_cities_stay_cities(self, catalog, name, city):
        s = catalog.signals(f"ترافیک 4G {name}")
        assert s.cities == [city] and s.provinces == []

    def test_named_province_resolves_shared_city_name(self, catalog):
        s = catalog.signals("ترافیک خرم آباد مازندران")
        assert s.cities == ["Khorramabad (Mazandaran)"]

    def test_city_voice_ranking_is_scoped_to_province_with_note(self, catalog):
        plan = catalog.ranking_plan("پرترافیک ترین سایت های ارلانگ شیراز")
        assert plan["province"]["name"] == "Fars"
        assert "no city column" in plan["notes"][0]


class TestSplitPersianNames:
    @pytest.mark.parametrize("text, province", [
        ("cell های کم ترافیک اذر بایجان غربی", "West Azarbaijan"),
        ("ترافیک کرمان شاه", "Kermanshah"),
        ("ترافیک کرمان", "Kerman"),
        ("ترافیک چهار محال", "Chahar Mahal Va Bakhtiari"),
    ])
    def test_split_or_joined_names_match(self, catalog, text, province):
        assert catalog.signals(text).provinces == [province]


    def test_low_traffic_cells_are_ranked_inside_the_province(self, catalog):
        plan = catalog.ranking_plan("cell های کم ترافیک اذر بایجان غربی")
        assert plan["order"] == "ASC" and plan["province"]["name"] == "West Azarbaijan"
        assert "[province] IN ('West Azarbaijan')" in plan["sql"]
