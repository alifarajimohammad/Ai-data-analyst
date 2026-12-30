"""SQL Server persistence for multi-turn analysis sessions."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from src.db.connection import DatabasePool


class ConversationStore:
    """Persist application-owned sessions without mixing them with telecom source tables."""

    def __init__(self, pool: DatabasePool) -> None:
        self.pool = pool

    def ensure_schema(self) -> None:
        statements = (
            """
            IF OBJECT_ID('dbo.app_analysis_sessions', 'U') IS NULL
            CREATE TABLE dbo.app_analysis_sessions (
                session_id NVARCHAR(100) NOT NULL PRIMARY KEY,
                user_id NVARCHAR(200) NOT NULL,
                title NVARCHAR(500) NOT NULL,
                status NVARCHAR(30) NOT NULL DEFAULT 'active',
                created_at DATETIME2 NOT NULL,
                updated_at DATETIME2 NOT NULL
            )
            """,
            """
            IF OBJECT_ID('dbo.app_analysis_messages', 'U') IS NULL
            CREATE TABLE dbo.app_analysis_messages (
                message_id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID() PRIMARY KEY,
                session_id NVARCHAR(100) NOT NULL,
                role NVARCHAR(20) NOT NULL,
                content NVARCHAR(MAX) NOT NULL,
                intent_json NVARCHAR(MAX) NULL,
                result_json NVARCHAR(MAX) NULL,
                created_at DATETIME2 NOT NULL,
                CONSTRAINT FK_app_messages_session FOREIGN KEY (session_id)
                    REFERENCES dbo.app_analysis_sessions(session_id)
            )
            """,
        )
        with self.pool.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)

    def save_turn(
        self,
        session_id: str,
        user_id: str,
        question: str,
        result: dict[str, Any],
    ) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        intent_json = json.dumps(result.get("intent") or {}, ensure_ascii=False, default=str)
        result_json = json.dumps(result, ensure_ascii=False, default=str)
        with self.pool.cursor() as cursor:
            cursor.execute(
                """
                IF EXISTS (SELECT 1 FROM dbo.app_analysis_sessions WHERE session_id = ?)
                    UPDATE dbo.app_analysis_sessions SET updated_at = ? WHERE session_id = ?
                ELSE
                    INSERT INTO dbo.app_analysis_sessions
                        (session_id, user_id, title, status, created_at, updated_at)
                    VALUES (?, ?, ?, 'active', ?, ?)
                """,
                session_id, now, session_id,
                session_id, user_id, question[:500], now, now,
            )
            cursor.execute(
                """INSERT INTO dbo.app_analysis_messages
                    (session_id, role, content, created_at)
                    VALUES (?, 'user', ?, ?)""",
                session_id, question, now,
            )
            cursor.execute(
                """INSERT INTO dbo.app_analysis_messages
                    (session_id, role, content, intent_json, result_json, created_at)
                    VALUES (?, 'assistant', ?, ?, ?, ?)""",
                session_id, str(result.get("report") or ""), intent_json, result_json, now,
            )

    def sessions(self, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
        rows, _ = self.pool.execute_query(
            """SELECT TOP (?) session_id, title, status, created_at, updated_at
            FROM dbo.app_analysis_sessions WHERE user_id = ? ORDER BY updated_at DESC""",
            (limit, user_id),
            max_rows=limit,
        )
        return rows

    def messages(self, session_id: str, user_id: str) -> list[dict[str, Any]]:
        rows, _ = self.pool.execute_query(
            """SELECT m.role, m.content, m.intent_json, m.result_json, m.created_at
            FROM dbo.app_analysis_messages m
            JOIN dbo.app_analysis_sessions s ON s.session_id = m.session_id
            WHERE m.session_id = ? AND s.user_id = ? ORDER BY m.created_at, m.message_id""",
            (session_id, user_id),
            max_rows=200,
        )
        for row in rows:
            for field in ("intent_json", "result_json"):
                if row.get(field):
                    row[field.removesuffix("_json")] = json.loads(row.pop(field))
        return rows
