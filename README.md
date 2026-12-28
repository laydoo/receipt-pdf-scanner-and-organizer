# Receipt Renamer

A local desktop app that reads PDF receipts, renames each file in-place to
`YYYY-MM-DD_Payee.PDF`, and builds rows you can paste directly into your
Cashflow spreadsheet with columns: **Date · Amount · Payee · Type · Acct · Note**.

**Everything stays on your computer.** The app makes zero network calls at
runtime. PDF text extraction and optional Tesseract OCR run strictly locally,
settings are stored with owner-only permissions (`0600`) without any receipt
data, and exported TSV/CSV cells are guarded against spreadsheet formula
injection.

## Project Layout

- `receipt_renamer.py` — desktop entrypoint
- `profiles.example.json` — category profiles (`Corporate`, `Personal`, `Real Estate`) with a blank account list; copy it to `profiles.json` for your own accounts and card hints (see below)
- `receipt_app/models.py` — declarative column schema (`FIELDS`) and dataclasses
- `receipt_app/config.py` — local settings & profile loading/saving
- `receipt_app/parser.py` — local PDF text extraction, cached Tesseract OCR, and date/amount/payee/account extractors
- `receipt_app/organizer.py` — filename sanitization, collision handling, safe rename, and case-safe undo
- `receipt_app/exporter.py` — formula-safe TSV clipboard & CSV export
- `receipt_app/ui.py` — Tkinter GUI
- `receipt_app/theme.py` — charcoal colour theme and text sizes (edit colours here)
- `tests/test_receipt_app.py` — automated unit tests

## Install (one time)

1. Install **Python 3.11 or newer** from python.org.
   - Windows: tick "Add python.exe to PATH".
   - Mac: use the python.org installer (includes Tk).
2. *Optional, for scanned receipts:* install **Tesseract OCR**:
   - Mac: `brew install tesseract`
   - Windows: UB-Mannheim Tesseract installer
   - Linux: `sudo apt install tesseract-ocr`

   Without Tesseract the app still works for normal PDFs that contain text;
   for scanned receipts you type the details in yourself.

## Run

- **Mac:** double-click `run_mac.command` (first time: right-click → Open)
- **Windows:** double-click `run_windows.bat`
- **Command line:** `pip install -r requirements.txt && python receipt_renamer.py`

First launch creates a local `.venv` and installs the pinned packages in
`requirements.txt`. Once set up, launches make no network calls.

To try it, use a **copy** of the `samples/` folder: the app really renames files.

## How to use it

1. Choose your **Profile** (`Corporate`, `Personal`, or `Real Estate`) in the top bar.
2. Click **Open receipts** and select one or more PDFs.
3. Review **Date**, **Amount**, **Payee**, **Type**, **Acct** (auto-guessed when card last-4 digits match `profiles.json`), and **Note**.
4. Check the **Rename preview** and click **✓ Rename & add row** (or press Enter).
   - Original files are renamed in their own folder; duplicates get ` (2)` so nothing is overwritten.
   - Use **↶ Undo rename** to revert the last rename, or **Skip** to leave a receipt as it is.
5. Click **Copy all rows** and paste into the first empty cell under `Date` in your spreadsheet.

**Text size:** use the **Text size** drop-down or **A− / A+** at the top right, or press
Ctrl/Cmd **+** and **−** (Ctrl/Cmd **0** resets). The window grows to fit, and your choice is remembered.

### Your accounts and categories (`profiles.json`)

The app reads `profiles.json` if it exists, otherwise `profiles.example.json`.

1. Copy `profiles.example.json` to `profiles.json` in the same folder.
2. Put your own accounts in `accounts`, and map card last-4 digits to them in
   `account_hints`, e.g. `"1234": "Visa 1234"`. Receipts that print the card
   masked (`****1234`, `XXXX1234`) or as "ending in 1234" then fill **Acct**
   automatically.
3. Edit the category lists under `profiles` if you like.

`profiles.json` is listed in `.gitignore`, so your card digits and account
names stay on your computer and are never committed to GitHub. Any new Type
or Acct typed in the app is also remembered in `~/.receipt_renamer.json`.

## Running tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```
