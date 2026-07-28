# BrainDrive

**BrainDrive** is an AI-powered Windows file intelligence platform (V1: rule-based engine).

It scans a OneDrive folder (or any selected directory), understands files offline, proposes an organized layout (`Year / Category / Month`), shows a preview before moving, supports undo, and never overwrites duplicates.

> V1 is fully offline. No OpenAI, Claude, or other LLM APIs.

---

## Features

- Recursive scan with SHA-256 hashing and SQLite persistence
- Incremental scanning (skip unchanged size + mtime)
- Filename date parsing (`Jan-26`, `January 2026`, `Jul'25`, …)
- Configurable keyword category rules (Legal, Sales, Finance, HR, …)
- Optional offline content sampling (PDF, DOCX, XLSX, CSV, TXT, PPTX)
- Preview.csv before any move
- Safe move engine with auto-rename (never overwrite)
- Full undo via MoveLog + SQLite history
- Statistics.json dashboard metrics
- Professional CustomTkinter desktop UI
- Threaded scan/move for large libraries (100,000+ files)

---

## Project Structure

```
BrainDrive/
  app.py
  config.json
  requirements.txt
  README.md
  .gitignore
  brain_drive.db          # created at runtime
  engine/
    database.py
    scanner.py
    date_parser.py
    category_engine.py
    content.py
    preview.py
    mover.py
    undo.py
    duplicate.py
    logger.py
    reports.py
    utils.py
  gui/
    main_window.py
    settings_window.py
    preview_window.py
    widgets.py
  assets/
  logs/
  reports/
  tests/
```

---

## Requirements

- Python 3.12+
- Windows recommended for OneDrive workflows (also runs on Linux/macOS for development)

```bash
cd BrainDrive
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

---

## Configuration

Edit `config.json`:

| Key | Purpose |
|-----|---------|
| `root_folder` | OneDrive / folder to scan |
| `ignored_folders` | Directory names to skip |
| `extensions` | File types to include |
| `minimum_confidence` | Threshold for preview/move |
| `preview_before_move` | Require confirmation |
| `auto_rename_duplicates` | Append `_1`, `_2`, … |
| `organized_root` | Destination folder name under root |
| `keyword_rules` | Category → keywords map |

Destination layout:

```
<root>/Organized/<Year>/<Category>/<Month>/<filename>
```

Example: `2026/Sales/July/Sales_Orders_Jul25.xlsx`

---

## Run

### GUI

```bash
cd BrainDrive
python app.py
```

Workflow:

1. **Choose Folder** — select OneDrive or any directory  
2. **Scan** — index + classify files  
3. **Preview** — review `reports/Preview.csv` in the UI  
4. **Move** — confirm; creates folders and moves files  
5. **Undo** — restore every moved file  
6. **Settings** — tune rules, extensions, confidence  

### Headless CLI

```bash
python app.py --cli-scan --root "D:\OneDrive"
python app.py --cli-preview --root "D:\OneDrive"
```

---

## Reports

Written under `reports/`:

| File | Description |
|------|-------------|
| `Preview.csv` | Current Path, Suggested Path, Reason, Confidence |
| `MoveLog.csv` | Source/destination audit trail for undo |
| `Statistics.json` | Scanned, moved, duplicates, categories, errors, years, months |

Logs rotate under `logs/braindrive.log` and `logs/errors.log`.

---

## Tests

```bash
cd BrainDrive
pip install pytest
python -m pytest tests/ -v
```

Covered:

- Date parser patterns and fallbacks  
- Category keyword engine  
- Duplicate rename safety  
- End-to-end scan → preview → move → undo  

---

## Packaging (Windows)

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name BrainDrive ^
  --add-data "config.json;." ^
  app.py
```

On Linux/macOS use `:` instead of `;` in `--add-data`.

---

## Architecture Notes

- **SOLID / DI**: engines receive `Database`, `Config`, and collaborators via constructors  
- **SQLite WAL** + indexes on `hash`, `status`, `category`, `path`, `year/month`  
- **Batch upserts** during scan (200-row batches)  
- **Threading** for scan and move; UI updates marshalled with `after()`  
- **Type hints + docstrings** throughout  

---

## Version Roadmap

| Version | Focus |
|---------|-------|
| **V1 (this)** | Rule-based engine, offline |
| V2 | Optional local/cloud LLM classification |

---

## License

Proprietary — all rights reserved unless otherwise stated by the project owner.
