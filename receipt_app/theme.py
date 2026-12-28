"""Charcoal colour theme and adjustable text size for the Tkinter UI.

All colours live here so the look can be tuned in one place. The window uses
the same colours on every system, whatever the computer's light/dark setting.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# ---- palette (charcoal) --------------------------------------------------
BG = "#2b2d31"            # window and panels
FIELD = "#222327"         # entries, lists, receipt text, table body
HEADER = "#36383d"        # table header, disabled buttons
BORDER = "#4b4d53"        # panel and field borders
FIELD_BORDER = "#575a61"
BUTTON = "#41434a"
BUTTON_HOVER = "#4b4e55"
BUTTON_BORDER = "#62656c"
FG = "#e4e4e1"            # main text
MUTED = "#a5a6aa"         # hints and secondary text
DISABLED_FG = "#7d7e83"
SELECT = "#3b5781"        # selected receipt / row
OK = "#6fcf8f"            # "looks good", renamed
WARN = "#f0a35a"          # warnings
ERROR = "#f28b82"         # unreadable file
SKIPPED = "#8d8e93"
ACCENT = "#2f6f3e"        # green action buttons
ACCENT_ACTIVE = "#275c33"

# ---- text size -----------------------------------------------------------
TEXT_SIZES: dict[str, float] = {"Small": 0.9, "Normal": 1.0, "Large": 1.15, "Extra large": 1.3}
SIZE_NAMES = list(TEXT_SIZES)

_TK_FONTS = ("TkDefaultFont", "TkTextFont", "TkFixedFont", "TkHeadingFont", "TkMenuFont", "TkTooltipFont")


def _scaled(base: int, factor: float) -> int:
    """Scale a Tk font size, keeping its sign (negative sizes are pixels)."""
    sign = -1 if base < 0 else 1
    return sign * max(6, round(abs(base) * factor))


class Fonts:
    """The app's fonts. Tk's built-in fonts plus a few of our own, all scaled together."""

    def __init__(self, root: tk.Misc):
        self._base: list[tuple[tkfont.Font, int]] = []
        for name in _TK_FONTS:
            try:
                f = tkfont.nametofont(name, root=root)
            except tk.TclError:
                continue
            self._base.append((f, int(f.cget("size"))))

        default = tkfont.nametofont("TkDefaultFont", root=root).actual()
        fixed = tkfont.nametofont("TkFixedFont", root=root).actual()
        d = int(tkfont.nametofont("TkDefaultFont", root=root).cget("size")) or 10
        fx = int(tkfont.nametofont("TkFixedFont", root=root).cget("size")) or 10

        def own(family: str, size: int, weight: str = "normal") -> tkfont.Font:
            f = tkfont.Font(root=root, family=family, size=size, weight=weight)
            self._base.append((f, size))
            return f

        self.bold = own(default["family"], d, "bold")
        self.big = own(default["family"], _scaled(d, 1.3), "bold")        # Open receipts
        self.mid = own(default["family"], _scaled(d, 1.1), "bold")        # Copy all rows
        self.preview = own(fixed["family"], _scaled(fx, 1.2), "bold")     # new file name
        self.receipt = own(fixed["family"], _scaled(fx, 0.95))            # receipt text

    def apply(self, factor: float) -> None:
        for f, base in self._base:
            f.configure(size=_scaled(base, factor))

    def row_height(self) -> int:
        return int(tkfont.nametofont("TkDefaultFont").metrics("linespace") * 1.45) + 2


def apply_theme(root: tk.Tk, style: ttk.Style, fonts: Fonts) -> None:
    """Paint every widget in the charcoal theme."""
    # "clam" on every system: the native Mac and Windows themes ignore colours.
    if "clam" in style.theme_names():
        style.theme_use("clam")

    root.configure(bg=BG)
    # Plain Tk widgets (lists, text box, combobox drop-downs) follow these defaults.
    for pattern, value in (
        ("*Listbox.background", FIELD), ("*Listbox.foreground", FG),
        ("*Listbox.selectBackground", SELECT), ("*Listbox.selectForeground", FG),
        ("*Listbox.highlightThickness", 1), ("*Listbox.highlightBackground", FIELD_BORDER),
        ("*Listbox.highlightColor", FIELD_BORDER), ("*Listbox.borderWidth", 0),
        ("*Text.background", FIELD), ("*Text.foreground", FG), ("*Text.insertBackground", FG),
        ("*Text.selectBackground", SELECT), ("*Text.highlightThickness", 1),
        ("*Text.highlightBackground", FIELD_BORDER), ("*Text.highlightColor", FIELD_BORDER),
        ("*Text.borderWidth", 0),
        ("*TCombobox*Listbox.background", FIELD), ("*TCombobox*Listbox.foreground", FG),
        ("*TCombobox*Listbox.selectBackground", SELECT), ("*TCombobox*Listbox.selectForeground", FG),
    ):
        root.option_add(pattern, value)

    style.configure(
        ".", background=BG, foreground=FG, fieldbackground=FIELD, bordercolor=BORDER,
        lightcolor=BG, darkcolor=BG, troughcolor=FIELD, selectbackground=SELECT,
        selectforeground=FG, insertcolor=FG, focuscolor=SELECT, arrowcolor=FG,
    )
    style.map(".", foreground=[("disabled", DISABLED_FG)])
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=FG)
    style.configure("TLabelframe", background=BG, bordercolor=BORDER, lightcolor=BG, darkcolor=BG)
    style.configure("TLabelframe.Label", background=BG, foreground=FG)
    style.configure("TPanedwindow", background=BG)
    style.configure("Sash", background=BG, sashthickness=6, gripcount=0)

    style.configure("TButton", background=BUTTON, foreground=FG, bordercolor=BUTTON_BORDER,
                    lightcolor=BUTTON, darkcolor=BUTTON, padding=(10, 3))
    style.map(
        "TButton",
        background=[("disabled", HEADER), ("pressed", BUTTON_HOVER), ("active", BUTTON_HOVER)],
        foreground=[("disabled", DISABLED_FG)],
        bordercolor=[("disabled", BORDER)],
        lightcolor=[("disabled", HEADER), ("active", BUTTON_HOVER)],
        darkcolor=[("disabled", HEADER), ("active", BUTTON_HOVER)],
    )
    style.configure("Accent.TButton", font=fonts.bold, background=ACCENT, foreground="#ffffff",
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT, focuscolor="#ffffff")
    style.map(
        "Accent.TButton",
        background=[("disabled", HEADER), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_ACTIVE)],
        foreground=[("disabled", DISABLED_FG)],
        bordercolor=[("disabled", BORDER)],
        lightcolor=[("disabled", HEADER), ("active", ACCENT_ACTIVE)],
        darkcolor=[("disabled", HEADER), ("active", ACCENT_ACTIVE)],
    )
    style.configure("Big.Accent.TButton", font=fonts.big, padding=(18, 7))
    style.configure("Mid.Accent.TButton", font=fonts.mid, padding=(14, 5))
    style.configure("Small.TButton", padding=(6, 3))

    for widget in ("TEntry", "TCombobox"):
        style.configure(widget, fieldbackground=FIELD, foreground=FG, insertcolor=FG,
                        bordercolor=FIELD_BORDER, lightcolor=FIELD, darkcolor=FIELD,
                        background=BUTTON, arrowcolor=FG, selectbackground=SELECT, selectforeground=FG)
        style.map(widget,
                  fieldbackground=[("readonly", FIELD), ("disabled", BG)],
                  foreground=[("disabled", DISABLED_FG), ("readonly", FG)],
                  background=[("active", BUTTON_HOVER), ("pressed", BUTTON_HOVER)],
                  bordercolor=[("focus", SELECT)],
                  selectbackground=[("readonly", FIELD)])

    style.configure("TCheckbutton", background=BG, foreground=FG, indicatorbackground=FIELD,
                    indicatorforeground=FG, upperbordercolor=FIELD_BORDER, lowerbordercolor=FIELD_BORDER)
    style.map("TCheckbutton", background=[("active", BG)],
              indicatorbackground=[("selected", ACCENT), ("pressed", BUTTON_HOVER)],
              indicatorforeground=[("selected", "#ffffff")])

    style.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=FG,
                    bordercolor=FIELD_BORDER, lightcolor=FIELD, darkcolor=FIELD,
                    rowheight=fonts.row_height())
    style.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", FG)])
    style.configure("Treeview.Heading", background=HEADER, foreground=FG, bordercolor=BORDER,
                    lightcolor=HEADER, darkcolor=HEADER, relief="flat")
    style.map("Treeview.Heading", background=[("active", BUTTON_HOVER)])

    style.configure("TScrollbar", background=BUTTON, troughcolor=FIELD, bordercolor=BORDER,
                    lightcolor=BUTTON, darkcolor=BUTTON, arrowcolor=FG)
    style.map("TScrollbar", background=[("active", BUTTON_HOVER)])

    style.configure("Preview.TLabel", font=fonts.preview, foreground=FG)
    style.configure("Old.TLabel", foreground=MUTED)
    style.configure("Warn.TLabel", foreground=WARN)
    style.configure("Ok.TLabel", foreground=OK)
