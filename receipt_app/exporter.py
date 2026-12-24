"""Spreadsheet TSV/CSV formatting with formula-injection protection."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Sequence

from .models import COLUMNS, FIELDS

FORMULA_PREFIXES = ("=", "+", "-", "@")


def sanitize_cell(value: str, is_numeric: bool = False) -> str:
    """Flatten whitespace/tabs and guard text cells against spreadsheet formula injection."""
    s = str(value).replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
    if not is_numeric and s.startswith(FORMULA_PREFIXES):
        return "'" + s
    return s


def sanitize_row(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        sanitize_cell(v, is_numeric=spec.is_numeric)
        for v, spec in zip(values, FIELDS)
    )


def format_tsv(rows: Sequence[Sequence[str]], include_header: bool = False) -> str:
    lines: list[str] = []
    if include_header:
        lines.append("\t".join(COLUMNS))
    lines.extend("\t".join(sanitize_row(r)) for r in rows)
    return "\n".join(lines)


def write_csv(path: str | Path, rows: Sequence[Sequence[str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        writer.writerows(sanitize_row(r) for r in rows)
