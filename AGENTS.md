# Receipt Renamer: agent notes

Local desktop app (Python 3.11+, Tkinter) that reads PDF receipts, renames each file to
`YYYY-MM-DD_Payee.PDF`, and builds rows to paste into the owner's Cashflow spreadsheet:
**Date · Amount · Payee · Type · Acct · Note** (Type, Acct and Note are chosen by the user).

## Rules that must hold

- **Local only.** No network calls at runtime, and no cloud OCR, APIs or LLMs for receipt content.
  OCR is local Tesseract. The only network use is the first-run `pip install`.
- **Never commit `profiles.json`.** It holds the owner's real card last-4 digits and account names,
  and it is git-ignored. Ship changes in `profiles.example.json` (no real card data). Use
  placeholder digits (1234, 5678) in tests, comments and docs.
- **Preview before rename; never overwrite.** Collisions get ` (2)`; undo must work, including
  case-only renames on macOS and Windows.
- **Folder sorting/moving of PDFs is undecided.** It exists only in the UI mockup. Don't
  implement it until the owner confirms the layout and behaviour.
- **UI changes go to the mockup first**, and to the app only after the owner approves.
  Mockup: claude.ai artifact "Receipt Renamer UI mockup".

## Layout

- `receipt_renamer.py`, `receipt_parser.py`: entry point and backwards-compatible facades
- `receipt_app/parser.py`: text extraction, OCR, and date/amount/payee/card-last-4 rules
- `receipt_app/organizer.py`: filename sanitising, collisions, rename, undo
- `receipt_app/exporter.py`: TSV/CSV with formula-injection guard (amounts stay numeric)
- `receipt_app/config.py`: settings (`~/.receipt_renamer.json`, mode 0600) and profiles loading;
  `profiles.json` is used if present, otherwise `profiles.example.json`
- `receipt_app/theme.py`: charcoal palette and text sizes (clam theme on every OS)
- `receipt_app/ui.py`: Tkinter window
- `profiles.example.json`: Corporate / Personal / Real Estate type lists, generic accounts

## Working on it

- Tests: `python -m unittest discover -s tests` (set `HOME` to a temp folder so real settings stay untouched)
- GUI check without a display: `xvfb-run python …` and a screenshot; check the window still fits
  at Normal and Extra large text sizes.
- After a change, update `README.md` and the user guide doc (claude.ai doc "Receipt Renamer user guide").
- The owner downloads ZIPs from GitHub and isn't a programmer: explain in plain words.
