"""Data models and declarative schema shared across parser, organizer, exporter, and UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    width: int
    widget: str = "entry"  # "entry" | "combo"
    hint: str = ""
    anchor: str = "w"
    is_numeric: bool = False


# Matches Cashflow spreadsheet layout: Date | Amount | Payee | Type | Acct | Note
FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("date", "Date", 100, "combo", "YYYY-MM-DD · pick another"),
    FieldSpec("amount", "Amount", 90, "combo", "pick another if wrong", anchor="e", is_numeric=True),
    FieldSpec("payee", "Payee", 200, "entry"),
    FieldSpec("ttype", "Type", 180, "combo", "type a new one to add it"),
    FieldSpec("acct", "Acct", 160, "combo", "auto-matched by card last-4"),
    FieldSpec("notes", "Note", 240, "entry"),
)

COLUMNS: tuple[str, ...] = tuple(f.label for f in FIELDS)
FIELD_BY_KEY: dict[str, FieldSpec] = {f.key: f for f in FIELDS}

SPACE_CHOICES: dict[str, str] = {
    "keep": " ",
    "_": "_",
    "-": "-",
    "remove": "",
}
SPACE_LABELS: dict[str, str] = {v: k for k, v in SPACE_CHOICES.items()}


@dataclass
class ReceiptData:
    date: str = ""        # YYYY-MM-DD
    amount: str = ""      # "42.10"
    payee: str = ""
    acct: str = ""
    method: str = "none"  # "text" | "ocr" | "none"
    raw_text: str = ""
    date_options: list[str] = field(default_factory=list)
    amount_options: list[str] = field(default_factory=list)


@dataclass
class ReceiptItem:
    """One receipt in the processing queue."""

    path: Path
    original: Path = field(init=False)
    status: str = "reading"  # reading | ready | renamed | skipped | error
    data: ReceiptData | None = None
    error: str = ""
    date: str = ""
    amount: str = ""
    payee: str = ""
    ttype: str = ""
    acct: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        self.path = self.path.resolve()
        self.original = self.path

    def row_values(self) -> tuple[str, ...]:
        return tuple(getattr(self, f.key) for f in FIELDS)


@dataclass(frozen=True)
class RenamePlan:
    target: Path | None
    errors: tuple[str, ...] = ()
    notices: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.target is not None and not self.errors


@dataclass(frozen=True)
class UndoEntry:
    new_path: Path
    old_path: Path
    row_iid: str
