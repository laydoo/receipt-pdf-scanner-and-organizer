"""
Local receipt parsing: reads a PDF's text (with optional local OCR fallback)
and guesses the Date, Amount and Payee.

Everything here runs on your own computer. No network calls are made.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

# --------------------------------------------------------------------------
# Text extraction
# --------------------------------------------------------------------------


def extract_text(pdf_path: str | Path, use_ocr: bool = True, max_pages: int = 3) -> tuple[str, str]:
    """Return (text, method). method is 'text', 'ocr', or 'none'."""
    text = ""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        parts = []
        for page in reader.pages[:max_pages]:
            parts.append(page.extract_text() or "")
        text = "\n".join(parts)
    except Exception:
        text = ""

    # Enough real characters? Then it's a text-based PDF.
    if len(re.sub(r"\s", "", text)) >= 20:
        return text, "text"

    if use_ocr:
        ocr = ocr_pdf(pdf_path, max_pages=max_pages)
        if ocr.strip():
            return ocr, "ocr"

    return text, "none"


def ocr_available() -> tuple[bool, str]:
    """Check whether local OCR (Tesseract) can be used."""
    try:
        import pypdfium2  # noqa: F401
        import pytesseract

        _point_to_tesseract(pytesseract)
        pytesseract.get_tesseract_version()
        return True, "OCR ready"
    except ImportError as e:
        return False, f"OCR off: missing Python package ({e.name})"
    except Exception:
        return False, "OCR off: Tesseract program not found"


def _point_to_tesseract(pytesseract) -> None:
    """If tesseract isn't on PATH, look in the usual install folders."""
    import os
    import shutil

    if shutil.which("tesseract"):
        return
    for c in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        "/opt/homebrew/bin/tesseract",
        "/usr/local/bin/tesseract",
    ):
        if os.path.isfile(c):
            pytesseract.pytesseract.tesseract_cmd = c
            return


def ocr_pdf(pdf_path: str | Path, max_pages: int = 3) -> str:
    """Render pages to images and OCR them locally with Tesseract."""
    ok, _ = ocr_available()
    if not ok:
        return ""
    import pypdfium2 as pdfium
    import pytesseract

    out = []
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        for i in range(min(len(pdf), max_pages)):
            image = pdf[i].render(scale=300 / 72).to_pil()  # ~300 dpi
            out.append(pytesseract.image_to_string(image))
    finally:
        pdf.close()
    return "\n".join(out)


# --------------------------------------------------------------------------
# Field detection
# --------------------------------------------------------------------------

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"

DATE_PATTERNS = [
    # 2024-03-15, 2024/03/15, 2024.03.15
    ("ymd", re.compile(r"\b((?:19|20)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")),
    # 03/15/2024, 15/03/2024, 03-15-24, 15.03.2024
    ("xxy", re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.]((?:19|20)?\d{2})\b")),
    # Mar 15, 2024 / March 15 2024
    ("mdy", re.compile(MONTH_RE + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+((?:19|20)\d{2})", re.I)),
    # 15 Mar 2024 / 15-Mar-2024
    ("dmy", re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s-]+" + MONTH_RE + r"\.?[\s,-]+((?:19|20)\d{2})", re.I)),
]

DATE_HINT = re.compile(r"\b(date|dated|issued|purchase|transaction|invoice date|order date)\b", re.I)
DATE_AVOID = re.compile(r"\b(exp|expires?|expiry|due|valid|birth|dob|return by)\b", re.I)


def _mk_date(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000
    try:
        dt = date(y, m, d)
    except ValueError:
        return None
    if not (2000 <= dt.year <= date.today().year + 1):
        return None
    return dt


def find_dates(text: str, day_first: bool = False) -> list[tuple[date, int]]:
    """Return candidate dates with a score (higher = more likely)."""
    found: list[tuple[date, int]] = []
    lines = text.splitlines()
    n = max(len(lines), 1)
    for idx, line in enumerate(lines):
        for kind, rx in DATE_PATTERNS:
            for m in rx.finditer(line):
                g = m.groups()
                dt = None
                if kind == "ymd":
                    dt = _mk_date(int(g[0]), int(g[1]), int(g[2]))
                elif kind == "xxy":
                    a, b, y = int(g[0]), int(g[1]), int(g[2])
                    if a > 12:
                        dt = _mk_date(y, b, a)
                    elif b > 12:
                        dt = _mk_date(y, a, b)
                    else:
                        dt = _mk_date(y, b, a) if day_first else _mk_date(y, a, b)
                elif kind == "mdy":
                    dt = _mk_date(int(g[2]), MONTHS[g[0][:3].lower()], int(g[1]))
                elif kind == "dmy":
                    dt = _mk_date(int(g[2]), MONTHS[g[1][:3].lower()], int(g[0]))
                if not dt:
                    continue
                score = 10
                if DATE_HINT.search(line):
                    score += 15
                if DATE_AVOID.search(line):
                    score -= 25
                if dt > date.today():
                    score -= 10
                score += int(5 * (1 - idx / n))  # earlier in the receipt is a bit more likely
                found.append((dt, score))
    found.sort(key=lambda t: -t[1])
    return found


MONEY_RE = re.compile(
    r"(?<![\d.,])(?:[$€£¥]|USD|CAD|EUR|GBP|AUD)?\s?(-?\d{1,3}(?:[,\s]\d{3})*(?:[.,]\d{2})|-?\d+[.,]\d{2})(?![\d])"
)
TOTAL_STRONG = re.compile(r"\b(grand\s+total|amount\s+due|total\s+due|balance\s+due|amount\s+paid|total\s+paid|total\s+amount|amount\s+charged|order\s+total|invoice\s+total)\b", re.I)
TOTAL_WEAK = re.compile(r"\b(total|balance|paid|charged|amount|visa|mastercard|amex|debit|credit)\b", re.I)
TOTAL_AVOID = re.compile(r"\b(sub\s*-?\s*total|subtotal|tax|vat|gst|hst|pst|tip|gratuity|discount|savings|saved|change|cash\s+tendered|tendered|points|items?\s+sold|qty|quantity|rounding)\b", re.I)


def _to_float(s: str) -> float | None:
    s = s.replace(" ", "")
    # Decide which separator is the decimal one: whatever comes last.
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # "12,34" -> decimal comma; "1,234" would not match MONEY_RE's 2-decimal rule
        head, _, tail = s.rpartition(",")
        s = head.replace(",", "") + "." + tail if len(tail) == 2 else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def find_amounts(text: str) -> list[tuple[float, int]]:
    """Return candidate totals with a score."""
    cands: list[tuple[float, int]] = []
    lines = text.splitlines()
    n = max(len(lines), 1)
    all_vals: list[float] = []
    for idx, line in enumerate(lines):
        vals = [v for v in (_to_float(m.group(1)) for m in MONEY_RE.finditer(line)) if v is not None]
        if not vals:
            continue
        all_vals.extend(vals)
        # Label might be on the previous line (e.g. "TOTAL" \n "$42.10")
        context = line
        if idx > 0 and not MONEY_RE.search(lines[idx - 1]):
            context = lines[idx - 1] + " " + line
        score = 0
        if TOTAL_STRONG.search(context):
            score += 40
        elif TOTAL_WEAK.search(context):
            score += 20
        if TOTAL_AVOID.search(line):
            score -= 35
        score += int(5 * idx / n)  # totals tend to be lower down
        v = vals[-1]  # rightmost number on the line is usually the amount
        if v <= 0:
            score -= 20
        cands.append((v, score))
    if all_vals:
        biggest = max(all_vals)
        cands = [(v, s + (8 if v == biggest else 0)) for v, s in cands]
    cands.sort(key=lambda t: (-t[1], -t[0]))
    return cands


PAYEE_SKIP = re.compile(
    r"(receipt|invoice|tax\s+invoice|order\s*#|order\s+number|transaction|welcome|thank\s+you|"
    r"customer\s+copy|merchant\s+copy|store\s*#|register|cashier|server|table|guest|"
    r"tel\b|phone|fax|www\.|https?://|\.com\b|@|"
    r"\bp\.?o\.?\s*box\b|^\s*page\s+\d)",
    re.I,
)
# Street words only count as an address when the line also has a number ("12 Main Street")
ADDRESS = re.compile(r"\b(street|st|avenue|ave|road|rd|blvd|boulevard|suite|ste|drive|dr|lane|ln|way|hwy|highway|unit)\b\.?", re.I)
PAYEE_EXPLICIT = [
    re.compile(r"(?:merchant|vendor|seller|payee|sold\s+by|billed\s+by|from|store)\s*[:\-]\s*(.+)", re.I),
    re.compile(r"thank\s+you\s+for\s+(?:shopping|dining|visiting|choosing|your\s+(?:order|purchase|business))\s+(?:at|with)\s+([A-Za-z0-9&'.\- ]{2,40})", re.I),
]


def find_payee(text: str) -> str:
    for rx in PAYEE_EXPLICIT:
        m = rx.search(text)
        if m:
            name = clean_payee(m.group(1))
            if name:
                return name

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in lines[:12]:
        if PAYEE_SKIP.search(line):
            continue
        letters = sum(c.isalpha() for c in line)
        digits = sum(c.isdigit() for c in line)
        if letters < 2 or digits > letters:
            continue
        if MONEY_RE.search(line):  # prices aren't names
            continue
        if digits and ADDRESS.search(line):
            continue
        if any(rx.search(line) for _, rx in DATE_PATTERNS):
            continue
        if re.search(r"\b[A-Z]{2}\s+\d{5}(-\d{4})?\b", line):  # US "CA 94107"
            continue
        if re.search(r"\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b", line):  # Canadian postcode
            continue
        name = clean_payee(line)
        if name:
            return name
    return ""


def clean_payee(s: str) -> str:
    s = re.sub(r"\s{2,}.*$", "", s.strip())  # drop trailing columns
    s = re.sub(r"[#*=_~|<>]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -.,:;")
    if len(s) > 40:
        s = s[:40].rsplit(" ", 1)[0]
    # Title-case SHOUTY names, keep mixed-case brands as they are
    if s.isupper() and len(s) > 3:
        s = " ".join(w if len(w) <= 3 and w.isalpha() and w in {"LLC", "INC", "LTD", "CO", "USA"} else w.capitalize() for w in s.split())
    return s


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------


@dataclass
class ReceiptData:
    date: str = ""        # YYYY-MM-DD
    amount: str = ""      # "42.10"
    payee: str = ""
    method: str = "none"  # text / ocr / none
    raw_text: str = ""
    date_options: list[str] = field(default_factory=list)
    amount_options: list[str] = field(default_factory=list)


def parse_text(text: str, day_first: bool = False) -> ReceiptData:
    r = ReceiptData(raw_text=text)
    dates = find_dates(text, day_first=day_first)
    seen = []
    for d, _ in dates:
        iso = d.isoformat()
        if iso not in seen:
            seen.append(iso)
    r.date_options = seen[:6]
    r.date = seen[0] if seen else ""

    amts = find_amounts(text)
    aseen = []
    for v, _ in amts:
        s = f"{v:.2f}"
        if s not in aseen:
            aseen.append(s)
    r.amount_options = aseen[:8]
    r.amount = aseen[0] if aseen else ""

    r.payee = find_payee(text)
    return r


def parse_pdf(pdf_path: str | Path, use_ocr: bool = True, day_first: bool = False) -> ReceiptData:
    text, method = extract_text(pdf_path, use_ocr=use_ocr)
    r = parse_text(text, day_first=day_first)
    r.method = method
    return r


# --------------------------------------------------------------------------
# Filenames
# --------------------------------------------------------------------------

ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_payee_for_filename(payee: str, spaces: str = " ") -> str:
    s = ILLEGAL.sub("", payee).strip().strip(".")
    s = re.sub(r"\s+", spaces, s)
    return s[:60] or "Unknown"


def build_filename(date_str: str, payee: str, ext: str = ".PDF", spaces: str = " ") -> str:
    d = date_str.strip() or "0000-00-00"
    return f"{d}_{safe_payee_for_filename(payee, spaces)}{ext}"


def unique_target(folder: Path, name: str, current: Path | None = None) -> Path:
    """Avoid overwriting: add ' (2)', ' (3)'... if the name is already taken."""
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    i = 2
    while target.exists() and not (current and _same_file(target, current)):
        target = folder / f"{stem} ({i}){suffix}"
        i += 1
    return target


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


def valid_iso_date(s: str) -> bool:
    try:
        date.fromisoformat(s.strip())
        return True
    except ValueError:
        return False
