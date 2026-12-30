"""Semantic KPI routing: province / national questions go to province tables (semantic/kpi_routing.yaml)."""

import pytest

from src.semantic.routing import load_routing
from src.semantic.telecom import load_telecom_catalog
from src.tools.telecom_toolkit import TelecomToolkit


@pytest.fixture(scope="module")
def routing():
    return load_routing()


def test_mci_province_throughput_routes_to_province_tables(routing):
    routes = routing.match("میتونی median تروپوت 4G استانهای ایران رو برای همراه بگی", {"user_throughput"})
    assert [r.kpi for r in routes] == ["MCI 4G DL user throughput"]
    assert [s.table for s in routes[0].sources] == ["telecom.operator_compare_daily", "dbo.IRAN_PS_Province_Daily"]


@pytest.mark.parametrize("question", [
    "throughput سکتورهای تهران",              # sectors asked
    "4G throughput of Huawei in Tehran province",  # vendor split asked
    "تروپوت 4G شهر مشهد",                     # city asked
])
def test_detail_questions_are_not_routed(routing, question):
    assert routing.match(question, {"user_throughput"}) == []


def test_operator_words(routing):
    assert routing.operators_in("تروپوت استان‌ها") == {"MCI"}  # no operator named
    assert routing.operators_in("ترافیک صوتی همراه با ایرانسل") == {"MTN Irancell"}  # "همراه با" = "with"
    assert routing.operators_in("پیلود ایرانسل و همراه اول") == {"MTN Irancell", "MCI"}


def test_voice_and_payload_routes_are_separate(routing):
    voice = routing.match("ترافیک صوتی همراه اول در کشور", {"traffic_volume"})
    data = routing.match("پیلود همراه اول در کشور", {"traffic_volume"})
    assert [r.kpi for r in voice] == ["MCI CS voice traffic"]
    assert [r.kpi for r in data] == ["MCI total data payload"]


def test_search_prints_routing_and_ranks_sector_tables_down():
    tk = TelecomToolkit(None, load_telecom_catalog())
    text = tk.search_kpis("میانه تروپوت 4G استان‌های ایران برای همراه")
    assert text.startswith("SOURCE ROUTING") and "[mci_dl_thr_mbps]" in text
    first_table = text.split("\n## ", 1)[1].split(" ", 1)[0]
    assert "sector" not in first_table and "cell" not in first_table


def test_a_named_province_is_province_level(routing):
    assert routing.is_province_level("throughput 4G ایرانسل در فارس", province_named=True)
    assert not routing.is_province_level("throughput in Isfahan city", province_named=True)  # city asked


def test_search_prints_table_cards_with_recipes():
    tk = TelecomToolkit(None, load_telecom_catalog())
    text = tk.search_kpis("throughput 4G ایرانسل در فارس")
    assert "TABLE CARD telecom.operator_compare_daily" in text and "TABLE CARD telecom.mtn_province_daily" in text
    assert "SQL weighted 4G throughput (Mbps)" in text
