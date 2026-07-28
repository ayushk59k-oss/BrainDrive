"""Rule-based category classification engine (no LLM)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from .logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class CategoryMatch:
    """Result of keyword-based category classification."""

    category: str
    confidence: float
    matched_keywords: tuple[str, ...]
    reason: str


class CategoryEngine:
    """Classify files using configurable keyword dictionaries.

    Matching is case-insensitive against filename (and optionally parent folder).
    Confidence is derived from keyword specificity and match count.
    """

    DEFAULT_CATEGORY = "Uncategorized"
    DEFAULT_CONFIDENCE = 0.0

    def __init__(
        self,
        keyword_rules: Optional[Mapping[str, Sequence[str]]] = None,
        minimum_confidence: float = 90.0,
    ) -> None:
        self.minimum_confidence = float(minimum_confidence)
        self._rules: dict[str, list[str]] = {}
        self._compiled: dict[str, list[tuple[str, re.Pattern[str]]]] = {}
        if keyword_rules:
            self.update_rules(keyword_rules)

    def update_rules(self, keyword_rules: Mapping[str, Sequence[str]]) -> None:
        """Replace keyword rules and recompile matchers."""
        self._rules = {
            str(category): [str(k) for k in keywords if str(k).strip()]
            for category, keywords in keyword_rules.items()
        }
        self._compiled = {}
        for category, keywords in self._rules.items():
            compiled: list[tuple[str, re.Pattern[str]]] = []
            for keyword in keywords:
                escaped = re.escape(keyword)
                # Underscore-aware boundaries; substring match for symbols (P&L).
                if re.search(r"[^A-Za-z0-9\s]", keyword):
                    pattern = re.compile(escaped, re.IGNORECASE)
                elif " " in keyword or len(keyword) > 3:
                    pattern = re.compile(
                        rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])",
                        re.IGNORECASE,
                    )
                else:
                    pattern = re.compile(
                        rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])",
                        re.IGNORECASE,
                    )
                compiled.append((keyword, pattern))
            self._compiled[category] = compiled
        logger.info(
            "Category rules loaded: %d categories, %d keywords",
            len(self._rules),
            sum(len(v) for v in self._rules.values()),
        )

    @property
    def categories(self) -> list[str]:
        """Return configured category names."""
        return list(self._rules.keys())

    def classify(
        self,
        filename: str,
        parent_folder: str = "",
        extra_text: str = "",
    ) -> CategoryMatch:
        """Classify a file based on keyword matches.

        Args:
            filename: File name including extension.
            parent_folder: Immediate parent directory name (optional signal).
            extra_text: Optional additional text (path segments, etc.).

        Returns:
            CategoryMatch with category, confidence, and reason.
        """
        haystack = " ".join(
            part for part in (filename, parent_folder, extra_text) if part
        )

        best_category = self.DEFAULT_CATEGORY
        best_score = 0.0
        best_keywords: list[str] = []

        for category, patterns in self._compiled.items():
            matched: list[str] = []
            score = 0.0
            for keyword, pattern in patterns:
                if pattern.search(haystack):
                    matched.append(keyword)
                    # Longer / more specific keywords weigh more.
                    score += 40.0 + min(len(keyword), 20) * 2.0

            if matched:
                # Cap and boost for multiple matches in same category.
                score = min(100.0, score + (len(matched) - 1) * 10.0)
                if score > best_score:
                    best_score = score
                    best_category = category
                    best_keywords = matched

        if best_category == self.DEFAULT_CATEGORY:
            return CategoryMatch(
                category=self.DEFAULT_CATEGORY,
                confidence=self.DEFAULT_CONFIDENCE,
                matched_keywords=(),
                reason="No keyword matches; defaulting to Uncategorized",
            )

        reason = (
            f"Matched keywords [{', '.join(best_keywords)}] → {best_category}"
        )
        return CategoryMatch(
            category=best_category,
            confidence=round(best_score, 1),
            matched_keywords=tuple(best_keywords),
            reason=reason,
        )

    def meets_threshold(self, match: CategoryMatch) -> bool:
        """Return True if match confidence meets configured minimum."""
        return match.confidence >= self.minimum_confidence
