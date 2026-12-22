"""Sanitize customer text and remarks before crossing model or log boundaries."""
from __future__ import annotations

from collections.abc import Iterable
import re
import unicodedata

from ..pii import scrub_text

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]+")


def _sanitize(text: str, *, secrets: Iterable[str | None] = (), limit: int) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    compact = " ".join(_CTRL_RE.sub(" ", normalized).split())
    if not compact:
        return ""
    scrubbed = scrub_text(compact, secrets=secrets)
    return " ".join(scrubbed.split())[:limit].strip()


def public_message(text: str, *, secrets: Iterable[str | None] = ()) -> str:
    """Scrub structural PII and known secrets from customer text (max 500 chars)."""
    return _sanitize(text, secrets=secrets, limit=500)


def scrub_remark(text: str | None, *, secrets: Iterable[str | None] = ()) -> str | None:
    """Scrub courier remarks for safe prompt or snapshot inclusion (max 160 chars)."""
    if not text:
        return None
    cleaned = _sanitize(text, secrets=secrets, limit=160)
    return cleaned or None
