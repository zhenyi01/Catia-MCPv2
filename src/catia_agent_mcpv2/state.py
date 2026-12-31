"""Persistent request idempotency and document state tracking."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RequestRecord:
    request_id: str
    tool_name: str
    status: str
    result: dict[str, Any] | None
    request_fingerprint: str | None = None


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS requests (
                    request_id TEXT PRIMARY KEY,
                    tool_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    state_version INTEGER NOT NULL DEFAULT 0,
                    fingerprint TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS checkpoints (
                    checkpoint_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    document_id TEXT,
                    path TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(requests)")}
            if "request_fingerprint" not in columns:
                db.execute("ALTER TABLE requests ADD COLUMN request_fingerprint TEXT")

    def get_request(self, request_id: str) -> RequestRecord | None:
        with self._lock, self._connect() as db:
            row = db.execute(
                "SELECT request_id, tool_name, status, result_json, request_fingerprint FROM requests WHERE request_id=?",
                (request_id,),
            ).fetchone()
        if row is None:
            return None
        result = json.loads(row[3]) if row[3] else None
        return RequestRecord(row[0], row[1], row[2], result, row[4])

    def begin_request(self, request_id: str, tool_name: str, request_fingerprint: str | None = None) -> RequestRecord | None:
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT request_id, tool_name, status, result_json, request_fingerprint FROM requests WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if existing:
                result = json.loads(existing[3]) if existing[3] else None
                return RequestRecord(existing[0], existing[1], existing[2], result, existing[4])
            db.execute(
                "INSERT INTO requests(request_id, tool_name, status, request_fingerprint) VALUES(?, ?, 'queued', ?)",
                (request_id, tool_name, request_fingerprint),
            )
        return None

    def set_status(self, request_id: str, status: str, result: dict[str, Any] | None = None) -> None:
        payload = json.dumps(result, ensure_ascii=False, sort_keys=True) if result is not None else None
        with self._lock, self._connect() as db:
            condition = " AND status IN ('queued', 'running')" if status == "time_unknown" else ""
            db.execute(
                "UPDATE requests SET status=?, result_json=COALESCE(?, result_json), "
                "updated_at=CURRENT_TIMESTAMP WHERE request_id=?" + condition,
                (status, payload, request_id),
            )

    def get_state_version(self, document_id: str | None) -> int | None:
        if not document_id:
            return None
        with self._lock, self._connect() as db:
            row = db.execute(
                "SELECT state_version FROM documents WHERE document_id=?", (document_id,)
            ).fetchone()
        return int(row[0]) if row else 0

    def bump_state_version(self, document_id: str | None, fingerprint: str | None = None) -> int | None:
        if not document_id:
            return None
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO documents(document_id, state_version, fingerprint) VALUES(?, 1, ?) "
                "ON CONFLICT(document_id) DO UPDATE SET state_version=state_version+1, "
                "fingerprint=excluded.fingerprint, updated_at=CURRENT_TIMESTAMP",
                (document_id, fingerprint),
            )
            row = db.execute(
                "SELECT state_version FROM documents WHERE document_id=?", (document_id,)
            ).fetchone()
        return int(row[0])
