"""Typed errors for the TMS client."""
from __future__ import annotations

import json


class TmsError(Exception):
    """Base error for anything the TMS returned."""


class TmsHttpError(TmsError):
    def __init__(self, status: int, body: str, retry_after: float | None = None) -> None:
        super().__init__(f"HTTP {status}: {body[:200]}")
        self.status = status
        self.body = body
        self.retry_after = retry_after

    @property
    def code(self) -> str:
        """Pull the machine-readable error code out of the response body."""
        try:
            return json.loads(self.body).get("error", {}).get("code", "")
        except Exception:
            return ""


class TmsTimeout(TmsError):
    """The request did not complete in time."""


def is_retryable(status: int) -> bool:
    """429 and 5xx are transient; other 4xx are caller errors."""
    return status == 429 or status >= 500

