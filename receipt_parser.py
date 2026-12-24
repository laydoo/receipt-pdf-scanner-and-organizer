"""Backwards-compatible facade re-exporting receipt_app.parser and receipt_app.organizer."""

from __future__ import annotations

from receipt_app.models import ReceiptData
from receipt_app.organizer import (
    build_filename,
    safe_payee_for_filename,
    same_file,
    unique_target,
)
from receipt_app.parser import (
    clean_payee,
    extract_text,
    find_account,
    find_amounts,
    find_dates,
    find_payee,
    ocr_available,
    ocr_pdf,
    parse_pdf,
    parse_text,
    valid_iso_date,
)

__all__ = [
    "ReceiptData",
    "build_filename",
    "clean_payee",
    "extract_text",
    "find_account",
    "find_amounts",
    "find_dates",
    "find_payee",
    "ocr_available",
    "ocr_pdf",
    "parse_pdf",
    "parse_text",
    "safe_payee_for_filename",
    "same_file",
    "unique_target",
    "valid_iso_date",
]
