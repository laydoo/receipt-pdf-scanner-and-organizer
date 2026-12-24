"""Safe filename sanitization, collision handling, in-place rename, and undo."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .config import AppSettings
from .models import ReceiptItem, RenamePlan
from .parser import valid_iso_date

ILLEGAL_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SLASHES = re.compile(r"[/\\]+")


def same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


def safe_payee_for_filename(payee: str, spaces: str = " ", max_len: int = 60) -> str:
    """Sanitize a payee name for safe use in a filename."""
    s = SLASHES.sub(" - ", payee)
    s = ILLEGAL_CHARS.sub("", s).strip().strip(".")
    s = re.sub(r"\s+", spaces, s)
    return s[:max_len].strip() or "Unknown"


def build_filename(date_str: str, payee: str, ext: str = ".PDF", spaces: str = " ") -> str:
    d = date_str.strip() or "0000-00-00"
    return f"{d}_{safe_payee_for_filename(payee, spaces=spaces)}{ext}"


def unique_target(folder: Path, name: str, current: Path | None = None) -> Path:
    """Avoid overwriting: add ' (2)', ' (3)'... if the name is already taken."""
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    i = 2
    while target.exists() and not (current and same_file(target, current)):
        target = folder / f"{stem} ({i}){suffix}"
        i += 1
    return target


def plan_rename(
    item: ReceiptItem,
    date_str: str,
    payee: str,
    settings: AppSettings,
) -> RenamePlan:
    """Compute in-place target path plus structured blocking errors and notices."""
    errors: list[str] = []
    notices: list[str] = []

    date_s = date_str.strip()
    payee_s = payee.strip()

    if not valid_iso_date(date_s):
        errors.append("Date must be a real date in YYYY-MM-DD form.")
    if not payee_s:
        errors.append("Payee is empty.")

    name = build_filename(date_s, payee_s, ext=settings.ext, spaces=settings.spaces)
    target = unique_target(item.path.parent, name, current=item.path)

    if target.name != name:
        notices.append(f"“{name}” already exists in this folder, so a number will be added.")

    return RenamePlan(target=target, errors=tuple(errors), notices=tuple(notices))


def apply_rename(old: Path, target: Path) -> Path:
    """Rename a receipt file in-place without overwriting a different existing file."""
    if target == old:
        return target
    if target.exists() and not same_file(target, old):
        raise FileExistsError(f"{target.name} already exists")
    os.rename(old, target)
    return target


def revert_rename(new: Path, old: Path) -> None:
    """Undo a rename, safely handling case-only renames on APFS/NTFS."""
    if old.exists() and not same_file(old, new):
        raise FileExistsError(f"“{old.name}” already exists again.")
    os.rename(new, old)
