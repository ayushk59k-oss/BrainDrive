"""Reusable CustomTkinter widgets for BrainDrive."""

from __future__ import annotations

from typing import Callable, Optional, Sequence

import customtkinter as ctk
from tkinter import ttk


# Visual system — cool slate / teal (avoid purple/cream AI clichés)
COLORS = {
    "bg": "#0F1419",
    "panel": "#1A2332",
    "panel_alt": "#243044",
    "accent": "#2DD4BF",
    "accent_hover": "#14B8A6",
    "accent_dim": "#0D9488",
    "text": "#E8EEF6",
    "text_muted": "#94A3B8",
    "danger": "#F87171",
    "warning": "#FBBF24",
    "success": "#34D399",
    "border": "#334155",
    "row_alt": "#1E293B",
}


def apply_theme() -> None:
    """Apply global CustomTkinter appearance defaults."""
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")


class SidebarButton(ctk.CTkButton):
    """Left-nav action button with consistent styling."""

    def __init__(
        self,
        master,
        text: str,
        command: Optional[Callable[[], None]] = None,
        **kwargs,
    ) -> None:
        super().__init__(
            master,
            text=text,
            command=command,
            height=40,
            corner_radius=8,
            fg_color=COLORS["panel_alt"],
            hover_color=COLORS["accent_dim"],
            text_color=COLORS["text"],
            anchor="w",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            **kwargs,
        )


class StatCard(ctk.CTkFrame):
    """Compact statistic display (label + value)."""

    def __init__(
        self,
        master,
        title: str,
        value: str = "0",
        **kwargs,
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["panel_alt"],
            corner_radius=10,
            **kwargs,
        )
        self.title_label = ctk.CTkLabel(
            self,
            text=title,
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
            anchor="w",
        )
        self.title_label.pack(fill="x", padx=12, pady=(10, 0))
        self.value_label = ctk.CTkLabel(
            self,
            text=value,
            text_color=COLORS["accent"],
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            anchor="w",
        )
        self.value_label.pack(fill="x", padx=12, pady=(4, 12))

    def set_value(self, value: str | int | float) -> None:
        self.value_label.configure(text=str(value))


class PreviewTable(ctk.CTkFrame):
    """Scrollable preview table backed by ttk.Treeview for performance."""

    COLUMNS = ("current", "suggested", "reason", "confidence")

    def __init__(self, master, **kwargs) -> None:
        super().__init__(master, fg_color=COLORS["panel"], corner_radius=10, **kwargs)

        header = ctk.CTkLabel(
            self,
            text="Preview",
            text_color=COLORS["text"],
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            anchor="w",
        )
        header.pack(fill="x", padx=12, pady=(10, 4))

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:  # noqa: BLE001
            pass
        style.configure(
            "BrainDrive.Treeview",
            background=COLORS["panel_alt"],
            foreground=COLORS["text"],
            fieldbackground=COLORS["panel_alt"],
            borderwidth=0,
            rowheight=26,
            font=("Segoe UI", 10),
        )
        style.configure(
            "BrainDrive.Treeview.Heading",
            background=COLORS["border"],
            foreground=COLORS["text"],
            relief="flat",
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "BrainDrive.Treeview",
            background=[("selected", COLORS["accent_dim"])],
            foreground=[("selected", COLORS["text"])],
        )

        tree_frame = ctk.CTkFrame(self, fg_color="transparent")
        tree_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.tree = ttk.Treeview(
            tree_frame,
            columns=self.COLUMNS,
            show="headings",
            style="BrainDrive.Treeview",
            selectmode="extended",
        )
        self.tree.heading("current", text="Current Path")
        self.tree.heading("suggested", text="Suggested Path")
        self.tree.heading("reason", text="Reason")
        self.tree.heading("confidence", text="Confidence")

        self.tree.column("current", width=280, stretch=True)
        self.tree.column("suggested", width=280, stretch=True)
        self.tree.column("reason", width=260, stretch=True)
        self.tree.column("confidence", width=90, stretch=False, anchor="center")

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        self._count_label = ctk.CTkLabel(
            self,
            text="0 rows",
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family="Segoe UI", size=11),
            anchor="e",
        )
        self._count_label.pack(fill="x", padx=12, pady=(0, 8))

    def clear(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self._count_label.configure(text="0 rows")

    def set_rows(
        self,
        rows: Sequence[tuple[str, str, str, str | float]],
    ) -> None:
        """Replace table contents. Each row: (current, suggested, reason, confidence)."""
        self.clear()
        for row in rows:
            values = (
                row[0],
                row[1],
                row[2],
                f"{float(row[3]):.1f}" if row[3] != "" else "",
            )
            self.tree.insert("", "end", values=values)
        self._count_label.configure(text=f"{len(rows)} rows")
