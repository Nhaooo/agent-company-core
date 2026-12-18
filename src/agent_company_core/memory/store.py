"""Persistent memory interface and SQLite implementation."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4


@dataclass(frozen=True, slots=True)
class MemoryItem:
    content: str
    scope: str = "default"
    key: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class MemoryStore:
    """Replaceable memory backend used by ``MissionEngine``.

    This is the extension point for alternative retrieval, such as embedding or
    remote backends. Keep their dependencies optional and inject the instance
    with ``MissionEngine(memory=...)``.
    """

    def remember(self, item: MemoryItem) -> MemoryItem:
        """Persist ``item`` and return the stored value."""
        raise NotImplementedError

    def search(self, query: str, *, scope: str | None = None, limit: int = 10) -> list[MemoryItem]:
        """Return at most ``limit`` items, most relevant first.

        ``scope=None`` searches every scope; otherwise only items whose scope
        equals ``scope`` are returned. Implementations document their relevance
        rule and must order ties deterministically.
        """
        raise NotImplementedError


class SQLiteMemoryStore(MemoryStore):
    """Rank literal substring matches by frequency, position, length, recency and id."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS memories ("
                "id TEXT PRIMARY KEY, scope TEXT NOT NULL, key TEXT, content TEXT NOT NULL, "
                "metadata TEXT NOT NULL, created_at TEXT NOT NULL)"
            )

    def remember(self, item: MemoryItem) -> MemoryItem:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO memories VALUES (?, ?, ?, ?, ?, ?)",
                (
                    str(item.id),
                    item.scope,
                    item.key,
                    item.content,
                    json.dumps(item.metadata, sort_keys=True),
                    item.created_at.isoformat(),
                ),
            )
        return item

    def search(self, query: str, *, scope: str | None = None, limit: int = 10) -> list[MemoryItem]:
        query = query.strip()
        if not query or limit < 1:
            return []
        sql = """
            SELECT * FROM memories
            WHERE (:scope IS NULL OR scope = :scope)
              AND instr(lower(content), lower(:query)) > 0
            ORDER BY occurrences(lower(content), lower(:query)) DESC,
                     instr(lower(content), lower(:query)), char_count(content),
                     created_at DESC, id
            LIMIT :limit
        """
        with closing(sqlite3.connect(self.path)) as db, db:
            # Count literal, non-overlapping matches. Unlike SQLite length(),
            # Python len() also counts text after an embedded NUL.
            db.create_function("occurrences", 2, str.count, deterministic=True)
            db.create_function("char_count", 1, len, deterministic=True)
            db.row_factory = sqlite3.Row
            rows = db.execute(sql, {"query": query, "scope": scope, "limit": limit}).fetchall()
        return [
            MemoryItem(
                content=row["content"],
                scope=row["scope"],
                key=row["key"],
                metadata=json.loads(row["metadata"]),
                id=UUID(row["id"]),
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]
