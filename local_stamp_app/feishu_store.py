from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator


ACTIVE_STATES = ("collecting", "awaiting_confirmation")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class StoredBatch:
    batch_id: str
    chat_id: str
    sender_open_id: str
    state: str
    created_at: str
    updated_at: str
    submit_message_id: str | None


@dataclass(frozen=True)
class StoredFile:
    file_id: int
    batch_id: str
    source_message_id: str
    file_key: str
    original_name: str
    local_path: str
    source_sha256: str
    status: str
    document_type: str
    seller: str
    buyer: str
    error: str
    output_path: str


class FeishuStore:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=20)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS processed_messages (
                    message_id TEXT PRIMARY KEY,
                    processed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS batches (
                    batch_id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    sender_open_id TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    submit_message_id TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_batches_owner_state
                    ON batches(chat_id, sender_open_id, state, updated_at);
                CREATE TABLE IF NOT EXISTS batch_files (
                    file_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
                    source_message_id TEXT NOT NULL UNIQUE,
                    file_key TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    local_path TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    document_type TEXT NOT NULL DEFAULT '',
                    seller TEXT NOT NULL DEFAULT '',
                    buyer TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    output_path TEXT NOT NULL DEFAULT ''
                );
                """
            )

    def is_processed(self, message_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM processed_messages WHERE message_id = ?", (message_id,)
            ).fetchone()
        return row is not None

    def mark_processed(self, message_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO processed_messages(message_id, processed_at) VALUES (?, ?)",
                (message_id, utc_now()),
            )

    def expire_batches(self, timeout_minutes: int) -> int:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
        ).isoformat(timespec="seconds")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE batches SET state = 'expired', updated_at = ?
                WHERE state IN ('collecting', 'awaiting_confirmation')
                  AND updated_at < ?
                """,
                (utc_now(), cutoff),
            )
            return cursor.rowcount

    def start_batch(self, chat_id: str, sender_open_id: str) -> StoredBatch:
        now = utc_now()
        batch_id = uuid.uuid4().hex
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE batches SET state = 'cancelled', updated_at = ?
                WHERE chat_id = ? AND sender_open_id = ?
                  AND state IN ('collecting', 'awaiting_confirmation')
                """,
                (now, chat_id, sender_open_id),
            )
            connection.execute(
                """
                INSERT INTO batches(
                    batch_id, chat_id, sender_open_id, state,
                    created_at, updated_at, submit_message_id
                ) VALUES (?, ?, ?, 'collecting', ?, ?, NULL)
                """,
                (batch_id, chat_id, sender_open_id, now, now),
            )
        return self.get_batch(batch_id)

    def get_batch(self, batch_id: str) -> StoredBatch:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
        if row is None:
            raise KeyError(batch_id)
        return self._batch_from_row(row)

    def get_active_batch(
        self, chat_id: str, sender_open_id: str
    ) -> StoredBatch | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM batches
                WHERE chat_id = ? AND sender_open_id = ?
                  AND state IN ('collecting', 'awaiting_confirmation')
                ORDER BY updated_at DESC LIMIT 1
                """,
                (chat_id, sender_open_id),
            ).fetchone()
        return self._batch_from_row(row) if row is not None else None

    def set_batch_state(
        self, batch_id: str, state: str, submit_message_id: str | None = None
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE batches
                SET state = ?, updated_at = ?,
                    submit_message_id = COALESCE(?, submit_message_id)
                WHERE batch_id = ?
                """,
                (state, utc_now(), submit_message_id, batch_id),
            )

    def add_file(
        self,
        *,
        batch_id: str,
        source_message_id: str,
        file_key: str,
        original_name: str,
        local_path: str,
    ) -> StoredFile:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO batch_files(
                    batch_id, source_message_id, file_key, original_name,
                    local_path, status
                ) VALUES (?, ?, ?, ?, ?, 'received')
                """,
                (batch_id, source_message_id, file_key, original_name, local_path),
            )
            connection.execute(
                "UPDATE batches SET updated_at = ? WHERE batch_id = ?",
                (utc_now(), batch_id),
            )
            row = connection.execute(
                "SELECT * FROM batch_files WHERE source_message_id = ?",
                (source_message_id,),
            ).fetchone()
        return self._file_from_row(row)

    def update_file_analysis(
        self,
        file_id: int,
        *,
        source_sha256: str,
        status: str,
        document_type: str = "",
        seller: str = "",
        buyer: str = "",
        error: str = "",
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE batch_files
                SET source_sha256 = ?, status = ?, document_type = ?,
                    seller = ?, buyer = ?, error = ?
                WHERE file_id = ?
                """,
                (
                    source_sha256,
                    status,
                    document_type,
                    seller,
                    buyer,
                    error,
                    file_id,
                ),
            )

    def update_file_result(
        self, file_id: int, *, status: str, output_path: str = "", error: str = ""
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE batch_files SET status = ?, output_path = ?, error = ?
                WHERE file_id = ?
                """,
                (status, output_path, error, file_id),
            )

    def list_files(self, batch_id: str) -> list[StoredFile]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM batch_files WHERE batch_id = ? ORDER BY file_id",
                (batch_id,),
            ).fetchall()
        return [self._file_from_row(row) for row in rows]

    @staticmethod
    def _batch_from_row(row: sqlite3.Row) -> StoredBatch:
        return StoredBatch(
            batch_id=row["batch_id"],
            chat_id=row["chat_id"],
            sender_open_id=row["sender_open_id"],
            state=row["state"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            submit_message_id=row["submit_message_id"],
        )

    @staticmethod
    def _file_from_row(row: sqlite3.Row) -> StoredFile:
        return StoredFile(
            file_id=row["file_id"],
            batch_id=row["batch_id"],
            source_message_id=row["source_message_id"],
            file_key=row["file_key"],
            original_name=row["original_name"],
            local_path=row["local_path"],
            source_sha256=row["source_sha256"],
            status=row["status"],
            document_type=row["document_type"],
            seller=row["seller"],
            buyer=row["buyer"],
            error=row["error"],
            output_path=row["output_path"],
        )
