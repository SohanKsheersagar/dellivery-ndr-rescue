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
    (r"day\s*after\s*tomorrow", 2),
    (r"\bparson?\b", 2),
    (r"\bnaanu\b", 2),
    (r"(?<!\w)परसों(?!\w)", 2),
    (r"(?<!\w)மறுநாள்(?!\w)", 2),
    (r"\btomorrow\b", 1),
    (r"\bkal\b", 1),
    (r"\b(?:naale|naalai|naalaiku)\b", 1),
    (r"\bnaal\b", 1),
    (r"(?<!\w)कल(?!\w)", 1),
    (r"(?<!\w)(?:நாளை|நாளைக்கு)(?!\w)", 1),
    (r"(?<!\w)(?:today|aaj|आज|இன்று)(?!\w)", 0),
]

SLOT_PATTERNS: list[tuple[str, Slot]] = [
    (r"\bmorning\b|\b(?:subah|savere|kaalai)\b|(?<!\w)सुबह(?!\w)|(?<!\w)காலை(?!\w)", Slot.MORNING),
    (r"\bafternoon\b|\b(?:dopahar|dopaher|dopahr|dopar|madhiyam)\b|(?<!\w)दोपहर(?!\w)|(?<!\w)மதியம்(?!\w)|(?<!\w)மதிய(?!\w)", Slot.AFTERNOON),
    (r"\bevening\b|\b(?:shaam|sham|maalai)\b|(?<!\w)शाम(?!\w)|(?<!\w)மாலை(?!\w)|(?<!\w)சாயல்(?!\w)|\braat\b|(?<!\w)रात(?!\w)", Slot.EVENING),
]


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
    return None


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


def requested_date(text: str, today: date) -> str | None:
    """None means no date was mentioned. An invalid request must clear any prior date."""
    offset = parse_day_offset(text)
    absolute = re.search(r"\b\d{4}-\d{2}-\d{2}\b", text)
    weekday = re.search(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", text)
    if absolute:
        offset = (date.fromisoformat(absolute[0]) - today).days
    elif weekday:
        names = "monday tuesday wednesday thursday friday saturday sunday".split()
        offset = (names.index(weekday[0]) - today.weekday()) % 7
    elif re.search(r"\b(?:next week|next month)\b|रविवार|ஞாயிறு", text):
        raise ValueError("Outside the delivery window")
    if offset is None:
        return None
    return reattempt_date(offset, today).isoformat()


# Keep excluded dates and slots out of both local extraction and model overrides.
_EXCLUDED = re.compile(
    r"(?<!\w)(?:subah|dopahar|shaam|sham|kal|parson?|aaj|सुबह|दोपहर|शाम|कल|परसों|आज|"
    r"காலை|மதியம்|மாலை|நாளை|இன்று)\s+(?:nahin?|नहीं|नही|வேண்டாம்|இல்லை)(?!\w)|"
    r"\b(?:not|except)\s+(?:on\s+|in\s+)?(?:the\s+)?"
    r"(?:(?:day after tomorrow|tomorrow|today|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"\d{4}-\d{2}-\d{2})(?:\s+(?:morning|afternoon|evening))?|morning|afternoon|evening)\b"
)


def positive_timing(text: str) -> str:
    return _EXCLUDED.sub(" ", text).strip()
