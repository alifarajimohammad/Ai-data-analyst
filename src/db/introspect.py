"""Database schema introspection for SQL Server via INFORMATION_SCHEMA/sys."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.db.connection import DatabasePool


@dataclass
class ColumnInfo:
    name: str
    data_type: str
    is_nullable: bool
    column_default: str | None = None
    is_primary_key: bool = False


@dataclass
class TableInfo:
    schema: str
    name: str
    columns: list[ColumnInfo] = field(default_factory=list)
    row_count_estimate: int = 0


class SchemaIntrospector:
    """Introspect SQL Server schema metadata."""

    def __init__(self, pool: DatabasePool, include_tables: list[str] | None = None) -> None:
        self._pool = pool
        self._include_tables = include_tables or []

    def get_tables(self, schema: str = "dbo") -> list[TableInfo]:
        """Return all tables with columns and row counts."""
        tables: list[TableInfo] = []
        with self._pool.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM INFORMATION_SCHEMA.TABLES
                WHERE table_schema = ? AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """,
                schema,
            )
            table_names = [row[0] for row in cur.fetchall()]
            if self._include_tables:
                allowed = {t.lower() for t in self._include_tables}
                table_names = [t for t in table_names if t.lower() in allowed]

            for tname in table_names:
                table = TableInfo(schema=schema, name=tname)

                cur.execute(
                    """
                    SELECT column_name, data_type, is_nullable, column_default
                    FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE table_schema = ? AND table_name = ?
                    ORDER BY ordinal_position
                    """,
                    schema,
                    tname,
                )
                for row in cur.fetchall():
                    table.columns.append(
                        ColumnInfo(
                            name=row[0],
                            data_type=row[1],
                            is_nullable=row[2] == "YES",
                            column_default=row[3],
                        )
                    )

                # Primary keys
                cur.execute(
                    """
                    SELECT c.name
                    FROM sys.key_constraints kc
                    JOIN sys.index_columns ic
                        ON ic.object_id = kc.parent_object_id
                        AND ic.index_id = kc.unique_index_id
                    JOIN sys.columns c
                        ON c.object_id = ic.object_id
                        AND c.column_id = ic.column_id
                    WHERE kc.parent_object_id = OBJECT_ID(?)
                    """,
                    f"{schema}.{tname}",
                )
                pk_names = {row[0] for row in cur.fetchall()}
                for col in table.columns:
                    col.is_primary_key = col.name in pk_names

                # Row count
                cur.execute(
                    """
                    SELECT SUM(p.rows)
                    FROM sys.partitions p
                    JOIN sys.objects o ON o.object_id = p.object_id
                    WHERE p.index_id IN (0, 1) AND o.object_id = OBJECT_ID(?)
                    """,
                    f"{schema}.{tname}",
                )
                row = cur.fetchone()
                table.row_count_estimate = int(row[0]) if row and row[0] else 0

                tables.append(table)

        return tables

    def get_schema_summary(self, schema: str = "dbo") -> str:
        """Return a text summary of the database schema suitable for LLM context."""
        tables = self.get_tables(schema)
        lines: list[str] = [f"Database schema '{schema}' (SQL Server):\n"]
        for t in tables:
            lines.append(f"Table: {t.name} ({t.row_count_estimate} rows)")
            for c in t.columns:
                pk = " [PK]" if c.is_primary_key else ""
                nullable = " NULL" if c.is_nullable else " NOT NULL"
                lines.append(f"  - {c.name}: {c.data_type}{nullable}{pk}")
            # Low-cardinality name columns: expose actual values so the LLM
            # filters with exact strings (e.g. NE = 'Tehran', not 'تهران')
            for c in t.columns:
                if c.name in ("NE", "PROVINCE", "Province") and c.data_type in (
                    "varchar", "nvarchar", "char", "nchar",
                ):
                    try:
                        vals = self.get_sample_values(t.name, c.name, limit=60, schema=schema)
                        names = [str(v) for v in vals if v is not None]
                        if names and len(names) <= 60:
                            lines.append(
                                f"  Values of {c.name} (use EXACTLY as written): "
                                + ", ".join(sorted(names))
                            )
                    except Exception:
                        pass
            lines.append("")
        return "\n".join(lines)

    def get_sample_values(
        self, table: str, column: str, limit: int = 10, schema: str = "dbo"
    ) -> list[Any]:
        """Return sample distinct values from a column."""
        with self._pool.cursor() as cur:
            cur.execute(
                f"SELECT DISTINCT TOP (?) [{column}] FROM [{schema}].[{table}]",  # noqa: S608
                limit,
            )
            return [row[0] for row in cur.fetchall()]
