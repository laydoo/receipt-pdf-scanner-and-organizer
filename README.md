# Receipt Renamer

A small desktop app that reads PDF receipts, renames each file to
`YYYY-MM-DD_Payee.PDF`, and builds rows you can paste into a spreadsheet
with these columns: **Date · Amount · Payee · Transaction Type · Notes**.

**Everything stays on your computer.** The app makes no internet
connections. Text is read from the PDF on your machine, OCR (for scanned
receipts) uses Tesseract installed on your machine, and the rows go to
your own clipboard.

## Install (one time)

1. Install **Python 3.10 or newer** from python.org.
   On Windows, tick "Add python.exe to PATH" in the installer.
   On a Mac, use the python.org installer: it includes the window toolkit the app needs.
2. *Optional, for scanned or photographed receipts:* install **Tesseract OCR**.
   - Windows: the installer from the UB-Mannheim Tesseract project
     (tick "Add to PATH", or install it to the default folder)
   - Mac: `brew install tesseract`
   - Linux: `sudo apt install tesseract-ocr`

   Without Tesseract the app still works for normal PDFs that contain text.
   For scanned receipts you would type the details in yourself.

## Run

- **Windows:** double-click `run_windows.bat`
- **Mac:** double-click `run_mac.command`. The first time, right-click it and
  choose Open, because macOS blocks downloaded scripts.
- **Any system:** `pip install -r requirements.txt`, then `python receipt_renamer.py`

The first launch sets up a private `.venv` folder next to the app. That
step downloads the Python libraries from PyPI once. Your receipts are
never sent anywhere.

You can try it on the made-up receipts in `samples/`. Use a copy of the
folder, because the app really renames the files.

## How to use it

1. Click **Open PDF receipts…** and pick one or more PDFs.
2. For each receipt the app fills in **Date**, **Amount** and **Payee**.
   If a guess is wrong, use the dropdown arrow to see other dates and
   amounts it found, or type over it. The receipt's text appears on the
   right so you can check it.
3. Fill in **Transaction Type** (pick one, or type a new one; it's
   remembered) and **Notes**.
4. Check the **Rename preview**. It shows the current and new name. If a
   file with the new name already exists, it adds " (2)" so nothing is
   overwritten.
5. Click **✓ Rename & add row** (or press Enter). The original file is
   renamed in its own folder and a row is added to the table. Use
   **↶ Undo rename** if you change your mind. **Add row only** adds the row
   without renaming the file.
6. Click **📋 Copy all rows**, click the first empty cell under your
   spreadsheet's *Date* column, and paste. Each value lands in its own
   column. Tick **Include header row** if you want column titles too.
   Double-click any cell in the table to edit it before copying.

### Settings (top bar, remembered between runs)

| Setting | What it does |
|---|---|
| Date order | How to read ambiguous dates like 04/09/2025: MM/DD (US) or DD/MM |
| Extension | `.PDF` (as requested) or `.pdf` |
| Spaces in payee | Keep spaces, or replace them with `_` or `-`, or remove them |
| Use OCR | Read scanned receipts with Tesseract |

**Transaction Type list:** the choices are in `TRANSACTION_TYPES` near the
top of `receipt_renamer.py`. Edit that list to change them. Types you type
in the app that aren't on the list are remembered in the settings file.

Settings are saved in `.receipt_renamer.json` in your home folder.
The table rows are **not** saved: copy them to your spreadsheet before
closing. The app reminds you.

## Limits

Detection is rule-based, not perfect. It handles common layouts (TOTAL /
Amount due / Grand total lines, most date formats, the business name at
the top). Always look at the preview before renaming. Rows go to the
clipboard as tab-separated text, which Excel, Google Sheets, Numbers and
LibreOffice all paste into separate columns.
