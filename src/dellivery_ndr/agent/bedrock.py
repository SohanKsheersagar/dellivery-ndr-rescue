"""Bounded Mumbai inference for the pilot desk and assessment replay."""
import hashlib
import json
from types import SimpleNamespace

import httpx
from pydantic_ai.exceptions import AgentRunError

from .gemini import Decision, _INSTRUCTIONS
from .dialogue import LIVE, messages
from .tools import DEFINITIONS, dispatch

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
# Mumbai standard on-demand USD per million tokens. See README for assumptions.
INPUT, OUTPUT = 0.18, 1.41


def cache_key(prompt):
    return hashlib.sha256((MODEL + SYSTEM + prompt).encode()).hexdigest()


def request_body(prompt, system=SYSTEM):
    if len((system + prompt).encode()) > 4096:
        raise AgentRunError("Bedrock input limit exceeded")
    return {"model": MODEL, "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": MAX_TOKENS}


def parse(data):
    raw = data["choices"][0]["message"]["content"].strip()
    return Decision.model_validate_json(raw.removeprefix("```json").removesuffix("```").strip())


class LiveBedrock:
    dialogue = True
    provider_label = "Bedrock"

    def __init__(self, client, db):
        self.client = client
        self.db = db
        db.execute("""CREATE TABLE IF NOT EXISTS bedrock_calls (
            digest TEXT, decision TEXT, tokens INTEGER)""")

        if not any(col[1] == "output_tokens" for col in db.execute("PRAGMA table_info(bedrock_calls)")):
            db.execute("ALTER TABLE bedrock_calls ADD COLUMN output_tokens INTEGER")

    def estimated_usd(self):
        # Legacy rows only have totals. Return unknown instead of guessing the split.
        total, generated, missing = self.db.execute(
            "SELECT sum(tokens), sum(output_tokens), count(*) - count(output_tokens) FROM bedrock_calls"
        ).fetchone()
        if missing or total is None:
            return None
        return ((total - generated) * INPUT + generated * OUTPUT) / 1e6

    def usage(self):
        attempts, tokens = self.db.execute(
            "SELECT count(*), coalesce(sum(tokens), 0) FROM bedrock_calls"
        ).fetchone()
        return dict(attempts=attempts, limit=LIVE_LIMIT, reported_tokens=tokens)

    async def run(self, prompt, timeout):
        body = request_body(prompt, LIVE)
        body["messages"] = messages(LIVE, prompt)
        body.update(tools=DEFINITIONS, tool_choice="required")
        key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        cached = self.db.execute(
            "SELECT decision FROM bedrock_calls WHERE digest=? AND decision IS NOT NULL", (key,)
        ).fetchone()
        if cached:
            return SimpleNamespace(output=Decision.model_validate_json(cached[0]))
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
            decision = dispatch(data["choices"][0]["message"])
            usage = data["usage"]
            counts = usage["prompt_tokens"], usage["completion_tokens"]
            if any(type(n) is not int or not 0 <= n <= 100000 for n in counts):
                raise ValueError
            tokens = sum(counts)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AgentRunError("Invalid Bedrock response") from None
        with self.db:
            self.db.execute("UPDATE bedrock_calls SET decision=?, tokens=?, output_tokens=? WHERE rowid=?",
                            (decision.model_dump_json(), tokens, counts[1], row.lastrowid))
        return SimpleNamespace(output=decision)


def live_agent(cfg, db):
    if cfg.aws_region != REGION:
        raise ValueError("Bedrock pilot requires ap-south-1")
    client = httpx.AsyncClient(headers={"Authorization": f"Bearer {cfg.bedrock_token}"})
    return LiveBedrock(client, db)
