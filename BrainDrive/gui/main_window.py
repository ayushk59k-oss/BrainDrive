"""Main application window for BrainDrive."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import customtkinter as ctk
from tkinter import filedialog, messagebox

from engine.category_engine import CategoryEngine
from engine.database import Database
from engine.date_parser import DateParser
from engine.duplicate import DuplicateHandler
from engine.logger import get_logger
from engine.mover import MoveEngine, MoveResult
from engine.preview import PreviewEngine, PreviewResult
from engine.reports import ReportGenerator
from engine.scanner import FileScanner, ScanResult
from engine.undo import UndoEngine, UndoResult
from engine.utils import (
    Config,
    DEFAULT_CONFIG_PATH,
    DEFAULT_DB_PATH,
    DEFAULT_REPORTS_DIR,
    ensure_directories,
    load_config,
    save_config,
)
from gui.preview_window import PreviewWindow
from gui.settings_window import SettingsWindow
from gui.widgets import COLORS, PreviewTable, SidebarButton, StatCard, apply_theme

logger = get_logger(__name__)


class MainWindow(ctk.CTk):
    """Primary BrainDrive shell: nav, stats, preview table, status."""

    def __init__(
        self,
        config_path: Path | str | None = None,
        db_path: Path | str | None = None,
    ) -> None:
        apply_theme()
        super().__init__()

        ensure_directories()
        self.config_path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.reports_dir = DEFAULT_REPORTS_DIR

        self.config: Config = load_config(self.config_path)
        self.database = Database(self.db_path)
        self.date_parser = DateParser()
        self.category_engine = CategoryEngine(
            self.config.keyword_rules,
            minimum_confidence=self.config.minimum_confidence,
        )
        self.duplicate_handler = DuplicateHandler(
            auto_rename=self.config.auto_rename_duplicates
        )
        self.scanner = FileScanner(
            self.database, self.config, self.date_parser, self.category_engine
        )
        self.preview_engine = PreviewEngine(
            self.database, self.config, self.reports_dir, self.duplicate_handler
        )
        self.move_engine = MoveEngine(
            self.database,
            self.config,
            self.reports_dir,
            self.duplicate_handler,
            self.preview_engine,
        )
        self.undo_engine = UndoEngine(
            self.database, self.reports_dir, self.duplicate_handler
        )
        self.reports = ReportGenerator(self.database, self.reports_dir)

        self._busy = False
        self._last_preview: Optional[PreviewResult] = None
        self._preview_window: Optional[PreviewWindow] = None

        self.title("BrainDrive")
        self.geometry("1280x800")
        self.minsize(1024, 640)
        self.configure(fg_color=COLORS["bg"])

        self._build_layout()
        self._refresh_stats()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        logger.info("Main window initialized")

    # ------------------------------------------------------------------ UI
    def _build_layout(self) -> None:
        # Top bar
        top = ctk.CTkFrame(self, fg_color=COLORS["panel"], height=72, corner_radius=0)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)

        brand = ctk.CTkLabel(
            top,
            text="BrainDrive",
            font=ctk.CTkFont(family="Segoe UI", size=24, weight="bold"),
            text_color=COLORS["accent"],
        )
        brand.pack(side="left", padx=(20, 12), pady=16)

        ctk.CTkLabel(
            top,
            text="File Intelligence",
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=COLORS["text_muted"],
        ).pack(side="left", pady=16)

        self.root_label = ctk.CTkLabel(
            top,
            text=self._root_display(),
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["text"],
            anchor="e",
        )
        self.root_label.pack(side="right", padx=20, pady=16)

        ctk.CTkButton(
            top,
            text="Choose Folder",
            width=130,
            height=34,
            fg_color=COLORS["accent_dim"],
            hover_color=COLORS["accent"],
            command=self._choose_folder,
        ).pack(side="right", padx=(0, 8), pady=16)

        # Body
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=12)

        # Left sidebar
        sidebar = ctk.CTkFrame(body, fg_color=COLORS["panel"], width=200, corner_radius=12)
        sidebar.pack(side="left", fill="y", padx=(0, 12))
        sidebar.pack_propagate(False)

        ctk.CTkLabel(
            sidebar,
            text="Actions",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(16, 8))

        self.btn_scan = SidebarButton(sidebar, text="  Scan", command=self._on_scan)
        self.btn_scan.pack(fill="x", padx=12, pady=4)
        self.btn_preview = SidebarButton(sidebar, text="  Preview", command=self._on_preview)
        self.btn_preview.pack(fill="x", padx=12, pady=4)
        self.btn_move = SidebarButton(sidebar, text="  Move", command=self._on_move)
        self.btn_move.pack(fill="x", padx=12, pady=4)
        self.btn_undo = SidebarButton(sidebar, text="  Undo", command=self._on_undo)
        self.btn_undo.pack(fill="x", padx=12, pady=4)
        self.btn_settings = SidebarButton(sidebar, text="  Settings", command=self._on_settings)
        self.btn_settings.pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(
            sidebar,
            text="V1 · Rule Engine\nOffline · No LLM",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLORS["text_muted"],
            justify="left",
        ).pack(side="bottom", padx=16, pady=16, anchor="w")

        # Right + center column
        center = ctk.CTkFrame(body, fg_color="transparent")
        center.pack(side="left", fill="both", expand=True)

        # Stats panel (right of center area — top strip)
        stats_panel = ctk.CTkFrame(center, fg_color=COLORS["panel"], corner_radius=12)
        stats_panel.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            stats_panel,
            text="Statistics",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(12, 4))

        cards = ctk.CTkFrame(stats_panel, fg_color="transparent")
        cards.pack(fill="x", padx=12, pady=(4, 12))
        for i in range(5):
            cards.grid_columnconfigure(i, weight=1)

        self.stat_scanned = StatCard(cards, "Files Scanned", "0")
        self.stat_scanned.grid(row=0, column=0, sticky="ew", padx=4)
        self.stat_moved = StatCard(cards, "Files Moved", "0")
        self.stat_moved.grid(row=0, column=1, sticky="ew", padx=4)
        self.stat_dupes = StatCard(cards, "Duplicates", "0")
        self.stat_dupes.grid(row=0, column=2, sticky="ew", padx=4)
        self.stat_cats = StatCard(cards, "Categories", "0")
        self.stat_cats.grid(row=0, column=3, sticky="ew", padx=4)
        self.stat_errors = StatCard(cards, "Errors", "0")
        self.stat_errors.grid(row=0, column=4, sticky="ew", padx=4)

        self.category_detail = ctk.CTkLabel(
            stats_panel,
            text="No category data yet.",
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family="Segoe UI", size=11),
            anchor="w",
            justify="left",
        )
        self.category_detail.pack(fill="x", padx=16, pady=(0, 12))

        # Preview table (bottom)
        self.preview_table = PreviewTable(center)
        self.preview_table.pack(fill="both", expand=True)

        # Status / progress bar (bottom of window)
        status_bar = ctk.CTkFrame(self, fg_color=COLORS["panel"], height=64, corner_radius=0)
        status_bar.pack(fill="x", side="bottom")
        status_bar.pack_propagate(False)

        self.progress = ctk.CTkProgressBar(
            status_bar,
            height=8,
            progress_color=COLORS["accent"],
            fg_color=COLORS["panel_alt"],
        )
        self.progress.pack(fill="x", padx=20, pady=(12, 4))
        self.progress.set(0)

        self.status_label = ctk.CTkLabel(
            status_bar,
            text="Ready",
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
            anchor="w",
        )
        self.status_label.pack(fill="x", padx=20, pady=(0, 10))

    def _root_display(self) -> str:
        root = self.config.root_folder or "(no folder selected)"
        if len(root) > 72:
            return "…" + root[-71:]
        return root

    # ----------------------------------------------------------- State helpers
    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (
            self.btn_scan,
            self.btn_preview,
            self.btn_move,
            self.btn_undo,
            self.btn_settings,
        ):
            btn.configure(state=state)
        if message:
            self.status_label.configure(text=message)

    def _set_status(self, message: str) -> None:
        self.status_label.configure(text=message)

    def _set_progress(self, processed: int, total: int, message: str = "") -> None:
        def _update() -> None:
            if total > 0:
                self.progress.set(min(1.0, processed / total))
            else:
                self.progress.set(0)
            if message:
                self.status_label.configure(
                    text=f"{message}  ({processed}/{total})" if total else message
                )

        self.after(0, _update)

    def _refresh_stats(self) -> None:
        try:
            stats = self.reports.generate_statistics()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to refresh stats")
            self._set_status(f"Stats error: {exc}")
            return

        self.stat_scanned.set_value(stats.get("files_scanned", 0))
        self.stat_moved.set_value(stats.get("files_moved", 0))
        self.stat_dupes.set_value(stats.get("duplicate_count", 0))
        cats = stats.get("category_count") or {}
        self.stat_cats.set_value(len(cats))
        self.stat_errors.set_value(stats.get("errors", 0))

        if cats:
            detail = "  ·  ".join(f"{k}: {v}" for k, v in list(cats.items())[:8])
            years = stats.get("years") or {}
            months = stats.get("months") or {}
            if years:
                detail += f"   |   Years: {', '.join(years.keys())}"
            if months:
                detail += f"   |   Months: {len(months)}"
            self.category_detail.configure(text=detail)
        else:
            self.category_detail.configure(text="No category data yet.")

    def _reload_engines(self) -> None:
        """Refresh dependent engines after config changes."""
        self.category_engine.update_rules(self.config.keyword_rules)
        self.category_engine.minimum_confidence = float(self.config.minimum_confidence)
        self.duplicate_handler.auto_rename = self.config.auto_rename_duplicates
        self.scanner.config = self.config
        self.preview_engine.config = self.config
        self.move_engine.config = self.config
        self.root_label.configure(text=self._root_display())

    # ---------------------------------------------------------------- Actions
    def _choose_folder(self) -> None:
        path = filedialog.askdirectory(title="Select Root Folder (OneDrive or other)")
        if not path:
            return
        self.config.root_folder = path
        save_config(self.config, self.config_path)
        self.root_label.configure(text=self._root_display())
        self._set_status(f"Root folder set: {path}")

    def _on_settings(self) -> None:
        if self._busy:
            return

        def _saved(cfg: Config) -> None:
            self.config = cfg
            self._reload_engines()
            self._set_status("Settings updated")

        SettingsWindow(self, self.config, self.config_path, on_save=_saved)

    def _ensure_root(self) -> bool:
        if not self.config.root_folder:
            messagebox.showwarning(
                "No Folder",
                "Please choose a root folder (OneDrive or other) first.",
                parent=self,
            )
            return False
        if not Path(self.config.root_folder).exists():
            messagebox.showerror(
                "Missing Folder",
                f"Root folder does not exist:\n{self.config.root_folder}",
                parent=self,
            )
            return False
        return True

    def _on_scan(self) -> None:
        if self._busy:
            return
        if not self._ensure_root():
            return

        self._set_busy(True, "Scanning...")
        self.progress.set(0)

        def progress(processed: int, total: int, message: str) -> None:
            self._set_progress(processed, total, message)

        def on_complete(result: ScanResult) -> None:
            def _ui() -> None:
                self._set_busy(False)
                self.progress.set(1.0 if result.scanned else 0)
                self._refresh_stats()
                self._set_status(
                    f"Scan complete — {result.scanned} scanned, "
                    f"{result.inserted_or_updated} updated, "
                    f"{result.errors} errors ({result.duration_seconds:.1f}s)"
                )
                if result.errors and result.error_messages:
                    messagebox.showwarning(
                        "Scan Finished with Errors",
                        f"{result.errors} error(s).\nSee logs for details.\n\n"
                        + "\n".join(result.error_messages[:5]),
                        parent=self,
                    )

            self.after(0, _ui)

        self.scanner.scan_async(
            progress_callback=progress,
            on_complete=on_complete,
        )

    def _on_preview(self) -> None:
        if self._busy:
            return
        if self.database.get_statistics().get("files_scanned", 0) == 0:
            messagebox.showinfo(
                "Nothing to Preview",
                "Run a scan first so BrainDrive can classify files.",
                parent=self,
            )
            return

        self._set_busy(True, "Generating preview...")
        self.progress.set(0)

        def progress(processed: int, total: int, message: str) -> None:
            self._set_progress(processed, total, message)

        def worker() -> None:
            try:
                result = self.preview_engine.generate(progress_callback=progress)
                self.reports.generate_statistics()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Preview failed")
                self.after(0, lambda: self._preview_failed(str(exc)))
                return
            self.after(0, lambda: self._preview_done(result))

        threading.Thread(target=worker, name="BrainDrive-Preview", daemon=True).start()

    def _preview_failed(self, error: str) -> None:
        self._set_busy(False)
        self._set_status(f"Preview failed: {error}")
        messagebox.showerror("Preview Failed", error, parent=self)

    def _preview_done(self, result: PreviewResult) -> None:
        self._set_busy(False)
        self._last_preview = result
        self.progress.set(1.0)
        self._refresh_stats()
        self.preview_table.set_rows(
            [
                (r.current_path, r.suggested_path, r.reason, r.confidence)
                for r in result.rows
            ]
        )
        self._set_status(
            f"Preview ready — {result.included} files "
            f"(excluded {result.excluded_low_confidence} low-confidence) → {result.csv_path}"
        )

        def confirm_and_move() -> None:
            self._execute_move(result.rows)

        self._preview_window = PreviewWindow(
            self,
            result.rows,
            on_confirm=confirm_and_move if self.config.preview_before_move else None,
            csv_path=str(result.csv_path),
        )

    def _on_move(self) -> None:
        if self._busy:
            return

        rows = None
        if self._last_preview and self._last_preview.rows:
            rows = self._last_preview.rows
        else:
            rows = self.preview_engine.load_preview_csv()

        if not rows:
            messagebox.showinfo(
                "No Preview",
                "Generate a preview before moving files.",
                parent=self,
            )
            return

        if self.config.preview_before_move:
            ok = messagebox.askyesno(
                "Confirm Move",
                f"Move {len(rows)} file(s) to their suggested destinations?\n\n"
                "This cannot be undone without using Undo.",
                parent=self,
            )
            if not ok:
                return

        self._execute_move(rows)

    def _execute_move(self, rows) -> None:
        self._set_busy(True, "Moving files...")
        self.progress.set(0)

        def progress(processed: int, total: int, message: str) -> None:
            self._set_progress(processed, total, message)

        def on_complete(result: MoveResult) -> None:
            def _ui() -> None:
                self._set_busy(False)
                self.progress.set(1.0 if result.moved else 0)
                self.reports.generate_statistics()
                self._refresh_stats()
                self._set_status(
                    f"Move complete — {result.moved} moved, "
                    f"{result.failed} failed, {result.skipped} skipped"
                )
                if result.failed:
                    messagebox.showwarning(
                        "Move Finished with Errors",
                        f"{result.failed} file(s) failed. See MoveLog.csv and logs.",
                        parent=self,
                    )
                else:
                    messagebox.showinfo(
                        "Move Complete",
                        f"Successfully moved {result.moved} file(s).",
                        parent=self,
                    )

            self.after(0, _ui)

        self.move_engine.move_async(
            preview_rows=rows,
            progress_callback=progress,
            on_complete=on_complete,
        )

    def _on_undo(self) -> None:
        if self._busy:
            return

        ok = messagebox.askyesno(
            "Undo Moves",
            "Restore all previously moved files to their original locations?",
            parent=self,
        )
        if not ok:
            return

        self._set_busy(True, "Undoing moves...")
        self.progress.set(0)

        def progress(processed: int, total: int, message: str) -> None:
            self._set_progress(processed, total, message)

        def worker() -> None:
            try:
                result = self.undo_engine.undo_all(progress_callback=progress)
                self.reports.generate_statistics()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Undo failed")
                self.after(0, lambda: self._undo_failed(str(exc)))
                return
            self.after(0, lambda: self._undo_done(result))

        threading.Thread(target=worker, name="BrainDrive-Undo", daemon=True).start()

    def _undo_failed(self, error: str) -> None:
        self._set_busy(False)
        self._set_status(f"Undo failed: {error}")
        messagebox.showerror("Undo Failed", error, parent=self)

    def _undo_done(self, result: UndoResult) -> None:
        self._set_busy(False)
        self.progress.set(1.0 if result.restored else 0)
        self._refresh_stats()
        self._set_status(
            f"Undo complete — {result.restored} restored, "
            f"{result.failed} failed, {result.skipped} skipped"
        )
        messagebox.showinfo(
            "Undo Complete",
            f"Restored {result.restored} file(s).\n"
            f"Failed: {result.failed}  ·  Skipped: {result.skipped}",
            parent=self,
        )

    def _on_close(self) -> None:
        try:
            self.database.close()
        except Exception:  # noqa: BLE001
            logger.exception("Error closing database")
        self.destroy()


def run_app(
    config_path: Path | str | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Launch the BrainDrive GUI."""
    app = MainWindow(config_path=config_path, db_path=db_path)
    app.mainloop()
