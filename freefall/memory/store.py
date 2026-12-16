"""
Memory/persistence module for Windows Freefall.

Stores conversation history, learned patterns, and user preferences.
"""

import json
import sqlite3
import time
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict
from contextlib import contextmanager

from freefall.config import MemoryConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class MemoryEntry:
    """A single memory entry."""
    id: Optional[int] = None
    session_id: str = ""
    timestamp: float = 0.0
    entry_type: str = ""  # conversation, pattern, preference, fact
    content: str = ""
    metadata: str = "{}"  # JSON string

    def __post_init__(self):
        if self.timestamp == 0.0:
            self.timestamp = time.time()


class MemoryStore:
    """Persistent memory store using SQLite."""

    def __init__(self, config: MemoryConfig):
        self.config = config
        self._db_path = self._get_db_path()
        self._conn: Optional[sqlite3.Connection] = None
        self._init_db()

    def _get_db_path(self) -> Path:
        """Get database path."""
        if self.config.db_path:
            return Path(self.config.db_path)

        from freefall.config import CONFIG_DIR
        return CONFIG_DIR / "memory.db"

    def _init_db(self) -> None:
        """Initialize database schema."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    entry_type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}'
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_session_timestamp
                ON memories(session_id, timestamp)
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_entry_type
                ON memories(entry_type)
            """)

            conn.commit()

    @contextmanager
    def _get_connection(self):
        """Get database connection."""
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def add(self, entry: MemoryEntry) -> int:
        """Add a memory entry."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """INSERT INTO memories (session_id, timestamp, entry_type, content, metadata)
                   VALUES (?, ?, ?, ?, ?)""",
                (entry.session_id, entry.timestamp, entry.entry_type, entry.content, entry.metadata)
            )
            conn.commit()
            return cursor.lastrowid

    def get(self, entry_id: int) -> Optional[MemoryEntry]:
        """Get a memory entry by ID."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM memories WHERE id = ?", (entry_id,)
            ).fetchone()

            if row:
                return MemoryEntry(
                    id=row["id"],
                    session_id=row["session_id"],
                    timestamp=row["timestamp"],
                    entry_type=row["entry_type"],
                    content=row["content"],
                    metadata=row["metadata"],
                )
        return None

    def search(
        self,
        session_id: Optional[str] = None,
        entry_type: Optional[str] = None,
        query: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[MemoryEntry]:
        """Search memory entries."""
        sql = "SELECT * FROM memories WHERE 1=1"
        params = []

        if session_id:
            sql += " AND session_id = ?"
            params.append(session_id)

        if entry_type:
            sql += " AND entry_type = ?"
            params.append(entry_type)

        if query:
            sql += " AND content LIKE ?"
            params.append(f"%{query}%")

        sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._get_connection() as conn:
            rows = conn.execute(sql, params).fetchall()

            return [
                MemoryEntry(
                    id=row["id"],
                    session_id=row["session_id"],
                    timestamp=row["timestamp"],
                    entry_type=row["entry_type"],
                    content=row["content"],
                    metadata=row["metadata"],
                )
                for row in rows
            ]

    def get_recent(self, session_id: str, limit: int = 50) -> List[MemoryEntry]:
        """Get recent entries for a session."""
        return self.search(session_id=session_id, limit=limit)

    def get_conversation_history(self, session_id: str, max_entries: int = 20) -> List[Dict[str, Any]]:
        """Get conversation history formatted for LLM."""
        entries = self.get_recent(session_id, max_entries)

        history = []
        for entry in reversed(entries):  # Chronological order
            if entry.entry_type == "conversation":
                try:
                    data = json.loads(entry.content)
                    history.append(data)
                except json.JSONDecodeError:
                    pass

        return history

    def add_conversation(self, session_id: str, role: str, content: str, metadata: Dict = None) -> int:
        """Add a conversation entry."""
        entry = MemoryEntry(
            session_id=session_id,
            entry_type="conversation",
            content=json.dumps({"role": role, "content": content}),
            metadata=json.dumps(metadata or {}),
        )
        return self.add(entry)

    def add_pattern(self, session_id: str, pattern: str, success: bool, context: Dict = None) -> int:
        """Add a learned pattern (what worked/didn't work)."""
        entry = MemoryEntry(
            session_id=session_id,
            entry_type="pattern",
            content=pattern,
            metadata=json.dumps({"success": success, "context": context or {}}),
        )
        return self.add(entry)

    def add_preference(self, session_id: str, key: str, value: Any) -> int:
        """Add a user preference."""
        entry = MemoryEntry(
            session_id=session_id,
            entry_type="preference",
            content=key,
            metadata=json.dumps({"value": value}),
        )
        return self.add(entry)

    def get_preference(self, session_id: str, key: str) -> Optional[Any]:
        """Get a user preference."""
        entries = self.search(session_id=session_id, entry_type="preference", query=key, limit=1)
        if entries:
            try:
                return json.loads(entries[0].metadata).get("value")
            except json.JSONDecodeError:
                pass
        return None

    def cleanup_old_entries(self, max_entries: Optional[int] = None) -> int:
        """Remove old entries beyond max_entries."""
        max_entries = max_entries or self.config.max_entries

        with self._get_connection() as conn:
            # Count total
            total = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]

            if total <= max_entries:
                return 0

            # Delete oldest entries
            to_delete = total - max_entries
            conn.execute(
                "DELETE FROM memories WHERE id IN (SELECT id FROM memories ORDER BY timestamp ASC LIMIT ?)",
                (to_delete,)
            )
            conn.commit()
            return to_delete

    def get_stats(self) -> Dict[str, Any]:
        """Get memory statistics."""
        with self._get_connection() as conn:
            total = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]

            by_type = conn.execute(
                "SELECT entry_type, COUNT(*) as count FROM memories GROUP BY entry_type"
            ).fetchall()

            sessions = conn.execute(
                "SELECT COUNT(DISTINCT session_id) FROM memories"
            ).fetchone()[0]

            return {
                "total_entries": total,
                "sessions": sessions,
                "by_type": {row["entry_type"]: row["count"] for row in by_type},
                "db_path": str(self._db_path),
            }

    def close(self) -> None:
        """Close database connection."""
        # Connections are closed automatically via context manager
        pass


# Global memory store instance
_memory_store: Optional[MemoryStore] = None


def get_memory_store(config: Optional[MemoryConfig] = None) -> MemoryStore:
    """Get or create memory store singleton."""
    global _memory_store
    if _memory_store is None:
        if config is None:
            from freefall.config import load_config
            config = load_config().memory
        _memory_store = MemoryStore(config)
    return _memory_store