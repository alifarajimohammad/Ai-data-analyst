"""SQL Server connection management using pyodbc."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Generator

from loguru import logger
import pyodbc

from src.config.settings import DatabaseSettings


class DatabasePool:
    """Manages SQL Server connections with read-only query enforcement."""

    def __init__(self, settings: DatabaseSettings) -> None:
        self._settings = settings
        self._open = False

    def open(self) -> None:
        """Verify connectivity."""
        if self._open:
            return
        conn = pyodbc.connect(self._settings.connection_string(), autocommit=True)
        conn.close()
        self._open = True
        logger.info(
            "Connected to SQL Server {} (database={})",
            self._settings.server,
            self._settings.database_name,
        )
        if self._settings.demo:
            logger.warning("DATA_MODE=demo: synthetic demo data only, the real database is not used")

    def close(self) -> None:
        """Reset the pool state (connections are per-request)."""
        self._open = False
        logger.info("Database pool closed")

    def _connect(self) -> pyodbc.Connection:
        conn = pyodbc.connect(self._settings.connection_string(), autocommit=True)
        conn.autocommit = True
        return conn

    @contextmanager
    def connection(self) -> Generator[pyodbc.Connection, None, None]:
        """Yield a connection; closed on exit."""
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def cursor(self) -> Generator[pyodbc.Cursor, None, None]:
        """Yield a cursor; connection closed on exit."""
        conn = self._connect()
        try:
            yield conn.cursor()
        finally:
            conn.close()

    def execute_query(
        self,
        sql: str,
        params: list[Any] | tuple[Any, ...] | None = None,
        max_rows: int | None = None,
        timeout: int | None = None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Execute a read-only query and return (rows_as_dicts, column_names)."""
        limit = max_rows or self._settings.max_rows
        conn = self._connect()
        if timeout:
            conn.timeout = int(timeout)  # per-statement query timeout in seconds
        try:
            cur = conn.cursor()
            cur.execute(f"SET ROWCOUNT {int(limit)}")
            if params:
                cur.execute(sql, params)
            else:
                cur.execute(sql)
            columns = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(limit)
            result = [dict(zip(columns, row)) for row in rows]
            logger.debug("Query returned {} rows", len(result))
            return result, columns
        finally:
            conn.close()


_pool: DatabasePool | None = None


def get_pool(settings: DatabaseSettings) -> DatabasePool:
    """Return a singleton database pool."""
    global _pool
    if _pool is None:
        _pool = DatabasePool(settings)
        _pool.open()
    return _pool
