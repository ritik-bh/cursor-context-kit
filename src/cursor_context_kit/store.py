"""SQLite store: chunk rows, FTS5 keyword search, and a sqlite-vec index."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import sqlite_vec

from .config import db_path


def connect(path: Path | None = None, *, read_only: bool = False) -> sqlite3.Connection:
    path = path or db_path()
    # Two reindexes can overlap (two chats). Wait for the other writer instead of failing at 5 seconds.
    if read_only:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=60)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=60)
        db.execute("PRAGMA journal_mode=WAL")
    db.row_factory = sqlite3.Row
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    return db


def init_schema(db: sqlite3.Connection) -> None:
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS chunks (
          id INTEGER PRIMARY KEY,
          file TEXT NOT NULL,
          section_path TEXT NOT NULL,
          chunk_index INTEGER NOT NULL,
          text TEXT NOT NULL,
          body TEXT NOT NULL,
          repo TEXT NOT NULL DEFAULT '',
          tickets TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT '',
          always_apply INTEGER NOT NULL DEFAULT 0,
          mtime REAL NOT NULL,
          content_hash TEXT NOT NULL,
          UNIQUE(file, section_path, chunk_index)
        );
        CREATE INDEX IF NOT EXISTS chunks_file ON chunks(file);
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
          text,
          tokenize='porter'
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks USING vec0(
          embedding float[384]
        );
        """
    )
    db.commit()


def existing_for_file(db: sqlite3.Connection, file_name: str) -> list[sqlite3.Row]:
    return list(
        db.execute(
            """
            SELECT id, section_path, chunk_index, content_hash
            FROM chunks WHERE file = ?
            ORDER BY section_path, chunk_index
            """,
            (file_name,),
        )
    )


def indexed_files(db: sqlite3.Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT DISTINCT file FROM chunks")}


def delete_chunk(db: sqlite3.Connection, chunk_id: int) -> None:
    db.execute("DELETE FROM chunks WHERE id = ?", (chunk_id,))
    db.execute("DELETE FROM chunks_fts WHERE rowid = ?", (chunk_id,))
    db.execute("DELETE FROM vec_chunks WHERE rowid = ?", (chunk_id,))


def insert_chunk(db: sqlite3.Connection, row: dict) -> int:
    cursor = db.execute(
        """
        INSERT INTO chunks (
          file, section_path, chunk_index, text, body, repo, tickets,
          status, always_apply, mtime, content_hash
        ) VALUES (
          :file, :section_path, :chunk_index, :text, :body, :repo, :tickets,
          :status, :always_apply, :mtime, :content_hash
        )
        """,
        row,
    )
    chunk_id = int(cursor.lastrowid)
    db.execute(
        "INSERT INTO chunks_fts(rowid, text) VALUES (?, ?)",
        (chunk_id, row["text"]),
    )
    return chunk_id


def touch_file(db: sqlite3.Connection, file_name: str, mtime: float) -> None:
    db.execute("UPDATE chunks SET mtime = ? WHERE file = ?", (mtime, file_name))


def set_embedding(db: sqlite3.Connection, chunk_id: int, vector: list[float]) -> None:
    blob = sqlite_vec.serialize_float32(vector)
    db.execute("DELETE FROM vec_chunks WHERE rowid = ?", (chunk_id,))
    db.execute(
        "INSERT INTO vec_chunks(rowid, embedding) VALUES (?, ?)",
        (chunk_id, blob),
    )


def search_fts(db: sqlite3.Connection, match: str, limit: int) -> list[tuple[int, float]]:
    if not match.strip():
        return []
    try:
        rows = db.execute(
            """
            SELECT rowid, bm25(chunks_fts) AS score
            FROM chunks_fts
            WHERE chunks_fts MATCH ?
            ORDER BY score
            LIMIT ?
            """,
            (match, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [(int(row[0]), float(row[1])) for row in rows]


def search_vec(db: sqlite3.Connection, vector: list[float], limit: int) -> list[tuple[int, float]]:
    blob = sqlite_vec.serialize_float32(vector)
    try:
        rows = db.execute(
            """
            SELECT rowid, distance
            FROM vec_chunks
            WHERE embedding MATCH ? AND k = ?
            """,
            (blob, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [(int(row[0]), float(row[1])) for row in rows]


def fetch_chunks(db: sqlite3.Connection, ids: list[int]) -> dict[int, sqlite3.Row]:
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    rows = db.execute(
        f"SELECT * FROM chunks WHERE id IN ({placeholders})",
        ids,
    ).fetchall()
    return {int(row["id"]): row for row in rows}


def sections_for(db: sqlite3.Connection, file_like: str, heading_like: str) -> list[sqlite3.Row]:
    return list(
        db.execute(
            """
            SELECT * FROM chunks
            WHERE lower(file) LIKE ? AND lower(section_path) LIKE ?
            ORDER BY section_path, chunk_index
            """,
            (file_like, heading_like),
        )
    )
