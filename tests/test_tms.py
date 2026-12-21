import httpx
import pytest

from dellivery_ndr.tms.client import TmsClient
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.tms.rate_limiter import RateLimiter


async def test_pages_and_transient_errors(monkeypatch, caplog):
    calls = []

    def handle(request):
        page = request.url.params["page"]
        calls.append(page)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        if len(calls) == 2:
            return httpx.Response(500, text="sensitive body")
        return httpx.Response(200, json={"data": [{"awb": page}], "next_page": 2 if page == "1" else None})

    monkeypatch.setattr("dellivery_ndr.tms.retry.backoff_s", lambda _: 0)
    client = TmsClient()
    async with httpx.AsyncClient(base_url="https://mock", transport=httpx.MockTransport(handle)) as http:
        client._client = http
        assert [n.awb for n in await Tms(client).list_ndr(api_key="abc")] == ["1", "2"]
        assert calls == ["1", "1", "1", "2"]
        assert "sensitive body" not in caplog.text
        with pytest.raises(ValueError):
            await client.write("POST", "/test", {})


async def test_rate_limit_and_cooldown(monkeypatch):
    from types import SimpleNamespace
    import dellivery_ndr.tms.rate_limiter as module

    times = [0]

    async def sleep(seconds):
        times.append(times[-1] + seconds)

    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: times[-1]))
    monkeypatch.setattr(module, "asyncio", SimpleNamespace(sleep=sleep))
    limiter = RateLimiter(2)
    await limiter.acquire()
    await limiter.penalize(7)
    await limiter.acquire()
    await limiter.acquire()
    assert times == [0, 7, 60]


async def test_repeated_500s_stop_at_budget_and_reuse_key(monkeypatch):
    from dellivery_ndr.config import TmsConfig
    from dellivery_ndr.tms.errors import TmsHttpError
    from dellivery_ndr.tms import retry
    from unittest.mock import AsyncMock

    sleep = AsyncMock()
    monkeypatch.setattr(retry.asyncio, "sleep", sleep)
    monkeypatch.setattr(retry.random, "random", lambda: 0.5)
    keys = []

    def fail(request):
        keys.append(request.headers["Idempotency-Key"])
        return httpx.Response(500)

    client = TmsClient(TmsConfig(max_attempts=4))
    async with httpx.AsyncClient(base_url="https://mock", transport=httpx.MockTransport(fail)) as http:
        client._client = http
        with pytest.raises(TmsHttpError):
            await Tms(client).set_prepaid("TEST", "key")
    assert len(keys) == 4 and len(set(keys)) == 1
    assert [call.args[0] for call in sleep.await_args_list] == [0.1875, 0.375, 0.75]
