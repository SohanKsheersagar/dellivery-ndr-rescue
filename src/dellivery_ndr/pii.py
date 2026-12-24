"""Structural PII and secret scrubbing.

Legal constraint from the client: no customer phone numbers, addresses,
or secrets in third-party AI prompts or logs.
"""
from __future__ import annotations

from collections.abc import Iterable
import re

URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"']*[^\s<>\"'.,;:!?)]", re.IGNORECASE)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
UPI_RE = re.compile(r"(?<![\w.])[\w.-]+@[A-Za-z]{2,}(?![\w.])")
BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE)
KEY_ASSIGN_RE = re.compile(
    r"\b(?:api[_-]?key|token|secret|password)\s*[:=]\s*\S{6,}",
    re.IGNORECASE,
)
PREFIX_TOKEN_RE = re.compile(
    r"\b(?:(?:sk|pk|rk|ghp|gho|glpat|xox[baprs]|AIza|AKIA)[-_A-Za-z0-9]{10,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9._-]{8,})\b"
)
LONG_TOKEN_RE = re.compile(
    r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{16,}\b"
)
PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?91[-\s]?)?"
    r"(?:[6-9]\d{9}|[6-9]\d{4}[-\s]\d{5}|[6-9]\d{2}[-\s]\d{3}[-\s]\d{4}|[6-9]\d{3}[-\s]\d{3}[-\s]\d{3})"
    r"(?!\d)"
)
AWB_RE = re.compile(
    r"\bDLV[A-Z0-9]{6,}\b|\b(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{10,}\b"
)
PINCODE_RE = re.compile(r"\b\d{6}\b")
HOUSE_RE = re.compile(
    r"(?:\b(?:flat|house|plot|door|apt|apartment|room|h\.?\s*no\b\.?)(?:\s*(?:no\b\.?|number|#))?"
    r"|\bno\b\.|(?<!\w)#)"
    r"\s*[:.-]?\s*(?=[A-Za-z0-9/-]*\d)[A-Za-z0-9/-]{1,10}\b",
    re.IGNORECASE,
)
_PROSE_STARTER = (
    r"can|could|will|would|shall|should|may|might|must|is|are|was|were|am|do|does|did|"
    r"have|has|had|what|when|where|why|how|which|who|whom|whose|please|pls|kindly|"
    r"deliver|send|pay|paid|check|confirm|cancel|return|rto|refund|discount|thank|thanks|"
    r"sorry|yes|no|not|ok|okay|hi|hello|hey|and|or|but|if|then|so|for|to|in|on|at|of|with|"
    r"from|by|i|my|me|we|our|you|your|it|its|this|that|these|those|sir|madam|bhai|yaar|"
    r"email|phone|awb|order|item|parcel|status|delivery|already|just|only|also|tomorrow|"
    r"today|kal|aaj|naalai|morning|afternoon|evening|night|pm|am|cod|upi|prepaid|rs|inr|"
    r"the|a|an|any|some|all|each|every|near|opposite|opp|behind|beside|next|in\s+front|landmark|"
    r"flat|house|plot|door|apt|apartment|room|no|sector|block|phase|lane|cross|main"
)
_ADDR_WORD = rf"(?!(?:{_PROSE_STARTER})\b)[A-Za-z0-9][A-Za-z0-9.'-]*"
_LOC_PHRASE = rf"(?!(?:{_PROSE_STARTER})\b)[A-Za-z][A-Za-z.'-]*(?:\s+(?!(?:{_PROSE_STARTER})\b)[A-Za-z][A-Za-z.'-]*){{0,2}}"
HOUSE_LOCALITY_RE = re.compile(rf"(?:{HOUSE_RE.pattern})\s*,\s*{_LOC_PHRASE}", re.IGNORECASE)
LANDMARK_PII_RE = re.compile(
    r"(?:\b(?:in\s+front\s+of|next\s+to|near|opposite|beside|landmark)\b|\bopp\.?(?!\w))"
    r"(?:\s*[:,-]\s*|\s+)[^\n,;?!.]{1,40}"
    r"|\bbehind\b(?:\s*[:,-]\s*|\s+)(?!(?:schedule|time)\b)[^\n,;?!.]{1,40}"
    r"|(?:[A-Za-z0-9.'-]+\s+){1,3}ke\s+(?:paas|saamne|peeche)\b"
    r"|(?:[^\s,;?!.]+\s+){1,3}(?:के\s*पास|pakkathula|அருகில்)(?=\s|[,;?!.]|$)",
    re.IGNORECASE,
)
STREET_SUFFIX_RE = re.compile(
    rf"(?<![₹$\d/.-])\b(?:\d{{1,4}}[A-Za-z-]{{0,4}}\s*,\s*)?(?:{_ADDR_WORD}\s+){{1,3}}"
    r"(?:road|rd|street|st|lane|ln|gali|marg|avenue|ave|nagar|colony|layout|enclave|vihar|"
    r"puram|society|apartments?|residency|heights|towers?|villa|village|chowk|bazaar|"
    r"(?<!delivery\s)(?<!time\s)(?<!date\s)(?:extension|ext))\b\.?"
    r"|(?<![₹$\d/.-])\b(?:\d{1,4}[A-Za-z-]{0,4}\s*,\s*)?civil\s+lines\b"
    r"|\b[A-Za-z]{2,}(?:nagar|puram|vihar)\b"
    r"|\b[A-Za-z]{3,}\s+gram\b"
    r"|(?:\b[A-Za-z]{2,}\s+){1,2}apt\.?\b"
    r"|\b\d{1,4}(?:st|nd|rd|th)?\s+(?:main|cross|phase|sector|block)(?:\s+(?:road|rd|street|st|lane|ln))?\b",
    re.IGNORECASE,
)
SECTOR_BLOCK_RE = re.compile(
    r"(?<![₹$\d/.-])\b(?:\d{1,4}[A-Za-z-]{0,4}\s*,\s*)?"
    r"(?:sector|block|phase|lane|ln|cross|main)\s*(?:no\.?\s*|-?\s*)"
    r"(?:\d+[A-Za-z0-9/-]*|(?-i:I{1,3}|IV|VI{0,3}|IX|X|[B-Z]|[b-hj-z])(?![A-Za-z])|[Aa](?=\s*(?:,|$)))\b",
    re.IGNORECASE,
)
HOUSE_PAIR_RE = re.compile(rf"(?<![₹$\d/.-])\b\d{{1,4}}[A-Za-z-]{{0,4}}\s*,\s*{_LOC_PHRASE}", re.IGNORECASE)
ADDR_INTRO_RE = re.compile(
    r"\b(?:my\s+address\s+is\s+|address\s*:\s*|i\s+(?:live|stay|am)\s+at\s+|deliver\s+to\s+|send\s+it\s+to\s+)"
    rf"(?:\d+[A-Za-z0-9/-]*|[A-Za-z]-?\d+[A-Za-z0-9/-]*)"
    rf"(?:\s*,\s*|\s+){_ADDR_WORD}(?:\s+{_ADDR_WORD}){{0,3}}(?:\s*,\s*{_LOC_PHRASE})*",
    re.IGNORECASE,
)

_ADDR_PATTERNS = (
    ADDR_INTRO_RE, HOUSE_LOCALITY_RE, HOUSE_RE, LANDMARK_PII_RE, STREET_SUFFIX_RE, SECTOR_BLOCK_RE, HOUSE_PAIR_RE,
)
_PRE_ADDR: tuple[tuple[re.Pattern[str], str], ...] = (
    (URL_RE, "[url]"), (EMAIL_RE, "[email]"), (UPI_RE, "[upi]"), (BEARER_RE, "[token]"),
    (KEY_ASSIGN_RE, "[token]"), (PREFIX_TOKEN_RE, "[token]"), (AWB_RE, "[awb]"),
    (LONG_TOKEN_RE, "[token]"), (PHONE_RE, "[phone]"),
)
_STRUCTURAL = (*_PRE_ADDR, (PINCODE_RE, "[pincode]"), *((p, "[addr]") for p in _ADDR_PATTERNS))


def _secret_patterns(secrets: Iterable[str | None]) -> list[re.Pattern[str]]:
    tokens: set[str] = set()
    for raw in secrets:
        if not isinstance(raw, str):
            continue
        val = " ".join(raw.split()).strip()
        if not val:
            continue
        digits = re.sub(r"\D", "", val)
        if len(val) >= 3 or len(digits) >= 6:
            tokens.add(val)
        if len(digits) >= 6 and digits != val:
            tokens.add(digits)
        parts = [p.strip(".") for p in val.split() if p.strip(".")]
        if 1 < len(parts) <= 4 and all(p.isalpha() for p in parts):
            tokens.update(p for p in parts if len(p) >= 3)
    patterns: list[re.Pattern[str]] = []
    for tok in sorted(tokens, key=len, reverse=True):
        esc = re.escape(tok)
        pre = r"(?<!\w)" if tok[0].isalnum() or tok[0] == "_" else ""
        suf = r"(?!\w)" if tok[-1].isalnum() or tok[-1] == "_" else ""
        patterns.append(re.compile(f"{pre}{esc}{suf}", re.IGNORECASE))
    return patterns


def scrub_text(text: str, *, secrets: Iterable[str | None] = ()) -> str:
    """Mask literal secrets and structural PII while keeping ordinary prose intact."""
    out = text
    for pattern in _secret_patterns(secrets):
        out = pattern.sub("[redacted]", out)
    for pattern, replacement in _STRUCTURAL:
        out = pattern.sub(replacement, out)
    return out


def mask_phone(text: str) -> str:
    return PHONE_RE.sub("[phone]", text)


def mask_pincode(text: str) -> str:
    return PINCODE_RE.sub("[pincode]", text)


def has_address_like_pii(text: str) -> bool:
    """True when text contains an actual street, house, landmark, or pincode pattern."""
    cleaned = text
    for pattern, replacement in _PRE_ADDR:
        cleaned = pattern.sub(replacement, cleaned)
    return bool(PINCODE_RE.search(cleaned) or any(p.search(cleaned) for p in _ADDR_PATTERNS))


def mask_address(text: str) -> str:
    out = mask_pincode(text)
    for pattern in _ADDR_PATTERNS:
        out = pattern.sub("[addr]", out)
    return out


def mask_pii(text: str) -> str:
    """Mask everything sensitive. Use before any LLM call or log write."""
    return scrub_text(text)


def mask_dict(data: dict) -> dict:
    """Recursively mask string values in a JSON-ish structure."""
    out = {}
    for key, value in data.items():
        if isinstance(value, str):
            out[key] = mask_pii(value)
        elif isinstance(value, dict):
            out[key] = mask_dict(value)
        elif isinstance(value, list):
            out[key] = [
                mask_dict(v) if isinstance(v, dict)
                else mask_pii(v) if isinstance(v, str)
                else v
                for v in value
            ]
        else:
            out[key] = value
    return out
