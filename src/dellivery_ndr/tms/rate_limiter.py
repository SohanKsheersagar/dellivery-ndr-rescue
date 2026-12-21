"""Token-bucket rate limiter.

The TMS allows 30 requests/minute per key and answers 429 + Retry-After when
exceeded. We pace locally so we rarely see a 429, and also honour the server's
Retry-After when one slips through.
"""
from __future__ import annotations

import asyncio
import time


class RateLimiter:
    def __init__(self, per_minute: int = 30) -> None:
        self.per_minute = per_minute
        self._tokens = float(per_minute)
        self._last = time.monotonic()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = (now - self._last) / 60.0
        if elapsed > 0:
            self._tokens = min(self.per_minute, self._tokens + elapsed * self.per_minute)
            self._last = now

    async def acquire(self) -> None:
        """Block until a token is available, then consume it."""
        async with self._lock:
            while True:
                self._refill()
                if self._tokens >= 1:
                    self._tokens -= 1
                    return
                wait = ((1 - self._tokens) / self.per_minute) * 60.0
                await asyncio.sleep(max(0.02, wait))

    async def penalize(self, seconds: float) -> None:
        """Extend the cooldown after a 429 told us to wait."""
        async with self._lock:
            self._tokens = 0.0
            self._last = time.monotonic() + seconds

