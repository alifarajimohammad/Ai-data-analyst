"""Readable KPI names in analyst answers, and the NULL-first ranking guard."""

from src.agents.telecom_analyst import null_ranking_problems
from src.graph.state import QueryResult
from src.semantic.kpi_names import column_labels, humanize_text, kpi_label


def test_persian_labels_put_head_noun_first_and_keep_units():
    assert kpi_label("dl_user_throughput_mbps", "fa") == "سرعت دانلود کاربر (Mbps)"
    assert kpi_label("ps_volume_gb", "fa") == "حجم ترافیک دیتا (GB)"
    assert kpi_label("availability_pct", "fa") == "دسترس‌پذیری (%)"
    assert kpi_label("hsdpa_drop_rate_pct", "fa") == "نرخ قطع HSDPA (%)"
    assert kpi_label("avg_cqi", "fa") == "میانگین CQI"
    assert kpi_label("cells_excluded_idle", "fa") == "سلول‌های بی‌ترافیک حذف‌شده"


def test_english_labels():
    assert kpi_label("dl_user_throughput_mbps", "en") == "DL user throughput (Mbps)"
    assert kpi_label("nack_ratio_pct", "en") == "NACK ratio (%)"


def test_entity_ids_are_not_renamed():
    assert kpi_label("GN2U1698A1", "fa") == "GN2U1698A1"
    assert column_labels(["cell"], "fa") == {"cell": "سلول"}


def test_humanize_replaces_columns_and_backticks():
    text = "10 cell پایین‌ترین `dl_user_throughput_mbps`: `GN2U1698A1` (0.12)، با `ps_volume_gb` > 0"
    out = humanize_text(text, ["dl_user_throughput_mbps", "ps_volume_gb"], "fa")
    assert out == "10 سلول پایین‌ترین سرعت دانلود کاربر (Mbps): GN2U1698A1 (0.12)، با حجم ترافیک دیتا (GB) > 0"
    assert "`" not in out


def test_humanize_keeps_numbers_untouched():
    out = humanize_text("availability_pct = 93.889%", ["availability_pct"], "fa")
    assert "93.889%" in out


def _rank(rows):
    return QueryResult(
        sql="SELECT TOP (30) [cell], [tp] FROM x ORDER BY [tp] ASC",
        columns=["cell", "tp"], rows=rows, row_count=len(rows),
    )


def test_null_first_ascending_ranking_is_flagged():
    problems = null_ranking_problems([({"id": "q1"}, _rank([{"cell": "A", "tp": None}, {"cell": "B", "tp": 0.4}]))])
    assert problems and "IS NOT NULL" in problems[0]


def test_clean_or_descending_ranking_is_not_flagged():
    assert null_ranking_problems([({"id": "q1"}, _rank([{"cell": "B", "tp": 0.4}]))]) == []
    desc = _rank([{"cell": "A", "tp": None}]).model_copy(update={"sql": "SELECT * FROM x ORDER BY [tp] DESC"})
    assert null_ranking_problems([({"id": "q1"}, desc)]) == []
