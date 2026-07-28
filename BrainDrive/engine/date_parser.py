"""Filename date parsing for BrainDrive classification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .logger import get_logger

logger = get_logger(__name__)

MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

# Abbreviation / full name -> month index (1-12)
MONTH_LOOKUP: dict[str, int] = {}
for _idx, _name in enumerate(MONTH_NAMES, start=1):
    MONTH_LOOKUP[_name.lower()] = _idx
    MONTH_LOOKUP[_name[:3].lower()] = _idx

# September / Sept special cases
MONTH_LOOKUP["sept"] = 9
MONTH_LOOKUP["sep"] = 9

# Boundary that treats underscore/punctuation as separators (unlike \b).
_BOUND_LEFT = r"(?<![A-Za-z])"
_BOUND_RIGHT = r"(?![A-Za-z])"


@dataclass(frozen=True)
class ParsedDate:
    """Result of parsing a date from a filename."""

    year: int
    month: str
    month_number: int
    source: str  # "filename" | "filename_month_only" | "modified"
    raw_match: str = ""
    confidence: float = 100.0


class DateParser:
    """Detect year/month from filenames using configurable regex patterns.

    Supported patterns (examples):
        Jan-26, Jan26, Jan_26, Jan 26, Jan'26
        January 2026, January-26, Jul25, Jul'25
        Apr24, Apr-2024, 2026 Jan, 2026 January
    """

    # Month token: full names first so "September" wins over "Sep".
    _MONTH = (
        r"(?P<month>"
        r"January|February|March|April|June|July|August|September|October|November|December|"
        r"Sept|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
        r")"
    )

    def __init__(self) -> None:
        # Ordered from most specific / preferred to least.
        # Separators between month and year: -, _, space, ', or none (Jan26).
        sep = r"[\s\-_'']?"
        sep_req = r"[\s\-_]+"

        self._patterns: list[tuple[str, re.Pattern[str]]] = [
            # January 2026 / January-2026 / January_2026
            (
                "full_month_year4",
                re.compile(
                    rf"(?i){_BOUND_LEFT}{self._MONTH}{sep}(?P<year>\d{{4}}){_BOUND_RIGHT}"
                ),
            ),
            # 2026 January / 2026-Jan / 2026_January
            (
                "year4_month",
                re.compile(
                    rf"(?i){_BOUND_LEFT}(?P<year>\d{{4}}){sep_req}{self._MONTH}{_BOUND_RIGHT}"
                ),
            ),
            # Jan-2024 / April-2024 / March-2023
            (
                "month_year4",
                re.compile(
                    rf"(?i){_BOUND_LEFT}{self._MONTH}{sep_req}(?P<year>\d{{4}}){_BOUND_RIGHT}"
                ),
            ),
            # January-26 / January_26 / January 26 / January'26 / Jan26 / Jul25 / Apr24
            (
                "month_year2",
                re.compile(
                    rf"(?i){_BOUND_LEFT}{self._MONTH}{sep}(?P<year>\d{{2}}){_BOUND_RIGHT}"
                ),
            ),
            # Month only (no year) — e.g. "Report_July.xlsx"
            (
                "month_only",
                re.compile(rf"(?i){_BOUND_LEFT}{self._MONTH}{_BOUND_RIGHT}"),
            ),
        ]

    @staticmethod
    def _normalize_year(year_raw: str, modified: Optional[datetime] = None) -> int:
        """Convert 2-digit or 4-digit year string to an absolute year."""
        year_raw = year_raw.strip()
        if len(year_raw) == 4:
            return int(year_raw)
        if len(year_raw) == 2:
            yy = int(year_raw)
            # Pivot: 00-69 -> 2000-2069, 70-99 -> 1970-1999
            base = 2000 if yy <= 69 else 1900
            candidate = base + yy
            if modified is not None and abs(candidate - modified.year) > 80:
                candidate = (1900 if base == 2000 else 2000) + yy
            return candidate
        raise ValueError(f"Unsupported year token: {year_raw}")

    @staticmethod
    def _month_name(month_token: str) -> tuple[int, str]:
        """Map month token to (number, full English name)."""
        key = month_token.lower()
        number = MONTH_LOOKUP.get(key)
        if number is None:
            raise ValueError(f"Unknown month token: {month_token}")
        return number, MONTH_NAMES[number - 1]

    @staticmethod
    def _parse_modified(modified: datetime | float | str | None) -> Optional[datetime]:
        """Normalize modified timestamp input."""
        if modified is None:
            return None
        if isinstance(modified, datetime):
            return modified
        if isinstance(modified, (int, float)):
            try:
                return datetime.fromtimestamp(float(modified))
            except (OSError, OverflowError, ValueError):
                return None
        if isinstance(modified, str):
            for fmt in (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d",
                "%Y/%m/%d",
                "%d-%m-%Y",
            ):
                try:
                    return datetime.strptime(modified, fmt)
                except ValueError:
                    continue
        return None

    def parse(
        self,
        filename: str,
        modified: datetime | float | str | None = None,
    ) -> ParsedDate:
        """Parse year and month from a filename, falling back to modified date.

        Args:
            filename: File name (with or without extension).
            modified: File modified timestamp used as fallback.

        Returns:
            ParsedDate with year, month name, and provenance.
        """
        stem = filename.rsplit(".", 1)[0] if "." in filename else filename
        modified_dt = self._parse_modified(modified)

        for pattern_name, pattern in self._patterns:
            match = pattern.search(stem)
            if not match:
                continue

            groups = match.groupdict()
            month_token = groups.get("month") or ""
            try:
                month_number, month_name = self._month_name(month_token)
            except ValueError:
                continue

            if pattern_name == "month_only" or not groups.get("year"):
                if modified_dt is None:
                    year = datetime.now().year
                    confidence = 70.0
                else:
                    year = modified_dt.year
                    confidence = 85.0
                return ParsedDate(
                    year=year,
                    month=month_name,
                    month_number=month_number,
                    source="filename_month_only",
                    raw_match=match.group(0),
                    confidence=confidence,
                )

            try:
                year = self._normalize_year(groups["year"], modified_dt)
            except ValueError:
                continue

            return ParsedDate(
                year=year,
                month=month_name,
                month_number=month_number,
                source="filename",
                raw_match=match.group(0),
                confidence=100.0,
            )

        # Nothing found — use modified date entirely.
        if modified_dt is not None:
            return ParsedDate(
                year=modified_dt.year,
                month=MONTH_NAMES[modified_dt.month - 1],
                month_number=modified_dt.month,
                source="modified",
                raw_match="",
                confidence=60.0,
            )

        now = datetime.now()
        logger.debug("No date found for %s; using current date", filename)
        return ParsedDate(
            year=now.year,
            month=MONTH_NAMES[now.month - 1],
            month_number=now.month,
            source="modified",
            raw_match="",
            confidence=40.0,
        )
