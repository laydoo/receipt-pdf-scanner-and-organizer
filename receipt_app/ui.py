"""
Thin Tkinter desktop UI for Receipt Renamer.

Delegates parsing, naming/renaming, config, and export to dedicated local modules.
Everything runs on this computer; nothing is uploaded anywhere.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import queue
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import config, exporter, organizer, parser, theme
from .models import (
    COLUMNS,
    FIELDS,
    SPACE_CHOICES,
    SPACE_LABELS,
    ReceiptItem,
    UndoEntry,
)

APP_TITLE = "Receipt Renamer"
EDITABLE_STATUSES = ("ready", "skipped")


class App(tk.Tk):
    ICONS = {"reading": "…", "ready": "●", "renamed": "✓", "skipped": "–", "error": "!"}

    def __init__(self, initial_files: list[str]):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1220x800")
        self.minsize(980, 660)

        self.profiles = config.load_profiles()
        self.settings = config.load_settings(default_profile=self.profiles.default_profile)
        if self.settings.profile not in self.profiles.profiles:
            self.settings.profile = self.profiles.default_profile
        if self.settings.text_size not in theme.TEXT_SIZES:
            self.settings.text_size = "Normal"
        self.fonts = theme.Fonts(self)
        self._base_size = (1220, 800)

        self.items: list[ReceiptItem] = []
        self.current: ReceiptItem | None = None
        self.undo_stack: list[UndoEntry] = []
        self.results: queue.Queue = queue.Queue()
        self._executor = ThreadPoolExecutor(max_workers=2)
        self._loading_fields = False
        self.ocr_ok = False

        self.vars: dict[str, tk.StringVar] = {f.key: tk.StringVar() for f in FIELDS}
        self.widgets: dict[str, ttk.Widget] = {}

        self._build_style()
        self._build_ui()
        # Open large enough for everything at the saved text size.
        self.after(50, lambda: self._fit_window(theme.TEXT_SIZES[self.settings.text_size]))
        self._refresh_ocr_status()
        self.after(100, self._poll_results)

        if initial_files:
            self.add_files([f for f in initial_files if f.lower().endswith(".pdf")])

    # ------------------------------------------------------------------ UI
    def _build_style(self) -> None:
        self.style = ttk.Style(self)
        self.fonts.apply(theme.TEXT_SIZES[self.settings.text_size])
        theme.apply_theme(self, self.style, self.fonts)

    def _add_combo(
        self,
        parent: ttk.Frame,
        label: str,
        var: tk.StringVar,
        values: list[str],
        width: int,
        callback,
        pad_left: int = 0,
    ) -> ttk.Combobox:
        ttk.Label(parent, text=label).pack(side="left", padx=(pad_left, 0))
        cb = ttk.Combobox(parent, textvariable=var, values=values, width=width, state="readonly")
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda _e: callback())
        return cb

    def _build_ui(self) -> None:
        # ---- header bar
        header_bar = ttk.Frame(self, padding=(10, 8))
        header_bar.pack(fill="x")
        ttk.Button(header_bar, text="Open receipts", command=self.open_files, style="Big.Accent.TButton").pack(side="left")
        ttk.Label(
            header_bar,
            text="   🔒 Runs only on this computer. Nothing is uploaded.",
            foreground=theme.OK,
        ).pack(side="left")

        # Text size: drop-down plus a joined A- / A+ pair (also Ctrl/Cmd + and -).
        size_pair = ttk.Frame(header_bar)
        size_pair.pack(side="right")
        self.btn_larger = ttk.Button(size_pair, text="A+", width=3, style="Small.TButton",
                                     command=lambda: self.step_text_size(1))
        self.btn_larger.pack(side="right")
        self.btn_smaller = ttk.Button(size_pair, text="A\u2212", width=3, style="Small.TButton",
                                      command=lambda: self.step_text_size(-1))
        self.btn_smaller.pack(side="right")
        self.var_text_size = tk.StringVar(value=self.settings.text_size)
        cb_size = ttk.Combobox(header_bar, textvariable=self.var_text_size, values=theme.SIZE_NAMES,
                               width=11, state="readonly")
        cb_size.pack(side="right", padx=(4, 4))
        cb_size.bind("<<ComboboxSelected>>", lambda _e: self.set_text_size(self.var_text_size.get()))
        ttk.Label(header_bar, text="Text size:").pack(side="right")

        # ---- settings bar
        settings_bar = ttk.Frame(self, padding=(10, 0, 10, 6))
        settings_bar.pack(fill="x")

        self.var_profile = tk.StringVar(value=self.settings.profile)
        self._add_combo(
            settings_bar, "Profile:", self.var_profile, self.profiles.profile_names(), 12,
            lambda: self._settings_changed(profile_changed=True),
        )

        self.var_dayfirst = tk.StringVar(value="DD/MM" if self.settings.day_first else "MM/DD")
        self._add_combo(
            settings_bar, "Date order (01/02/2025):", self.var_dayfirst, ["MM/DD", "DD/MM"], 7,
            lambda: self._settings_changed(reparse=True), pad_left=12,
        )

        self.var_ext = tk.StringVar(value=self.settings.ext)
        self._add_combo(
            settings_bar, "Extension:", self.var_ext, [".PDF", ".pdf"], 6,
            self._settings_changed, pad_left=12,
        )

        self.var_spaces = tk.StringVar(value=SPACE_LABELS.get(self.settings.spaces, "keep"))
        self._add_combo(
            settings_bar, "Spaces in payee:", self.var_spaces, list(SPACE_CHOICES.keys()), 7,
            self._settings_changed, pad_left=12,
        )

        self.var_ocr = tk.BooleanVar(value=self.settings.use_ocr)
        ttk.Checkbutton(
            settings_bar, text="Use OCR for scanned PDFs", variable=self.var_ocr,
            command=self._settings_changed,
        ).pack(side="left", padx=(14, 4))
        self.lbl_ocr = ttk.Label(settings_bar, text="")
        self.lbl_ocr.pack(side="left")

        # ---- main split: queue | editor | extracted text
        main = ttk.PanedWindow(self, orient="horizontal")
        main.pack(fill="both", expand=True, padx=10)

        # queue
        qf = ttk.Labelframe(main, text="Receipts", padding=6)
        self.queue_list = tk.Listbox(qf, activestyle="none", exportselection=False, width=32)
        self.queue_list.pack(fill="both", expand=True)
        self.queue_list.bind("<<ListboxSelect>>", self._on_queue_select)
        qb = ttk.Frame(qf)
        qb.pack(fill="x", pady=(6, 0))
        ttk.Button(qb, text="Remove from list", command=self.remove_current).pack(side="left")
        main.add(qf, weight=1)

        # editor
        ef = ttk.Labelframe(main, text="Details", padding=10)
        main.add(ef, weight=2)

        for r, spec in enumerate(FIELDS):
            var = self.vars[spec.key]
            if spec.widget == "combo":
                widget: ttk.Widget = ttk.Combobox(ef, textvariable=var, height=18, width=36)
            else:
                widget = ttk.Entry(ef, textvariable=var)
            ttk.Label(ef, text=spec.label).grid(row=r, column=0, sticky="w", pady=4)
            widget.grid(row=r, column=1, sticky="ew", pady=4)
            if spec.hint:
                ttk.Label(ef, text=spec.hint, style="Old.TLabel").grid(row=r, column=2, sticky="w", padx=6)
            widget.bind("<Return>", lambda _e: self.commit_rename() if str(self.btn_rename["state"]) != "disabled" else None)
            var.trace_add("write", lambda *_a: self._on_field_change())
            self.widgets[spec.key] = widget

        ef.columnconfigure(1, weight=1)
        self._refresh_choice_lists()

        # rename preview
        preview_row = len(FIELDS)
        pf = ttk.Labelframe(ef, text="Rename preview", padding=10)
        pf.grid(row=preview_row, column=0, columnspan=3, sticky="ew", pady=(14, 6))
        pf.columnconfigure(1, weight=1)
        ttk.Label(pf, text="Now:").grid(row=0, column=0, sticky="w")
        self.lbl_old = ttk.Label(pf, text="—", style="Old.TLabel")
        self.lbl_old.grid(row=0, column=1, sticky="w")
        ttk.Label(pf, text="New:").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.lbl_new = ttk.Label(pf, text="—", style="Preview.TLabel")
        self.lbl_new.grid(row=1, column=1, sticky="w", pady=(4, 0))
        ttk.Label(pf, text="Folder:").grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.lbl_folder = ttk.Label(pf, text="—", style="Old.TLabel")
        self.lbl_folder.grid(row=2, column=1, sticky="w", pady=(4, 0))
        self.lbl_warn = ttk.Label(pf, text="", style="Warn.TLabel", wraplength=520)
        self.lbl_warn.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        bf = ttk.Frame(ef)
        bf.grid(row=preview_row + 1, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self.btn_rename = ttk.Button(bf, text="✓ Rename & add row", style="Accent.TButton", command=self.commit_rename)
        self.btn_rename.pack(side="left")
        ttk.Button(bf, text="Skip", width=6, command=self.skip_current).pack(side="left", padx=6)
        self.btn_undo = ttk.Button(bf, text="↶ Undo rename", command=self.undo_rename, state="disabled")
        self.btn_undo.pack(side="right")

        self.lbl_status = ttk.Label(ef, text="Click Open receipts to begin.", style="Old.TLabel", wraplength=560)
        self.lbl_status.grid(row=preview_row + 2, column=0, columnspan=3, sticky="w", pady=(10, 0))

        # extracted text
        tf = ttk.Labelframe(main, text="Text found on the receipt", padding=6)
        self.txt = tk.Text(tf, wrap="word", width=40, height=10, font=self.fonts.receipt)
        sb = ttk.Scrollbar(tf, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set, state="disabled")
        sb.pack(side="right", fill="y")
        self.txt.pack(fill="both", expand=True)
        main.add(tf, weight=2)

        # ---- spreadsheet table
        col_summary = " · ".join(COLUMNS)
        sf = ttk.Labelframe(self, text=f"Spreadsheet rows ({col_summary})", padding=6)
        sf.pack(fill="both", expand=False, padx=10, pady=(8, 10))
        self.table = ttk.Treeview(sf, columns=COLUMNS, show="headings", height=4, selectmode="extended")
        for spec in FIELDS:
            self.table.heading(spec.label, text=spec.label)
            self.table.column(spec.label, width=spec.width, anchor=spec.anchor)
        tsb = ttk.Scrollbar(sf, command=self.table.yview)
        self.table.configure(yscrollcommand=tsb.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        tsb.grid(row=0, column=1, sticky="ns")
        sf.columnconfigure(0, weight=1)
        self.table.bind("<Double-1>", self._edit_cell)
        self.table.bind("<Delete>", lambda _e: self.delete_rows())
        self.table.bind("<BackSpace>", lambda _e: self.delete_rows())

        tb = ttk.Frame(sf)
        tb.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(tb, text="Copy all rows", style="Mid.Accent.TButton", command=lambda: self.copy_rows(False)).pack(side="left")
        ttk.Button(tb, text="Copy selected", command=lambda: self.copy_rows(True)).pack(side="left", padx=6)
        self.var_header = tk.BooleanVar(value=self.settings.include_header)
        ttk.Checkbutton(
            tb, text="Include header row", variable=self.var_header,
            command=self._settings_changed,
        ).pack(side="left", padx=6)
        ttk.Button(tb, text="Save as CSV…", command=self.export_csv).pack(side="left", padx=6)
        ttk.Button(tb, text="Delete selected", command=self.delete_rows).pack(side="right")
        ttk.Label(tb, text="Double-click a cell to edit it.  ", style="Old.TLabel").pack(side="right")

        self.bind_all("<Control-o>", lambda _e: self.open_files())
        self.bind_all("<Command-o>", lambda _e: self.open_files())
        for mod in ("Control", "Command"):
            for key in ("plus", "equal", "KP_Add"):
                self.bind_all(f"<{mod}-{key}>", lambda _e: self.step_text_size(1))
            for key in ("minus", "KP_Subtract"):
                self.bind_all(f"<{mod}-{key}>", lambda _e: self.step_text_size(-1))
            self.bind_all(f"<{mod}-0>", lambda _e: self.set_text_size("Normal"))
        self._update_size_buttons()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._update_preview()

    # ------------------------------------------------------------ settings
    def _type_choices(self) -> list[str]:
        return self.profiles.types_for(
            self.settings.profile,
            self.settings.custom_types_for(self.settings.profile),
        )

    def _acct_choices(self) -> list[str]:
        return self.profiles.accounts_with_custom(self.settings.custom_accounts)

    def _refresh_choice_lists(self) -> None:
        self.widgets["ttype"]["values"] = self._type_choices()
        self.widgets["acct"]["values"] = self._acct_choices()

    # ------------------------------------------------------------ text size
    def set_text_size(self, name: str) -> None:
        if name not in theme.TEXT_SIZES:
            return
        factor = theme.TEXT_SIZES[name]
        self.settings.text_size = name
        self.var_text_size.set(name)
        self.fonts.apply(factor)
        self.style.configure("Treeview", rowheight=self.fonts.row_height())
        config.save_settings(self.settings)
        self._update_size_buttons()
        self._fit_window(factor)

    def step_text_size(self, delta: int) -> None:
        names = theme.SIZE_NAMES
        i = names.index(self.settings.text_size) + delta
        self.set_text_size(names[max(0, min(len(names) - 1, i))])

    def _update_size_buttons(self) -> None:
        i = theme.SIZE_NAMES.index(self.settings.text_size)
        self.btn_smaller.configure(state="disabled" if i == 0 else "normal")
        self.btn_larger.configure(state="disabled" if i == len(theme.SIZE_NAMES) - 1 else "normal")

    def _fit_window(self, factor: float) -> None:
        """Grow the window so larger text still fits; never shrink what the user chose."""
        self.update_idletasks()
        bw, bh = self._base_size
        want_w = max(self.winfo_width(), int(bw * factor), self.winfo_reqwidth())
        want_h = max(self.winfo_height(), int(bh * factor), self.winfo_reqheight())
        want_w = min(want_w, self.winfo_screenwidth() - 40)
        want_h = min(want_h, self.winfo_screenheight() - 80)
        self.minsize(min(int(980 * factor), want_w), min(int(660 * factor), want_h))
        if (want_w, want_h) != (self.winfo_width(), self.winfo_height()):
            self.geometry(f"{want_w}x{want_h}")

    def _settings_changed(self, reparse: bool = False, profile_changed: bool = False) -> None:
        self.settings.profile = self.var_profile.get()
        self.settings.day_first = self.var_dayfirst.get() == "DD/MM"
        self.settings.ext = self.var_ext.get()
        self.settings.spaces = SPACE_CHOICES[self.var_spaces.get()]
        self.settings.use_ocr = self.var_ocr.get()
        self.settings.include_header = self.var_header.get()
        config.save_settings(self.settings)

        if profile_changed:
            self._refresh_choice_lists()
            # A Type from the old profile would otherwise be added to the new profile's list on rename.
            choices = {t.casefold() for t in self._type_choices()}
            for it in self.items:
                if it.status in EDITABLE_STATUSES and it.ttype.strip().casefold() not in choices:
                    it.ttype = ""
            if self.current and self.current.status in EDITABLE_STATUSES:
                self._loading_fields = True
                self.vars["ttype"].set(self.current.ttype)
                self._loading_fields = False
        if reparse:
            for it in self.items:
                if it.status == "ready" and it.data:
                    d = parser.parse_text(
                        it.data.raw_text,
                        day_first=self.settings.day_first,
                        account_hints=self.profiles.account_hints,
                    )
                    it.data.date_options = d.date_options
                    it.date = d.date
            if self.current:
                self._show_item(self.current)
        self._update_preview()

    def _refresh_ocr_status(self) -> None:
        ok, msg = parser.ocr_available()
        self.ocr_ok = ok
        self.lbl_ocr.configure(text=f"({msg})", style="Ok.TLabel" if ok else "Old.TLabel")

    # --------------------------------------------------------------- files
    def open_files(self) -> None:
        files = filedialog.askopenfilenames(
            title="Choose PDF receipts",
            initialdir=self.settings.last_dir or str(Path.home()),
            filetypes=[("PDF files", "*.pdf *.PDF"), ("All files", "*.*")],
        )
        if files:
            self.settings.last_dir = str(Path(files[0]).parent)
            config.save_settings(self.settings)
            self.add_files(list(files))

    def add_files(self, files: list[str]) -> None:
        existing = {str(it.path.resolve()) for it in self.items}
        use_ocr = self.settings.use_ocr
        day_first = self.settings.day_first
        hints = dict(self.profiles.account_hints)
        first_new: ReceiptItem | None = None

        for f in files:
            p = Path(f)
            if not p.is_file() or str(p.resolve()) in existing:
                continue
            it = ReceiptItem(p)
            self.items.append(it)
            existing.add(str(it.path))
            first_new = first_new or it
            self._executor.submit(self._parse_worker, it, use_ocr, day_first, hints)

        self._refresh_queue()
        if first_new and (self.current is None or self.current.status in ("renamed", "skipped")):
            self._select_item(first_new)

    def _parse_worker(
        self,
        it: ReceiptItem,
        use_ocr: bool,
        day_first: bool,
        account_hints: dict[str, str],
    ) -> None:
        try:
            data = parser.parse_pdf(
                it.path,
                use_ocr=use_ocr,
                day_first=day_first,
                account_hints=account_hints,
            )
            self.results.put((it, data, ""))
        except Exception as e:  # noqa: BLE001
            self.results.put((it, None, str(e)))

    def _poll_results(self) -> None:
        try:
            while True:
                it, data, err = self.results.get_nowait()
                if err:
                    it.status, it.error = "error", err
                else:
                    it.data = data
                    it.date, it.amount, it.payee, it.acct = data.date, data.amount, data.payee, data.acct
                    it.status = "ready"
                self._refresh_queue()
                if it is self.current:
                    self._show_item(it)
        except queue.Empty:
            pass
        self.after(150, self._poll_results)

    # --------------------------------------------------------------- queue
    def _refresh_queue(self) -> None:
        sel = self.items.index(self.current) if self.current in self.items else None
        self.queue_list.delete(0, "end")
        for it in self.items:
            self.queue_list.insert("end", f" {self.ICONS[it.status]}  {it.path.name}")
            color = {"renamed": theme.OK, "skipped": theme.SKIPPED, "error": theme.ERROR}.get(it.status)
            if color:
                self.queue_list.itemconfig("end", foreground=color)
        if sel is not None:
            self.queue_list.selection_set(sel)
            self.queue_list.see(sel)

    def _on_queue_select(self, _e=None) -> None:
        s = self.queue_list.curselection()
        if s:
            self._select_item(self.items[s[0]])

    def _select_item(self, it: ReceiptItem) -> None:
        self._store_fields()
        self.current = it
        self._refresh_queue()
        self._show_item(it)

    def _store_fields(self) -> None:
        it = self.current
        if it and it.status in EDITABLE_STATUSES:
            for spec in FIELDS:
                setattr(it, spec.key, self.vars[spec.key].get())

    def _clear_fields(self) -> None:
        self._loading_fields = True
        for var in self.vars.values():
            var.set("")
        self._loading_fields = False

    def _show_item(self, it: ReceiptItem) -> None:
        self._loading_fields = True
        d = it.data
        for spec in FIELDS:
            self.vars[spec.key].set(getattr(it, spec.key))
        self.widgets["date"]["values"] = d.date_options if d else []
        self.widgets["amount"]["values"] = d.amount_options if d else []
        self._loading_fields = False

        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        if it.status == "reading":
            self.txt.insert("end", "Reading receipt…")
        elif d:
            self.txt.insert("end", d.raw_text.strip() or "(No text could be read from this PDF.)")
        self.txt.configure(state="disabled")

        msg = {
            "reading": "Reading this receipt…",
            "renamed": f"Already renamed from “{it.original.name}”.",
            "skipped": "Skipped. You can still fill in the details and rename it.",
            "error": f"Couldn't read this PDF: {it.error}",
        }.get(it.status, "")
        if it.status == "ready" and d:
            how = {
                "text": "Read the text in the PDF.",
                "ocr": "Read with OCR (scanned receipt), so double-check the values.",
            }.get(d.method)
            if d.method == "none":
                how = (
                    "No text found. This looks like a scanned receipt. "
                    + (
                        "OCR found nothing either."
                        if self.ocr_ok and self.var_ocr.get()
                        else "Turn on OCR (see README) or type the details in."
                    )
                )
            missing = [n for n, v in (("date", it.date), ("amount", it.amount), ("payee", it.payee)) if not v]
            msg = how + (
                f"  Couldn't find: {', '.join(missing)}. Please fill in."
                if missing
                else "  Check the values, then rename."
            )
        self.lbl_status.configure(text=msg)
        self._update_preview()
        if it.status == "ready":
            (self.widgets["payee"] if not it.payee else self.widgets["ttype"]).focus_set()

    def _on_field_change(self) -> None:
        if not self._loading_fields:
            self._store_fields()
            self._update_preview()

    # ------------------------------------------------------------- preview
    def _current_plan(self, it: ReceiptItem):
        return organizer.plan_rename(
            it,
            date_str=self.vars["date"].get(),
            payee=self.vars["payee"].get(),
            settings=self.settings,
        )

    def _update_preview(self) -> None:
        it = self.current
        can_edit = bool(it) and it.status in EDITABLE_STATUSES
        if not it:
            for lbl in (self.lbl_old, self.lbl_new, self.lbl_folder):
                lbl.configure(text="—")
            self.lbl_warn.configure(text="")
            can_rename = False
        else:
            self.lbl_old.configure(text=it.path.name)
            self.lbl_folder.configure(text=str(it.path.parent))
            if can_edit:
                plan = self._current_plan(it)
                self.lbl_new.configure(text=plan.target.name if plan.target else "—")
                messages = plan.errors + plan.notices
                if messages:
                    self.lbl_warn.configure(text="⚠ " + "  ".join(messages), style="Warn.TLabel")
                else:
                    self.lbl_warn.configure(
                        text="Looks good. The original file will be renamed to the name above.",
                        style="Ok.TLabel",
                    )
                can_rename = plan.ok
            else:
                self.lbl_new.configure(text=it.path.name if it.status == "renamed" else "—")
                self.lbl_warn.configure(text="")
                can_rename = False

        self.btn_rename.configure(state="normal" if can_rename else "disabled")
        self.btn_undo.configure(state="normal" if self.undo_stack else "disabled")

    # -------------------------------------------------------------- commit
    def _remember_choice(self, raw: str, choices: list[str], store_list: list[str]) -> str:
        """Return canonical match if present; otherwise remember new value in settings."""
        cleaned = raw.strip()
        if not cleaned:
            return ""
        canon = {c.casefold(): c for c in choices}.get(cleaned.casefold())
        if canon:
            return canon
        store_list.append(cleaned)
        self._refresh_choice_lists()
        config.save_settings(self.settings)
        return cleaned

    def _canonicalize_and_remember(self, key: str, choices: list[str], store_list: list[str]) -> None:
        canon = self._remember_choice(self.vars[key].get(), choices, store_list)
        if canon:
            self.vars[key].set(canon)

    def commit_rename(self, rename: bool = True) -> None:
        it = self.current
        if not it or it.status not in EDITABLE_STATUSES:
            return

        self._canonicalize_and_remember(
            "ttype", self._type_choices(), self.settings.custom_types_for(self.settings.profile)
        )
        self._canonicalize_and_remember("acct", self._acct_choices(), self.settings.custom_accounts)
        self._store_fields()

        old = it.path
        if rename:
            plan = self._current_plan(it)
            if not plan.ok or plan.target is None:
                return
            try:
                organizer.apply_rename(old, plan.target)
            except OSError as e:
                messagebox.showerror(
                    APP_TITLE,
                    f"Couldn't rename the file.\n\n{e}\n\n"
                    "If it's open in another program, close it and try again.",
                )
                return
            it.path = plan.target
            it.status = "renamed"

        row_iid = self.table.insert("", "end", values=exporter.sanitize_row(it.row_values()))
        self.table.see(row_iid)

        if rename:
            self.undo_stack.append(UndoEntry(new_path=it.path, old_path=old, row_iid=row_iid))
            self.lbl_status.configure(text=f"Renamed to “{it.path.name}” and added a row.")
        else:
            it.status = "skipped"
            self.lbl_status.configure(text="Added a row. The file was not renamed.")
        self._refresh_queue()
        self._next_item()

    def skip_current(self) -> None:
        if self.current and self.current.status == "ready":
            self.current.status = "skipped"
            self._refresh_queue()
        self._next_item()

    def _next_item(self) -> None:
        start = self.items.index(self.current) if self.current in self.items else -1
        for it in self.items[start + 1:] + self.items[:start + 1]:
            if it.status in ("ready", "reading"):
                self._select_item(it)
                return
        self._update_preview()

    def undo_rename(self) -> None:
        if not self.undo_stack:
            return
        entry = self.undo_stack.pop()
        try:
            organizer.revert_rename(entry.new_path, entry.old_path)
        except OSError as e:
            self.undo_stack.append(entry)
            messagebox.showerror(APP_TITLE, f"Couldn't undo the rename.\n\n{e}")
            return

        for it in self.items:
            if it.path == entry.new_path:
                it.path, it.status = entry.old_path, "ready"
                self._select_item(it)
                break
        if self.table.exists(entry.row_iid):
            self.table.delete(entry.row_iid)
        self.lbl_status.configure(text=f"Undone: back to “{entry.old_path.name}”.")
        self._refresh_queue()
        self._update_preview()

    def remove_current(self) -> None:
        if self.current in self.items:
            i = self.items.index(self.current)
            self.items.remove(self.current)
            self.current = None
            self._refresh_queue()
            if self.items:
                self._select_item(self.items[min(i, len(self.items) - 1)])
            else:
                self._clear_fields()
                self._update_preview()

    # --------------------------------------------------------------- table
    def _rows(self, selected_only: bool) -> list[tuple]:
        iids = self.table.selection() if selected_only else self.table.get_children()
        return [self.table.item(i, "values") for i in iids]

    def copy_rows(self, selected_only: bool) -> None:
        rows = self._rows(selected_only)
        if not rows:
            messagebox.showinfo(
                APP_TITLE,
                "There are no rows to copy yet." if not selected_only else "Select one or more rows first.",
            )
            return
        tsv = exporter.format_tsv(rows, include_header=self.var_header.get())
        self.clipboard_clear()
        self.clipboard_append(tsv)
        self.update()
        self.lbl_status.configure(text=f"Copied {len(rows)} row(s). Click a cell in your spreadsheet and paste.")

    def export_csv(self) -> None:
        rows = self._rows(False)
        if not rows:
            messagebox.showinfo(APP_TITLE, "There are no rows to save yet.")
            return
        f = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="receipts.csv",
            initialdir=self.settings.last_dir,
        )
        if f:
            exporter.write_csv(f, rows)
            self.lbl_status.configure(text=f"Saved {len(rows)} row(s) to {f}")

    def delete_rows(self) -> None:
        for i in self.table.selection():
            self.table.delete(i)

    def _edit_cell(self, event) -> None:
        iid = self.table.identify_row(event.y)
        col = self.table.identify_column(event.x)
        if not iid or not col:
            return
        box = self.table.bbox(iid, col)
        if not box:
            return
        ci = int(col[1:]) - 1
        spec = FIELDS[ci]
        x, y, w, h = box
        val = self.table.item(iid, "values")[ci]
        e = ttk.Entry(self.table)
        e.insert(0, val)
        e.select_range(0, "end")
        e.place(x=x, y=y, width=w, height=h)
        e.focus_set()

        closed = False

        def done(_=None, save: bool = True) -> None:
            nonlocal closed
            if closed:
                return
            closed = True
            if save:
                raw = e.get()
                if spec.key == "ttype":
                    raw = self._remember_choice(
                        raw, self._type_choices(), self.settings.custom_types_for(self.settings.profile)
                    )
                elif spec.key == "acct":
                    raw = self._remember_choice(raw, self._acct_choices(), self.settings.custom_accounts)
                vals = list(self.table.item(iid, "values"))
                vals[ci] = exporter.sanitize_cell(raw, is_numeric=spec.is_numeric)
                self.table.item(iid, values=vals)
            e.destroy()

        e.bind("<Return>", done)
        e.bind("<FocusOut>", done)
        e.bind("<Escape>", lambda _: done(save=False))

    def _on_close(self) -> None:
        if self.table.get_children():
            if not messagebox.askyesno(
                APP_TITLE,
                "Rows in the table are not saved when you close the app.\n\n"
                "Have you copied them to your spreadsheet? Close anyway?",
            ):
                return
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.destroy()


def main() -> None:
    app = App(sys.argv[1:])
    app.mainloop()
