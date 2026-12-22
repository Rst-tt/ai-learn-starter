"""SQLite ledger and small durable-state helpers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from . import config


SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS sessions (
    source TEXT NOT NULL,
    remote_id TEXT NOT NULL,
    url TEXT,
    title TEXT,
    updated_at INTEGER,
    updated_hint TEXT,
    created_at TEXT,
    first_seen TEXT,
    last_seen TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    course TEXT,
    reason TEXT,
    staging_dir TEXT,
    last_hash TEXT,
    last_capture_id TEXT,
    last_error TEXT,
    PRIMARY KEY (source, remote_id)
);

CREATE TABLE IF NOT EXISTS captures (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    remote_id TEXT NOT NULL,
    title TEXT,
    url TEXT,
    captured_at TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    raw_dir TEXT,
    image_count INTEGER NOT NULL DEFAULT 0,
    complete INTEGER NOT NULL DEFAULT 1,
    issues TEXT NOT NULL DEFAULT '[]',
    class_status TEXT,
    notes_status TEXT NOT NULL DEFAULT 'pending',
    notes_generated_at TEXT,
    processed_at TEXT,
    summary TEXT,
    UNIQUE (source, remote_id, content_hash)
);

CREATE TABLE IF NOT EXISTS notes (
    note_id TEXT PRIMARY KEY,
    course TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]',
    chapter TEXT,
    tags TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sources TEXT NOT NULL DEFAULT '[]',
    content_hash TEXT,
    revision INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def connect() -> sqlite3.Connection:
    config.ensure_dirs()
    con = sqlite3.connect(config.DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def kv_get(key: str, default: str | None = None) -> str | None:
    with db() as con:
        row = con.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def kv_set(key: str, value: str) -> None:
    with db() as con:
        con.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def upsert_session_meta(meta: dict[str, Any]) -> None:
    with db() as con:
        con.execute(
            """
            INSERT INTO sessions(source, remote_id, url, title, updated_at, updated_hint, first_seen, last_seen)
            VALUES(:source,:remote_id,:url,:title,:updated_at,:updated_hint,:now,:now)
            ON CONFLICT(source,remote_id) DO UPDATE SET
                url=excluded.url, title=excluded.title,
                updated_at=COALESCE(excluded.updated_at, sessions.updated_at),
                updated_hint=excluded.updated_hint,
                last_seen=excluded.last_seen
            """,
            {**meta, "now": config.iso()},
        )


def get_session(source: str, remote_id: str) -> sqlite3.Row | None:
    with db() as con:
        return con.execute("SELECT * FROM sessions WHERE source=? AND remote_id=?", (source, remote_id)).fetchone()


def capture_by_id(capture_id: str) -> sqlite3.Row | None:
    with db() as con:
        return con.execute("SELECT * FROM captures WHERE id=?", (capture_id,)).fetchone()


def latest_capture(source: str, remote_id: str) -> sqlite3.Row | None:
    with db() as con:
        return con.execute(
            "SELECT * FROM captures WHERE source=? AND remote_id=? ORDER BY captured_at DESC LIMIT 1",
            (source, remote_id),
        ).fetchone()


def json_field(row: sqlite3.Row | dict, key: str, default: Any) -> Any:
    value = row[key] if not isinstance(row, dict) else row.get(key)
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None
