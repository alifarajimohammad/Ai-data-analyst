"""Tests for greeting detection and SQL digit-column fixes."""

from src.utils.greeting import greeting_reply, is_greeting
from src.utils.language import EN, FA
from src.utils.sqlfix import bracket_digit_columns, columns_from_schema_summary


class TestGreeting:
    def test_english_hello(self):
        assert is_greeting("Hello!", EN)
        assert is_greeting("hi", EN)
        assert is_greeting("good morning", EN)
        assert is_greeting("thanks", EN)

    def test_persian_salam(self):
        assert is_greeting("سلام", FA)
        assert is_greeting("سلام علیکم!", FA)
        assert is_greeting("خوبی؟", FA)
        assert is_greeting("ممنون", FA)

    def test_real_question_not_greeting(self):
        assert not is_greeting("What was the total DL payload on 2026-06-08?", EN)
        assert not is_greeting("میزان کل ترافیک دانلود چقدر بود؟", FA)

    def test_empty_and_long(self):
        assert not is_greeting("", EN)
        assert not is_greeting("hi " * 40, EN)

    def test_replies_are_localized(self):
        assert "How can I help" in greeting_reply(EN)
        assert "چطور می‌تونم" in greeting_reply(FA)


class TestSqlfix:
    SUMMARY = (
        "Database schema 'dbo' (SQL Server):\n\n"
        "Table: IRAN_PS_Province_Daily (3379 rows)\n"
        "  - Date: date NULL\n"
        "  - NE: varchar NULL\n"
        "  - 4G_Total_Data_Traffic_GB_Province: float NULL\n"
        "  - 5G_Downlink_User_Throughput_Mbps_Province: float NULL\n"
        "  - 2G_Payload_Total_Prov: float NULL\n"
    )

    def test_columns_extracted(self):
        cols = columns_from_schema_summary(self.SUMMARY)
        assert "4G_Total_Data_Traffic_GB_Province" in cols
        assert "Date" in cols

    def test_brackets_unbracketed_columns(self):
        cols = columns_from_schema_summary(self.SUMMARY)
        sql = "SELECT Date, NE, 4G_Total_Data_Traffic_GB_Province FROM T"
        fixed = bracket_digit_columns(sql, cols)
        assert "[4G_Total_Data_Traffic_GB_Province]" in fixed
        assert "Date" in fixed

    def test_does_not_double_bracket(self):
        cols = columns_from_schema_summary(self.SUMMARY)
        sql = "SELECT [4G_Total_Data_Traffic_GB_Province] FROM T"
        assert bracket_digit_columns(sql, cols) == sql

    def test_case_insensitive(self):
        cols = ["4G_Total_Data_Traffic_GB_Province"]
        sql = "SELECT 4g_total_data_traffic_gb_province FROM T"
        assert "[4G_Total_Data_Traffic_GB_Province]" in bracket_digit_columns(sql, cols)

    def test_ignores_normal_columns(self):
        cols = columns_from_schema_summary(self.SUMMARY)
        sql = "SELECT Date, NE FROM T WHERE Day = '2026-06-08'"
        assert bracket_digit_columns(sql, cols) == sql
