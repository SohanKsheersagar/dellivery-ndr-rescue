"""Bounded Mumbai inference for the pilot desk and assessment replay."""
import asyncio
import hashlib
import json
import time
from types import SimpleNamespace

import httpx
from pydantic_ai.exceptions import AgentRunError

from .dialogue import LIVE, PROMPT_VERSION, messages
from .gemini import Decision, _INSTRUCTIONS
from .llm_cache import RETRY_STATUSES, CallLedger, retry_delay
from .tools import DEFINITIONS, dispatch

REGION = "ap-south-1"
MODEL = "qwen.qwen3-next-80b-a3b-instruct"
URL = f"https://bedrock-mantle.{REGION}.api.aws/v1/chat/completions"
MAX_TOKENS = 220
MAX_BODY_BYTES = 8192
SYSTEM = _INSTRUCTIONS + """
Output only a compact JSON object, no markdown:
{"language":"en","intent":"redirect","day_offset":null,"slot":null}
language: en|hi|hinglish|ta. intent: reattempt|prepaid|rto|address_update|redirect|no_promise|close_politely|handoff.
day_offset: integer or null. slot: morning|afternoon|evening|null."""

LIVE_LIMIT = 500
# Mumbai standard on-demand USD per million tokens. See README for assumptions.
INPUT, OUTPUT = 0.18, 1.41


def cache_key(prompt):
    return hashlib.sha256((PROMPT_VERSION + MODEL + SYSTEM + prompt).encode()).hexdigest()


def _serialized_bytes(body: dict) -> int:
    return len(json.dumps(body, sort_keys=True, ensure_ascii=False).encode())


def request_body(prompt, system=SYSTEM):
    body = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
    }
    if _serialized_bytes(body) > MAX_BODY_BYTES:
        raise AgentRunError("Bedrock input limit exceeded")
    return body


def parse(data):
    raw = data["choices"][0]["message"]["content"].strip()
    return Decision.model_validate_json(raw.removeprefix("```json").removesuffix("```").strip())


class LiveBedrock:
    dialogue = True
    provider_label = "Bedrock"

    def __init__(self, client, db, limit: int | None = None):
        self.client = client
        self.db = db
        self.limit = LIVE_LIMIT if limit is None else limit
        self.cache_hits = 0
        self.ledger = CallLedger(db, "bedrock_calls", self.limit)

    def estimated_usd(self):
        total, generated, missing = self.ledger.ok_token_totals()
        if missing or total is None:
            return None
        return ((total - generated) * INPUT + generated * OUTPUT) / 1e6

    def usage(self):
        return self.ledger.usage(self.cache_hits)

    async def aclose(self):
        await self.client.aclose()

    async def run(self, prompt, timeout):
        body = {
            "model": MODEL,
            "messages": messages(LIVE, prompt),
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
            "tools": DEFINITIONS,
            "tool_choice": "required",
        }
        serialized = json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
        if len(serialized) > MAX_BODY_BYTES:
            raise AgentRunError("Bedrock input limit exceeded")
        key = hashlib.sha256(PROMPT_VERSION.encode() + b":" + serialized).hexdigest()
        cached = self.ledger.get(key)
        if cached:
            self.cache_hits += 1
            return SimpleNamespace(output=Decision.model_validate_json(cached))
        rowid = self.ledger.reserve(key, self.provider_label)
        started = time.monotonic()
        response = None
        for attempt in range(3):
            try:
                response = await self.client.post(URL, json=body, timeout=timeout)
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                if attempt < 2:
                    await asyncio.sleep(retry_delay(None, attempt))
                    continue
                self.ledger.fail(rowid, latency_ms=int((time.monotonic() - started) * 1000), model=MODEL)
                raise AgentRunError(type(exc).__name__) from None
            if response.status_code in RETRY_STATUSES and attempt < 2:
                await asyncio.sleep(retry_delay(response.headers, attempt))
                continue
            break
        latency_ms = int((time.monotonic() - started) * 1000)
        if response is None or not response.is_success:
            self.ledger.fail(rowid, latency_ms=latency_ms, model=MODEL)
            code = response.status_code if response is not None else "error"
            raise AgentRunError(f"Bedrock HTTP {code}")
        try:
            data = response.json()
            decision = dispatch(data["choices"][0]["message"])
            usage = data["usage"]
            counts = usage["prompt_tokens"], usage["completion_tokens"]
            if any(type(n) is not int or not 0 <= n <= 100000 for n in counts):
                raise ValueError
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            self.ledger.fail(rowid, latency_ms=latency_ms, model=MODEL)
            raise AgentRunError("Invalid Bedrock response") from None
        self.ledger.finish(
            rowid,
            decision_json=decision.model_dump_json(),
            input_tokens=counts[0],
            output_tokens=counts[1],
            latency_ms=latency_ms,
            model=MODEL,
        )
        return SimpleNamespace(output=decision)


def live_agent(cfg, db):
    if cfg.aws_region != REGION:
        raise ValueError("Bedrock pilot requires ap-south-1")
    client = httpx.AsyncClient(headers={"Authorization": f"Bearer {cfg.bedrock_token}"})
    return LiveBedrock(client, db, limit=cfg.llm_call_limit)
