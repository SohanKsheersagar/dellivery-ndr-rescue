"""Live Gemini runner, fallback wrapper, and provider selection."""
from __future__ import annotations

import asyncio
import hashlib
import time
from types import SimpleNamespace

import httpx
from google.genai.errors import APIError
from google.genai.types import HttpRetryOptions
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.exceptions import AgentRunError, ModelHTTPError
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from ..config import AgentConfig
from .dialogue import LIVE, PROMPT_VERSION
from .llm_cache import CallLedger, retry_delay

_RETRY_CODES = frozenset({429, 500, 503})


class LiveGemini:
    dialogue = True
    provider_label = "Gemini"

    def __init__(self, cfg: AgentConfig, db, agent=None):
        from .gemini import Decision, LiveDecision

        self.model = cfg.gemini_model
        self.limit = cfg.llm_call_limit
        self.cache_hits = 0
        self.http_client = None
        self.ledger = CallLedger(db, "gemini_calls", self.limit)
        self._decision = Decision
        self._live_decision = LiveDecision
        if agent is None:
            self.http_client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0))
            provider = GoogleProvider(
                api_key=cfg.gemini_api_key,
                retry_options=HttpRetryOptions(attempts=1),
                http_client=self.http_client,
            )
            google_model = GoogleModel(cfg.gemini_model, provider=provider)
            agent = Agent(
                google_model,
                output_type=NativeOutput(LiveDecision),
                instructions=LIVE,
                retries=1,
                name="ndr",
                model_settings={"temperature": 0, "max_tokens": 220},
            )
        self._agent = agent

    def estimated_usd(self):
        return None

    def usage(self):
        return self.ledger.usage(self.cache_hits)

    async def aclose(self):
        if self.http_client is not None:
            await self.http_client.aclose()

    def _retryable(self, exc: Exception) -> tuple[bool, dict | None]:
        if isinstance(exc, ModelHTTPError) and exc.status_code in _RETRY_CODES:
            return True, dict(exc.headers) if exc.headers else None
        if isinstance(exc, APIError) and getattr(exc, "code", None) in _RETRY_CODES:
            return True, None
        return isinstance(exc, (TimeoutError, httpx.TimeoutException, httpx.ConnectError)), None

    async def run(self, prompt, timeout):
        key = hashlib.sha256(f"{PROMPT_VERSION}:{self.model}:{prompt}".encode()).hexdigest()
        cached = self.ledger.get(key)
        if cached:
            self.cache_hits += 1
            return SimpleNamespace(output=self._decision.model_validate_json(cached))
        rowid = self.ledger.reserve(key, self.provider_label)
        started = time.monotonic()
        result = None
        for attempt in range(2):
            try:
                result = await self._agent.run(prompt, timeout=timeout)
                break
            except (AgentRunError, TimeoutError, httpx.HTTPError, APIError) as exc:
                retry, headers = self._retryable(exc)
                if retry and attempt < 1:
                    await asyncio.sleep(retry_delay(headers, attempt))
                    continue
                self.ledger.fail(rowid, latency_ms=int((time.monotonic() - started) * 1000), model=self.model)
                raise
        output = result.output
        if isinstance(output, self._live_decision):
            output = self._decision.model_validate(output.model_dump())
        latency_ms = int((time.monotonic() - started) * 1000)
        usage_obj = getattr(result, "usage", None)
        if callable(usage_obj) and not hasattr(usage_obj, "input_tokens"):
            usage_obj = usage_obj()
        in_tok = getattr(usage_obj, "input_tokens", None) if usage_obj is not None else None
        out_tok = getattr(usage_obj, "output_tokens", None) if usage_obj is not None else None
        self.ledger.finish(
            rowid,
            decision_json=output.model_dump_json(),
            input_tokens=in_tok if isinstance(in_tok, int) else None,
            output_tokens=out_tok if isinstance(out_tok, int) else None,
            latency_ms=latency_ms,
            model=self.model,
        )
        return SimpleNamespace(output=output)


def _label(agent, default: str = "Gemini") -> str:
    return getattr(agent, "provider_label", None) or getattr(type(agent), "provider_label", default)


class FallbackAgent:
    def __init__(self, primary, secondary=None):
        self.primary = primary
        self.secondary = secondary
        self.dialogue = getattr(primary, "dialogue", getattr(type(primary), "dialogue", False))
        self.provider_label = _label(primary)
        self.last_provider: str | None = None
        self.fallbacks = 0

    def usage(self):
        base = self.primary.usage() if hasattr(self.primary, "usage") else {}
        out = {**base, "fallbacks": self.fallbacks}
        if self.secondary is not None and hasattr(self.secondary, "usage"):
            out["secondary"] = self.secondary.usage()
        return out

    def estimated_usd(self):
        return self.primary.estimated_usd() if hasattr(self.primary, "estimated_usd") else None

    async def aclose(self):
        for target in (self.primary, self.secondary):
            if target is not None and hasattr(target, "aclose"):
                await target.aclose()

    async def run(self, prompt, timeout):
        self.last_provider = None
        try:
            res = await self.primary.run(prompt, timeout=timeout)
            self.last_provider = _label(self.primary, self.provider_label)
            return res
        except (AgentRunError, TimeoutError, httpx.HTTPError, APIError):
            if self.secondary is None:
                self.last_provider = _label(self.primary, self.provider_label)
                raise
            self.fallbacks += 1
            try:
                res = await self.secondary.run(prompt, timeout=timeout)
                self.last_provider = _label(self.secondary)
                return res
            except Exception:
                self.last_provider = _label(self.secondary)
                raise


def select_agent(cfg: AgentConfig, db):
    mode = (cfg.llm_provider or "auto").strip().lower()
    if mode == "offline":
        return None
    if mode == "gemini":
        return LiveGemini(cfg, db) if cfg.gemini_api_key else None
    from .bedrock import live_agent

    if mode == "bedrock":
        return live_agent(cfg, db) if cfg.bedrock_token else None
    if mode != "auto":
        raise ValueError(f"Unknown LLM_PROVIDER: {mode}")
    primary = live_agent(cfg, db) if cfg.bedrock_token else None
    secondary = LiveGemini(cfg, db) if cfg.gemini_api_key else None
    return FallbackAgent(primary, secondary) if primary and secondary else (primary or secondary)
