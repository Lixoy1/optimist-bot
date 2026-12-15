"""SQLite persistence for NOCTURNE: chat context, private profiles and guide index."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any


class SQLiteStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(path))
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self._create_schema()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                thread_id INTEGER NOT NULL DEFAULT 0,
                user_id INTEGER,
                role TEXT NOT NULL CHECK(role IN ('user','assistant','system')),
                author TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_chat_created
                ON messages(chat_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS players (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                server TEXT,
                region TEXT,
                level INTEGER,
                profile_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL,
                PRIMARY KEY(chat_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS easter_egg_state (
                chat_id INTEGER PRIMARY KEY,
                state_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS knowledge_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                source TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'guide',
                updated_at REAL NOT NULL,
                UNIQUE(source, title)
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                title, body, source, category,
                tokenize='unicode61 remove_diacritics 2'
            );
            """
        )
        # Migrate databases created by earlier NOCTURNE prototypes.
        message_columns = {
            str(row["name"])
            for row in self.connection.execute("PRAGMA table_info(messages)").fetchall()
        }
        if "thread_id" not in message_columns:
            self.connection.execute(
                "ALTER TABLE messages ADD COLUMN thread_id INTEGER NOT NULL DEFAULT 0"
            )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_chat_thread_created "
            "ON messages(chat_id, thread_id, created_at DESC)"
        )
        self.connection.commit()

    def add_message(
        self,
        chat_id: int,
        role: str,
        content: str,
        *,
        user_id: int | None = None,
        author: str = "",
        thread_id: int | None = None,
        keep: int = 500,
    ) -> None:
        thread = int(thread_id or 0)
        self.connection.execute(
            "INSERT INTO messages(chat_id,thread_id,user_id,role,author,content,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (chat_id, thread, user_id, role, author[:100], content[:6000], time.time()),
        )
        self.connection.execute(
            """
            DELETE FROM messages
            WHERE chat_id=? AND thread_id=? AND id NOT IN (
                SELECT id FROM messages WHERE chat_id=? AND thread_id=?
                ORDER BY created_at DESC, id DESC LIMIT ?
            )
            """,
            (chat_id, thread, chat_id, thread, keep),
        )
        self.connection.commit()

    def recent_messages(
        self,
        chat_id: int,
        limit: int = 18,
        *,
        thread_id: int | None = None,
    ) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT role,author,content,created_at,user_id,thread_id FROM messages "
            "WHERE chat_id=? AND thread_id=? ORDER BY created_at DESC,id DESC LIMIT ?",
            (chat_id, int(thread_id or 0), limit),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def get_egg_state(self, chat_id: int) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT state_json FROM easter_egg_state WHERE chat_id=?", (chat_id,)
        ).fetchone()
        if not row:
            return {}
        try:
            value = json.loads(row["state_json"])
            return value if isinstance(value, dict) else {}
        except (ValueError, TypeError):
            return {}

    def save_egg_state(self, chat_id: int, state: dict[str, Any]) -> None:
        self.connection.execute(
            """
            INSERT INTO easter_egg_state(chat_id,state_json,updated_at) VALUES(?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET
                state_json=excluded.state_json, updated_at=excluded.updated_at
            """,
            (chat_id, json.dumps(state, ensure_ascii=False), time.time()),
        )
        self.connection.commit()

    def save_player_profile(
        self,
        chat_id: int,
        user_id: int,
        display_name: str,
        *,
        server: str | None = None,
        region: str | None = None,
        level: int | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO players(chat_id,user_id,display_name,server,region,level,profile_json,updated_at)
            VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(chat_id,user_id) DO UPDATE SET
                display_name=excluded.display_name,
                server=COALESCE(excluded.server,players.server),
                region=COALESCE(excluded.region,players.region),
                level=COALESCE(excluded.level,players.level),
                profile_json=excluded.profile_json,
                updated_at=excluded.updated_at
            """,
            (
                chat_id, user_id, display_name[:100], server, region, level,
                json.dumps(extra or {}, ensure_ascii=False), time.time(),
            ),
        )
        self.connection.commit()

    def get_player_profile(self, chat_id: int, user_id: int) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM players WHERE chat_id=? AND user_id=?", (chat_id, user_id)
        ).fetchone()
        return dict(row) if row else None

    def index_document(self, title: str, body: str, source: str, category: str = "guide") -> None:
        existing = self.connection.execute(
            "SELECT id FROM knowledge_documents WHERE source=? AND title=?", (source, title)
        ).fetchone()
        if existing:
            doc_id = int(existing["id"])
            self.connection.execute("DELETE FROM knowledge_fts WHERE rowid=?", (doc_id,))
            self.connection.execute(
                "UPDATE knowledge_documents SET body=?,category=?,updated_at=? WHERE id=?",
                (body, category, time.time(), doc_id),
            )
        else:
            cursor = self.connection.execute(
                "INSERT INTO knowledge_documents(title,body,source,category,updated_at) VALUES(?,?,?,?,?)",
                (title, body, source, category, time.time()),
            )
            doc_id = int(cursor.lastrowid)
        self.connection.execute(
            "INSERT INTO knowledge_fts(rowid,title,body,source,category) VALUES(?,?,?,?,?)",
            (doc_id, title, body, source, category),
        )
        self.connection.commit()

    def search_documents(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        import re

        terms = re.findall(r"[\w-]+", query.lower(), flags=re.UNICODE)[:10]
        if not terms:
            return []
        expression = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
        try:
            rows = self.connection.execute(
                """
                SELECT d.title,d.body,d.source,d.category,d.updated_at
                FROM knowledge_fts f JOIN knowledge_documents d ON d.id=f.rowid
                WHERE knowledge_fts MATCH ?
                ORDER BY bm25(knowledge_fts) LIMIT ?
                """,
                (expression, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if rows:
            return [dict(row) for row in rows]
        like = "%" + "%".join(terms[:3]) + "%"
        rows = self.connection.execute(
            "SELECT title,body,source,category,updated_at FROM knowledge_documents "
            "WHERE lower(title || ' ' || body) LIKE ? ORDER BY updated_at DESC LIMIT ?",
            (like, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_sources(self, limit: int = 30) -> list[str]:
        rows = self.connection.execute(
            "SELECT DISTINCT source FROM knowledge_documents ORDER BY source LIMIT ?", (limit,)
        ).fetchall()
        return [str(row["source"]) for row in rows]

    def close(self) -> None:
        self.connection.close()
