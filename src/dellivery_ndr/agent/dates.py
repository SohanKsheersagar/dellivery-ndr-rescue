"""Date and slot parsing.

The TMS accepts re-attempt dates from today to 3 days ahead in IST, never on a
Sunday, with slots morning / afternoon / evening. We parse what the customer
said, then validate the requested date before booking.

Order matters: "day after tomorrow" is checked before "tomorrow", and Tamil
"மறுநாள்" (day after) before "நாளை" (tomorrow).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..types import Slot

DAY_OFFSETS: list[tuple[str, int]] = [
    (r"\b(?:in\s+3\s+days?|after\s+3\s+days?|3\s+days?\s+(?:later|from\s+now))\b", 3),
    (r"\bteen\s+din\s+baad\b|तीन\s+दिन\s+बाद", 3),
    (r"day\s*after\s*tomorrow", 2),
    (r"\b(?:in\s+2\s+days?|after\s+2\s+days?|2\s+days?\s+(?:later|from\s+now))\b", 2),
    (r"\bdo\s+din\s+baad\b|दो\s+दिन\s+बाद", 2),
    (r"\bparson?\b", 2),
    (r"\bnaanu\b", 2),
    (r"(?<!\w)परसों(?!\w)", 2),
    (r"(?<!\w)மறுநாள்(?!\w)", 2),
    (r"\b(?:in\s+1\s+days?|after\s+1\s+days?|1\s+days?\s+(?:later|from\s+now)|ek\s+din\s+baad)\b", 1),
    (r"\btomorrow\b", 1),
    (r"\bkal\b", 1),
    (r"\b(?:naale|naalai|naalaiku)\b", 1),
    (r"\bnaal\b", 1),
    (r"(?<!\w)कल(?!\w)", 1),
    (r"(?<!\w)(?:நாளை|நாளைக்கு)(?!\w)", 1),
    (r"\b(?:in\s+0\s+days?|after\s+0\s+days?|0\s+days?\s+(?:later|from\s+now))\b", 0),
    (r"(?<!\w)(?:today|aaj|आज|இன்று)(?!\w)", 0),
]

SLOT_PATTERNS: list[tuple[str, Slot]] = [
    (r"\bmorning\b|\b(?:subah|savere|kaalai)\b|(?<!\w)सुबह(?!\w)|(?<!\w)காலை(?!\w)", Slot.MORNING),
    (r"\bafternoon\b|\b(?:dopahar|dopaher|dopahr|dopar|madhiyam)\b|(?<!\w)दोपहर(?!\w)|(?<!\w)மதியம்(?!\w)|(?<!\w)மதிய(?!\w)", Slot.AFTERNOON),
    (r"\bevening\b|\b(?:shaam|sham|maalai)\b|(?<!\w)शाम(?!\w)|(?<!\w)மாலை(?!\w)|(?<!\w)சாயல்(?!\w)|\braat\b|(?<!\w)रात(?!\w)", Slot.EVENING),
]

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_RE = "|".join(_MONTHS)
_DAY_MONTH_RE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE})\b", re.I)
_MONTH_DAY_RE = re.compile(rf"\b({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
_DMY_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})\b(?!\s*(?:am|pm|baje)\b)", re.I)
_TIME_RE = re.compile(r"\b(\d{1,2})(?::\d{2})?\s*(am|pm|baje)\b", re.I)


def parse_day_offset(text: str) -> int | None:
    """Days from today the customer asked for, or None if not stated."""
    lowered = text.lower()
    for pattern, offset in DAY_OFFSETS:
        if re.search(pattern, lowered):
            return offset
    return None


def parse_slot(text: str) -> Slot | None:
    """The slot the customer named, or None."""
    lowered = text.lower()
    for pattern, slot in SLOT_PATTERNS:
        if re.search(pattern, lowered):
            return slot
    if match := _TIME_RE.search(lowered):
        hour, unit = int(match.group(1)), match.group(2)
        if unit == "am" and 5 <= hour <= 11:
            return Slot.MORNING
        if unit == "pm":
            if hour == 12 or 1 <= hour <= 4:
                return Slot.AFTERNOON
            if 5 <= hour <= 9:
                return Slot.EVENING
        if unit == "baje":
            if 9 <= hour <= 11:
                return Slot.MORNING
            if hour == 12 or 1 <= hour <= 4:
                return Slot.AFTERNOON
            if 5 <= hour <= 8:
                return Slot.EVENING
    return None


def _resolve_short_date(day: int, month: int, today: date) -> date:
    """Pick the nearest calendar date in +/- 1 year so Dec -> Jan wraps cleanly."""
    candidates: list[date] = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    if not candidates:
        raise ValueError("Invalid calendar date")
    return min(candidates, key=lambda d: abs((d - today).days))


def reattempt_date(offset: int, today: date | None = None) -> date:
    """Resolve a day offset to a real date the TMS accepts (no Sunday)."""
    base = today or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    target = base + timedelta(days=offset)
    if not 0 <= offset <= 3 or target.weekday() == 6:
        raise ValueError("Request a new delivery date")
    return target


def next_reattempt_date(today: date | None = None) -> date:
    """Earliest date we can offer when the customer gave no preference."""
    base = today or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    return reattempt_date(1 if base.weekday() == 6 else 0, base)


_DAYS_PHRASE_RE = re.compile(
    r"\b(?:(?:in|after)\s+(\d+)\s+days?|(\d+)\s+days?\s+(?:later|from\s+now))\b"
)
_OUT_OF_WINDOW_RE = re.compile(
    r"\b(?:yesterday|last\s+week|last\s+month|next\s+week|next\s+month|agle\s+hafte|agle\s+mahine)\b|रविवार|ஞாயிறு"
)


def requested_date(text: str, today: date) -> str | None:
    """None means no date was mentioned. An invalid request must clear any prior date."""
    lowered = positive_timing(text.lower())
    if any(int(m.group(1) or m.group(2)) >= 4 for m in _DAYS_PHRASE_RE.finditer(lowered)):
        raise ValueError("Out of window")
    offset = parse_day_offset(lowered)
    absolute = re.search(r"\b\d{4}-\d{2}-\d{2}\b", lowered)
    weekday = re.search(r"\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", lowered)
    if absolute:
        offset = (date.fromisoformat(absolute[0]) - today).days
    elif dm := _DAY_MONTH_RE.search(lowered):
        offset = (_resolve_short_date(int(dm.group(1)), _MONTHS[dm.group(2)], today) - today).days
    elif md := _MONTH_DAY_RE.search(lowered):
        offset = (_resolve_short_date(int(md.group(2)), _MONTHS[md.group(1)], today) - today).days
    elif dmy := _DMY_RE.search(lowered):
        offset = (_resolve_short_date(int(dmy.group(1)), int(dmy.group(2)), today) - today).days
    elif weekday:
        names = "monday tuesday wednesday thursday friday saturday sunday".split()
        offset = (names.index(weekday.group(2)) - today.weekday()) % 7
        if weekday.group(1) and offset == 0:
            offset = 7
    elif _OUT_OF_WINDOW_RE.search(lowered):
        raise ValueError("Out of window")
    if offset is None:
        return None
    return reattempt_date(offset, today).isoformat()


# Keep excluded dates and slots out of both local extraction and model overrides.
_EXCLUDED = re.compile(
    r"(?<!\w)(?:subah|dopahar|shaam|sham|kal|parson?|aaj|सुबह|दोपहर|शाम|कल|परसों|आज|"
    r"காலை|மதியம்|மாலை|நாளை|இன்று)\s+(?:nahin?|नहीं|नही|வேண்டாம்|இல்லை)(?!\w)|"
    r"\b(?:not|except)\s+(?:on\s+|in\s+)?(?:the\s+)?"
    r"(?:(?:day after tomorrow|tomorrow|today|yesterday|last\s+week|last\s+month|"
    r"next\s+week|next\s+month|agle\s+hafte|agle\s+mahine|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"\d{4}-\d{2}-\d{2})(?:\s+(?:morning|afternoon|evening))?|morning|afternoon|evening)\b",
    re.I,
)


def positive_timing(text: str) -> str:
    return _EXCLUDED.sub(" ", text).strip()
