"""Excel report generation with embedded native charts (xlsxwriter)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

from src.graph.state import AnalystState

_MAX_CHART_ROWS = 60


def _is_numeric(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, (str,)):
        try:
            float(value.replace(",", ""))
            return True
        except ValueError:
            return False
    return False


def _column_series(rows: list[dict], column: str) -> list[Any]:
    return [row.get(column) for row in rows]


def _numeric_columns(rows: list[dict], columns: list[str]) -> list[str]:
    if not rows:
        return []
    return [c for c in columns if _is_numeric(rows[0].get(c))]


def _category_columns(rows: list[dict], columns: list[str]) -> list[str]:
    if not rows:
        return []
    return [c for c in columns if not _is_numeric(rows[0].get(c))]


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        return float(str(value).replace(",", ""))
    except (ValueError, TypeError):
        return None


def _write_report_sheet(workbook, state: AnalystState) -> None:
    """Write the narrative report sheet."""
    rtl = state.language == "fa"
    ws = workbook.add_worksheet("Report" if not rtl else "گزارش")
    if rtl:
        ws.right_to_left()

    title_fmt = workbook.add_format(
        {"bold": True, "font_size": 16, "font_name": "Vazirmatn"}
    )
    heading_fmt = workbook.add_format(
        {"bold": True, "font_size": 12, "font_color": "#0C447C", "font_name": "Vazirmatn"}
    )
    body_fmt = workbook.add_format(
        {"text_wrap": True, "valign": "top", "font_name": "Vazirmatn"}
    )
    label_fmt = workbook.add_format({"bold": True, "font_name": "Vazirmatn"})

    ws.set_column(0, 0, 110)
    row = 0
    ws.write(row, 0, "AI Data Analyst Report" if not rtl else "گزارش تحلیلگر داده", title_fmt)
    row += 2
    ws.write(row, 0, "Question:" if not rtl else "سوال:", label_fmt)
    ws.write(row, 1, state.question, body_fmt)
    row += 1
    ws.write(row, 0, "Generated:" if not rtl else "تاریخ تولید:", label_fmt)
    ws.write_string(row, 1, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    row += 1
    ws.write(row, 0, "SQL:" if not rtl else "کوئری SQL:", label_fmt)
    ws.write(row, 1, state.query_result.sql, body_fmt)
    row += 1
    ws.write(row, 0, "Rows:" if not rtl else "تعداد ردیف:", label_fmt)
    ws.write_number(row, 1, state.query_result.row_count)
    row += 2

    # Render markdown-ish report line by line
    for line in state.report.splitlines():
        text = line.rstrip()
        if not text:
            row += 1
            continue
        stripped = text.lstrip()
        if stripped.startswith("#"):
            ws.write(row, 0, re.sub(r"^#+\s*", "", stripped), heading_fmt)
        elif re.match(r"^\*\*.+\*\*$", stripped.strip()):
            ws.write(row, 0, stripped.strip().strip("*"), heading_fmt)
        else:
            clean = re.sub(r"\*\*(.+?)\*\*", r"\1", stripped)
            ws.write(row, 0, clean, body_fmt)
        row += 1


def _write_data_sheet(workbook, state: AnalystState) -> tuple[int, int]:
    """Write query results; returns (header_row, first_data_row) - 0-based rows."""
    ws = workbook.add_worksheet("Data")
    columns = state.query_result.columns
    rows = state.query_result.rows

    header_fmt = workbook.add_format(
        {"bold": True, "bg_color": "#0C447C", "font_color": "white", "border": 1}
    )
    num_fmt = workbook.add_format({"num_format": "#,##0.####"})
    text_fmt = workbook.add_format({})

    for c, name in enumerate(columns):
        ws.write(0, c, name, header_fmt)
        width = max(12, min(30, len(str(name)) + 4))
        ws.set_column(c, c, width)

    for r, row in enumerate(rows, start=1):
        for c, name in enumerate(columns):
            value = row.get(name)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                ws.write_number(r, c, float(value), num_fmt)
            elif value is None:
                ws.write_blank(r, c, None, text_fmt)
            else:
                ws.write_string(r, c, str(value), text_fmt)

    if rows:
        ws.autofilter(0, 0, len(rows), max(0, len(columns) - 1))
    ws.freeze_panes(1, 0)
    return 0, 1


def _write_charts_sheet(workbook, state: AnalystState, data_sheet: str) -> int:
    """Create native Excel charts linked to the Data sheet. Returns charts written."""
    ws = workbook.add_worksheet("Charts")
    if state.language == "fa":
        ws.right_to_left()

    columns = state.query_result.columns
    rows = state.query_result.rows
    if not rows or len(rows) < 2 or not columns:
        ws.write(0, 0, "No data available for charts." if state.language != "fa"
                 else "داده‌ای برای نمودار موجود نیست.")
        return 0

    numeric_cols = _numeric_columns(rows, columns)
    category_cols = _category_columns(rows, columns)
    if not numeric_cols:
        ws.write(0, 0, "No numeric columns available for charts.")
        return 0

    n = min(len(rows), _MAX_CHART_ROWS)
    cat_col = category_cols[0] if category_cols else columns[0]

    # Map chart types requested by the visualizer
    requested = [c.chart_type for c in state.charts] or ["bar", "line"]
    titles = [c.title for c in state.charts]

    chart_specs: list[tuple[str, str]] = []  # (chart_type, value_column)
    for ctype in requested:
        for vcol in numeric_cols:
            if (ctype, vcol) not in chart_specs:
                chart_specs.append((ctype, vcol))
                break

    charts_written = 0
    col_index = {name: i for i, name in enumerate(columns)}
    cat_idx = col_index[cat_col]

    for i, (ctype, vcol) in enumerate(chart_specs[:4]):
        val_idx = col_index[vcol]
        title = titles[i] if i < len(titles) and titles[i] else f"{vcol} by {cat_col}"
        if ctype == "pie":
            if n > 12:
                continue
            chart = workbook.add_chart({"type": "pie"})
        elif ctype == "line":
            chart = workbook.add_chart({"type": "line"})
        elif ctype == "scatter":
            chart = workbook.add_chart({"type": "scatter"})
        else:
            chart = workbook.add_chart({"type": "column"})

        chart.add_series(
            {
                "name": vcol,
                "categories": [data_sheet, 1, cat_idx, n, cat_idx],
                "values": [data_sheet, 1, val_idx, n, val_idx],
            }
        )
        chart.set_title({"name": title})
        chart.set_size({"width": 640, "height": 380})
        chart.set_legend({"none": ctype != "pie"})
        anchor_col = (i % 2) * 7
        anchor_row = (i // 2) * 20
        ws.insert_chart(anchor_row, anchor_col, chart)
        charts_written += 1

    if charts_written == 0:
        ws.write(0, 0, "No suitable chart could be built.")
    return charts_written


def build_excel_report(state: AnalystState, output_dir: str = "output") -> str:
    """Build an .xlsx report (report + data + charts) and return its path."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = out / f"report_{stamp}.xlsx"

    import xlsxwriter

    workbook = xlsxwriter.Workbook(str(path), {"constant_memory": False})
    _write_report_sheet(workbook, state)
    _, _ = _write_data_sheet(workbook, state)
    _write_charts_sheet(workbook, state, "Data")
    workbook.close()

    logger.info("Excel report saved to {}", path)
    return str(path)
