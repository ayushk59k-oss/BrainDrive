"""Utility helpers, configuration loading, and shared types for BrainDrive."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .logger import get_logger

logger = get_logger(__name__)

# Resolve paths relative to the BrainDrive package root (parent of engine/).
PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PACKAGE_ROOT / "config.json"
DEFAULT_DB_PATH = PACKAGE_ROOT / "brain_drive.db"
DEFAULT_LOGS_DIR = PACKAGE_ROOT / "logs"
DEFAULT_REPORTS_DIR = PACKAGE_ROOT / "reports"


@dataclass
class Config:
    """Application configuration loaded from config.json."""

    root_folder: str = ""
    ignored_folders: list[str] = field(default_factory=list)
    extensions: list[str] = field(default_factory=list)
    minimum_confidence: int = 90
    preview_before_move: bool = True
    auto_rename_duplicates: bool = True
    organized_root: str = "Organized"
    keyword_rules: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a dictionary."""
        return {
            "root_folder": self.root_folder,
            "ignored_folders": list(self.ignored_folders),
            "extensions": list(self.extensions),
            "minimum_confidence": self.minimum_confidence,
            "preview_before_move": self.preview_before_move,
            "auto_rename_duplicates": self.auto_rename_duplicates,
            "organized_root": self.organized_root,
            "keyword_rules": {k: list(v) for k, v in self.keyword_rules.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        """Create a Config instance from a dictionary."""
        return cls(
            root_folder=str(data.get("root_folder", "")),
            ignored_folders=list(data.get("ignored_folders", [])),
            extensions=[
                ext.lower() if ext.startswith(".") else f".{ext.lower()}"
                for ext in data.get("extensions", [])
            ],
            minimum_confidence=int(data.get("minimum_confidence", 90)),
            preview_before_move=bool(data.get("preview_before_move", True)),
            auto_rename_duplicates=bool(data.get("auto_rename_duplicates", True)),
            organized_root=str(data.get("organized_root", "Organized")),
            keyword_rules={
                str(k): list(v) for k, v in data.get("keyword_rules", {}).items()
            },
        )


def load_config(path: Path | str | None = None) -> Config:
    """Load configuration from JSON. Creates defaults if the file is missing."""
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        logger.warning("Config not found at %s; using defaults.", config_path)
        config = Config()
        save_config(config, config_path)
        return config

    try:
        with config_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return Config.from_dict(data)
    except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
        logger.error("Failed to load config from %s: %s", config_path, exc)
        raise


def save_config(config: Config, path: Path | str | None = None) -> None:
    """Persist configuration to JSON."""
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with config_path.open("w", encoding="utf-8") as handle:
        json.dump(config.to_dict(), handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    logger.info("Config saved to %s", config_path)


def ensure_directories() -> None:
    """Create runtime directories (logs, reports) if they do not exist."""
    for directory in (DEFAULT_LOGS_DIR, DEFAULT_REPORTS_DIR, PACKAGE_ROOT / "assets"):
        directory.mkdir(parents=True, exist_ok=True)


def format_bytes(num_bytes: int | float) -> str:
    """Human-readable file size."""
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size) < 1024.0:
            return f"{size:3.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} PB"


def format_timestamp(value: float | int | datetime | str | None) -> str:
    """Convert various timestamp representations to ISO-like strings."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, str):
        return value
    try:
        return datetime.fromtimestamp(float(value)).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return str(value)


def safe_filename(name: str) -> str:
    """Strip characters that are illegal on Windows file systems."""
    illegal = '<>:"/\\|?*'
    cleaned = "".join("_" if ch in illegal else ch for ch in name)
    cleaned = cleaned.rstrip(" .")
    return cleaned or "unnamed"


def is_ignored_path(path: Path, ignored_folders: list[str]) -> bool:
    """Return True if any path component matches an ignored folder name."""
    ignored = {name.lower() for name in ignored_folders}
    return any(part.lower() in ignored for part in path.parts)


def get_file_timestamps(path: Path) -> tuple[float, float]:
    """Return (created, modified) timestamps for a file.

    On Windows, st_ctime is creation time. On Unix it is metadata change time;
    we still expose it as 'created' for cross-platform consistency in V1.
    """
    stat = path.stat()
    created = getattr(stat, "st_birthtime", None)
    if created is None:
        created = float(stat.st_ctime)
    modified = float(stat.st_mtime)
    return float(created), modified


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 hash of a file in streaming fashion."""
    import hashlib

    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def build_destination(
    year: int | str,
    category: str,
    month: str,
    filename: str,
    organized_root: str | Path,
) -> Path:
    """Build Year/Category/Month/filename destination path under organized_root."""
    return (
        Path(organized_root)
        / str(year)
        / safe_filename(category)
        / safe_filename(month)
        / filename
    )


def project_path(*parts: str | Path) -> Path:
    """Join path segments under the BrainDrive package root."""
    return PACKAGE_ROOT.joinpath(*(str(p) for p in parts))


def env_flag(name: str, default: bool = False) -> bool:
    """Read a boolean environment variable."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}
