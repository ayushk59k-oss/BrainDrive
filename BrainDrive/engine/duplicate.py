"""Duplicate filename / hash handling for safe moves."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .logger import get_logger

logger = get_logger(__name__)


class DuplicateHandler:
    """Resolve destination collisions without overwriting existing files."""

    def __init__(self, auto_rename: bool = True) -> None:
        self.auto_rename = auto_rename

    @staticmethod
    def split_name(filename: str) -> tuple[str, str]:
        """Split filename into (stem, extension including dot)."""
        path = Path(filename)
        return path.stem, path.suffix

    def next_available_path(
        self,
        destination: Path,
        *,
        existing_names: Optional[set[str]] = None,
    ) -> Path:
        """Return a non-colliding destination path.

        If ``destination`` does not exist (and is not in ``existing_names``),
        it is returned unchanged. Otherwise appends ``_1``, ``_2``, ... before
        the extension when auto_rename is enabled.

        Raises:
            FileExistsError: When auto_rename is False and the target exists.
        """
        dest = Path(destination)
        name_set = existing_names or set()

        def is_taken(candidate: Path) -> bool:
            if candidate.name.lower() in {n.lower() for n in name_set}:
                return True
            return candidate.exists()

        if not is_taken(dest):
            return dest

        if not self.auto_rename:
            raise FileExistsError(f"Destination already exists: {dest}")

        stem, suffix = self.split_name(dest.name)
        parent = dest.parent
        counter = 1
        while True:
            candidate = parent / f"{stem}_{counter}{suffix}"
            if not is_taken(candidate):
                logger.debug("Renamed duplicate: %s → %s", dest.name, candidate.name)
                return candidate
            counter += 1
            if counter > 100_000:
                raise RuntimeError(f"Unable to resolve duplicate name for {dest}")

    def resolve_batch(
        self,
        destinations: list[Path],
    ) -> list[Path]:
        """Resolve a batch of destinations, tracking in-batch collisions too."""
        reserved: set[str] = set()
        resolved: list[Path] = []
        for dest in destinations:
            unique = self.next_available_path(dest, existing_names=reserved)
            reserved.add(unique.name)
            # Also reserve case-insensitive variants for Windows parity.
            reserved.add(unique.name.lower())
            resolved.append(unique)
        return resolved

    @staticmethod
    def are_content_duplicates(hash_a: str, hash_b: str) -> bool:
        """Return True if both hashes are non-empty and equal."""
        if not hash_a or not hash_b:
            return False
        return hash_a.lower() == hash_b.lower()
