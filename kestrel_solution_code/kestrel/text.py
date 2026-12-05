"""Normalising the messy bits: money (Indian grouping, lakh/crore), dates and names."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july", "august",
               "september", "october", "november", "december"]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
UNITS = {"lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000,
         "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000, "k": 1_000}

_MONEY = re.compile(r"(?:₹|\bRs\.?|\bINR|\bUSD|\bEUR|\$|€)\s*([0-9][0-9,]*(?:\.[0-9]+)?)"
                    r"(?:\s*(lakhs?|lacs?|crores?|cr|k)\b)?", re.I)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent)", re.I)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_DMON = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[ -]([A-Za-z]{3,9})\.?(?:[ -,]+(\d{4}))?\b")
_MOND = re.compile(r"\b([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?(?:,? (\d{4}))?\b")


@dataclass(frozen=True)
class Money:
    paise: int
    tol: int = 0          # rounding slack: "0.52 lakh" means 52,000 give or take 500


def to_paise(value) -> int:
    """'82588.2' -> 8258820. Decimal, so no float drift on money."""
    try:
        return int((Decimal(str(value).replace(",", "").strip()) * 100).to_integral_value())
    except (InvalidOperation, ValueError):
        raise ValueError(f"not a money amount: {value!r}")


def find_money(text: str) -> list:
    """Every money amount written with a currency marker, Indian or Western grouping."""
    out = []
    for m in _MONEY.finditer(text):
        digits = m.group(1).replace(",", "")
        unit = UNITS.get((m.group(2) or "").lower(), 1)
        try:
            value = Decimal(digits) * unit
        except InvalidOperation:
            continue
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        tol = int(Decimal(unit) * 100 / (2 * 10 ** decimals)) if unit > 1 else 0
        out.append(Money(int((value * 100).to_integral_value()), tol))
    return out


def find_percents(text: str) -> list:
    return [float(m.group(1)) for m in _PERCENT.finditer(text) if 0 < float(m.group(1)) < 50]


def _safe_date(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def parse_iso(text: str):
    m = _ISO.search(text or "")
    return _safe_date(*m.groups()) if m else None


def find_dates(text: str, anchor: date = None) -> list:
    """Dates mentioned in free text. Relative words are resolved against `anchor`."""
    found = []
    for m in _ISO.finditer(text):
        found.append(_safe_date(*m.groups()))
    for m in _DMY.finditer(text):                      # Indian order: day/month/year
        found.append(_safe_date(m.group(3), m.group(2), m.group(1)))
    year = anchor.year if anchor else None
    for rx, di, mi in ((_DMON, 1, 2), (_MOND, 2, 1)):
        for m in rx.finditer(text):
            month = MONTHS.get(m.group(mi)[:3].lower())
            if not month or m.group(mi).lower() not in MONTH_NAMES + list(MONTHS):
                continue
            y = m.group(3) or year
            if y:
                d = _safe_date(y, month, m.group(di))
                if d and anchor and not m.group(3) and d > anchor + timedelta(days=31):
                    d = _safe_date(int(y) - 1, month, m.group(di))   # "28 Dec" written in January
                found.append(d)
    if anchor:
        low = text.lower()
        if re.search(r"\btoday\b", low):
            found.append(anchor)
        if re.search(r"\byesterday\b", low):
            found.append(anchor - timedelta(days=1))
        for i, day in enumerate(WEEKDAYS):
            if re.search(rf"\b(?:on|last|this)?\s*{day}\b", low):
                back = (anchor.weekday() - i) % 7
                found.append(anchor - timedelta(days=back))
    seen, out = set(), []
    for d in found:
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def compact(text: str) -> str:
    """Upper-case letters and digits only: 'Kaveri Pharma LLP' -> 'KAVERIPHARMALLP'."""
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def words(text: str) -> list:
    return re.findall(r"[A-Z0-9]+", (text or "").upper())


def digits_tail(text: str) -> str:
    """Trailing digit run of a reference: 'KS/26-27/0416' -> '0416'."""
    m = re.search(r"(\d+)\D*$", text or "")
    return m.group(1) if m else ""
