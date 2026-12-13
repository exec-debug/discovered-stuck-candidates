"""Date parsing for messy exports.

Accepted: 2026-11-12 (optionally with a time), 2026/11/12, 12 Nov 2026, 12-Nov-2026,
12 November 2026, Nov 12 2026, Nov 12, 2026, and numeric day/month dates such as
11/12/2026, 11-12-2026, 11.12.26.

Numeric dates are ambiguous (11/12 = 12 Nov or 11 Dec), so the order is decided once
for the whole file from dates that can only be read one way (11/25/2026 -> month first).
Nothing is ever guessed silently: undecidable values come back as a problem, not a date.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

MISSING = "missing"
UNPARSEABLE = "unparseable"
AMBIGUOUS = "ambiguous"

MONTHS = {
    name: i
    for i, names in enumerate(
        [("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
         ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
         ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"), ("dec", "december")],
        start=1,
    )
    for name in names
}

# Same separator twice (2026-11-12 or 2026/11/12, never 2026-11/12). Anything after the date
# must be a real time of day: "2026-11-12 14:30", "2026-11-12T14:30:05.123Z", "...+08:00".
_ISO = re.compile(
    r"^(\d{4})([-/])(\d{1,2})\2(\d{1,2})"
    r"(?:[ t]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?: ?(?:am|pm))?(?: ?(?:z|[+-]\d{2}:?\d{2}))?)?$"
)
_NUMERIC = re.compile(r"^(\d{1,2})([/.\-])(\d{1,2})\2(\d{4}|\d{2})$")
_DAY_MON_YEAR = re.compile(r"^(\d{1,2})[ \-]([a-z]+)\.?[ \-,]+(\d{4})$")
_MON_DAY_YEAR = re.compile(r"^([a-z]+)\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})$")

MDY, DMY, MIXED = "MDY", "DMY", "MIXED"


def _year(text: str) -> int:
    y = int(text)
    return 2000 + y if len(text) == 2 else y


def _numeric_parts(value: str) -> tuple[int, int, int] | None:
    m = _NUMERIC.match(value.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(3)), _year(m.group(4))


def _is_date(y: int, m: int, d: int) -> bool:
    try:
        date(y, m, d)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class DateOrder:
    order: str      # MDY, DMY or MIXED ("" when the file has no numeric dates)
    note: str       # plain-English explanation for the audit log
    from_fallback: bool = False


def infer_order(values, fallback: str = MDY) -> DateOrder:
    """Decide month/day order for numeric dates from the evidence in the whole file."""
    month_first = day_first = numeric = 0
    for v in values:
        parts = _numeric_parts(v) if v else None
        if not parts:
            continue
        numeric += 1
        a, b, y = parts
        # Only a real calendar date counts as evidence: 02/31/2026 or 31/02/2026 proves nothing.
        if a > 12 and b <= 12 and _is_date(y, b, a):
            day_first += 1
        elif b > 12 and a <= 12 and _is_date(y, a, b):
            month_first += 1
    if numeric == 0:
        return DateOrder("", "")
    if month_first and day_first:
        return DateOrder(
            MIXED,
            f"This file mixes month/day dates ({month_first}) and day/month dates ({day_first}). "
            "Numeric dates that could be read either way are flagged instead of guessed.",
        )
    if month_first:
        return DateOrder(MDY, f"Numeric dates read as month/day/year ({month_first} date(s) such as "
                              "11/25/2026 can only be read that way).")
    if day_first:
        return DateOrder(DMY, f"Numeric dates read as day/month/year ({day_first} date(s) such as "
                              "25/11/2026 can only be read that way).")
    label = "month/day/year" if fallback == MDY else "day/month/year"
    return DateOrder(
        fallback,
        f"No numeric date in this file proves the order, so they were read as {label} "
        "(the slash_date_fallback setting in rules.toml). Please spot-check them.",
        from_fallback=True,
    )


def parse_date(value: str, order: str = MDY) -> tuple[date | None, str | None]:
    """Return (date, None) or (None, problem) where problem is missing/unparseable/ambiguous."""
    text = (value or "").strip()
    if not text:
        return None, MISSING
    low = re.sub(r"\s+", " ", text.lower())
    try:
        if m := _ISO.match(low):
            return date(int(m.group(1)), int(m.group(3)), int(m.group(4))), None
        if parts := _numeric_parts(low):
            a, b, y = parts
            if a == b:
                return date(y, a, b), None
            if a > 12 or b > 12:            # only one reading is possible
                return (date(y, b, a) if a > 12 else date(y, a, b)), None
            if order == MDY:
                return date(y, a, b), None
            if order == DMY:
                return date(y, b, a), None
            return None, AMBIGUOUS
        if m := _DAY_MON_YEAR.match(low):
            if m.group(2) in MONTHS:
                return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))), None
        if m := _MON_DAY_YEAR.match(low):
            if m.group(1) in MONTHS:
                return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))), None
    except ValueError:                      # e.g. 2026-02-30, 13/45/2026
        return None, UNPARSEABLE
    return None, UNPARSEABLE
