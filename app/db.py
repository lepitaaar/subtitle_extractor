from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


SCHEMA = """
CREATE TABLE IF NOT EXISTS anime_cache (
    anime_no INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    original_subject TEXT,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subtitle_failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_path TEXT NOT NULL,
    parsed_title TEXT,
    parsed_episode TEXT,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS subtitle_successes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_path TEXT NOT NULL,
    subtitle_path TEXT NOT NULL,
    anime_no INTEGER,
    maker TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_subtitle_successes_media_path
    ON subtitle_successes(media_path);
"""


class Database:
    """SQLite cache and processing history with short-lived connections."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            self._migrate_failures(connection)
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_subtitle_failures_status
                ON subtitle_failures(status, created_at)
                """
            )

    init = initialize

    @staticmethod
    def _migrate_failures(connection: sqlite3.Connection) -> None:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(subtitle_failures)")
        }
        additions = {
            "status": "TEXT NOT NULL DEFAULT 'pending'",
            "retry_count": "INTEGER NOT NULL DEFAULT 0",
            "updated_at": "TEXT",
            "resolved_at": "TEXT",
        }
        for name, declaration in additions.items():
            if name not in columns:
                connection.execute(
                    f"ALTER TABLE subtitle_failures ADD COLUMN {name} {declaration}"
                )
        now = _now()
        connection.execute(
            "UPDATE subtitle_failures SET updated_at = COALESCE(updated_at, created_at, ?)",
            (now,),
        )

    def upsert_anime_cache(
        self,
        anime_no: int,
        subject: str,
        original_subject: str | None,
        payload: Any,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO anime_cache
                    (anime_no, subject, original_subject, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(anime_no) DO UPDATE SET
                    subject = excluded.subject,
                    original_subject = excluded.original_subject,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (
                    anime_no,
                    subject,
                    original_subject,
                    json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                    _now(),
                ),
            )

    set_anime_cache = upsert_anime_cache

    def get_anime_cache(
        self, anime_no: int, ttl_seconds: int | float | None = None
    ) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM anime_cache WHERE anime_no = ?", (anime_no,)
            ).fetchone()
        if row is None:
            return None
        if ttl_seconds is not None:
            updated_at = _parse_time(row["updated_at"])
            if updated_at is None or datetime.now(timezone.utc) - updated_at > timedelta(
                seconds=ttl_seconds
            ):
                return None
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, json.JSONDecodeError):
            payload = None
        return {
            "anime_no": row["anime_no"],
            "subject": row["subject"],
            "original_subject": row["original_subject"],
            "payload": payload,
            "updated_at": row["updated_at"],
        }

    def record_failure(
        self,
        media_path: str | Path,
        reason: str,
        parsed_title: str | None = None,
        parsed_episode: str | None = None,
    ) -> int:
        now = _now()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO subtitle_failures (
                    media_path, parsed_title, parsed_episode, reason,
                    status, retry_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'pending', 0, ?, ?)
                """,
                (
                    str(media_path),
                    parsed_title,
                    parsed_episode,
                    reason,
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def pending_failures(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM subtitle_failures
                WHERE status IN ('pending', 'retry')
                ORDER BY created_at ASC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    get_pending_failures = pending_failures

    def mark_failure_retry(self, failure_id: int, reason: str | None = None) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE subtitle_failures
                SET status = 'retry',
                    retry_count = retry_count + 1,
                    reason = COALESCE(?, reason),
                    updated_at = ?
                WHERE id = ?
                """,
                (reason, _now(), failure_id),
            )

    def resolve_failure(self, failure_id: int) -> None:
        now = _now()
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE subtitle_failures
                SET status = 'resolved', resolved_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, failure_id),
            )

    def record_success(
        self,
        media_path: str | Path,
        subtitle_path: str | Path,
        anime_no: int | None = None,
        maker: str | None = None,
    ) -> int:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO subtitle_successes
                    (media_path, subtitle_path, anime_no, maker, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(media_path), str(subtitle_path), anime_no, maker, _now()),
            )
            return int(cursor.lastrowid)

    def was_successful(self, media_path: str | Path) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM subtitle_successes WHERE media_path = ? LIMIT 1",
                (str(media_path),),
            ).fetchone()
        return row is not None


def init_db(path: str | Path) -> Database:
    database = Database(path)
    database.initialize()
    return database


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return (
        parsed.replace(tzinfo=timezone.utc)
        if parsed.tzinfo is None
        else parsed.astimezone(timezone.utc)
    )
