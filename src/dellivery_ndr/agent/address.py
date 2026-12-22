"""Address parsing from free-form customer text.

Customers give the address as one line, in whatever language they think in.
We pull out three things: the street line, a landmark and a 6-digit pincode.

Landmark cues split into two directions: "near SBI ATM" puts the landmark
after the cue, "Reliance Fresh ke paas" puts it before.

shortcut: the line/landmark split only knows the landmark cues that appear
across the sample set (ATM, shop, school, temple, "near"). Upgrade to an LLM
extractor for addresses that use none of these cues.
"""
from __future__ import annotations

import re

from ..types import Address
from .privacy import public_message

# Cue -> landmark follows the cue?
LANDMARK_CUES: tuple[tuple[str, bool], ...] = (
    (r"\bnear\b", True),
    (r"\bopposite\b", True),
    (r"\bbehind\b", True),
    (r"\bbeside\b", True),
    (r"\blandmark\b", True),
    (r"\bके पास\s*$", False),
    (r"\bke\s+paas\s*$", False),
    (r"\bpaas\s*$", False),
    (r"(?<!\S)அருகில்(?!\S)", False),
    (r"\barukil\b", False),
    (r"\baruke\b", False),
    (r"\bकु पास\b", False),
)

# Prefixes that introduce the address body.
LEAD_NOISE = re.compile(
    r"^(?:the\s+|my\s+)?(?:address\s*(?:is\s*)?(?:wrong\s*\.?|galat\s*hai\.?|galt\s*hai\.?)"
    r"|ghar\s+ka\s+number\s+missing\s+tha\.?"
    r"|house\s+no\s+is\s+missing\.?"
    r"|(?:change|update)\s+(?:my\s+)?address(?:\s+to)?"
    r"|full\s+address\s*:"
    r"|pata\s+galt\s+hai\.?|पता\s+गलत\s+है\.?"
    r"|முகவரி\s*தவறு\.?)",
    re.IGNORECASE,
)

# "It is", "full address:" style leftovers.
FILLER = re.compile(r"^(?:it\s+is|(?:my\s+|new\s+)?address\s+is|full\s+address\s*:|address\s*:)\s*", re.IGNORECASE)

# The pincode keyword, in every language we see.
PIN_KEYWORD = re.compile(
    r"(?<!\w)(?:pin\s*code|pincode|pin|postal\s*code|पिनकोड|पिन\s*कोड|பின்கோடு)\s*[:-]?\s*(?=[0-9])",
    re.IGNORECASE,
)

PINCODE_RE = re.compile(r"(?<!\w)([0-9]{6})(?!\w)")


def find_pincode(text: str) -> str | None:
    """The 6-digit pincode in the text, or None if there is not a clean one."""
    match = PINCODE_RE.search(text)
    return match.group(1) if match else None


def split_landmark(segments: list[str]) -> tuple[str, str | None]:
    """Split comma-separated segments into (street line, landmark)."""
    for index, segment in enumerate(segments):
        lowered = segment.lower()
        for cue, follows in LANDMARK_CUES:
            match = re.search(cue, lowered)
            if not match:
                continue
            if follows:
                # "near SBI ATM" -> the landmark is what comes after the cue.
                landmark = segment[match.end() :].strip(" ,،-:")
                street = segments[:index] + [segment[: match.start()].strip(" ,،-:")]
            else:
                # "Reliance Fresh ke paas" -> the landmark is what comes before.
                landmark = segment[: match.start()].strip(" ,،-:")
                street = segments[:index]
            line = ", ".join(part for part in street if part).strip(" ,،-:")
            return line, landmark or None
    return ", ".join(part for part in segments if part).strip(" ,،-:"), None


def parse_address(text: str, city: str = "") -> Address:
    """Parse a customer-supplied address out of free-form text."""
    cleaned = text.strip()
    # Drop the pincode keyword and its digits, wherever they sit.
    cleaned = PIN_KEYWORD.sub(" ", cleaned)
    pincode = find_pincode(cleaned)
    cleaned = PINCODE_RE.sub(" ", cleaned)
    cleaned = re.sub(r",\s*[0-9]{4,5}\s*$", "", cleaned)

    # Strip the "my address is wrong" preamble, repeatedly.
    while True:
        stripped = LEAD_NOISE.sub("", cleaned).lstrip(" ,.,।")
        if stripped == cleaned:
            break
        cleaned = stripped
    cleaned = FILLER.sub("", cleaned).lstrip(" ,.,।")

    segments = [seg.strip(" ,،-:") for seg in cleaned.split(",")]
    segments = [seg for seg in segments if seg]
    line1, landmark = split_landmark(segments)
    return Address(line1=line1, landmark=landmark, city=city, pincode=pincode or "")


def split_turn(text: str, pending: Address | None, address_issue: bool) -> tuple[str, str]:
    """Separate local address fields from the part that needs semantic reasoning."""
    parts = parse_address(text)
    pin = PINCODE_RE.search(text)
    # Never treat a question as a free-form street or landmark, even mid-collection.
    if pin:
        before, after = text[:pin.start()], text[pin.end():]
        tail = re.sub(r"^[\s.,;:–—-]*(?:(?:and|but|aur|और|மற்றும்)\s+)?", "", after, flags=re.I)
        if tail and public_message(tail) and ("?" in tail or len(tail.split()) >= 3):
            prefix = before.strip(" ,.:")
            # Keep a supplied street with the PIN, never its conversational prefix.
            local = text[:pin.end()] if any(ch.isdigit() for ch in prefix) else pin.group()
            return local, tail
        if "?" in before and not after.strip(" ."):
            return pin.group(), before.split("?", 1)[0]
    digits = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", text)
    if "?" in text and not pin and not re.search(r"\d", digits):
        return "", text
    if pin or parts.landmark or (re.search(r"\d", digits) and (pending or address_issue or "," in text)):
        return text, ""
    if pending and pending.line1 and not pending.landmark and "?" not in text:
        # Only take a bare landmark when the message is not conversational.
        clean = public_message(text)
        if not clean or "[redacted]" in clean and len(clean.split()) <= 2:
            return text, ""
    return "", text
