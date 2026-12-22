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
    (r"\b(?:in\s+front\s+of|next\s+to|near|opposite|behind|beside|landmark)\b", True),
    (r"\bopp\.?(?!\w)", True),
    (r"\bके पास\s*$", False),
    (r"\b(?:ke\s+)?(?:paas|saamne|peeche)\s*$", False),
    (r"(?<!\S)அருகில்(?!\S)", False),
    (r"\b(?:pakkathula|arukil|aruke|aruge)\b", False),
    (r"\bकु पास\b", False),
)

_CITIES = (
    "new delhi,navi mumbai,greater noida,bengaluru,bangalore,mumbai,delhi,pune,hyderabad,"
    "chennai,kolkata,ahmedabad,jaipur,lucknow,surat,nagpur,indore,thane,bhopal,visakhapatnam,"
    "patna,vadodara,ghaziabad,ludhiana,agra,nashik,faridabad,meerut,rajkot,varanasi,srinagar,"
    "aurangabad,dhanbad,amritsar,prayagraj,allahabad,ranchi,howrah,coimbatore,jabalpur,gwalior,"
    "vijayawada,jodhpur,madurai,raipur,kota,chandigarh,guwahati,solapur,mysuru,mysore,"
    "tiruchirappalli,trichy,bareilly,gurugram,gurgaon,noida,kochi,thiruvananthapuram,"
    "bhubaneswar,salem,mangaluru,mangalore,dehradun,udaipur"
).split(",")
_CITY_SET = frozenset(_CITIES)
_TRAILING_CITY_RE = re.compile(r"\b(" + "|".join(re.escape(c) for c in _CITIES) + r")\s*$", re.I)
_NON_CITY = frozenset({
    "library", "school", "temple", "atm", "mall", "hospital", "station", "bank",
    "market", "church", "mosque", "mandir", "masjid", "college", "office", "store",
    "shop", "bakery", "hotel", "pump", "metro", "gate", "circle", "stop", "stand",
})
_STREET_KW = re.compile(
    r"\b(?:nagar|society|apartments?|apt|tower|block|sector|colony|enclave|vihar|puram"
    r"|street|road|rd|lane|gali|marg|main|cross|residency|heights|villa|village|gram"
    r"|chowk|bazaar|layout|park|garden|phase)\b",
    re.I,
)
_NON_ADDR_RE = re.compile(
    r"\?|\b(?:who|what|when|where|why|how|which|kya|kaun|kon|kab|kitna|kaise|kidhar|kahan|kyun"
    r"|enna|eppadi|eppo|enga|yaar|yaaru|can\s+you|could\s+you|is\s+this|are\s+you|tell\s+me|explain"
    r"|cancel|return|rto|prepaid|online|stop|tomorrow|today|kal|aaj|naalai|refund|discount"
    r"|weather|joke|code|hello|hey|hi)\b"
    r"|क्या|कौन|कब|कैसे|कहाँ|क्यों|என்ன|எப்படி|யார்|எங்கே|ஏன்",
    re.I,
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


def has_street_detail(line1: str) -> bool:
    """True when line1 has a house/flat number or an Indian street/locality keyword."""
    cleaned = line1.strip()
    return bool(cleaned and not re.fullmatch(r"\d{4,}", cleaned) and (re.search(r"\d", cleaned) or _STREET_KW.search(cleaned)))


def _extract_city(segments: list[str], has_pin: bool, fallback: str) -> tuple[list[str], str]:
    if not segments:
        return segments, fallback
    last = segments[-1]
    if last.lower() in _CITY_SET:
        return segments[:-1], last.title()
    for idx in range(len(segments) - 1, 0, -1):
        if segments[idx].lower() in _CITY_SET:
            return segments[:idx] + segments[idx + 1:], segments[idx].title()
    if match := _TRAILING_CITY_RE.search(last):
        prefix = last[:match.start()].strip(" ,،-:")
        if prefix:
            return [*segments[:-1], prefix], match.group(1).title()
    if (
        has_pin and len(segments) >= 2 and not re.search(r"\d", last) and not has_street_detail(last)
        and not any(re.search(cue, last.lower()) for cue, _ in LANDMARK_CUES)
        and re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,28}", last) and len(last.split()) <= 3
        and not any(word in _NON_CITY for word in last.lower().split())
    ):
        return segments[:-1], last.title()
    return segments, fallback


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

    segments = [seg.strip(" ,،-:") for seg in cleaned.split(",") if seg.strip(" ,،-:")]
    segments, resolved_city = _extract_city(segments, bool(pincode), city)
    line1, landmark = split_landmark(segments)
    return Address(line1=line1, landmark=landmark, city=resolved_city, pincode=pincode or "")


def split_turn(text: str, pending: Address | None, address_issue: bool) -> tuple[str, str]:
    """Separate local address fields from the part that needs semantic reasoning."""
    parts = parse_address(text)
    pin = PINCODE_RE.search(text)
    if pin:
        before, after = text[:pin.start()], text[pin.end():]
        tail = re.sub(r"^[\s.,;:–—-]*(?:(?:and|but|aur|और|மற்றும்)\s+)?", "", after, flags=re.I)
        if tail and public_message(tail) and ("?" in tail or len(tail.split()) >= 3):
            prefix = before.strip(" ,.:")
            local = text[:pin.end()] if has_street_detail(prefix) else pin.group()
            return local, tail
        if "?" in before and not after.strip(" ."):
            return pin.group(), before.split("?", 1)[0]
    digits = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", text)
    if ("?" in text or _NON_ADDR_RE.search(text)) and not pin and not parts.landmark:
        return "", text
    if pin or parts.landmark or (re.search(r"\d", digits) and (pending or address_issue or "," in text)):
        return text, ""
    if pending and not _NON_ADDR_RE.search(text) and 1 <= len(text.split()) <= 10:
        if not pending.line1 or not pending.landmark or not pending.city:
            return text, ""
    return "", text
