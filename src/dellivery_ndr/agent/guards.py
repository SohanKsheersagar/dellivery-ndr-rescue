"""Output safety guards: policy blocks, grounded numbers, and repeat detection."""
from __future__ import annotations

import re
from typing import Any

_UNSAFE_TEXT = re.compile(
    r"[@<>{}\[\]#$%]|https?://|www\.|[a-z]\.[a-z]|redacted|"
    r"\b(?:otp|pin|password|passwd|cvv|upi|paytm|bank|aadhaar|pan|"
    r"refund\w*|free|discount\w*|cashback|coupon|guarantee\w*|promise\w*|waiv\w*|"
    r"muft|paisa|paise|chhoot|human agent here)\b|"
    r"मुफ़?्त|छूट|पैसे|रिफंड|गारंटी|पक्का|ओटीपी|"
    r"இலவச|தள்ளுபடி|பணத்தை|ஓடிபி",
    re.I,
)
_WRITE_CLAIMS = re.compile(
    r"\b(?:confirmed|booked|scheduled|cancelled|canceled|processed|approved|completed|pakka)\b|"
    r"पुष्टि हो|உறுதி செய்யப்பட்டது",
    re.I,
)
_NEGATED_WRITE = re.compile(
    r"\b(?:not|wasn't|isn't|aren't|weren't|haven't|hasn't|couldn't|cannot|can't|never|didn't)\s+"
    r"(?:yet\s+|been\s+|be\s+)?"
    r"(?:confirmed|booked|scheduled|cancelled|canceled|processed|approved|completed)\b",
    re.I,
)
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_PHONE_LIKE = re.compile(r"(?:\+?91[\s-]?)?[6-9](?:[\s-]?\d){9}\b|\d(?:[\s-]?\d){6,}")
_CURRENCY_NUM = re.compile(r"(?:₹|\brs\.?|\binr)\s*(\d+(?:\.\d+)?)", re.I)
_CLOCK_SPAN = re.compile(
    r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b|"
    r"\b(?:[1-9]|1[0-2])(?::(?:00|30))?\s*(?:am|pm|a\.m\.?|p\.m\.?|baje|बजे|மணி)\b",
    re.I,
)
_NUM_RE = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?(?![A-Za-z])")
_WORD_RE = re.compile(r"[\w\u0900-\u097f\u0b80-\u0bff]+")
_SMALL_COUNTS = frozenset({"0", "1", "2", "3", "4"})
_CLOCK_NUMS = frozenset({str(n) for n in range(1, 13)} | {"00", "30"})


def _norm_num(raw: str) -> str:
    try:
        val = float(raw)
        return str(int(val)) if val.is_integer() else f"{val:g}"
    except ValueError:
        return raw


def _date_tokens(value: str | None) -> set[str]:
    if not value:
        return set()
    return {t for part in re.findall(r"\d+", str(value)) for t in (part, part.lstrip("0") or "0")}


def _grounded_numbers(parcel: dict[str, Any] | None) -> tuple[set[str], set[str]]:
    """Return (currency_numbers, general_parcel_numbers)."""
    money: set[str] = set()
    nums: set[str] = set()
    if not isinstance(parcel, dict):
        return money, nums
    cod = parcel.get("cod_amount")
    if isinstance(cod, (int, float)) and not isinstance(cod, bool):
        money.update((_norm_num(str(cod)), str(cod)))
        nums.update(money)
    if isinstance(parcel.get("attempt_no"), int) and not isinstance(parcel.get("attempt_no"), bool):
        nums.add(str(parcel["attempt_no"]))
    awb4 = parcel.get("awb_last4")
    if isinstance(awb4, str) and awb4.isdigit():
        nums.add(awb4)
    for item in parcel.get("items") or ():
        for m in re.findall(r"\b(\d+)x\b", str(item)):
            nums.add(m)
    nums.update(_date_tokens(parcel.get("attempted_date")))
    if isinstance(parcel.get("next_attempt"), dict):
        for v in parcel["next_attempt"].values():
            nums.update(_date_tokens(str(v)))
    return money, nums


def _clock_positions(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in _CLOCK_SPAN.finditer(text)]


def is_safe_answer(
    text: str,
    parcel: dict[str, Any] | None = None,
    *,
    performed: bool = False,
    awb: str = "",
) -> bool:
    """Block unsafe promises, PII/URLs, fake write confirmations, and ungrounded numbers."""
    if _UNSAFE_TEXT.search(text) or _PHONE_LIKE.search(_ISO_DATE.sub("", text)):
        return False
    if not performed and _WRITE_CLAIMS.search(_NEGATED_WRITE.sub("", text)):
        return False
    if len(awb) > 4 and awb.casefold() in text.casefold():
        return False
    money, grounded = _grounded_numbers(parcel)
    if "₹" in text and not money:
        return False
    currency_spans: list[tuple[int, int]] = []
    for match in _CURRENCY_NUM.finditer(text):
        currency_spans.append(match.span(1))
        if _norm_num(match.group(1)) not in money and match.group(1) not in money:
            return False
    clock_spans = _clock_positions(text)
    for match in _NUM_RE.finditer(text):
        start, end = match.span()
        if any(cs <= start and end <= ce for cs, ce in currency_spans):
            continue
        raw = match.group()
        norm = _norm_num(raw)
        if raw in grounded or norm in grounded or norm in _SMALL_COUNTS:
            continue
        if (raw in _CLOCK_NUMS or norm in _CLOCK_NUMS) and any(
            cs <= start and end <= ce for cs, ce in clock_spans
        ):
            continue
        return False
    return True


def _words(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall(text.casefold()) if len(w) >= 3}


def is_repeat(messages: list[Any], candidate: str, threshold: float = 0.85) -> bool:
    """Return True when candidate closely repeats the most recent agent message."""
    last = next((m.text for m in reversed(messages) if getattr(m, "role", "") == "agent"), "")
    if not last:
        return False
    if _ISO_DATE.findall(last) != _ISO_DATE.findall(candidate):
        return False
    a, b = _words(last), _words(candidate)
    if not a or not b:
        return False
    return (len(a & b) / len(a | b)) >= threshold
