"""Integration-style tests for scan → preview → move → undo pipeline."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engine.category_engine import CategoryEngine
from engine.database import Database
from engine.date_parser import DateParser
from engine.duplicate import DuplicateHandler
from engine.mover import MoveEngine
from engine.preview import PreviewEngine
from engine.reports import ReportGenerator
from engine.scanner import FileScanner
from engine.undo import UndoEngine
from engine.utils import Config


@pytest.fixture
def workspace(tmp_path: Path) -> dict:
    root = tmp_path / "onedrive"
    root.mkdir()
    (root / "Sales_Orders_Jan-26.xlsx").write_text("orders", encoding="utf-8")
    (root / "Invoice_GST_Jul25.pdf").write_text("%PDF invoice", encoding="utf-8")
    (root / "Lease_Agreement_2026 January.docx").write_text("lease", encoding="utf-8")
    (root / "random_notes.txt").write_text("hello", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "ignore.xlsx").write_text("x", encoding="utf-8")

    reports = tmp_path / "reports"
    reports.mkdir()
    db = Database(tmp_path / "test.db")

    config = Config(
        root_folder=str(root),
        ignored_folders=["node_modules", ".git", "__pycache__"],
        extensions=[".xlsx", ".pdf", ".docx", ".txt"],
        minimum_confidence=50,
        preview_before_move=True,
        auto_rename_duplicates=True,
        organized_root="Organized",
        keyword_rules={
            "Legal": ["Lease", "Agreement"],
            "Sales": ["Sales", "Orders"],
            "Finance": ["Invoice", "GST"],
        },
    )
    return {"root": root, "reports": reports, "db": db, "config": config}


def test_end_to_end_pipeline(workspace: dict) -> None:
    db: Database = workspace["db"]
    config: Config = workspace["config"]
    reports: Path = workspace["reports"]

    scanner = FileScanner(
        db,
        config,
        DateParser(),
        CategoryEngine(config.keyword_rules, config.minimum_confidence),
    )
    scan_result = scanner.scan(compute_hash=True, classify=True)
    assert scan_result.scanned == 4  # node_modules ignored
    assert scan_result.errors == 0

    files = db.get_all_files()
    assert len(files) == 4
    assert any(f.category == "Sales" for f in files)
    assert any(f.category == "Finance" for f in files)
    assert any(f.category == "Legal" for f in files)

    preview = PreviewEngine(db, config, reports, DuplicateHandler(True))
    preview_result = preview.generate()
    assert preview_result.included >= 3
    assert preview_result.csv_path.exists()

    mover = MoveEngine(db, config, reports, DuplicateHandler(True), preview)
    move_result = mover.move_from_preview(preview_result.rows)
    assert move_result.moved >= 3
    assert move_result.log_path and move_result.log_path.exists()

    # Files should now live under Organized/Year/Category/Month
    organized = workspace["root"] / "Organized"
    assert organized.exists()
    moved_files = list(organized.rglob("*"))
    assert any(p.is_file() for p in moved_files)

    stats = ReportGenerator(db, reports).generate_statistics()
    assert stats["files_scanned"] == 4
    assert stats["files_moved"] >= 3
    assert (reports / "Statistics.json").exists()
    with (reports / "Statistics.json").open(encoding="utf-8") as handle:
        loaded = json.load(handle)
    assert "category_count" in loaded
    assert "years" in loaded
    assert "months" in loaded

    undo = UndoEngine(db, reports, DuplicateHandler(True))
    undo_result = undo.undo_all()
    assert undo_result.restored >= 3

    # Original files restored
    assert (workspace["root"] / "Sales_Orders_Jan-26.xlsx").exists()
    assert (workspace["root"] / "Invoice_GST_Jul25.pdf").exists()

    db.close()


def test_incremental_scan_skips_unchanged(workspace: dict) -> None:
    db: Database = workspace["db"]
    config: Config = workspace["config"]
    scanner = FileScanner(db, config, DateParser(), CategoryEngine(config.keyword_rules, 50))

    first = scanner.scan()
    second = scanner.scan()
    assert second.skipped_unchanged >= 1
    assert first.scanned == second.scanned
    db.close()
