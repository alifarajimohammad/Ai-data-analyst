"""Excel exporter node: saves the final report + data + charts to .xlsx."""

from __future__ import annotations

from typing import Any

from loguru import logger

from src.graph.state import AnalystState
from src.tools.excel_report import build_excel_report


def create_excel_exporter_node(output_dir: str = "output"):
    """Create an Excel exporter node bound to an output directory."""

    def excel_exporter_node(state: AnalystState) -> dict[str, Any]:
        """Export report, data, and charts into an Excel workbook."""
        if state.query_result.error and not state.report:
            logger.warning("Skipping Excel export: no report generated")
            return {"excel_path": ""}
        try:
            path = build_excel_report(state, output_dir=output_dir)
            return {"excel_path": path}
        except Exception as e:
            logger.error("Excel export failed: {}", e)
            return {"excel_path": "", "errors": [f"Excel export failed: {e}"]}

    return excel_exporter_node
