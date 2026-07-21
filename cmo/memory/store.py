import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class MemoryHit:
    content: str
    role: str
    session_summary: str | None
    session_date: str


@dataclass
class SessionInfo:
    id: str
    channel: str
    user_id: str
    started_at: str
    summary: str | None = None
    tool_count: int = 0


class MemoryStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(db_path))
        self.db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                channel TEXT NOT NULL,
                user_id TEXT NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                summary TEXT,
                tool_count INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES sessions(id),
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                tool_name TEXT,
                tool_input TEXT,
                tool_output TEXT
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
                content,
                content='messages',
                content_rowid='id'
            );

            CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
                INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
            END;

            CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
                INSERT INTO messages_fts(messages_fts, rowid, content)
                    VALUES('delete', old.id, old.content);
            END;

            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                fact TEXT NOT NULL,
                source_session TEXT,
                created_at TEXT NOT NULL
            );
        """)

    def create_session(self, channel: str, user_id: str) -> SessionInfo:
        session = SessionInfo(
            id=str(uuid.uuid4()),
            channel=channel,
            user_id=user_id,
            started_at=datetime.now(timezone.utc).isoformat(),
        )
        self.db.execute(
            "INSERT INTO sessions (id, channel, user_id, started_at) VALUES (?, ?, ?, ?)",
            (session.id, session.channel, session.user_id, session.started_at),
        )
        self.db.commit()
        return session

    def save_message(
        self,
        session_id: str,
        role: str,
        content: str,
        tool_name: str | None = None,
        tool_input: dict | None = None,
        tool_output: str | None = None,
    ):
        self.db.execute(
            "INSERT INTO messages (session_id, role, content, timestamp, tool_name, tool_input, tool_output) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                role,
                content,
                datetime.now(timezone.utc).isoformat(),
                tool_name,
                json.dumps(tool_input) if tool_input else None,
                tool_output,
            ),
        )
        self.db.commit()

    def end_session(self, session_id: str, summary: str | None = None, tool_count: int = 0):
        self.db.execute(
            "UPDATE sessions SET ended_at = ?, summary = ?, tool_count = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), summary, tool_count, session_id),
        )
        self.db.commit()

    def recall(self, query: str, limit: int = 5) -> list[MemoryHit]:
        """FTS5 search over past messages."""
        try:
            rows = self.db.execute(
                "SELECT m.content, m.role, s.summary, s.started_at "
                "FROM messages_fts f "
                "JOIN messages m ON f.rowid = m.id "
                "JOIN sessions s ON m.session_id = s.id "
                "WHERE messages_fts MATCH ? "
                "ORDER BY rank LIMIT ?",
                (query, limit),
            ).fetchall()
            return [
                MemoryHit(
                    content=row["content"],
                    role=row["role"],
                    session_summary=row["summary"],
                    session_date=row["started_at"],
                )
                for row in rows
            ]
        except Exception:
            return []

    def get_session_messages(self, session_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT role, content, tool_name, tool_input, tool_output "
            "FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_recent_sessions(self, limit: int = 10) -> list[SessionInfo]:
        rows = self.db.execute(
            "SELECT id, channel, user_id, started_at, summary, tool_count "
            "FROM sessions ORDER BY started_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            SessionInfo(**dict(row))
            for row in rows
        ]

    def save_profile_fact(self, user_id: str, fact: str, source_session: str | None = None):
        self.db.execute(
            "INSERT INTO profile (user_id, fact, source_session, created_at) VALUES (?, ?, ?, ?)",
            (user_id, fact, source_session, datetime.now(timezone.utc).isoformat()),
        )
        self.db.commit()

    def get_profile_facts(self, user_id: str) -> list[str]:
        rows = self.db.execute(
            "SELECT fact FROM profile WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [row["fact"] for row in rows]
