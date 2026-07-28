"""SQLite persistence layer for BrainDrive file intelligence."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generator, Iterable, Optional

from .logger import get_logger

logger = get_logger(__name__)

# Schema version for future migrations.
SCHEMA_VERSION = 1


@dataclass
class FileRecord:
    """Row representation for the files table."""

    id: Optional[int] = None
    path: str = ""
    filename: str = ""
    extension: str = ""
    created: str = ""
    modified: str = ""
    size: int = 0
    hash: str = ""
    year: Optional[int] = None
    month: str = ""
    category: str = ""
    destination: str = ""
    confidence: float = 0.0
    status: str = "scanned"
    reason: str = ""

    def to_tuple_insert(self) -> tuple[Any, ...]:
        """Values for INSERT (without id)."""
        return (
            self.path,
            self.filename,
            self.extension,
            self.created,
            self.modified,
            self.size,
            self.hash,
            self.year,
            self.month,
            self.category,
            self.destination,
            self.confidence,
            self.status,
            self.reason,
        )

    @classmethod
    def from_row(cls, row: sqlite3.Row | tuple[Any, ...]) -> FileRecord:
        """Hydrate from a sqlite row."""
        if isinstance(row, sqlite3.Row):
            data = dict(row)
        else:
            keys = (
                "id",
                "path",
                "filename",
                "extension",
                "created",
                "modified",
                "size",
                "hash",
                "year",
                "month",
                "category",
                "destination",
                "confidence",
                "status",
                "reason",
            )
            data = dict(zip(keys, row))
        return cls(
            id=data.get("id"),
            path=str(data.get("path") or ""),
            filename=str(data.get("filename") or ""),
            extension=str(data.get("extension") or ""),
            created=str(data.get("created") or ""),
            modified=str(data.get("modified") or ""),
            size=int(data.get("size") or 0),
            hash=str(data.get("hash") or ""),
            year=data.get("year"),
            month=str(data.get("month") or ""),
            category=str(data.get("category") or ""),
            destination=str(data.get("destination") or ""),
            confidence=float(data.get("confidence") or 0.0),
            status=str(data.get("status") or "scanned"),
            reason=str(data.get("reason") or ""),
        )


class Database:
    """Thread-safe SQLite database wrapper with indexing and incremental scan support."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        """Return a thread-local connection."""
        conn: Optional[sqlite3.Connection] = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(
                str(self.db_path),
                check_same_thread=False,
                timeout=60.0,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute("PRAGMA cache_size=-64000")  # ~64MB
            self._local.conn = conn
        return conn

    @contextmanager
    def connection(self) -> Generator[sqlite3.Connection, None, None]:
        """Yield a locked connection (commit on success, rollback on error)."""
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def _initialize(self) -> None:
        """Create tables and indexes if they do not exist."""
        with self.connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT NOT NULL UNIQUE,
                    filename TEXT NOT NULL,
                    extension TEXT NOT NULL,
                    created TEXT,
                    modified TEXT,
                    size INTEGER DEFAULT 0,
                    hash TEXT,
                    year INTEGER,
                    month TEXT,
                    category TEXT,
                    destination TEXT,
                    confidence REAL DEFAULT 0,
                    status TEXT DEFAULT 'scanned',
                    reason TEXT DEFAULT '',
                    scanned_at TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS move_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_id INTEGER,
                    source_path TEXT NOT NULL,
                    destination_path TEXT NOT NULL,
                    moved_at TEXT DEFAULT (datetime('now')),
                    undone INTEGER DEFAULT 0,
                    FOREIGN KEY(file_id) REFERENCES files(id)
                );

                CREATE INDEX IF NOT EXISTS idx_files_hash ON files(hash);
                CREATE INDEX IF NOT EXISTS idx_files_status ON files(status);
                CREATE INDEX IF NOT EXISTS idx_files_category ON files(category);
                CREATE INDEX IF NOT EXISTS idx_files_extension ON files(extension);
                CREATE INDEX IF NOT EXISTS idx_files_year_month ON files(year, month);
                CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);
                CREATE INDEX IF NOT EXISTS idx_move_log_undone ON move_log(undone);
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
        logger.info("Database initialized at %s", self.db_path)

    def close(self) -> None:
        """Close the thread-local connection if open."""
        conn: Optional[sqlite3.Connection] = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error as exc:
                logger.warning("Error closing DB connection: %s", exc)
            self._local.conn = None

    def upsert_file(self, record: FileRecord) -> int:
        """Insert or update a file record by path. Returns row id."""
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT id, size, modified, hash FROM files WHERE path = ?",
                (record.path,),
            ).fetchone()

            if existing is None:
                cursor = conn.execute(
                    """
                    INSERT INTO files (
                        path, filename, extension, created, modified, size, hash,
                        year, month, category, destination, confidence, status, reason
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    record.to_tuple_insert(),
                )
                return int(cursor.lastrowid)

            file_id = int(existing["id"])
            conn.execute(
                """
                UPDATE files SET
                    filename = ?,
                    extension = ?,
                    created = ?,
                    modified = ?,
                    size = ?,
                    hash = ?,
                    year = ?,
                    month = ?,
                    category = ?,
                    destination = ?,
                    confidence = ?,
                    status = ?,
                    reason = ?,
                    scanned_at = datetime('now')
                WHERE id = ?
                """,
                (
                    record.filename,
                    record.extension,
                    record.created,
                    record.modified,
                    record.size,
                    record.hash,
                    record.year,
                    record.month,
                    record.category,
                    record.destination,
                    record.confidence,
                    record.status,
                    record.reason,
                    file_id,
                ),
            )
            return file_id

    def batch_upsert(self, records: list[FileRecord]) -> int:
        """Batch upsert file records. Returns number processed."""
        if not records:
            return 0
        count = 0
        with self.connection() as conn:
            for record in records:
                existing = conn.execute(
                    "SELECT id FROM files WHERE path = ?",
                    (record.path,),
                ).fetchone()
                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO files (
                            path, filename, extension, created, modified, size, hash,
                            year, month, category, destination, confidence, status, reason
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        record.to_tuple_insert(),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE files SET
                            filename = ?, extension = ?, created = ?, modified = ?,
                            size = ?, hash = ?, year = ?, month = ?, category = ?,
                            destination = ?, confidence = ?, status = ?, reason = ?,
                            scanned_at = datetime('now')
                        WHERE id = ?
                        """,
                        (
                            record.filename,
                            record.extension,
                            record.created,
                            record.modified,
                            record.size,
                            record.hash,
                            record.year,
                            record.month,
                            record.category,
                            record.destination,
                            record.confidence,
                            record.status,
                            record.reason,
                            int(existing["id"]),
                        ),
                    )
                count += 1
        return count

    def get_file_by_path(self, path: str) -> Optional[FileRecord]:
        """Fetch a single file by absolute path."""
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM files WHERE path = ?",
                (path,),
            ).fetchone()
        return FileRecord.from_row(row) if row else None

    def get_existing_scan_index(self) -> dict[str, tuple[int, str, str]]:
        """Return path -> (size, modified, hash) for incremental scanning."""
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT path, size, modified, hash FROM files"
            ).fetchall()
        return {
            str(row["path"]): (int(row["size"] or 0), str(row["modified"] or ""), str(row["hash"] or ""))
            for row in rows
        }

    def get_files_by_status(self, status: str) -> list[FileRecord]:
        """Return all files with the given status."""
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM files WHERE status = ? ORDER BY path",
                (status,),
            ).fetchall()
        return [FileRecord.from_row(r) for r in rows]

    def get_preview_candidates(self, minimum_confidence: float = 0.0) -> list[FileRecord]:
        """Return files ready for preview/move (classified, not yet moved)."""
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM files
                WHERE status IN ('scanned', 'classified', 'preview')
                  AND confidence >= ?
                  AND destination IS NOT NULL
                  AND destination != ''
                ORDER BY year, category, month, filename
                """,
                (minimum_confidence,),
            ).fetchall()
        return [FileRecord.from_row(r) for r in rows]

    def get_all_files(self) -> list[FileRecord]:
        """Return every file record."""
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM files ORDER BY path").fetchall()
        return [FileRecord.from_row(r) for r in rows]

    def update_classification(
        self,
        file_id: int,
        *,
        year: Optional[int],
        month: str,
        category: str,
        destination: str,
        confidence: float,
        reason: str,
        status: str = "classified",
    ) -> None:
        """Update classification fields for a file."""
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE files SET
                    year = ?, month = ?, category = ?, destination = ?,
                    confidence = ?, reason = ?, status = ?
                WHERE id = ?
                """,
                (year, month, category, destination, confidence, reason, status, file_id),
            )

    def update_status(self, file_id: int, status: str, path: Optional[str] = None) -> None:
        """Update status and optionally the path after a move."""
        with self.connection() as conn:
            if path is not None:
                conn.execute(
                    "UPDATE files SET status = ?, path = ? WHERE id = ?",
                    (status, path, file_id),
                )
            else:
                conn.execute(
                    "UPDATE files SET status = ? WHERE id = ?",
                    (status, file_id),
                )

    def mark_preview(self, file_ids: Iterable[int]) -> None:
        """Mark a set of files as previewed."""
        ids = list(file_ids)
        if not ids:
            return
        with self.connection() as conn:
            conn.executemany(
                "UPDATE files SET status = 'preview' WHERE id = ?",
                [(i,) for i in ids],
            )

    def log_move(
        self,
        source_path: str,
        destination_path: str,
        file_id: Optional[int] = None,
    ) -> int:
        """Record a successful move for undo support."""
        with self.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO move_log (file_id, source_path, destination_path)
                VALUES (?, ?, ?)
                """,
                (file_id, source_path, destination_path),
            )
            return int(cursor.lastrowid)

    def get_pending_undo_moves(self) -> list[dict[str, Any]]:
        """Return move log entries that have not been undone (newest first)."""
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM move_log
                WHERE undone = 0
                ORDER BY id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_move_undone(self, move_id: int) -> None:
        """Flag a move log entry as undone."""
        with self.connection() as conn:
            conn.execute(
                "UPDATE move_log SET undone = 1 WHERE id = ?",
                (move_id,),
            )

    def get_statistics(self) -> dict[str, Any]:
        """Aggregate statistics for the dashboard and reports."""
        with self.connection() as conn:
            total = conn.execute("SELECT COUNT(*) AS c FROM files").fetchone()["c"]
            moved = conn.execute(
                "SELECT COUNT(*) AS c FROM files WHERE status = 'moved'"
            ).fetchone()["c"]
            errors = conn.execute(
                "SELECT COUNT(*) AS c FROM files WHERE status = 'error'"
            ).fetchone()["c"]
            duplicates = conn.execute(
                """
                SELECT COUNT(*) AS c FROM (
                    SELECT hash FROM files
                    WHERE hash IS NOT NULL AND hash != ''
                    GROUP BY hash HAVING COUNT(*) > 1
                )
                """
            ).fetchone()["c"]
            categories = conn.execute(
                """
                SELECT category, COUNT(*) AS c FROM files
                WHERE category IS NOT NULL AND category != ''
                GROUP BY category ORDER BY c DESC
                """
            ).fetchall()
            years = conn.execute(
                """
                SELECT year, COUNT(*) AS c FROM files
                WHERE year IS NOT NULL
                GROUP BY year ORDER BY year
                """
            ).fetchall()
            months = conn.execute(
                """
                SELECT month, COUNT(*) AS c FROM files
                WHERE month IS NOT NULL AND month != ''
                GROUP BY month
                """
            ).fetchall()
            statuses = conn.execute(
                "SELECT status, COUNT(*) AS c FROM files GROUP BY status"
            ).fetchall()

        return {
            "files_scanned": int(total),
            "files_moved": int(moved),
            "duplicate_count": int(duplicates),
            "errors": int(errors),
            "category_count": {str(r["category"]): int(r["c"]) for r in categories},
            "years": {str(r["year"]): int(r["c"]) for r in years},
            "months": {str(r["month"]): int(r["c"]) for r in months},
            "statuses": {str(r["status"]): int(r["c"]) for r in statuses},
        }

    def delete_missing_paths(self, existing_paths: set[str]) -> int:
        """Remove DB rows whose paths no longer exist on disk (optional cleanup)."""
        with self.connection() as conn:
            rows = conn.execute("SELECT id, path FROM files").fetchall()
            to_delete = [int(r["id"]) for r in rows if str(r["path"]) not in existing_paths]
            if not to_delete:
                return 0
            conn.executemany(
                "DELETE FROM files WHERE id = ?",
                [(i,) for i in to_delete],
            )
        logger.info("Removed %d stale file records", len(to_delete))
        return len(to_delete)

    def clear_all(self) -> None:
        """Wipe all file and move-log data (keeps schema)."""
        with self.connection() as conn:
            conn.execute("DELETE FROM move_log")
            conn.execute("DELETE FROM files")
        logger.warning("Database cleared")
