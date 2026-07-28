"""Recursive file scanner with incremental hashing and threading."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .category_engine import CategoryEngine
from .database import Database, FileRecord
from .date_parser import DateParser
from .logger import get_logger
from .content import extract_text_sample
from .utils import (
    Config,
    build_destination,
    compute_sha256,
    format_timestamp,
    get_file_timestamps,
    is_ignored_path,
)

logger = get_logger(__name__)

ProgressCallback = Callable[[int, int, str], None]
# (processed, total_or_zero, message)


@dataclass
class ScanResult:
    """Summary of a scan run."""

    scanned: int = 0
    inserted_or_updated: int = 0
    skipped_unchanged: int = 0
    skipped_extension: int = 0
    skipped_ignored: int = 0
    errors: int = 0
    duration_seconds: float = 0.0
    classified: int = 0
    error_messages: list[str] = field(default_factory=list)


class FileScanner:
    """Scan a root folder recursively and persist metadata to SQLite.

    Features:
        - Extension filtering
        - Ignored folder names
        - Incremental scan (skip unchanged size+mtime)
        - Background-friendly cancel flag
        - Batch DB writes for 100k+ file performance
        - Optional on-scan classification (date + category + destination)
    """

    BATCH_SIZE = 200

    def __init__(
        self,
        database: Database,
        config: Config,
        date_parser: Optional[DateParser] = None,
        category_engine: Optional[CategoryEngine] = None,
    ) -> None:
        self.database = database
        self.config = config
        self.date_parser = date_parser or DateParser()
        self.category_engine = category_engine or CategoryEngine(
            config.keyword_rules,
            minimum_confidence=config.minimum_confidence,
        )
        self._cancel = threading.Event()
        self._lock = threading.Lock()

    def cancel(self) -> None:
        """Request cooperative cancellation of an in-progress scan."""
        self._cancel.set()
        logger.info("Scan cancellation requested")

    def reset_cancel(self) -> None:
        """Clear the cancellation flag before a new scan."""
        self._cancel.clear()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def _collect_candidates(self, root: Path) -> list[Path]:
        """Walk the tree and collect candidate file paths."""
        import os

        extensions = {ext.lower() for ext in self.config.extensions}
        ignored_lower = {i.lower() for i in self.config.ignored_folders}
        organized_name = (self.config.organized_root or "").strip()
        candidates: list[Path] = []

        for dirpath, dirnames, filenames in os.walk(root):
            current = Path(dirpath)

            # Prune ignored directories in-place.
            dirnames[:] = [d for d in dirnames if d.lower() not in ignored_lower]

            # Skip the organized destination tree under root.
            if organized_name:
                try:
                    rel = current.relative_to(root)
                    if rel.parts and rel.parts[0] == organized_name:
                        dirnames[:] = []
                        continue
                except ValueError:
                    pass

            for name in filenames:
                file_path = current / name
                if file_path.suffix.lower() not in extensions:
                    continue
                if is_ignored_path(file_path, list(ignored_lower)):
                    continue
                candidates.append(file_path)

        return candidates

    def scan(
        self,
        root_folder: Optional[str | Path] = None,
        progress_callback: Optional[ProgressCallback] = None,
        compute_hash: bool = True,
        classify: bool = True,
    ) -> ScanResult:
        """Perform a full (incremental) scan of the root folder.

        Args:
            root_folder: Override for config.root_folder.
            progress_callback: Optional (processed, total, message) callback.
            compute_hash: When True, compute SHA-256 (skipped for unchanged files).
            classify: When True, assign year/month/category/destination during scan.

        Returns:
            ScanResult summary.
        """
        self.reset_cancel()
        result = ScanResult()
        started = time.perf_counter()

        root = Path(root_folder or self.config.root_folder).expanduser()
        if not root.exists() or not root.is_dir():
            msg = f"Root folder does not exist or is not a directory: {root}"
            logger.error(msg)
            result.errors += 1
            result.error_messages.append(msg)
            return result

        # Ensure category rules stay in sync with config.
        self.category_engine.update_rules(self.config.keyword_rules)
        self.category_engine.minimum_confidence = float(self.config.minimum_confidence)

        if progress_callback:
            progress_callback(0, 0, "Discovering files...")

        try:
            candidates = self._collect_candidates(root)
        except OSError as exc:
            msg = f"Failed to walk root folder: {exc}"
            logger.exception(msg)
            result.errors += 1
            result.error_messages.append(msg)
            return result

        total = len(candidates)
        logger.info("Discovered %d candidate files under %s", total, root)

        if progress_callback:
            progress_callback(0, total, f"Found {total} files")

        existing_index = self.database.get_existing_scan_index()
        batch: list[FileRecord] = []
        organized_root = root / self.config.organized_root

        for index, file_path in enumerate(candidates, start=1):
            if self.is_cancelled:
                logger.info("Scan cancelled after %d files", result.scanned)
                break

            try:
                record = self._process_file(
                    file_path=file_path,
                    existing_index=existing_index,
                    compute_hash=compute_hash,
                    classify=classify,
                    organized_root=organized_root,
                    result=result,
                )
                if record is not None:
                    batch.append(record)
                    result.inserted_or_updated += 1

                result.scanned += 1

                if len(batch) >= self.BATCH_SIZE:
                    self.database.batch_upsert(batch)
                    batch.clear()

                if progress_callback and (index % 25 == 0 or index == total):
                    progress_callback(index, total, str(file_path.name))

            except Exception as exc:  # noqa: BLE001 — per-file isolation
                result.errors += 1
                err = f"{file_path}: {exc}"
                result.error_messages.append(err)
                logger.exception("Error scanning %s", file_path)

        if batch:
            self.database.batch_upsert(batch)

        result.duration_seconds = time.perf_counter() - started
        logger.info(
            "Scan complete: scanned=%d updated=%d skipped=%d errors=%d (%.2fs)",
            result.scanned,
            result.inserted_or_updated,
            result.skipped_unchanged,
            result.errors,
            result.duration_seconds,
        )
        if progress_callback:
            progress_callback(
                result.scanned,
                total,
                f"Scan complete ({result.scanned} files)",
            )
        return result

    def _process_file(
        self,
        file_path: Path,
        existing_index: dict[str, tuple[int, str, str]],
        compute_hash: bool,
        classify: bool,
        organized_root: Path,
        result: ScanResult,
    ) -> Optional[FileRecord]:
        """Build a FileRecord for a single path, or None if unchanged."""
        abs_path = str(file_path.resolve())
        try:
            created_ts, modified_ts = get_file_timestamps(file_path)
            size = int(file_path.stat().st_size)
        except OSError as exc:
            raise RuntimeError(f"stat failed: {exc}") from exc

        created_str = format_timestamp(created_ts)
        modified_str = format_timestamp(modified_ts)

        prior = existing_index.get(abs_path)
        file_hash = ""
        if prior is not None:
            prior_size, prior_modified, prior_hash = prior
            if prior_size == size and prior_modified == modified_str and prior_hash:
                # Unchanged — still re-classify in case rules changed.
                file_hash = prior_hash
                result.skipped_unchanged += 1
            elif compute_hash:
                file_hash = compute_sha256(file_path)
            else:
                file_hash = prior_hash
        else:
            if compute_hash:
                file_hash = compute_sha256(file_path)

        record = FileRecord(
            path=abs_path,
            filename=file_path.name,
            extension=file_path.suffix.lower(),
            created=created_str,
            modified=modified_str,
            size=size,
            hash=file_hash,
            status="scanned",
        )

        if classify:
            self._classify_record(record, organized_root)
            result.classified += 1

        return record

    def _classify_record(self, record: FileRecord, organized_root: Path) -> None:
        """Apply date parsing and category rules; set destination."""
        parsed = self.date_parser.parse(record.filename, modified=record.modified)
        parent = Path(record.path).parent.name
        # Enrich with offline content sample when filename alone is weak.
        extra = ""
        try:
            extra = extract_text_sample(record.path)
        except Exception:  # noqa: BLE001
            extra = ""
        match = self.category_engine.classify(
            filename=record.filename,
            parent_folder=parent,
            extra_text=extra[:2000],
        )

        # Combined confidence: weighted average of date + category signals.
        # Category dominates when matched; date-only keeps lower confidence.
        if match.category != CategoryEngine.DEFAULT_CATEGORY:
            combined = round(0.7 * match.confidence + 0.3 * parsed.confidence, 1)
            reason = f"{match.reason}; date from {parsed.source}"
            if parsed.raw_match:
                reason += f" ('{parsed.raw_match}')"
        else:
            combined = round(parsed.confidence * 0.5, 1)
            reason = (
                f"Uncategorized; date from {parsed.source}"
                + (f" ('{parsed.raw_match}')" if parsed.raw_match else "")
            )

        destination = build_destination(
            year=parsed.year,
            category=match.category,
            month=parsed.month,
            filename=record.filename,
            organized_root=organized_root,
        )

        record.year = parsed.year
        record.month = parsed.month
        record.category = match.category
        record.destination = str(destination)
        record.confidence = combined
        record.reason = reason
        record.status = "classified"

    def scan_async(
        self,
        root_folder: Optional[str | Path] = None,
        progress_callback: Optional[ProgressCallback] = None,
        on_complete: Optional[Callable[[ScanResult], None]] = None,
        compute_hash: bool = True,
        classify: bool = True,
    ) -> threading.Thread:
        """Run scan in a daemon thread. Returns the Thread object."""

        def _runner() -> None:
            result = self.scan(
                root_folder=root_folder,
                progress_callback=progress_callback,
                compute_hash=compute_hash,
                classify=classify,
            )
            if on_complete:
                try:
                    on_complete(result)
                except Exception:  # noqa: BLE001
                    logger.exception("Scan on_complete callback failed")

        thread = threading.Thread(
            target=_runner,
            name="BrainDrive-Scanner",
            daemon=True,
        )
        thread.start()
        return thread
