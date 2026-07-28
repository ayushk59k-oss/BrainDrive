"""Lightweight content extractors for supported document types.

Used to enrich rule-based classification with in-file keyword signals.
Fully offline — no network calls.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .logger import get_logger

logger = get_logger(__name__)

# Cap extracted text to keep classification fast at 100k+ scale.
MAX_CHARS = 4000
MAX_PDF_PAGES = 3
MAX_XLSX_ROWS = 40


def extract_text_sample(path: Path | str, max_chars: int = MAX_CHARS) -> str:
    """Extract a short text sample from a file for keyword matching.

    Returns an empty string on unsupported types or errors.
    """
    file_path = Path(path)
    ext = file_path.suffix.lower()
    try:
        if ext == ".txt":
            return _from_text(file_path, max_chars)
        if ext == ".csv":
            return _from_csv(file_path, max_chars)
        if ext in {".xlsx", ".xlsm", ".xls"}:
            return _from_excel(file_path, max_chars)
        if ext == ".docx":
            return _from_docx(file_path, max_chars)
        if ext == ".pdf":
            return _from_pdf(file_path, max_chars)
        if ext == ".pptx":
            return _from_pptx_fallback(file_path, max_chars)
    except Exception as exc:  # noqa: BLE001 — never fail the scan for content
        logger.debug("Content extract failed for %s: %s", file_path, exc)
    return ""


def _from_text(path: Path, max_chars: int) -> str:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        return handle.read(max_chars)


def _from_csv(path: Path, max_chars: int) -> str:
    try:
        import pandas as pd

        frame = pd.read_csv(path, nrows=MAX_XLSX_ROWS, dtype=str, encoding_errors="ignore")
        text = " ".join(str(c) for c in frame.columns) + " "
        text += " ".join(frame.fillna("").astype(str).to_numpy().ravel().tolist())
        return text[:max_chars]
    except Exception:  # noqa: BLE001
        return _from_text(path, max_chars)


def _from_excel(path: Path, max_chars: int) -> str:
    from openpyxl import load_workbook

    # read_only + data_only for speed; .xls may fail — fall back to pandas.
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        return _from_excel_pandas(path, max_chars)

    parts: list[str] = []
    try:
        for sheet in wb.worksheets[:3]:
            parts.append(sheet.title)
            for i, row in enumerate(sheet.iter_rows(values_only=True)):
                if i >= MAX_XLSX_ROWS:
                    break
                for cell in row:
                    if cell is not None:
                        parts.append(str(cell))
                if sum(len(p) for p in parts) >= max_chars:
                    break
            if sum(len(p) for p in parts) >= max_chars:
                break
    finally:
        wb.close()
    return " ".join(parts)[:max_chars]


def _from_excel_pandas(path: Path, max_chars: int) -> str:
    import pandas as pd

    frame = pd.read_excel(path, nrows=MAX_XLSX_ROWS, dtype=str)
    text = " ".join(str(c) for c in frame.columns) + " "
    text += " ".join(frame.fillna("").astype(str).to_numpy().ravel().tolist())
    return text[:max_chars]


def _from_docx(path: Path, max_chars: int) -> str:
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = []
    for para in doc.paragraphs:
        if para.text:
            parts.append(para.text)
        if sum(len(p) for p in parts) >= max_chars:
            break
    for table in doc.tables[:5]:
        for row in table.rows:
            for cell in row.cells:
                if cell.text:
                    parts.append(cell.text)
            if sum(len(p) for p in parts) >= max_chars:
                break
    return " ".join(parts)[:max_chars]


def _from_pdf(path: Path, max_chars: int) -> str:
    import fitz  # PyMuPDF

    parts: list[str] = []
    with fitz.open(str(path)) as doc:
        for page_index in range(min(MAX_PDF_PAGES, doc.page_count)):
            parts.append(doc.load_page(page_index).get_text("text"))
            if sum(len(p) for p in parts) >= max_chars:
                break
    return " ".join(parts)[:max_chars]


def _from_pptx_fallback(path: Path, max_chars: int) -> str:
    """Best-effort PPTX text via zip XML (no python-pptx dependency required)."""
    import re
    import zipfile

    parts: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        slide_names = sorted(
            n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")
        )
        for name in slide_names[:5]:
            xml = zf.read(name).decode("utf-8", errors="ignore")
            texts = re.findall(r"<a:t[^>]*>(.*?)</a:t>", xml)
            parts.extend(texts)
            if sum(len(p) for p in parts) >= max_chars:
                break
    return " ".join(parts)[:max_chars]


def safe_extract(path: Path | str) -> Optional[str]:
    """Extract text or return None (never raises)."""
    text = extract_text_sample(path)
    return text or None
