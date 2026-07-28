"""File move engine — creates folders, moves files, never overwrites."""

from __future__ import annotations

import csv
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .database import Database
from .duplicate import DuplicateHandler
from .logger import get_logger
from .preview import PreviewEngine, PreviewRow
from .utils import Config, DEFAULT_REPORTS_DIR

logger = get_logger(__name__)

ProgressCallback = Callable[[int, int, str], None]


@dataclass
class MoveEntry:
    """Record of a single move operation."""

    source: str
    destination: str
    success: bool
    error: str = ""
    renamed: bool = False
    file_id: Optional[int] = None


@dataclass
class MoveResult:
    """Summary of a move batch."""

    moved: int = 0
    failed: int = 0
    skipped: int = 0
    entries: list[MoveEntry] = field(default_factory=list)
    log_path: Optional[Path] = None


class MoveEngine:
    """Move files according to preview suggestions after user confirmation."""

    def __init__(
        self,
        database: Database,
        config: Config,
        reports_dir: Path | str | None = None,
        duplicate_handler: Optional[DuplicateHandler] = None,
        preview_engine: Optional[PreviewEngine] = None,
    ) -> None:
        self.database = database
        self.config = config
        self.reports_dir = Path(reports_dir) if reports_dir else DEFAULT_REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.duplicate_handler = duplicate_handler or DuplicateHandler(
            auto_rename=config.auto_rename_duplicates
        )
        self.preview_engine = preview_engine
        self._cancel = threading.Event()

    def cancel(self) -> None:
        """Request cooperative cancellation."""
        self._cancel.set()

    def reset_cancel(self) -> None:
        self._cancel.clear()

    def move_from_preview(
        self,
        preview_rows: Optional[list[PreviewRow]] = None,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> MoveResult:
        """Execute moves for the given preview rows (or load Preview.csv)."""
        self.reset_cancel()
        result = MoveResult()

        if preview_rows is None:
            if self.preview_engine is not None:
                preview_rows = self.preview_engine.load_preview_csv()
            else:
                preview_rows = PreviewEngine(
                    self.database, self.config, self.reports_dir, self.duplicate_handler
                ).load_preview_csv()

        if not preview_rows:
            logger.warning("No preview rows to move")
            return result

        total = len(preview_rows)
        logger.info("Starting move of %d files", total)

        for index, row in enumerate(preview_rows, start=1):
            if self._cancel.is_set():
                logger.info("Move cancelled after %d files", result.moved + result.failed)
                break

            entry = self._move_one(row)
            result.entries.append(entry)
            if entry.success:
                result.moved += 1
            elif entry.error.startswith("SKIP"):
                result.skipped += 1
            else:
                result.failed += 1

            if progress_callback and (index % 10 == 0 or index == total):
                progress_callback(index, total, Path(row.current_path).name)

        log_path = self.reports_dir / "MoveLog.csv"
        self._write_move_log(log_path, result.entries)
        result.log_path = log_path

        logger.info(
            "Move complete: moved=%d failed=%d skipped=%d → %s",
            result.moved,
            result.failed,
            result.skipped,
            log_path,
        )
        return result

    def _move_one(self, row: PreviewRow) -> MoveEntry:
        """Move a single file safely."""
        source = Path(row.current_path)
        planned = Path(row.suggested_path)

        if not source.exists():
            msg = f"Source missing: {source}"
            logger.error(msg)
            if row.file_id is not None:
                self.database.update_status(row.file_id, "error")
            return MoveEntry(
                source=str(source),
                destination=str(planned),
                success=False,
                error=msg,
                file_id=row.file_id,
            )

        try:
            # Re-check collision at move time (filesystem may have changed).
            destination = self.duplicate_handler.next_available_path(planned)
            renamed = destination != planned

            destination.parent.mkdir(parents=True, exist_ok=True)

            # Final safety: never overwrite.
            if destination.exists():
                raise FileExistsError(f"Refusing to overwrite: {destination}")

            shutil.move(str(source), str(destination))

            # Persist move log for undo + update DB.
            self.database.log_move(
                source_path=str(source),
                destination_path=str(destination),
                file_id=row.file_id,
            )
            if row.file_id is not None:
                self.database.update_status(
                    row.file_id,
                    status="moved",
                    path=str(destination),
                )

            logger.debug("Moved %s → %s", source, destination)
            return MoveEntry(
                source=str(source),
                destination=str(destination),
                success=True,
                renamed=renamed,
                file_id=row.file_id,
            )
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            logger.exception("Failed to move %s", source)
            if row.file_id is not None:
                self.database.update_status(row.file_id, "error")
            return MoveEntry(
                source=str(source),
                destination=str(planned),
                success=False,
                error=msg,
                file_id=row.file_id,
            )

    @staticmethod
    def _write_move_log(path: Path, entries: list[MoveEntry]) -> None:
        """Write MoveLog.csv for undo support."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "Source Path",
            "Destination Path",
            "Success",
            "Renamed",
            "Error",
            "File ID",
        ]
        # Append if log already exists from prior runs (keep history).
        write_header = not path.exists()
        with path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            if write_header:
                writer.writeheader()
            for entry in entries:
                writer.writerow(
                    {
                        "Source Path": entry.source,
                        "Destination Path": entry.destination,
                        "Success": entry.success,
                        "Renamed": entry.renamed,
                        "Error": entry.error,
                        "File ID": entry.file_id if entry.file_id is not None else "",
                    }
                )

    def move_async(
        self,
        preview_rows: Optional[list[PreviewRow]] = None,
        progress_callback: Optional[ProgressCallback] = None,
        on_complete: Optional[Callable[[MoveResult], None]] = None,
    ) -> threading.Thread:
        """Run moves in a daemon thread."""

        def _runner() -> None:
            result = self.move_from_preview(preview_rows, progress_callback)
            if on_complete:
                try:
                    on_complete(result)
                except Exception:  # noqa: BLE001
                    logger.exception("Move on_complete callback failed")

        thread = threading.Thread(
            target=_runner,
            name="BrainDrive-Mover",
            daemon=True,
        )
        thread.start()
        return thread
