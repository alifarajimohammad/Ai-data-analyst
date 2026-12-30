"""Database query tool for executing read-only SQL against SQL Server."""

from __future__ import annotations

import re
from typing import Any

from langchain_core.tools import tool
from loguru import logger

from src.db.connection import DatabasePool

_FORBIDDEN = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "GRANT", "REVOKE", "EXEC", "EXECUTE", "MERGE", "BACKUP", "RESTORE",
    "WAITFOR", "OPENROWSET", "OPENDATASOURCE", "SHUTDOWN",
}
_COMMENT_RE = re.compile(r"/\*.*?\*/|--[^\n]*", re.DOTALL)


def validate_readonly_sql(sql: str) -> str | None:
    """Return an error message if the SQL is not a safe read-only SELECT, else None."""
    cleaned = _COMMENT_RE.sub(" ", sql).strip().rstrip(";").strip()
    if not cleaned:
        return "Empty SQL statement."

    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        return "Only SELECT and WITH (CTE) statements are allowed."

    # Reject system proc invocation / dangerous tokens as words
    tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", upper))
    bad = tokens & _FORBIDDEN
    if bad:
        return f"Forbidden SQL keywords detected: {bad}"
    if re.search(r"\b(XP_|SP_)\w+", upper):
        return "System procedure calls are not allowed."

    # Reject multiple statements (semicolon followed by more SQL)
    if ";" in cleaned:
        return "Multiple SQL statements are not allowed."

    return None


def create_db_query_tool(pool: DatabasePool, max_rows: int = 10_000):
    """Create a db_query tool bound to a specific pool."""

    @tool
    def db_query_tool(sql: str) -> dict[str, Any]:
        """Execute a read-only SQL query against the database.

        Args:
            sql: The SQL query to execute. Must be a SELECT statement.

        Returns:
            Dictionary with 'columns', 'rows', and 'row_count'.
        """
        error = validate_readonly_sql(sql)
        if error:
            return {"error": error}

        sql_stripped = sql.strip().rstrip(";")
        try:
            rows, columns = pool.execute_query(sql_stripped, max_rows=max_rows)
            logger.info("Query executed: {} rows returned", len(rows))
            return {
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
            }
        except Exception as e:
            logger.error("Query failed: {}", str(e))
            return {"error": str(e)}

    return db_query_tool
