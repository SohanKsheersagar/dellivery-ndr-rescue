"""Bounded Mumbai inference for the pilot desk and assessment replay."""
import hashlib
from types import SimpleNamespace

import httpx
from pydantic_ai.exceptions import AgentRunError

from .gemini import Decision, _INSTRUCTIONS

REGION = "ap-south-1"
MODEL = "qwen.qwen3-next-80b-a3b-instruct"
URL = f"https://bedrock-mantle.{REGION}.api.aws/v1/chat/completions"
MAX_TOKENS = 96
SYSTEM = _INSTRUCTIONS + """
Output only a compact JSON object, no markdown:
{"language":"en","intent":"redirect","day_offset":null,"slot":null}
language: en|hi|hinglish|ta. intent: reattempt|prepaid|rto|address_update|redirect|no_promise|close_politely|handoff.
day_offset: integer or null. slot: morning|afternoon|evening|null."""


LIVE_LIMIT = 110


def cache_key(prompt):
    return hashlib.sha256((MODEL + SYSTEM + prompt).encode()).hexdigest()


def request_body(prompt):
    if len((SYSTEM + prompt).encode()) > 4096:
        raise AgentRunError("Bedrock input limit exceeded")
    return {"model": MODEL, "messages": [{"role": "system", "content": SYSTEM},
                                         {"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": MAX_TOKENS}


def parse(data):
    raw = data["choices"][0]["message"]["content"].strip()
    return Decision.model_validate_json(raw.removeprefix("```json").removesuffix("```").strip())


class LiveBedrock:
    provider_label = "Bedrock"

    def __init__(self, client, db):
        self.client = client
        self.db = db
        db.execute("""CREATE TABLE IF NOT EXISTS bedrock_calls (
            digest TEXT, decision TEXT, tokens INTEGER)""")

    def usage(self):
        attempts, tokens = self.db.execute(
            "SELECT count(*), coalesce(sum(tokens), 0) FROM bedrock_calls"
        ).fetchone()
        return dict(attempts=attempts, limit=LIVE_LIMIT, reported_tokens=tokens)

    async def run(self, prompt, timeout):
        key = cache_key(prompt)
        cached = self.db.execute(
            "SELECT decision FROM bedrock_calls WHERE digest=? AND decision IS NOT NULL", (key,)
        ).fetchone()
        if cached:
            return SimpleNamespace(output=Decision.model_validate_json(cached[0]))
        body = request_body(prompt)
        # Reserve before dispatch. Even a timed-out request can be billed.
        with self.db:
            row = self.db.execute(
                "INSERT INTO bedrock_calls(digest) SELECT ? WHERE "
                "(SELECT count(*) FROM bedrock_calls) < ?", (key, LIVE_LIMIT)
            )
            if not row.rowcount:
                raise AgentRunError("Bedrock pilot limit reached")
        response = await self.client.post(URL, json=body, timeout=timeout)
        response.raise_for_status()
        try:
            data = response.json()
            decision = parse(data)
            usage = data["usage"]
            tokens = usage["prompt_tokens"] + usage["completion_tokens"]
            if type(tokens) is not int or not 0 <= tokens <= 100000:
                raise ValueError
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AgentRunError("Invalid Bedrock response") from None
        with self.db:
            self.db.execute("UPDATE bedrock_calls SET decision=?, tokens=? WHERE rowid=?",
                            (decision.model_dump_json(), tokens, row.lastrowid))
        return SimpleNamespace(output=decision)


def live_agent(cfg, db):
    if cfg.aws_region != REGION:
        raise ValueError("Bedrock pilot requires ap-south-1")
    client = httpx.AsyncClient(headers={"Authorization": f"Bearer {cfg.bedrock_token}"})
    return LiveBedrock(client, db)
