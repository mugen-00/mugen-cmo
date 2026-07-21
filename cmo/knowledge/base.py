"""Knowledge Base — Layer 2 of the CMO architecture.

Stores accumulated marketing intelligence across engagements.
Each entry follows: Insight, Context, Evidence, Confidence, Applicable When, Contradicts.
"""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from cmo.config import Settings


@dataclass
class KBEntry:
    id: str
    category: str  # market_intel, strategic_patterns, engagement_learnings, framework
    insight: str
    context: str
    evidence: str
    confidence: str  # high, medium, low
    applicable_when: str
    contradicts: str
    created_at: str
    updated_at: str


class KnowledgeBase:
    CATEGORIES = [
        "market_intel",
        "strategic_patterns",
        "engagement_learnings",
        "framework",
        "competitor_intel",
        "founder_pov",
        "copy_practice",
    ]

    def __init__(self, settings: Settings):
        self.db_path = settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.db_path))
        self.db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS knowledge (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                insight TEXT NOT NULL,
                context TEXT NOT NULL DEFAULT '',
                evidence TEXT NOT NULL DEFAULT '',
                confidence TEXT NOT NULL DEFAULT 'medium',
                applicable_when TEXT NOT NULL DEFAULT '',
                contradicts TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                insight, context, evidence, applicable_when,
                content='knowledge',
                content_rowid='rowid'
            );

            CREATE TRIGGER IF NOT EXISTS kb_ai AFTER INSERT ON knowledge BEGIN
                INSERT INTO knowledge_fts(rowid, insight, context, evidence, applicable_when)
                VALUES (new.rowid, new.insight, new.context, new.evidence, new.applicable_when);
            END;

            CREATE TRIGGER IF NOT EXISTS kb_ad AFTER DELETE ON knowledge BEGIN
                INSERT INTO knowledge_fts(knowledge_fts, rowid, insight, context, evidence, applicable_when)
                VALUES ('delete', old.rowid, old.insight, old.context, old.evidence, old.applicable_when);
            END;

            CREATE TRIGGER IF NOT EXISTS kb_au AFTER UPDATE ON knowledge BEGIN
                INSERT INTO knowledge_fts(knowledge_fts, rowid, insight, context, evidence, applicable_when)
                VALUES ('delete', old.rowid, old.insight, old.context, old.evidence, old.applicable_when);
                INSERT INTO knowledge_fts(rowid, insight, context, evidence, applicable_when)
                VALUES (new.rowid, new.insight, new.context, new.evidence, new.applicable_when);
            END;
        """)

    def add_entry(
        self,
        insight: str,
        category: str = "strategic_patterns",
        context: str = "",
        evidence: str = "",
        confidence: str = "medium",
        applicable_when: str = "",
        contradicts: str = "",
    ) -> str:
        entry_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        self.db.execute(
            "INSERT INTO knowledge (id, category, insight, context, evidence, confidence, "
            "applicable_when, contradicts, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (entry_id, category, insight, context, evidence, confidence,
             applicable_when, contradicts, now, now),
        )
        self.db.commit()
        return entry_id

    def search(self, query: str, limit: int = 10) -> list[KBEntry]:
        try:
            rows = self.db.execute(
                "SELECT k.* FROM knowledge_fts f "
                "JOIN knowledge k ON f.rowid = k.rowid "
                "WHERE knowledge_fts MATCH ? "
                "ORDER BY rank LIMIT ?",
                (query, limit),
            ).fetchall()
            return [self._row_to_entry(r) for r in rows]
        except Exception:
            return []

    def list_entries(self, category: str | None = None, limit: int = 50) -> list[KBEntry]:
        if category:
            rows = self.db.execute(
                "SELECT * FROM knowledge WHERE category = ? ORDER BY updated_at DESC LIMIT ?",
                (category, limit),
            ).fetchall()
        else:
            rows = self.db.execute(
                "SELECT * FROM knowledge ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def update_confidence(self, entry_id: str, new_confidence: str):
        now = datetime.now(timezone.utc).isoformat()
        self.db.execute(
            "UPDATE knowledge SET confidence = ?, updated_at = ? WHERE id = ?",
            (new_confidence, now, entry_id),
        )
        self.db.commit()

    def get_stale_entries(self, days: int = 180) -> list[KBEntry]:
        """Find entries not updated in N days."""
        from datetime import timedelta
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        rows = self.db.execute(
            "SELECT * FROM knowledge WHERE updated_at < ? ORDER BY updated_at ASC",
            (cutoff,),
        ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def audit(self) -> str:
        """Generate a knowledge base audit report."""
        total = self.db.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0]
        by_category = self.db.execute(
            "SELECT category, COUNT(*) as cnt FROM knowledge GROUP BY category"
        ).fetchall()
        by_confidence = self.db.execute(
            "SELECT confidence, COUNT(*) as cnt FROM knowledge GROUP BY confidence"
        ).fetchall()
        stale = len(self.get_stale_entries())

        lines = [
            f"Knowledge Base Audit",
            f"Total entries: {total}",
            "",
            "By category:",
        ]
        for row in by_category:
            lines.append(f"  {row['category']}: {row['cnt']}")
        lines.append("")
        lines.append("By confidence:")
        for row in by_confidence:
            lines.append(f"  {row['confidence']}: {row['cnt']}")
        lines.append("")
        lines.append(f"Stale entries (>6 months): {stale}")
        return "\n".join(lines)

    def get_context_summary(self, limit: int = 20) -> str:
        """Get high-confidence entries formatted for system prompt injection."""
        rows = self.db.execute(
            "SELECT insight, category, confidence, applicable_when FROM knowledge "
            "WHERE confidence IN ('high', 'medium') "
            "ORDER BY confidence DESC, updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        if not rows:
            return "No knowledge base entries yet."
        lines = []
        for r in rows:
            conf = f"[{r['confidence']}]"
            lines.append(f"- {conf} {r['insight']}")
            if r["applicable_when"]:
                lines.append(f"  Applies when: {r['applicable_when']}")
        return "\n".join(lines)

    def _row_to_entry(self, row) -> KBEntry:
        return KBEntry(
            id=row["id"],
            category=row["category"],
            insight=row["insight"],
            context=row["context"],
            evidence=row["evidence"],
            confidence=row["confidence"],
            applicable_when=row["applicable_when"],
            contradicts=row["contradicts"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
