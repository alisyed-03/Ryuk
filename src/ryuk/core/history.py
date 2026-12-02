"""Local download history backed by SQLite.

A single connection is shared behind a lock (``check_same_thread=False``),
which is safe because every access is serialised. Queries use parameter
binding exclusively, never string formatting.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ryuk.core.models import DownloadStatus

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    url         TEXT    NOT NULL,
    title       TEXT    NOT NULL,
    site        TEXT,
    kind        TEXT    NOT NULL,
    format      TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    files       TEXT    NOT NULL DEFAULT '[]',
    error       TEXT,
    thumbnail   TEXT,
    created_at  REAL    NOT NULL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_downloads_finished ON downloads(finished_at DESC);
"""


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    id: int
    url: str
    title: str
    site: str | None
    kind: str
    format: str
    status: DownloadStatus
    files: tuple[Path, ...]
    error: str | None
    thumbnail: str | None
    created_at: float
    finished_at: float | None

    @property
    def existing_files(self) -> tuple[Path, ...]:
        return tuple(f for f in self.files if f.exists())


class HistoryStore:
    def __init__(self, path: Path | str) -> None:
        self._path = str(path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._cursor() as cur:
            cur.executescript(_SCHEMA)
            cur.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @contextmanager
    def _cursor(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
            finally:
                cur.close()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._conn.close()

    @property
    def closed(self) -> bool:
        return getattr(self, "_closed", False)

    def add(
        self,
        *,
        url: str,
        title: str,
        kind: str,
        format: str,
        status: DownloadStatus,
        files: tuple[Path, ...] = (),
        site: str | None = None,
        error: str | None = None,
        thumbnail: str | None = None,
        created_at: float | None = None,
        finished_at: float | None = None,
    ) -> int:
        now = time.time()
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO downloads (url, title, site, kind, format, status, files, error,"
                " thumbnail, created_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    url,
                    title,
                    site,
                    kind,
                    format,
                    status.value,
                    json.dumps([str(f) for f in files]),
                    error,
                    thumbnail,
                    created_at or now,
                    finished_at or now,
                ),
            )
            return int(cur.lastrowid or 0)

    def list(self, search: str = "", limit: int = 500) -> list[HistoryEntry]:
        sql = "SELECT * FROM downloads"
        args: list[object] = []
        if search.strip():
            # Escape LIKE wildcards so user input is matched literally.
            term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            sql += " WHERE title LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\' OR site LIKE ? ESCAPE '\\'"
            args = [f"%{term}%"] * 3
        sql += " ORDER BY finished_at DESC, id DESC LIMIT ?"
        args.append(int(limit))
        with self._cursor() as cur:
            rows = cur.execute(sql, args).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def get(self, entry_id: int) -> HistoryEntry | None:
        with self._cursor() as cur:
            row = cur.execute("SELECT * FROM downloads WHERE id = ?", (entry_id,)).fetchone()
        return self._row_to_entry(row) if row else None

    def delete(self, entry_id: int) -> bool:
        with self._cursor() as cur:
            cur.execute("DELETE FROM downloads WHERE id = ?", (entry_id,))
            return cur.rowcount > 0

    def clear(self) -> int:
        with self._cursor() as cur:
            cur.execute("DELETE FROM downloads")
            return cur.rowcount

    def count(self) -> int:
        with self._cursor() as cur:
            return int(cur.execute("SELECT COUNT(*) FROM downloads").fetchone()[0])

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> HistoryEntry:
        try:
            files = tuple(Path(p) for p in json.loads(row["files"] or "[]"))
        except ValueError:
            files = ()
        try:
            status = DownloadStatus(row["status"])
        except ValueError:
            status = DownloadStatus.FAILED
        return HistoryEntry(
            id=row["id"],
            url=row["url"],
            title=row["title"],
            site=row["site"],
            kind=row["kind"],
            format=row["format"],
            status=status,
            files=files,
            error=row["error"],
            thumbnail=row["thumbnail"],
            created_at=row["created_at"],
            finished_at=row["finished_at"],
        )
