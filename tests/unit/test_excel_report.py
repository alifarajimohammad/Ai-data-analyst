"""Tests for the Excel report builder and SQL validator."""

from pathlib import Path

from src.graph.state import AnalysisPlan, AnalystState, ChartArtifact, QueryResult
from src.tools.db_query import validate_readonly_sql
from src.tools.excel_report import build_excel_report


def _state(language: str = "en") -> AnalystState:
    return AnalystState(
        question="Top sectors by payload",
        language=language,
        plan=AnalysisPlan(question="Top sectors by payload", analysis_type="ranking"),
        query_result=QueryResult(
            sql="SELECT TOP 5 SECTOR, SUM(Total_DL_Payload_GB) AS payload "
            "FROM TH_E_LTE_Sec_Counter_Hourly GROUP BY SECTOR ORDER BY payload DESC",
            columns=["SECTOR", "payload"],
            rows=[
                {"SECTOR": "TH1602B", "payload": 1234.5},
                {"SECTOR": "TH2020C", "payload": 987.6},
                {"SECTOR": "TH2951C", "payload": 654.3},
            ],
            row_count=3,
        ),
        charts=[ChartArtifact(chart_type="bar", title="Payload by sector")],
        report="**Executive Summary**\nTop sector was TH1602B.\n\n**Key Findings**\n- payload 1234.5 GB",
    )


class TestBuildExcelReport:
    def test_creates_xlsx_english(self, tmp_path):
        path = build_excel_report(_state("en"), output_dir=str(tmp_path))
        assert Path(path).exists()
        assert path.endswith(".xlsx")

        import openpyxl

        wb = openpyxl.load_workbook(path)
        assert "Report" in wb.sheetnames
        assert "Data" in wb.sheetnames
        assert "Charts" in wb.sheetnames
        data = wb["Data"]
        assert data.cell(row=1, column=1).value == "SECTOR"
        assert data.cell(row=2, column=1).value == "TH1602B"

    def test_creates_xlsx_persian_rtl(self, tmp_path):
        state = _state("fa")
        state.question = "سکتورهای برتر از نظر ترافیک"
        path = build_excel_report(state, output_dir=str(tmp_path))
        assert Path(path).exists()

        import openpyxl

        wb = openpyxl.load_workbook(path)
        assert "گزارش" in wb.sheetnames
        assert wb["گزارش"].sheet_view.rightToLeft is True


class TestValidateReadonlySql:
    def test_allows_select(self):
        assert validate_readonly_sql("SELECT TOP 10 * FROM t") is None

    def test_allows_cte(self):
        assert validate_readonly_sql("WITH c AS (SELECT 1) SELECT * FROM c") is None

    def test_blocks_drop(self):
        assert "Forbidden" in validate_readonly_sql("SELECT 1; DROP TABLE t")

    def test_blocks_insert(self):
        assert "Only SELECT" in validate_readonly_sql("INSERT INTO t VALUES (1)")

    def test_comment_is_stripped_before_validation(self):
        # Comment content is removed, so this validates as plain SELECT
        assert validate_readonly_sql("SELECT 1 /* ; DROP TABLE t */") is None

    def test_blocks_exec(self):
        assert validate_readonly_sql("EXEC xp_cmdshell 'dir'") is not None

    def test_strips_trailing_semicolon(self):
        assert validate_readonly_sql("SELECT 1;") is None
