"""PII masking.

Legal constraint from the client: no customer phone numbers or addresses in
third-party AI logs. Everything that crosses a trust boundary (LLM prompt,
log line) is passed through here first.
"""
from __future__ import annotations

import re

# Indian mobile numbers, optionally with +91 / separators.
PHONE_RE = re.compile(r"(?:\+?91[-\s]?)?[6-9]\d{4}[-\s]?\d{5}\b")
# Standalone 6-digit pincode.
PINCODE_RE = re.compile(r"\b\d{6}\b")
# House / flat / plot identifiers inside an address line.
HOUSE_RE = re.compile(
    r"\b(?:flat|house|plot|door|no\.?|number|#)\s*[A-Za-z0-9/-]{1,8}\b",
    re.IGNORECASE,
)


def mask_phone(text: str) -> str:
    return PHONE_RE.sub("[phone]", text)


def mask_pincode(text: str) -> str:
    return PINCODE_RE.sub("[pincode]", text)


def mask_address(text: str) -> str:
    return HOUSE_RE.sub("[addr]", mask_pincode(text))


def mask_pii(text: str) -> str:
    """Mask everything sensitive. Use before any LLM call or log write."""
    return mask_address(mask_phone(text))


def mask_dict(data: dict) -> dict:
    """Recursively mask string values in a JSON-ish structure."""
    out = {}
    for key, value in data.items():
        if isinstance(value, str):
            out[key] = mask_pii(value)
        elif isinstance(value, dict):
            out[key] = mask_dict(value)
        elif isinstance(value, list):
            out[key] = [mask_dict(v) if isinstance(v, dict) else v for v in value]
        else:
            out[key] = value
    return out

