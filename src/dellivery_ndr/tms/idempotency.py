"""Deterministic idempotency keys.

The same logical write always maps to the same key, so a retry (or a
lost-but-successful response) replays on the TMS side instead of
double-booking. Stability matters more than uniqueness here.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def _canonical(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def idempotency_key(awb: str, action: str, payload: Any) -> str:
    digest = hashlib.sha1(f"{awb}|{action}|{_canonical(payload)}".encode()).hexdigest()
    return f"{action}:{awb}:{digest[:16]}"

