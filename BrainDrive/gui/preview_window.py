"""Dedicated preview review window for BrainDrive."""

from __future__ import annotations

from typing import Callable, Optional, Sequence

import customtkinter as ctk

from engine.preview import PreviewRow
from gui.widgets import COLORS, PreviewTable


class PreviewWindow(ctk.CTkToplevel):
    """Full-window preview of proposed file moves before confirmation."""

    def __init__(
        self,
        master,
        rows: Sequence[PreviewRow],
        on_confirm: Optional[Callable[[], None]] = None,
        csv_path: str = "",
    ) -> None:
        super().__init__(master)
        self.title("BrainDrive — Preview")
        self.geometry("1100x640")
        self.minsize(800, 480)
        self.configure(fg_color=COLORS["bg"])
        self.on_confirm = on_confirm
        self.rows = list(rows)

        self.transient(master)
        self.focus_force()

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(16, 8))

        ctk.CTkLabel(
            header,
            text="Move Preview",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=COLORS["text"],
        ).pack(side="left")

        subtitle = (
            f"{len(self.rows)} files proposed"
            + (f"  ·  {csv_path}" if csv_path else "")
        )
        ctk.CTkLabel(
            header,
            text=subtitle,
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
        ).pack(side="left", padx=16)

        self.table = PreviewTable(self)
        self.table.pack(fill="both", expand=True, padx=20, pady=8)
        self.table.set_rows(
            [
                (r.current_path, r.suggested_path, r.reason, r.confidence)
                for r in self.rows
            ]
        )

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=20, pady=(8, 16))

        ctk.CTkButton(
            actions,
            text="Close",
            width=120,
            height=40,
            fg_color=COLORS["panel_alt"],
            hover_color=COLORS["border"],
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            actions,
            text="Confirm Move",
            width=160,
            height=40,
            fg_color=COLORS["accent_dim"],
            hover_color=COLORS["accent"],
            command=self._confirm,
        ).pack(side="right")

        note = ctk.CTkLabel(
            actions,
            text="Files are not moved until you confirm.",
            text_color=COLORS["warning"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        note.pack(side="left")

    def _confirm(self) -> None:
        if self.on_confirm:
            self.on_confirm()
        self.destroy()
