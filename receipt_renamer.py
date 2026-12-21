"""
Receipt Renamer: a local desktop app.

  1. Open one or more PDF receipts.
  2. The app reads each receipt and fills in Date, Amount and Payee.
  3. Check or correct them, add a Transaction Type and Notes.
  4. Preview the new file name, then click "Rename" to rename the original file.
  5. Copy the rows and paste them into your spreadsheet
     (columns: Date, Amount, Payee, Transaction Type, Notes).

Everything runs on this computer. Nothing is uploaded anywhere.
"""

from __future__ import annotations

import csv
import json
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import receipt_parser as rp

APP_TITLE = "Receipt Renamer"
SETTINGS_FILE = Path.home() / ".receipt_renamer.json"
COLUMNS = ("Date", "Amount", "Payee", "Transaction Type", "Notes")
# The Transaction Type choices. Edit this list to change them.
# Types you type in the app that aren't here are saved as "custom_types" in the settings file.
TRANSACTION_TYPES = [
    "Banking fee",
    "Books & publications",
    "Capital / Equipment",
    "Cellphone",
    "Clinical Overhead",
    "CME",
    "CME accomodations",
    "CME food",
    "CME travel",
    "Computer equipment",
    "Corporate expense",
    "Dues",
    "ERROR",
    "Gift",
    "Insurance",
    "Interest on business loans",
    "Internet",
    "Invest",
    "Investment Fee",
    "Loan",
    "Meals and Entertainment",
    "Medical equipment",
    "Office expenses",
    "Pager",
    "PERSONAL INCOME",
    "Private health service plan premiums",
    "Professional fees",
    "REFUND",
    "REIMBURSE",
    "Rent",
    "Subscriptions",
    "Tax - Corp Income",
    "Tax - PAYROLL remit",
    "Work travel",
]


def load_settings() -> dict:
    defaults = {
        "day_first": False,
        "ext": ".PDF",
        "spaces": " ",
        "use_ocr": True,
        "include_header": False,
        "custom_types": [],
        "last_dir": str(Path.home()),
    }
    try:
        defaults.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    defaults.pop("types", None)  # older versions saved the whole list here; the list now lives in the code
    return defaults


def save_settings(s: dict) -> None:
    try:
        SETTINGS_FILE.write_text(json.dumps(s, indent=2), encoding="utf-8")
    except Exception:
        pass


def tsv_cell(v: str) -> str:
    return str(v).replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


class Item:
    """One receipt in the queue."""

    def __init__(self, path: Path):
        self.path = path.resolve()
        self.original = self.path
        self.status = "reading"   # reading / ready / renamed / skipped / error
        self.data: rp.ReceiptData | None = None
        self.error = ""
        # user's edits
        self.date = self.amount = self.payee = ""
        self.ttype = self.notes = ""


class App(tk.Tk):
    def __init__(self, initial_files: list[str]):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1180x780")
        self.minsize(960, 640)

        self.settings = load_settings()
        self.items: list[Item] = []
        self.current: Item | None = None
        self.undo_stack: list[tuple[Path, Path, str]] = []  # (new, old, table row iid)
        self.results: queue.Queue = queue.Queue()
        self._loading_fields = False

        self._build_style()
        self._build_ui()
        self._refresh_ocr_status()
        self.after(100, self._poll_results)

        if initial_files:
            self.add_files([f for f in initial_files if f.lower().endswith(".pdf")])

    # ------------------------------------------------------------------ UI
    def _build_style(self):
        style = ttk.Style(self)
        if "clam" in style.theme_names() and sys.platform.startswith("linux"):
            style.theme_use("clam")
        style.configure("Preview.TLabel", font=("TkFixedFont", 12, "bold"))
        style.configure("Old.TLabel", foreground="#666")
        style.configure("Warn.TLabel", foreground="#b45309")
        style.configure("Ok.TLabel", foreground="#15803d")
        style.configure("Accent.TButton", font=("TkDefaultFont", 10, "bold"))

    def _build_ui(self):
        # ---- top bar
        top = ttk.Frame(self, padding=(10, 8))
        top.pack(fill="x")
        ttk.Button(top, text="Open PDF receipts…", command=self.open_files, style="Accent.TButton").pack(side="left")
        ttk.Label(top, text="   🔒 Runs only on this computer. Nothing is uploaded.", foreground="#15803d").pack(side="left")
        top = ttk.Frame(self, padding=(10, 0, 10, 6))
        top.pack(fill="x")

        ttk.Label(top, text="Date order for 01/02/2025:").pack(side="left")
        self.var_dayfirst = tk.StringVar(value="DD/MM" if self.settings["day_first"] else "MM/DD")
        cb = ttk.Combobox(top, textvariable=self.var_dayfirst, values=["MM/DD", "DD/MM"], width=7, state="readonly")
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._settings_changed(reparse=True))

        ttk.Label(top, text="   Extension:").pack(side="left")
        self.var_ext = tk.StringVar(value=self.settings["ext"])
        cb = ttk.Combobox(top, textvariable=self.var_ext, values=[".PDF", ".pdf"], width=6, state="readonly")
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._settings_changed())

        ttk.Label(top, text="   Spaces in payee:").pack(side="left")
        self.var_spaces = tk.StringVar(value={" ": "keep", "_": "_", "-": "-", "": "remove"}.get(self.settings["spaces"], "keep"))
        cb = ttk.Combobox(top, textvariable=self.var_spaces, values=["keep", "_", "-", "remove"], width=7, state="readonly")
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._settings_changed())

        self.var_ocr = tk.BooleanVar(value=self.settings["use_ocr"])
        ttk.Checkbutton(top, text="Use OCR for scanned PDFs", variable=self.var_ocr,
                        command=self._settings_changed).pack(side="left", padx=(14, 4))
        self.lbl_ocr = ttk.Label(top, text="")
        self.lbl_ocr.pack(side="left")


        # ---- main split: queue | editor | text
        main = ttk.PanedWindow(self, orient="horizontal")
        main.pack(fill="both", expand=True, padx=10)

        # queue
        qf = ttk.Labelframe(main, text="Receipts", padding=6)
        self.queue_list = tk.Listbox(qf, activestyle="none", exportselection=False, width=34)
        self.queue_list.pack(fill="both", expand=True)
        self.queue_list.bind("<<ListboxSelect>>", self._on_queue_select)
        qb = ttk.Frame(qf)
        qb.pack(fill="x", pady=(6, 0))
        ttk.Button(qb, text="Remove from list", command=self.remove_current).pack(side="left")
        main.add(qf, weight=1)

        # editor
        ef = ttk.Labelframe(main, text="Details", padding=10)
        main.add(ef, weight=2)
        self.var_date = tk.StringVar()
        self.var_amount = tk.StringVar()
        self.var_payee = tk.StringVar()
        self.var_type = tk.StringVar()
        self.var_notes = tk.StringVar()

        def row(r, label, widget, hint=""):
            ttk.Label(ef, text=label).grid(row=r, column=0, sticky="w", pady=4)
            widget.grid(row=r, column=1, sticky="ew", pady=4)
            if hint:
                ttk.Label(ef, text=hint, style="Old.TLabel").grid(row=r, column=2, sticky="w", padx=6)

        self.cb_date = ttk.Combobox(ef, textvariable=self.var_date)
        row(0, "Date", self.cb_date, "YYYY-MM-DD · pick another")
        self.cb_amount = ttk.Combobox(ef, textvariable=self.var_amount)
        row(1, "Amount", self.cb_amount, "pick another if wrong")
        self.ent_payee = ttk.Entry(ef, textvariable=self.var_payee)
        row(2, "Payee", self.ent_payee)
        self.cb_type = ttk.Combobox(ef, textvariable=self.var_type, values=self._type_choices(), height=18, width=38)
        row(3, "Transaction Type", self.cb_type, "type a new one to add it")
        self.ent_notes = ttk.Entry(ef, textvariable=self.var_notes)
        row(4, "Notes", self.ent_notes)
        ef.columnconfigure(1, weight=1)

        for v in (self.var_date, self.var_amount, self.var_payee, self.var_type, self.var_notes):
            v.trace_add("write", lambda *a: self._on_field_change())

        # preview
        pf = ttk.Labelframe(ef, text="Rename preview", padding=10)
        pf.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(14, 6))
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
        bf.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self.btn_rename = ttk.Button(bf, text="✓ Rename & add row", style="Accent.TButton", command=self.commit_rename)
        self.btn_rename.pack(side="left")
        self.btn_rowonly = ttk.Button(bf, text="Add row only", command=lambda: self.commit_rename(rename=False))
        self.btn_rowonly.pack(side="left", padx=6)
        ttk.Button(bf, text="Skip", width=6, command=self.skip_current).pack(side="left")
        self.btn_undo = ttk.Button(bf, text="↶ Undo rename", command=self.undo_rename, state="disabled")
        self.btn_undo.pack(side="right")

        self.lbl_status = ttk.Label(ef, text="Open one or more PDF receipts to begin.", style="Old.TLabel", wraplength=560)
        self.lbl_status.grid(row=7, column=0, columnspan=3, sticky="w", pady=(10, 0))

        # extracted text
        tf = ttk.Labelframe(main, text="Text found on the receipt", padding=6)
        self.txt = tk.Text(tf, wrap="word", width=40, height=10, font=("TkFixedFont", 9))
        sb = ttk.Scrollbar(tf, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set, state="disabled")
        sb.pack(side="right", fill="y")
        self.txt.pack(fill="both", expand=True)
        main.add(tf, weight=2)

        # ---- spreadsheet table
        sf = ttk.Labelframe(self, text="Spreadsheet rows (Date · Amount · Payee · Transaction Type · Notes)", padding=6)
        sf.pack(fill="both", expand=False, padx=10, pady=(8, 10))
        self.table = ttk.Treeview(sf, columns=COLUMNS, show="headings", height=6, selectmode="extended")
        widths = (100, 90, 220, 150, 320)
        for c, w in zip(COLUMNS, widths):
            self.table.heading(c, text=c)
            self.table.column(c, width=w, anchor="e" if c == "Amount" else "w")
        tsb = ttk.Scrollbar(sf, command=self.table.yview)
        self.table.configure(yscrollcommand=tsb.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        tsb.grid(row=0, column=1, sticky="ns")
        sf.columnconfigure(0, weight=1)
        self.table.bind("<Double-1>", self._edit_cell)
        self.table.bind("<Delete>", lambda e: self.delete_rows())
        self.table.bind("<BackSpace>", lambda e: self.delete_rows())

        tb = ttk.Frame(sf)
        tb.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(tb, text="📋 Copy all rows", style="Accent.TButton", command=lambda: self.copy_rows(False)).pack(side="left")
        ttk.Button(tb, text="Copy selected", command=lambda: self.copy_rows(True)).pack(side="left", padx=6)
        self.var_header = tk.BooleanVar(value=self.settings["include_header"])
        ttk.Checkbutton(tb, text="Include header row", variable=self.var_header,
                        command=self._settings_changed).pack(side="left", padx=6)
        ttk.Button(tb, text="Save as CSV…", command=self.export_csv).pack(side="left", padx=6)
        ttk.Button(tb, text="Delete selected", command=self.delete_rows).pack(side="right")
        ttk.Label(tb, text="Double-click a cell to edit it.  ", style="Old.TLabel").pack(side="right")

        self.bind_all("<Control-o>", lambda e: self.open_files())
        self.bind_all("<Command-o>", lambda e: self.open_files())
        for w in (self.cb_date, self.cb_amount, self.ent_payee, self.cb_type, self.ent_notes):
            w.bind("<Return>", lambda e: self.commit_rename() if str(self.btn_rename["state"]) != "disabled" else None)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._update_preview()

    # ------------------------------------------------------------ settings
    def _spaces(self) -> str:
        return {"keep": " ", "_": "_", "-": "-", "remove": ""}[self.var_spaces.get()]

    def _settings_changed(self, reparse: bool = False):
        self.settings.update(
            day_first=self.var_dayfirst.get() == "DD/MM",
            ext=self.var_ext.get(),
            spaces=self._spaces(),
            use_ocr=self.var_ocr.get(),
            include_header=self.var_header.get(),
        )
        save_settings(self.settings)
        if reparse:
            for it in self.items:
                if it.status == "ready" and it.data:
                    d = rp.parse_text(it.data.raw_text, day_first=self.settings["day_first"])
                    it.data.date_options = d.date_options
                    it.date = d.date
            if self.current:
                self._show_item(self.current)
        self._update_preview()

    def _refresh_ocr_status(self):
        ok, msg = rp.ocr_available()
        self.ocr_ok = ok
        self.lbl_ocr.configure(text=f"({msg})", style="Ok.TLabel" if ok else "Old.TLabel")

    # --------------------------------------------------------------- files
    def open_files(self):
        files = filedialog.askopenfilenames(
            title="Choose PDF receipts",
            initialdir=self.settings.get("last_dir") or str(Path.home()),
            filetypes=[("PDF files", "*.pdf *.PDF"), ("All files", "*.*")],
        )
        if files:
            self.settings["last_dir"] = str(Path(files[0]).parent)
            save_settings(self.settings)
            self.add_files(list(files))

    def add_files(self, files: list[str]):
        existing = {str(it.path.resolve()) for it in self.items}
        first_new = None
        for f in files:
            p = Path(f)
            if not p.is_file() or str(p.resolve()) in existing:
                continue
            it = Item(p)
            self.items.append(it)
            first_new = first_new or it
            threading.Thread(target=self._parse_worker, args=(it,), daemon=True).start()
        self._refresh_queue()
        if first_new and (self.current is None or self.current.status in ("renamed", "skipped")):
            self._select_item(first_new)

    def _parse_worker(self, it: Item):
        try:
            data = rp.parse_pdf(it.path, use_ocr=self.settings["use_ocr"], day_first=self.settings["day_first"])
            self.results.put((it, data, ""))
        except Exception as e:  # noqa: BLE001
            self.results.put((it, None, str(e)))

    def _poll_results(self):
        try:
            while True:
                it, data, err = self.results.get_nowait()
                if err:
                    it.status, it.error = "error", err
                else:
                    it.data = data
                    it.date, it.amount, it.payee = data.date, data.amount, data.payee
                    it.status = "ready"
                self._refresh_queue()
                if it is self.current:
                    self._show_item(it)
        except queue.Empty:
            pass
        self.after(150, self._poll_results)

    # --------------------------------------------------------------- queue
    ICONS = {"reading": "…", "ready": "●", "renamed": "✓", "skipped": "–", "error": "!"}

    def _refresh_queue(self):
        sel = self.items.index(self.current) if self.current in self.items else None
        self.queue_list.delete(0, "end")
        for it in self.items:
            self.queue_list.insert("end", f" {self.ICONS[it.status]}  {it.path.name}")
            color = {"renamed": "#15803d", "skipped": "#888", "error": "#b91c1c"}.get(it.status)
            if color:
                self.queue_list.itemconfig("end", foreground=color)
        if sel is not None:
            self.queue_list.selection_set(sel)
            self.queue_list.see(sel)

    def _on_queue_select(self, _e=None):
        s = self.queue_list.curselection()
        if s:
            self._select_item(self.items[s[0]])

    def _select_item(self, it: Item):
        self._store_fields()
        self.current = it
        self._refresh_queue()
        self._show_item(it)

    def _store_fields(self):
        it = self.current
        if it and it.status == "ready":
            it.date, it.amount, it.payee = self.var_date.get(), self.var_amount.get(), self.var_payee.get()
            it.ttype, it.notes = self.var_type.get(), self.var_notes.get()

    def _show_item(self, it: Item):
        self._loading_fields = True
        d = it.data
        self.var_date.set(it.date)
        self.var_amount.set(it.amount)
        self.var_payee.set(it.payee)
        self.var_type.set(it.ttype)
        self.var_notes.set(it.notes)
        self.cb_date["values"] = d.date_options if d else []
        self.cb_amount["values"] = d.amount_options if d else []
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
            how = {"text": "Read the text in the PDF.", "ocr": "Read with OCR (scanned receipt), so double-check the values."}.get(d.method)
            if d.method == "none":
                how = ("No text found. This looks like a scanned receipt. "
                       + ("OCR found nothing either." if self.ocr_ok and self.var_ocr.get()
                          else "Turn on OCR (see README) or type the details in."))
            missing = [n for n, v in (("date", it.date), ("amount", it.amount), ("payee", it.payee)) if not v]
            msg = how + (f"  Couldn't find: {', '.join(missing)}. Please fill in." if missing else "  Check the values, then rename.")
        self.lbl_status.configure(text=msg)
        self._update_preview()
        if it.status == "ready":
            self.ent_payee.focus_set() if not it.payee else self.cb_type.focus_set()

    def _on_field_change(self):
        if not self._loading_fields:
            self._store_fields()
            self._update_preview()

    # ------------------------------------------------------------- preview
    def _target_for(self, it: Item) -> tuple[Path, list[str]]:
        warns = []
        date_s = self.var_date.get().strip()
        payee = self.var_payee.get().strip()
        if not rp.valid_iso_date(date_s):
            warns.append("Date must be a real date in YYYY-MM-DD form.")
        if not payee:
            warns.append("Payee is empty.")
        name = rp.build_filename(date_s, payee, self.var_ext.get(), self._spaces())
        target = rp.unique_target(it.path.parent, name, current=it.path)
        if target.name != name:
            warns.append(f"“{name}” already exists in this folder, so a number will be added.")
        return target, warns

    def _update_preview(self):
        it = self.current
        can_edit = bool(it) and it.status in ("ready", "skipped")
        if not it:
            for lbl in (self.lbl_old, self.lbl_new, self.lbl_folder):
                lbl.configure(text="—")
            self.lbl_warn.configure(text="")
        else:
            self.lbl_old.configure(text=it.path.name)
            self.lbl_folder.configure(text=str(it.path.parent))
            if can_edit:
                target, warns = self._target_for(it)
                self.lbl_new.configure(text=target.name)
                blocking = [w for w in warns if "exists" not in w]
                self.lbl_warn.configure(text="⚠ " + "  ".join(warns) if warns else "",
                                        style="Warn.TLabel")
                if not warns:
                    self.lbl_warn.configure(text="Looks good. The original file will be renamed to the name above.",
                                            style="Ok.TLabel")
                can_rename = not blocking
            else:
                self.lbl_new.configure(text=it.path.name if it.status == "renamed" else "—")
                self.lbl_warn.configure(text="")
                can_rename = False
            self.btn_rename.configure(state="normal" if can_rename else "disabled")
        self.btn_rowonly.configure(state="normal" if can_edit else "disabled")
        self.btn_undo.configure(state="normal" if self.undo_stack else "disabled")

    # -------------------------------------------------------------- commit
    def commit_rename(self, rename: bool = True):
        it = self.current
        if not it or it.status not in ("ready", "skipped"):
            return
        canon = {x.casefold(): x for x in self._type_choices()}.get(self.var_type.get().strip().casefold())
        if canon:
            self.var_type.set(canon)  # "cme" -> "CME", so spreadsheet categories match exactly
        self._store_fields()
        self._remember_type(self.var_type.get().strip())
        row_iid = None
        old = it.path
        if rename:
            target, warns = self._target_for(it)
            if any("exists" not in w for w in warns):
                return
            try:
                if target != old:
                    if target.exists() and not rp._same_file(target, old):
                        raise FileExistsError(f"{target.name} already exists")
                    os.rename(old, target)
            except OSError as e:
                messagebox.showerror(APP_TITLE, f"Couldn't rename the file.\n\n{e}\n\n"
                                     "If it's open in another program, close it and try again.")
                return
            it.path = target
            it.status = "renamed"
        row_iid = self.table.insert("", "end", values=tuple(
            tsv_cell(v) for v in (it.date, it.amount, it.payee, it.ttype, it.notes)))
        self.table.see(row_iid)
        if rename:
            self.undo_stack.append((it.path, old, row_iid))
            self.lbl_status.configure(text=f"Renamed to “{it.path.name}” and added a row.")
        else:
            it.status = "skipped"
            self.lbl_status.configure(text="Added a row. The file was not renamed.")
        self._refresh_queue()
        self._next_item()

    def _remember_type(self, t: str):
        if t and t.casefold() not in {x.casefold() for x in self._type_choices()}:
            self.settings["custom_types"].append(t)
            self.cb_type["values"] = self._type_choices()
            save_settings(self.settings)

    def _type_choices(self) -> list[str]:
        return TRANSACTION_TYPES + [t for t in self.settings["custom_types"] if t not in TRANSACTION_TYPES]

    def skip_current(self):
        if self.current and self.current.status == "ready":
            self.current.status = "skipped"
            self._refresh_queue()
        self._next_item()

    def _next_item(self):
        start = self.items.index(self.current) if self.current in self.items else -1
        order = self.items[start + 1:] + self.items[:start + 1]
        for it in order:
            if it.status in ("ready", "reading"):
                self._select_item(it)
                return
        self._update_preview()

    def undo_rename(self):
        if not self.undo_stack:
            return
        new, old, row_iid = self.undo_stack.pop()
        if old.exists():
            messagebox.showerror(APP_TITLE, f"Can't undo: “{old.name}” already exists again.")
            return
        try:
            os.rename(new, old)
        except OSError as e:
            messagebox.showerror(APP_TITLE, f"Couldn't undo the rename.\n\n{e}")
            return
        for it in self.items:
            if it.path == new:
                it.path, it.status = old, "ready"
                self._select_item(it)
                break
        if self.table.exists(row_iid):
            self.table.delete(row_iid)
        self.lbl_status.configure(text=f"Undone: back to “{old.name}”.")
        self._refresh_queue()
        self._update_preview()

    def remove_current(self):
        if self.current in self.items:
            i = self.items.index(self.current)
            self.items.remove(self.current)
            self.current = None
            self._refresh_queue()
            if self.items:
                self._select_item(self.items[min(i, len(self.items) - 1)])
            else:
                self._loading_fields = True
                for v in (self.var_date, self.var_amount, self.var_payee, self.var_type, self.var_notes):
                    v.set("")
                self._loading_fields = False
                self._update_preview()

    # --------------------------------------------------------------- table
    def _rows(self, selected_only: bool) -> list[tuple]:
        iids = self.table.selection() if selected_only else self.table.get_children()
        return [self.table.item(i, "values") for i in iids]

    def copy_rows(self, selected_only: bool):
        rows = self._rows(selected_only)
        if not rows:
            messagebox.showinfo(APP_TITLE, "There are no rows to copy yet." if not selected_only
                                else "Select one or more rows first.")
            return
        lines = []
        if self.var_header.get():
            lines.append("\t".join(COLUMNS))
        lines += ["\t".join(tsv_cell(v) for v in r) for r in rows]
        self.clipboard_clear()
        self.clipboard_append("\n".join(lines))
        self.update()  # keep clipboard after focus changes
        self.lbl_status.configure(text=f"Copied {len(rows)} row(s). Click a cell in your spreadsheet and paste.")

    def export_csv(self):
        rows = self._rows(False)
        if not rows:
            messagebox.showinfo(APP_TITLE, "There are no rows to save yet.")
            return
        f = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                         initialfile="receipts.csv", initialdir=self.settings.get("last_dir"))
        if f:
            with open(f, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(COLUMNS)
                w.writerows(rows)
            self.lbl_status.configure(text=f"Saved {len(rows)} row(s) to {f}")

    def delete_rows(self):
        for i in self.table.selection():
            self.table.delete(i)

    def _edit_cell(self, event):
        iid = self.table.identify_row(event.y)
        col = self.table.identify_column(event.x)
        if not iid or not col:
            return
        ci = int(col[1:]) - 1
        x, y, w, h = self.table.bbox(iid, col)
        val = self.table.item(iid, "values")[ci]
        e = ttk.Entry(self.table)
        e.insert(0, val)
        e.select_range(0, "end")
        e.place(x=x, y=y, width=w, height=h)
        e.focus_set()

        def done(_=None, save=True):
            if save:
                vals = list(self.table.item(iid, "values"))
                vals[ci] = tsv_cell(e.get())
                self.table.item(iid, values=vals)
                if ci == 3:
                    self._remember_type(e.get().strip())
            e.destroy()

        e.bind("<Return>", done)
        e.bind("<FocusOut>", done)
        e.bind("<Escape>", lambda _: done(save=False))

    def _on_close(self):
        if self.table.get_children():
            if not messagebox.askyesno(APP_TITLE, "Rows in the table are not saved when you close the app.\n\n"
                                       "Have you copied them to your spreadsheet? Close anyway?"):
                return
        self.destroy()


def main():
    app = App(sys.argv[1:])
    app.mainloop()


if __name__ == "__main__":
    main()
