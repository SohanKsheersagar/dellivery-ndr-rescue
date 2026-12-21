"""Retry policy: exponential backoff with jitter on transient failures."""
from __future__ import annotations

import asyncio
import random
from json import JSONDecodeError
from typing import Awaitable, Callable, TypeVar

from .errors import TmsHttpError, TmsTimeout, is_retryable

T = TypeVar("T")


def backoff_s(attempt: int, base: float = 0.25, cap: float = 8.0) -> float:
    """Exponential backoff with equal jitter (50-100% of the exponential value)."""
    exp = min(cap, base * (2 ** (attempt - 1)))
    return exp * (0.5 + random.random() * 0.5)


async def with_retry(
    fn: Callable[[], Awaitable[T]],
    max_attempts: int = 5,
    on_retry: Callable[[int, float, str], None] | None = None,
) -> T:
    """Run the given coroutine with retries. Raises the last error once attempts run out."""
    last: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await fn()
        except TmsHttpError as err:
            last = err
            if not is_retryable(err.status) or attempt == max_attempts:
                raise
            wait = err.retry_after if err.retry_after else backoff_s(attempt)
        except (TmsTimeout, TimeoutError, JSONDecodeError) as err:  # timeout or malformed JSON
            last = err
            if attempt == max_attempts:
                raise
            wait = backoff_s(attempt)
        if on_retry:
            on_retry(attempt, wait, type(last).__name__)
        await asyncio.sleep(wait)
    raise last  # type: ignore[misc]

