"""Sliding 60-second request window, one instance per TMS key."""
import asyncio
import time
from collections import deque


class RateLimiter:
    def __init__(self, per_minute: int = 30) -> None:
        if not 1 <= per_minute <= 30:
            raise ValueError("TMS_RATE_LIMIT must be between 1 and 30")
        self.limit = per_minute
        self.requests = deque()
        self.resume_at = 0.0

    async def acquire(self) -> None:
        while True:
            now = time.monotonic()
            while self.requests and self.requests[0] <= now - 60:
                self.requests.popleft()
            resume = self.resume_at
            if len(self.requests) >= self.limit:
                resume = max(resume, self.requests[0] + 60)
            if resume <= now:
                self.requests.append(now)
                return
            await asyncio.sleep(resume - now)

    async def penalize(self, seconds: float) -> None:
        self.resume_at = max(self.resume_at, time.monotonic() + seconds)
