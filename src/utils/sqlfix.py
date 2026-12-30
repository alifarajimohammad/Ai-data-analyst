"""Fix T-SQL identifier issues (columns starting with a digit)."""

from __future__ import annotations

import re

_SCHEMA_LINE = re.compile(r"^\s*-\s+([^\s:]+):\s")


def columns_from_schema_summary(summary: str) -> list[str]:
    """Extract column names from the introspector's schema summary text."""
    columns: list[str] = []
    for line in summary.splitlines():
        m = _SCHEMA_LINE.match(line)
        if m:
            columns.append(m.group(1))
    return columns


def bracket_digit_columns(sql: str, columns: list[str]) -> str:
    """Wrap bare column names that start with a digit in square brackets.

    T-SQL silently parses ``4G_Total_X`` as literal ``4`` aliased ``G_Total_X``.
    Already-bracketed occurrences are left untouched.
    """
    fixed = sql
    digit_cols = sorted(
        (c for c in columns if c and c[0].isdigit()), key=len, reverse=True
    )
    for col in digit_cols:
        pattern = re.compile(r"(?<![\[\w])" + re.escape(col) + r"(?![\w])", re.IGNORECASE)
        fixed = pattern.sub(f"[{col}]", fixed)
    return fixed
