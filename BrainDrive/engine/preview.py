"""Preview generation — propose destinations without moving files."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .database import Database, FileRecord
from .duplicate import DuplicateHandler
from .logger import get_logger
from .utils import Config, DEFAULT_REPORTS_DIR

logger = get_logger(__name__)

ProgressCallback = Callable[[int, int, str], None]


@dataclass
class PreviewRow:
    """A single preview suggestion."""

    current_path: str
    suggested_path: str
    reason: str
    confidence: float
    file_id: Optional[int] = None
    category: str = ""
    year: Optional[int] = None
    month: str = ""

    def as_dict(self) -> dict[str, str | float | int | None]:
        return {
            "Current Path": self.current_path,
            "Suggested Path": self.suggested_path,
            "Reason": self.reason,
            "Confidence": self.confidence,
            "Category": self.category,
            "Year": self.year,
            "Month": self.month,
        }


@dataclass
class PreviewResult:
    """Outcome of preview generation."""

    rows: list[PreviewRow]
    csv_path: Path
    included: int = 0
    excluded_low_confidence: int = 0
    excluded_same_path: int = 0


class PreviewEngine:
    """Build a move preview (in-memory + Preview.csv) without touching files."""

    def __init__(
        self,
        database: Database,
        config: Config,
        reports_dir: Path | str | None = None,
        duplicate_handler: Optional[DuplicateHandler] = None,
    ) -> None:
        self.database = database
        self.config = config
        self.reports_dir = Path(reports_dir) if reports_dir else DEFAULT_REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.duplicate_handler = duplicate_handler or DuplicateHandler(
            auto_rename=config.auto_rename_duplicates
        )

    def generate(
        self,
        minimum_confidence: Optional[float] = None,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> PreviewResult:
        """Generate preview rows and write Preview.csv.

        Only includes files whose confidence meets the threshold and whose
        suggested destination differs from the current path.
        """
        threshold = float(
            minimum_confidence
            if minimum_confidence is not None
            else self.config.minimum_confidence
        )
        candidates = self.database.get_preview_candidates(minimum_confidence=0.0)
        total = len(candidates)
        logger.info("Building preview from %d candidates (threshold=%.1f)", total, threshold)

        preview_rows: list[PreviewRow] = []
        excluded_low = 0
        excluded_same = 0
        planned_destinations: list[Path] = []
        staging: list[FileRecord] = []

        for index, record in enumerate(candidates, start=1):
            if record.confidence < threshold:
                excluded_low += 1
                continue
            if not record.destination:
                excluded_low += 1
                continue

            current = Path(record.path)
            suggested = Path(record.destination)

            # Skip if already at destination (same resolved path).
            try:
                if current.resolve() == suggested.resolve():
                    excluded_same += 1
                    continue
            except OSError:
                if str(current) == str(suggested):
                    excluded_same += 1
                    continue

            staging.append(record)
            planned_destinations.append(suggested)

            if progress_callback and (index % 50 == 0 or index == total):
                progress_callback(index, total, "Building preview...")

        # Resolve duplicates across the batch so CSV shows final names.
        resolved = self.duplicate_handler.resolve_batch(planned_destinations)

        for record, dest in zip(staging, resolved):
            preview_rows.append(
                PreviewRow(
                    current_path=record.path,
                    suggested_path=str(dest),
                    reason=record.reason or "Rule-based classification",
                    confidence=record.confidence,
                    file_id=record.id,
                    category=record.category,
                    year=record.year,
                    month=record.month,
                )
            )
            # Persist resolved destination back to DB for the move engine.
            if record.id is not None:
                self.database.update_classification(
                    record.id,
                    year=record.year,
                    month=record.month,
                    category=record.category,
                    destination=str(dest),
                    confidence=record.confidence,
                    reason=record.reason,
                    status="preview",
                )

        csv_path = self.reports_dir / "Preview.csv"
        self._write_csv(csv_path, preview_rows)

        result = PreviewResult(
            rows=preview_rows,
            csv_path=csv_path,
            included=len(preview_rows),
            excluded_low_confidence=excluded_low,
            excluded_same_path=excluded_same,
        )
        logger.info(
            "Preview ready: %d included, %d low-confidence, %d already-placed → %s",
            result.included,
            result.excluded_low_confidence,
            result.excluded_same_path,
            csv_path,
        )
        return result

    @staticmethod
    def _write_csv(path: Path, rows: list[PreviewRow]) -> None:
        """Write Preview.csv with required columns."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = ["Current Path", "Suggested Path", "Reason", "Confidence"]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        "Current Path": row.current_path,
                        "Suggested Path": row.suggested_path,
                        "Reason": row.reason,
                        "Confidence": row.confidence,
                    }
                )

    def load_preview_csv(self, path: Path | str | None = None) -> list[PreviewRow]:
        """Load an existing Preview.csv into PreviewRow objects."""
        csv_path = Path(path) if path else self.reports_dir / "Preview.csv"
        if not csv_path.exists():
            return []
        rows: list[PreviewRow] = []
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for raw in reader:
                try:
                    confidence = float(raw.get("Confidence") or 0)
                except ValueError:
                    confidence = 0.0
                rows.append(
                    PreviewRow(
                        current_path=raw.get("Current Path", ""),
                        suggested_path=raw.get("Suggested Path", ""),
                        reason=raw.get("Reason", ""),
                        confidence=confidence,
                    )
                )
        return rows
