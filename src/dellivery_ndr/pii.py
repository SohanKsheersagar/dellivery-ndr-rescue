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

_STRUCTURAL: tuple[tuple[re.Pattern[str], str], ...] = (
    (URL_RE, "[url]"),
    (EMAIL_RE, "[email]"),
    (UPI_RE, "[upi]"),
    (BEARER_RE, "[token]"),
    (KEY_ASSIGN_RE, "[token]"),
    (PREFIX_TOKEN_RE, "[token]"),
    (AWB_RE, "[awb]"),
    (LONG_TOKEN_RE, "[token]"),
    (PHONE_RE, "[phone]"),
    (PINCODE_RE, "[pincode]"),
    (HOUSE_RE, "[addr]"),
)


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


def mask_address(text: str) -> str:
    return HOUSE_RE.sub("[addr]", mask_pincode(text))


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
