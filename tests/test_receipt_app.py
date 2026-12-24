"""Automated tests for local parsing, renaming/undo, config, and safe export."""

from __future__ import annotations

import csv
import os
import tempfile
import unittest
from pathlib import Path

import receipt_parser as legacy_rp
from receipt_app import config, exporter, organizer, parser
from receipt_app.models import COLUMNS, ReceiptItem

ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = ROOT / "samples"


class ParserTests(unittest.TestCase):
    def test_multiline_subtotal_is_penalized_below_grand_total(self) -> None:
        text = (
            "ACME COFFEE SHOP\n"
            "Date: 2026-04-12\n"
            "Sub-Total\n"
            "$40.00\n"
            "HST 13%\n"
            "$5.20\n"
            "Grand Total\n"
            "$45.20\n"
        )
        res = parser.parse_text(text)
        self.assertEqual(res.date, "2026-04-12")
        self.assertEqual(res.amount, "45.20")
        self.assertEqual(res.payee, "Acme Coffee Shop")

    def test_month_boundary_does_not_match_midword(self) -> None:
        text = "No dismay 15, 2026 here\nInvoice Date: 2026-05-03\nTotal $12.34\n"
        res = parser.parse_text(text)
        self.assertEqual(res.date, "2026-05-03")
        self.assertEqual(res.date_options, ["2026-05-03"])

    def test_label_above_total_line_does_not_penalize_it(self) -> None:
        for above in ("HST Reg No 81234 RT0001", "Prices include tax", "Tip suggestions: 15% 18% 20%"):
            text = f"CORNER STORE\n2025-03-01\nMilk 4.00\n{above}\nTOTAL 25.50\n"
            self.assertEqual(parser.parse_text(text).amount, "25.50", above)

    def test_masked_card_formats_match(self) -> None:
        hints = {"1234": "Card A", "5678": "Card B"}
        for text, want in (
            ("MC ****5678", "Card B"),
            ("Card #: XXXXXXXXXXXX1234", "Card A"),
            ("Last 4 digits: 1234", "Card A"),
        ):
            self.assertEqual(parser.find_account(text, hints), want, text)

    def test_unmasked_numbers_are_not_mistaken_for_cards(self) -> None:
        hints = {"4321": "Card C"}
        for text in ("Credit card payment $4321.00", "Debit 4321 Main St", "Store 4321 Visa"):
            self.assertEqual(parser.find_account(text, hints), "", text)

    def test_account_hint_matches_card_last4(self) -> None:
        hints = {"1234": "Visa 1234", "2468": "Visa 2468/1357"}
        text = "STAPLES\n2026-06-14\nVISA ending in 1234\nTOTAL $11.85\n"
        res = parser.parse_text(text, account_hints=hints)
        self.assertEqual(res.acct, "Visa 1234")

    def test_legacy_facade_still_works(self) -> None:
        res = legacy_rp.parse_text("Cafe 501\n2026-05-25\nTotal $5.75\n")
        self.assertEqual(res.date, "2026-05-25")
        self.assertEqual(res.amount, "5.75")

    def test_sample_pdfs_parse_cleanly(self) -> None:
        pdfs = sorted(SAMPLES_DIR.glob("*.pdf"))
        self.assertGreater(len(pdfs), 0)
        for pdf in pdfs:
            data = parser.parse_pdf(pdf, use_ocr=False)
            self.assertIn(data.method, ("text", "ocr", "none"))
            if data.method == "text":
                self.assertTrue(data.date or data.amount or data.payee, f"Nothing extracted from {pdf.name}")


class OrganizerTests(unittest.TestCase):
    def test_plan_rename_validation_and_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src = folder / "scan001.pdf"
            src.write_bytes(b"%PDF-1.4")
            existing = folder / "2026-05-01_Dymon.PDF"
            existing.write_bytes(b"%PDF-1.4")

            item = ReceiptItem(src)
            settings = config.AppSettings(ext=".PDF", spaces=" ")

            bad = organizer.plan_rename(item, "not-a-date", "", settings)
            self.assertFalse(bad.ok)
            self.assertEqual(len(bad.errors), 2)

            good = organizer.plan_rename(item, "2026-05-01", "Dymon", settings)
            self.assertTrue(good.ok)
            self.assertEqual(good.target.name, "2026-05-01_Dymon (2).PDF")
            self.assertEqual(len(good.notices), 1)

    def test_slash_in_payee_is_sanitized_safely(self) -> None:
        name = organizer.build_filename("2026-06-18", "Ratta US / Supernote", ext=".PDF")
        self.assertNotIn("/", name)
        self.assertEqual(name, "2026-06-18_Ratta US - Supernote.PDF")

    def test_apply_and_revert_case_only_rename(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            old = folder / "2026-05-01_Dymon.pdf"
            old.write_bytes(b"%PDF-1.4")
            new = folder / "2026-05-01_Dymon.PDF"

            organizer.apply_rename(old, new)
            self.assertTrue(new.exists())

            # Must not raise FileExistsError on case-insensitive filesystems (macOS APFS / Windows NTFS)
            organizer.revert_rename(new, old)
            self.assertTrue(old.exists())


class ExporterTests(unittest.TestCase):
    def test_formula_injection_guard_preserves_negative_amount(self) -> None:
        rows = [("2026-07-01", "-12.50", "=SUM(A1:A5)", "REFUND", "Visa 1234", "+note\twith\nnewline")]
        tsv = exporter.format_tsv(rows, include_header=True)
        lines = tsv.splitlines()
        self.assertEqual(lines[0], "\t".join(COLUMNS))
        cells = lines[1].split("\t")
        self.assertEqual(cells[0], "2026-07-01")
        self.assertEqual(cells[1], "-12.50")            # numeric negative refund untouched
        self.assertEqual(cells[2], "'=SUM(A1:A5)")      # formula guarded
        self.assertEqual(cells[5], "'+note with newline")

    def test_write_csv_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.csv"
            rows = [("2026-05-01", "75.27", "Dymon", "Office expenses", "Visa 1234", "@check")]
            exporter.write_csv(out, rows)
            with out.open("r", encoding="utf-8-sig", newline="") as fh:
                parsed = list(csv.reader(fh))
            self.assertEqual(tuple(parsed[0]), COLUMNS)
            self.assertEqual(parsed[1][5], "'@check")


class ConfigTests(unittest.TestCase):
    def test_example_profiles_load_all_three_profiles_without_card_data(self) -> None:
        cfg = config.load_profiles(ROOT / "profiles.example.json")
        self.assertEqual(cfg.default_profile, "Corporate")
        self.assertIn("Corporate", cfg.profiles)
        self.assertIn("Personal", cfg.profiles)
        self.assertIn("Real Estate", cfg.profiles)
        self.assertEqual(len(cfg.profiles["Corporate"]), 34)
        self.assertEqual(cfg.account_hints, {})

    def test_user_profiles_file_wins_over_example(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            user, example = Path(tmp) / "profiles.json", Path(tmp) / "profiles.example.json"
            example.write_text('{"profiles": {"Example": {"types": []}}}', encoding="utf-8")
            orig = (config.USER_PROFILES_FILE, config.EXAMPLE_PROFILES_FILE)
            config.USER_PROFILES_FILE, config.EXAMPLE_PROFILES_FILE = user, example
            try:
                self.assertEqual(config.load_profiles().profile_names(), ["Example"])
                user.write_text('{"profiles": {"Mine": {"types": []}}}', encoding="utf-8")
                self.assertEqual(config.load_profiles().profile_names(), ["Mine"])
            finally:
                config.USER_PROFILES_FILE, config.EXAMPLE_PROFILES_FILE = orig

    def test_settings_migration_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "settings.json"
            p.write_text('{"day_first": true, "custom_types": ["Legacy Type"]}', encoding="utf-8")
            s = config.load_settings(p, default_profile="Corporate")
            self.assertTrue(s.day_first)
            self.assertEqual(s.custom_types_for("Corporate"), ["Legacy Type"])

            config.save_settings(s, p)
            if os.name == "posix":
                mode = p.stat().st_mode & 0o777
                self.assertEqual(mode, 0o600)


if __name__ == "__main__":
    unittest.main()
