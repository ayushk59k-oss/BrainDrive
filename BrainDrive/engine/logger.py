"""Centralized logging setup for BrainDrive."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

_CONFIGURED = False
_LOGGERS: dict[str, logging.Logger] = {}


def setup_logging(
    logs_dir: Path | str | None = None,
    level: int = logging.INFO,
    console: bool = True,
) -> logging.Logger:
    """Configure root BrainDrive logger with rotating file + optional console.

    Safe to call multiple times; subsequent calls are no-ops unless force-reconfigured.
    """
    global _CONFIGURED

    from .utils import DEFAULT_LOGS_DIR

    if logs_dir is None:
        logs_dir = DEFAULT_LOGS_DIR
    logs_path = Path(logs_dir)
    logs_path.mkdir(parents=True, exist_ok=True)

    root_logger = logging.getLogger("braindrive")
    root_logger.setLevel(level)

    if _CONFIGURED and root_logger.handlers:
        return root_logger

    # Clear any stale handlers to avoid duplicates on re-entry.
    root_logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        logs_path / "braindrive.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    error_handler = RotatingFileHandler(
        logs_path / "errors.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    root_logger.addHandler(error_handler)

    if console:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setLevel(level)
        stream_handler.setFormatter(formatter)
        root_logger.addHandler(stream_handler)

    root_logger.propagate = False
    _CONFIGURED = True
    root_logger.info("Logging initialized (dir=%s)", logs_path)
    return root_logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a child logger under the braindrive namespace."""
    if name is None:
        full_name = "braindrive"
    elif name.startswith("braindrive"):
        full_name = name
    else:
        # Strip package prefixes for cleaner logger names.
        short = name
        for prefix in ("engine.", "gui.", "BrainDrive."):
            if short.startswith(prefix):
                short = short[len(prefix) :]
        full_name = f"braindrive.{short}" if short else "braindrive"

    if full_name in _LOGGERS:
        return _LOGGERS[full_name]

    logger = logging.getLogger(full_name)
    _LOGGERS[full_name] = logger
    return logger
