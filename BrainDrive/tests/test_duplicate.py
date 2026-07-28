"""Unit tests for DuplicateHandler."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engine.duplicate import DuplicateHandler


def test_no_collision_returns_same(tmp_path: Path) -> None:
    handler = DuplicateHandler(auto_rename=True)
    dest = tmp_path / "report.xlsx"
    assert handler.next_available_path(dest) == dest


def test_auto_rename_on_existing_file(tmp_path: Path) -> None:
    handler = DuplicateHandler(auto_rename=True)
    existing = tmp_path / "report.xlsx"
    existing.write_text("a", encoding="utf-8")

    resolved = handler.next_available_path(existing)
    assert resolved == tmp_path / "report_1.xlsx"
    assert not resolved.exists()


def test_auto_rename_multiple(tmp_path: Path) -> None:
    handler = DuplicateHandler(auto_rename=True)
    (tmp_path / "report.xlsx").write_text("a", encoding="utf-8")
    (tmp_path / "report_1.xlsx").write_text("b", encoding="utf-8")

    resolved = handler.next_available_path(tmp_path / "report.xlsx")
    assert resolved.name == "report_2.xlsx"


def test_auto_rename_disabled_raises(tmp_path: Path) -> None:
    handler = DuplicateHandler(auto_rename=False)
    existing = tmp_path / "report.xlsx"
    existing.write_text("a", encoding="utf-8")
    with pytest.raises(FileExistsError):
        handler.next_available_path(existing)


def test_batch_resolves_internal_collisions(tmp_path: Path) -> None:
    handler = DuplicateHandler(auto_rename=True)
    destinations = [
        tmp_path / "a.xlsx",
        tmp_path / "a.xlsx",
        tmp_path / "a.xlsx",
    ]
    resolved = handler.resolve_batch(destinations)
    names = [p.name for p in resolved]
    assert names == ["a.xlsx", "a_1.xlsx", "a_2.xlsx"]


def test_batch_respects_existing_files(tmp_path: Path) -> None:
    handler = DuplicateHandler(auto_rename=True)
    (tmp_path / "a.xlsx").write_text("x", encoding="utf-8")
    resolved = handler.resolve_batch([tmp_path / "a.xlsx", tmp_path / "b.xlsx"])
    assert resolved[0].name == "a_1.xlsx"
    assert resolved[1].name == "b.xlsx"


def test_split_name() -> None:
    stem, suffix = DuplicateHandler.split_name("my.file.name.pdf")
    assert stem == "my.file.name"
    assert suffix == ".pdf"


def test_content_duplicate_hashes() -> None:
    assert DuplicateHandler.are_content_duplicates("abc", "ABC")
    assert not DuplicateHandler.are_content_duplicates("", "abc")
    assert not DuplicateHandler.are_content_duplicates("a", "b")
