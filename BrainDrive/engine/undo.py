"""Undo engine — restore files from MoveLog / database move history."""

from __future__ import annotations

import csv
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .database import Database
from .duplicate import DuplicateHandler
from .logger import get_logger
from .utils import DEFAULT_REPORTS_DIR

logger = get_logger(__name__)

ProgressCallback = Callable[[int, int, str], None]


@dataclass
class UndoEntry:
    """Result of undoing a single move."""

    original_source: str
    current_path: str
    restored_path: str
    success: bool
    error: str = ""
    move_id: Optional[int] = None


@dataclass
class UndoResult:
    """Summary of an undo batch."""

    restored: int = 0
    failed: int = 0
    skipped: int = 0
    entries: list[UndoEntry] = field(default_factory=list)


class UndoEngine:
    """Restore every successfully moved file to its original path."""

    def __init__(
        self,
        database: Database,
        reports_dir: Path | str | None = None,
        duplicate_handler: Optional[DuplicateHandler] = None,
    ) -> None:
        self.database = database
        self.reports_dir = Path(reports_dir) if reports_dir else DEFAULT_REPORTS_DIR
        self.duplicate_handler = duplicate_handler or DuplicateHandler(auto_rename=True)

    def undo_all(
        self,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> UndoResult:
        """Undo all pending (not-yet-undone) moves from the database log.

        Moves are undone in reverse chronological order (newest first) so that
        chained renames restore correctly.
        """
        result = UndoResult()
        pending = self.database.get_pending_undo_moves()
        total = len(pending)
        logger.info("Undoing %d moves", total)

        if total == 0:
            # Fallback: try MoveLog.csv successful rows not yet reflected.
            pending_csv = self._load_move_log_fallback()
            total = len(pending_csv)
            for index, item in enumerate(pending_csv, start=1):
                entry = self._restore(
                    source_path=item["source"],
                    destination_path=item["destination"],
                    file_id=item.get("file_id"),
                    move_id=None,
                )
                result.entries.append(entry)
                if entry.success:
                    result.restored += 1
                elif entry.error.startswith("SKIP"):
                    result.skipped += 1
                else:
                    result.failed += 1
                if progress_callback:
                    progress_callback(index, total, Path(item["destination"]).name)
            logger.info(
                "Undo (CSV fallback) complete: restored=%d failed=%d skipped=%d",
                result.restored,
                result.failed,
                result.skipped,
            )
            return result

        for index, move in enumerate(pending, start=1):
            entry = self._restore(
                source_path=str(move["source_path"]),
                destination_path=str(move["destination_path"]),
                file_id=move.get("file_id"),
                move_id=int(move["id"]),
            )
            result.entries.append(entry)
            if entry.success:
                result.restored += 1
            elif entry.error.startswith("SKIP"):
                result.skipped += 1
            else:
                result.failed += 1

            if progress_callback and (index % 10 == 0 or index == total):
                progress_callback(index, total, Path(str(move["destination_path"])).name)

        logger.info(
            "Undo complete: restored=%d failed=%d skipped=%d",
            result.restored,
            result.failed,
            result.skipped,
        )
        return result

    def _restore(
        self,
        source_path: str,
        destination_path: str,
        file_id: Optional[int],
        move_id: Optional[int],
    ) -> UndoEntry:
        """Move a file from destination back to its original source path."""
        current = Path(destination_path)
        original = Path(source_path)

        if not current.exists():
            msg = f"SKIP: current file missing at {current}"
            logger.warning(msg)
            if move_id is not None:
                self.database.mark_move_undone(move_id)
            return UndoEntry(
                original_source=source_path,
                current_path=destination_path,
                restored_path=source_path,
                success=False,
                error=msg,
                move_id=move_id,
            )

        try:
            original.parent.mkdir(parents=True, exist_ok=True)
            restore_target = self.duplicate_handler.next_available_path(original)

            if restore_target.exists():
                raise FileExistsError(f"Refusing to overwrite on undo: {restore_target}")

            shutil.move(str(current), str(restore_target))

            if move_id is not None:
                self.database.mark_move_undone(move_id)
            if file_id is not None:
                self.database.update_status(
                    int(file_id),
                    status="restored",
                    path=str(restore_target),
                )

            logger.debug("Restored %s → %s", current, restore_target)
            return UndoEntry(
                original_source=source_path,
                current_path=destination_path,
                restored_path=str(restore_target),
                success=True,
                move_id=move_id,
            )
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            logger.exception("Undo failed for %s", destination_path)
            return UndoEntry(
                original_source=source_path,
                current_path=destination_path,
                restored_path=source_path,
                success=False,
                error=msg,
                move_id=move_id,
            )

    def _load_move_log_fallback(self) -> list[dict[str, Optional[int] | str]]:
        """Parse MoveLog.csv successful entries as a fallback undo source."""
        log_path = self.reports_dir / "MoveLog.csv"
        if not log_path.exists():
            return []

        items: list[dict[str, Optional[int] | str]] = []
        with log_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for raw in reader:
                success = str(raw.get("Success", "")).strip().lower() in {"1", "true", "yes"}
                if not success:
                    continue
                file_id_raw = raw.get("File ID", "")
                file_id: Optional[int]
                try:
                    file_id = int(file_id_raw) if str(file_id_raw).strip() else None
                except ValueError:
                    file_id = None
                items.append(
                    {
                        "source": raw.get("Source Path", ""),
                        "destination": raw.get("Destination Path", ""),
                        "file_id": file_id,
                    }
                )
        # Reverse so newest (last written) restores first.
        items.reverse()
        return items
