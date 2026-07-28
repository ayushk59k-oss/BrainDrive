"""Unit tests for CategoryEngine."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engine.category_engine import CategoryEngine
from engine.utils import load_config


@pytest.fixture
def engine() -> CategoryEngine:
    config = load_config(_ROOT / "config.json")
    return CategoryEngine(config.keyword_rules, minimum_confidence=90)


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("Lease_Agreement_Jan26.pdf", "Legal"),
        ("LOI_Rent_Review.docx", "Legal"),
        ("Sales_Orders_Q1.xlsx", "Sales"),
        ("Revenue_Pipeline.xlsx", "Sales"),
        ("Invoice_GST_Tax.pdf", "Finance"),
        ("P&L_Statement_2024.xlsx", "Finance"),
        ("Attendance_Payroll.xlsx", "HR"),
        ("Salary_Sheet_July.xlsx", "HR"),
        ("Power_BI_Dashboard.pbix", "Dashboards"),
        ("KPI_Metrics_Report.xlsx", "Dashboards"),
        ("SiteIQ_Rollout.pptx", "Projects"),
        ("Competition_Analysis.docx", "Marketing"),
        ("Campaign_Marketing_Plan.pptx", "Marketing"),
    ],
)
def test_keyword_classification(engine: CategoryEngine, filename: str, expected: str) -> None:
    match = engine.classify(filename)
    assert match.category == expected
    assert match.confidence > 0
    assert match.matched_keywords


def test_uncategorized(engine: CategoryEngine) -> None:
    match = engine.classify("random_notes_xyz.txt")
    assert match.category == "Uncategorized"
    assert match.confidence == 0.0


def test_parent_folder_signal(engine: CategoryEngine) -> None:
    match = engine.classify("summary.xlsx", parent_folder="Finance")
    assert match.category == "Finance"


def test_extra_text_signal(engine: CategoryEngine) -> None:
    match = engine.classify(
        "weekly.docx",
        extra_text="This document covers payroll and salary adjustments.",
    )
    assert match.category == "HR"


def test_meets_threshold(engine: CategoryEngine) -> None:
    strong = engine.classify("Invoice_GST_Tax_Payment.pdf")
    assert engine.meets_threshold(strong)
    weak = engine.classify("misc.txt")
    assert not engine.meets_threshold(weak)


def test_update_rules() -> None:
    engine = CategoryEngine({"Custom": ["Widgetron"]}, minimum_confidence=50)
    match = engine.classify("Widgetron_Spec.pdf")
    assert match.category == "Custom"
    engine.update_rules({"Other": ["Gadget"]})
    match2 = engine.classify("Widgetron_Spec.pdf")
    assert match2.category == "Uncategorized"
