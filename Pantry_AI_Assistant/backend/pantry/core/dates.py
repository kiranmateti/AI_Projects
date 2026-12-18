"""Parse the many ways people write expiry dates, respecting the number's date order."""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_name) if m})
MONTHS["sept"] = 9

_REL = re.compile(r"^(?:in\s+)?(\d{1,3})\s*(d|day|days|w|wk|wks|week|weeks|m|mo|mos|month|months)$")
_ISO = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")
_NUM = re.compile(r"^(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{2,4}))?$")
_WORD1 = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\.?,?(?:\s+(\d{2,4}))?$")  # 20 Dec 2026
_WORD2 = re.compile(r"^([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?(?:\s+(\d{2,4}))?$")  # Dec 20, 2026
_MONYR = re.compile(r"^([a-z]{3,9})\.?\s+(\d{4})$")  # Dec 2026


def _year(y: str | None) -> int | None:
    if not y:
        return None
    n = int(y)
    return n + 2000 if n < 100 else n


def _end_of_month(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def _build(y: int | None, m: int, d: int, today: date) -> date | None:
    try:
        if y is not None:
            return date(y, m, d)
        candidate = date(today.year, m, d)
        # No year given: a date more than ~2 months back most likely means next year.
        if candidate < today - timedelta(days=60):
            candidate = date(today.year + 1, m, d)
        return candidate
    except ValueError:
        return None


def parse_date(text: str, today: date, date_order: str = "MDY") -> date | None:
    t = text.strip().lower().rstrip(".")
    t = re.sub(r"^(exp(iry|ires)?|best before|bb|use by)[:\s]*", "", t).strip()
    if not t:
        return None
    if t == "today":
        return today
    if t in ("tomorrow", "tmrw", "tmr"):
        return today + timedelta(days=1)
    if m := _REL.match(t):
        n, unit = int(m.group(1)), m.group(2)
        if unit.startswith("d"):
            return today + timedelta(days=n)
        if unit.startswith("w"):
            return today + timedelta(weeks=n)
        return today + timedelta(days=30 * n)
    if m := _ISO.match(t):
        return _build(int(m.group(1)), int(m.group(2)), int(m.group(3)), today)
    if m := _NUM.match(t):
        a, b, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if y is None and 1 <= a <= 12 and b > 31:
            # "12/27" style on cans can't be a day; "08/2027" too. Treat as month/year.
            return _end_of_month(_year(str(b)), a)
        if date_order == "DMY":
            d, mo = a, b
        else:
            mo, d = a, b
        if mo > 12 and d <= 12:  # obviously swapped, e.g. 20/12 on a US number
            mo, d = d, mo
        return _build(_year(y), mo, d, today)
    if (m := _WORD1.match(t)) and m.group(2) in MONTHS:
        return _build(_year(m.group(3)), MONTHS[m.group(2)], int(m.group(1)), today)
    if (m := _WORD2.match(t)) and m.group(1) in MONTHS:
        return _build(_year(m.group(3)), MONTHS[m.group(1)], int(m.group(2)), today)
    if (m := _MONYR.match(t)) and m.group(1) in MONTHS:
        return _end_of_month(int(m.group(2)), MONTHS[m.group(1)])
    if re.match(r"^\d{1,2}/\d{4}$", t):
        mo, y = t.split("/")
        if 1 <= int(mo) <= 12:
            return _end_of_month(int(y), int(mo))
    return None


def fmt_date(d: date, date_order: str = "MDY") -> str:
    mon = calendar.month_abbr[d.month]
    return f"{d.day} {mon}" if date_order == "DMY" else f"{mon} {d.day}"


def describe_expiry(expiry: date | None, today: date, date_order: str = "MDY", estimated: bool = False) -> str:
    if expiry is None:
        return "no date"
    delta = (expiry - today).days
    est = " (est.)" if estimated else ""
    if delta < 0:
        return f"expired {-delta}d ago{est}"
    if delta == 0:
        return f"expires today{est}"
    if delta == 1:
        return f"expires tomorrow{est}"
    if delta <= 14:
        return f"{delta}d left{est}"
    return f"exp {fmt_date(expiry, date_order)}{est}"
