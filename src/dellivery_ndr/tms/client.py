"""Low-level TMS HTTP client.

Handles rate limiting, retries with backoff, JSON parsing and typed errors.
The higher-level operations live in endpoints.py.
"""
from __future__ import annotations

from collections import defaultdict
import json
import logging
from typing import Any

import httpx

from ..config import TmsConfig, config
from .errors import TmsHttpError, TmsTimeout
from .rate_limiter import RateLimiter
from .retry import with_retry

log = logging.getLogger(__name__)


class TmsClient:
    def __init__(self, cfg: TmsConfig | None = None) -> None:
        self.cfg = cfg or config.tms
        self.limiters = defaultdict(lambda: RateLimiter(self.cfg.rate_limit_per_minute))
        self._client: httpx.AsyncClient | None = None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.cfg.base_url,
                timeout=httpx.Timeout(self.cfg.timeout_s),
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _headers(self, api_key: str, idempotency_key: str | None, has_body: bool) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {api_key}"}
        if has_body:
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    async def _raw(
        self,
        method: str,
        path: str,
        body: Any,
        api_key: str,
        idempotency_key: str | None,
    ) -> tuple[int, str, httpx.Headers]:
        if method != "GET" and not idempotency_key:
            raise ValueError("TMS writes require an idempotency key")
        limiter = self.limiters[api_key]
        await limiter.acquire()
        client = await self._http()
        try:
            resp = await client.request(
                method,
                path,
                json=body if body is not None else None,
                headers=self._headers(api_key, idempotency_key, body is not None),
            )
        except httpx.TimeoutException as err:
            raise TmsTimeout(str(err)) from err
        except httpx.HTTPError as err:
            raise TmsHttpError(0, str(err)) from err
        if resp.status_code == 429:
            retry_after = float(resp.headers.get("Retry-After", "5"))
            await limiter.penalize(retry_after)
            raise TmsHttpError(429, resp.text, retry_after)
        return resp.status_code, resp.text, resp.headers

    async def request(
        self,
        method: str,
        path: str,
        body: Any = None,
        api_key: str = "",
        idempotency_key: str | None = None,
    ) -> Any:
        """Perform a request with retries. Raises TmsHttpError on a 4xx/5xx."""

        async def call() -> Any:
            status, text, _ = await self._raw(method, path, body, api_key, idempotency_key)
            if not 200 <= status < 300:
                raise TmsHttpError(status, text)
            return json.loads(text) if text else {}

        return await with_retry(
            call,
            max_attempts=self.cfg.max_attempts,
            on_retry=lambda attempt, wait, reason: log.warning(
                "tms retry %d in %.1fs: %s", attempt, wait, reason
            ),
        )

    async def write(
        self,
        method: str,
        path: str,
        body: Any,
        api_key: str = "",
        idempotency_key: str | None = None,
    ) -> tuple[Any, bool]:
        """Perform a write with retries.

        Returns the parsed body and whether the TMS reported an idempotent
        replay, so callers can tell a fresh write from a deduplicated one.
        """
        replayed = False

        async def call() -> Any:
            nonlocal replayed
            status, text, headers = await self._raw(method, path, body, api_key, idempotency_key)
            if headers.get("idempotent-replay") == "true":
                replayed = True
            if not 200 <= status < 300:
                raise TmsHttpError(status, text)
            return json.loads(text) if text else {}

        data = await with_retry(call, max_attempts=self.cfg.max_attempts)
        return data, replayed

