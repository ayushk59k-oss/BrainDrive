"""Settings dialog for BrainDrive configuration."""

from __future__ import annotations

import json
from typing import Callable, Optional

import customtkinter as ctk
from tkinter import filedialog, messagebox

from engine.utils import Config, save_config
from gui.widgets import COLORS


class SettingsWindow(ctk.CTkToplevel):
    """Modal-style settings editor for config.json fields."""

    def __init__(
        self,
        master,
        config: Config,
        config_path,
        on_save: Optional[Callable[[Config], None]] = None,
    ) -> None:
        super().__init__(master)
        self.title("BrainDrive — Settings")
        self.geometry("720x640")
        self.minsize(640, 520)
        self.configure(fg_color=COLORS["bg"])
        self.config_model = config
        self.config_path = config_path
        self.on_save = on_save

        self.transient(master)
        self.grab_set()
        self.focus_force()

        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        title = ctk.CTkLabel(
            self,
            text="Settings",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=COLORS["text"],
            anchor="w",
        )
        title.pack(fill="x", padx=20, pady=(16, 8))

        body = ctk.CTkScrollableFrame(self, fg_color=COLORS["panel"], corner_radius=12)
        body.pack(fill="both", expand=True, padx=20, pady=8)

        # Root folder
        self._section(body, "Root Folder")
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 12))
        self.root_entry = ctk.CTkEntry(row, height=36, placeholder_text="Select OneDrive or folder...")
        self.root_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            row,
            text="Browse",
            width=90,
            height=36,
            fg_color=COLORS["accent_dim"],
            hover_color=COLORS["accent"],
            command=self._browse_root,
        ).pack(side="right")

        # Organized root name
        self._section(body, "Organized Folder Name")
        self.organized_entry = ctk.CTkEntry(body, height=36)
        self.organized_entry.pack(fill="x", padx=12, pady=(0, 12))

        # Minimum confidence
        self._section(body, "Minimum Confidence")
        self.confidence_slider = ctk.CTkSlider(
            body,
            from_=0,
            to=100,
            number_of_steps=100,
            command=self._on_confidence,
        )
        self.confidence_slider.pack(fill="x", padx=12, pady=(0, 4))
        self.confidence_label = ctk.CTkLabel(
            body,
            text="90",
            text_color=COLORS["accent"],
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
        )
        self.confidence_label.pack(anchor="w", padx=12, pady=(0, 12))

        # Toggles
        self._section(body, "Options")
        self.preview_var = ctk.BooleanVar(value=True)
        self.rename_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            body,
            text="Preview before move",
            variable=self.preview_var,
            text_color=COLORS["text"],
            fg_color=COLORS["accent_dim"],
            hover_color=COLORS["accent"],
        ).pack(anchor="w", padx=12, pady=4)
        ctk.CTkCheckBox(
            body,
            text="Auto-rename duplicates",
            variable=self.rename_var,
            text_color=COLORS["text"],
            fg_color=COLORS["accent_dim"],
            hover_color=COLORS["accent"],
        ).pack(anchor="w", padx=12, pady=(4, 12))

        # Extensions
        self._section(body, "Supported Extensions (comma-separated)")
        self.extensions_entry = ctk.CTkEntry(body, height=36)
        self.extensions_entry.pack(fill="x", padx=12, pady=(0, 12))

        # Ignored folders
        self._section(body, "Ignored Folders (comma-separated)")
        self.ignored_entry = ctk.CTkEntry(body, height=36)
        self.ignored_entry.pack(fill="x", padx=12, pady=(0, 12))

        # Keyword rules JSON
        self._section(body, "Keyword Rules (JSON)")
        self.rules_box = ctk.CTkTextbox(
            body,
            height=180,
            font=ctk.CTkFont(family="Consolas", size=12),
            fg_color=COLORS["panel_alt"],
            text_color=COLORS["text"],
        )
        self.rules_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # Actions
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=20, pady=(8, 16))
        ctk.CTkButton(
            actions,
            text="Cancel",
            width=120,
            height=40,
            fg_color=COLORS["panel_alt"],
            hover_color=COLORS["border"],
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            actions,
            text="Save",
            width=120,
            height=40,
            fg_color=COLORS["accent_dim"],
            hover_color=COLORS["accent"],
            command=self._save,
        ).pack(side="right")

    @staticmethod
    def _section(parent, text: str) -> None:
        ctk.CTkLabel(
            parent,
            text=text,
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=12, pady=(8, 4))

    def _load_values(self) -> None:
        cfg = self.config_model
        self.root_entry.delete(0, "end")
        self.root_entry.insert(0, cfg.root_folder)
        self.organized_entry.delete(0, "end")
        self.organized_entry.insert(0, cfg.organized_root)
        self.confidence_slider.set(cfg.minimum_confidence)
        self.confidence_label.configure(text=str(int(cfg.minimum_confidence)))
        self.preview_var.set(cfg.preview_before_move)
        self.rename_var.set(cfg.auto_rename_duplicates)
        self.extensions_entry.delete(0, "end")
        self.extensions_entry.insert(0, ", ".join(cfg.extensions))
        self.ignored_entry.delete(0, "end")
        self.ignored_entry.insert(0, ", ".join(cfg.ignored_folders))
        self.rules_box.delete("1.0", "end")
        self.rules_box.insert(
            "1.0",
            json.dumps(cfg.keyword_rules, indent=2, ensure_ascii=False),
        )

    def _on_confidence(self, value: float) -> None:
        self.confidence_label.configure(text=str(int(float(value))))

    def _browse_root(self) -> None:
        path = filedialog.askdirectory(title="Select Root Folder (OneDrive or other)")
        if path:
            self.root_entry.delete(0, "end")
            self.root_entry.insert(0, path)

    def _save(self) -> None:
        try:
            rules_raw = self.rules_box.get("1.0", "end").strip()
            keyword_rules = json.loads(rules_raw) if rules_raw else {}
            if not isinstance(keyword_rules, dict):
                raise ValueError("Keyword rules must be a JSON object")
        except (json.JSONDecodeError, ValueError) as exc:
            messagebox.showerror("Invalid Rules", f"Keyword rules JSON error:\n{exc}", parent=self)
            return

        extensions = [
            e.strip() if e.strip().startswith(".") else f".{e.strip()}"
            for e in self.extensions_entry.get().split(",")
            if e.strip()
        ]
        ignored = [i.strip() for i in self.ignored_entry.get().split(",") if i.strip()]

        updated = Config(
            root_folder=self.root_entry.get().strip(),
            ignored_folders=ignored,
            extensions=extensions,
            minimum_confidence=int(float(self.confidence_slider.get())),
            preview_before_move=bool(self.preview_var.get()),
            auto_rename_duplicates=bool(self.rename_var.get()),
            organized_root=self.organized_entry.get().strip() or "Organized",
            keyword_rules={str(k): list(v) for k, v in keyword_rules.items()},
        )

        try:
            save_config(updated, self.config_path)
        except OSError as exc:
            messagebox.showerror("Save Failed", str(exc), parent=self)
            return

        self.config_model = updated
        if self.on_save:
            self.on_save(updated)
        messagebox.showinfo("Saved", "Settings saved successfully.", parent=self)
        self.destroy()
