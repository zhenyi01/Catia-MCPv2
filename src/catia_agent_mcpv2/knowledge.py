"""Small local manufacturing knowledge base backed by SQLite FTS5."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any


class KnowledgeBase:
    def __init__(self, database_path: Path, source_root: Path) -> None:
        self.database_path = database_path
        self.source_root = source_root
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path, timeout=10.0)

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_documents (
                    path TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                    path UNINDEXED, title, content
                );
                """
            )
        self.reindex()

    def reindex(self) -> int:
        documents: list[tuple[str, str, str]] = []
        if self.source_root.exists():
            for path in sorted(self.source_root.rglob("*")):
                if path.suffix.casefold() not in {".md", ".yaml", ".yml"}:
                    continue
                content = path.read_text(encoding="utf-8")
                title = next(
                    (line.removeprefix("#").strip() for line in content.splitlines() if line.startswith("#")),
                    path.stem,
                )
                documents.append((str(path.relative_to(self.source_root)), title, content))
        with self._connect() as db:
            db.execute("DELETE FROM knowledge_documents")
            db.execute("DELETE FROM knowledge_fts")
            db.executemany("INSERT INTO knowledge_documents(path, title, content) VALUES(?, ?, ?)", documents)
            db.executemany("INSERT INTO knowledge_fts(path, title, content) VALUES(?, ?, ?)", documents)
        return len(documents)

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        # Quote literal tokens so user punctuation/FTS operators cannot become query syntax.
        tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)[:64]
        safe_query = " OR ".join('"' + token + '"' for token in tokens)
        if not safe_query:
            return []
        with self._connect() as db:
            rows = db.execute(
                "SELECT path, title, snippet(knowledge_fts, 2, '[', ']', '...', 16) "
                "FROM knowledge_fts WHERE knowledge_fts MATCH ? ORDER BY bm25(knowledge_fts) LIMIT ?",
                (safe_query, max(1, min(limit, 20))),
            ).fetchall()
        return [{"path": row[0], "title": row[1], "snippet": row[2]} for row in rows]
