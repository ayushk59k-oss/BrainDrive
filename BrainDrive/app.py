#!/usr/bin/env python3
"""BrainDrive — AI-powered Windows file intelligence platform (V1 Rule Engine).

Entry point for the CustomTkinter desktop application.
All classification is rule-based and fully offline — no LLM APIs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure package root is on sys.path when launched as a script.
_PACKAGE_ROOT = Path(__file__).resolve().parent
if str(_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_ROOT))

from engine.logger import setup_logging, get_logger
from engine.utils import ensure_directories, DEFAULT_CONFIG_PATH, DEFAULT_DB_PATH


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        prog="BrainDrive",
        description="BrainDrive V1 — Offline rule-based file intelligence",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Path to config.json",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help="Path to SQLite database",
    )
    parser.add_argument(
        "--cli-scan",
        action="store_true",
        help="Run a headless scan (no GUI) then exit",
    )
    parser.add_argument(
        "--cli-preview",
        action="store_true",
        help="Generate Preview.csv headlessly then exit",
    )
    parser.add_argument(
        "--root",
        type=str,
        default="",
        help="Override root folder for CLI operations",
    )
    return parser.parse_args(argv)


def run_cli(args: argparse.Namespace) -> int:
    """Execute headless scan/preview for automation and testing."""
    from engine.category_engine import CategoryEngine
    from engine.database import Database
    from engine.date_parser import DateParser
    from engine.duplicate import DuplicateHandler
    from engine.preview import PreviewEngine
    from engine.reports import ReportGenerator
    from engine.scanner import FileScanner
    from engine.utils import load_config, save_config

    logger = get_logger("cli")
    config = load_config(args.config)
    if args.root:
        config.root_folder = args.root
        save_config(config, args.config)

    if not config.root_folder:
        logger.error("No root_folder configured. Pass --root or set it in config.json")
        return 2

    db = Database(args.db)
    date_parser = DateParser()
    category_engine = CategoryEngine(config.keyword_rules, config.minimum_confidence)
    scanner = FileScanner(db, config, date_parser, category_engine)

    exit_code = 0
    try:
        if args.cli_scan or not args.cli_preview:
            def progress(processed: int, total: int, message: str) -> None:
                if total:
                    pct = processed * 100 // total
                    print(f"\rScanning {pct}% ({processed}/{total}) {message[:40]:<40}", end="", flush=True)

            print(f"Scanning: {config.root_folder}")
            result = scanner.scan(progress_callback=progress)
            print()
            print(
                f"Scan done: scanned={result.scanned} updated={result.inserted_or_updated} "
                f"errors={result.errors} ({result.duration_seconds:.2f}s)"
            )

        if args.cli_preview or args.cli_scan:
            preview = PreviewEngine(
                db, config, duplicate_handler=DuplicateHandler(config.auto_rename_duplicates)
            )
            preview_result = preview.generate()
            print(
                f"Preview: {preview_result.included} files → {preview_result.csv_path}"
            )

        ReportGenerator(db).generate_statistics()
        print("Statistics.json updated")
    except Exception as exc:  # noqa: BLE001
        logger.exception("CLI operation failed: %s", exc)
        exit_code = 1
    finally:
        db.close()
    return exit_code


def main(argv: list[str] | None = None) -> int:
    """Application main."""
    ensure_directories()
    setup_logging()
    logger = get_logger("app")
    args = parse_args(argv)

    if args.cli_scan or args.cli_preview:
        return run_cli(args)

    logger.info("Starting BrainDrive GUI")
    try:
        from gui.main_window import run_app

        run_app(config_path=args.config, db_path=args.db)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fatal error: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
