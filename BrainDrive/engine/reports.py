"""Report generation — Preview.csv, MoveLog.csv, Statistics.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .database import Database
from .logger import get_logger
from .utils import DEFAULT_REPORTS_DIR, format_bytes

logger = get_logger(__name__)


class ReportGenerator:
    """Aggregate and persist BrainDrive operational reports."""

    def __init__(
        self,
        database: Database,
        reports_dir: Path | str | None = None,
    ) -> None:
        self.database = database
        self.reports_dir = Path(reports_dir) if reports_dir else DEFAULT_REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def generate_statistics(
        self,
        extra: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Build statistics dict and write Statistics.json.

        Required fields:
            Files scanned, Files moved, Duplicate count,
            Category count, Errors, Years, Months
        """
        db_stats = self.database.get_statistics()

        # Total size across scanned files.
        files = self.database.get_all_files()
        total_size = sum(f.size for f in files)

        statistics: dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "files_scanned": db_stats.get("files_scanned", 0),
            "files_moved": db_stats.get("files_moved", 0),
            "duplicate_count": db_stats.get("duplicate_count", 0),
            "category_count": db_stats.get("category_count", {}),
            "errors": db_stats.get("errors", 0),
            "years": db_stats.get("years", {}),
            "months": db_stats.get("months", {}),
            "statuses": db_stats.get("statuses", {}),
            "total_size_bytes": total_size,
            "total_size_human": format_bytes(total_size),
        }
        if extra:
            statistics.update(extra)

        path = self.reports_dir / "Statistics.json"
        with path.open("w", encoding="utf-8") as handle:
            json.dump(statistics, handle, indent=2, ensure_ascii=False)
            handle.write("\n")

        logger.info("Statistics written to %s", path)
        return statistics

    def statistics_path(self) -> Path:
        return self.reports_dir / "Statistics.json"

    def preview_path(self) -> Path:
        return self.reports_dir / "Preview.csv"

    def move_log_path(self) -> Path:
        return self.reports_dir / "MoveLog.csv"

    def load_statistics(self) -> dict[str, Any]:
        """Load Statistics.json if present, else generate fresh."""
        path = self.statistics_path()
        if path.exists():
            try:
                with path.open("r", encoding="utf-8") as handle:
                    return json.load(handle)
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Could not read Statistics.json: %s", exc)
        return self.generate_statistics()
