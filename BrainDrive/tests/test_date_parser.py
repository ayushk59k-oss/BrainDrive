"""Unit tests for DateParser."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

# Allow imports when running from BrainDrive/ or repo root.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engine.date_parser import DateParser, MONTH_NAMES


@pytest.fixture
def parser() -> DateParser:
    return DateParser()


@pytest.mark.parametrize(
    "filename,expected_month,expected_year",
    [
        ("Report_Jan-26.xlsx", "January", 2026),
        ("Report_Jan26.xlsx", "January", 2026),
        ("Report_Jan_26.xlsx", "January", 2026),
        ("Report_Jan 26.xlsx", "January", 2026),
        ("Report_Jan'26.xlsx", "January", 2026),
        ("Sales_January 2026.xlsx", "January", 2026),
        ("Sales_January-26.xlsx", "January", 2026),
        ("Dashboard_Jul25.pdf", "July", 2025),
        ("Dashboard_Jul'25.pdf", "July", 2025),
        ("Invoice_Apr24.pdf", "April", 2024),
        ("Invoice_Apr-2024.pdf", "April", 2024),
        ("Summary_2026 Jan.docx", "January", 2026),
        ("Summary_2026 January.docx", "January", 2026),
        ("Lease_March-2023.pdf", "March", 2023),
        ("Payroll_Sep_24.xlsx", "September", 2024),
        ("KPI_December 2025.xlsx", "December", 2025),
    ],
)
def test_filename_date_patterns(
    parser: DateParser,
    filename: str,
    expected_month: str,
    expected_year: int,
) -> None:
    result = parser.parse(filename)
    assert result.month == expected_month
    assert result.year == expected_year
    assert result.source == "filename"
    assert result.confidence == 100.0


def test_month_only_uses_modified_year(parser: DateParser) -> None:
    modified = datetime(2024, 11, 15)
    result = parser.parse("Attendance_July.xlsx", modified=modified)
    assert result.month == "July"
    assert result.year == 2024
    assert result.source == "filename_month_only"


def test_no_date_uses_modified(parser: DateParser) -> None:
    modified = datetime(2022, 3, 8, 10, 30, 0)
    result = parser.parse("random_file_notes.txt", modified=modified)
    assert result.year == 2022
    assert result.month == "March"
    assert result.month_number == 3
    assert result.source == "modified"


def test_modified_string_fallback(parser: DateParser) -> None:
    result = parser.parse("notes.txt", modified="2021-09-01 12:00:00")
    assert result.year == 2021
    assert result.month == "September"


def test_all_month_names_roundtrip(parser: DateParser) -> None:
    for index, name in enumerate(MONTH_NAMES, start=1):
        result = parser.parse(f"File_{name}_2020.pdf")
        assert result.month == name
        assert result.month_number == index
        assert result.year == 2020


def test_two_digit_year_pivot(parser: DateParser) -> None:
    assert parser.parse("Doc_Jan75.pdf").year == 1975
    assert parser.parse("Doc_Jan05.pdf").year == 2005
