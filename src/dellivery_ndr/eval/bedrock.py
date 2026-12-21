"""Cost-bounded, evaluation-only Bedrock Mantle replay of the masked pilot."""
import argparse
import asyncio
import fcntl
import hashlib
import json
import os
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

import httpx

from ..agent.gemini import Decision, _INSTRUCTIONS
from .paced import save
from .run import PILOT, replay

REGION = "ap-south-1"
MODEL = "qwen.qwen3-next-80b-a3b-instruct"
URL = f"https://bedrock-mantle.{REGION}.api.aws/v1/chat/completions"
OUT = Path("eval-results/bedrock")
# Standard Qwen3 Next Mumbai USD per million tokens. Reserve far more than the bounded prompt.
INPUT, OUTPUT = 0.168, 1.44
MAX_TOKENS = 96
MAX_REQUESTS = 110
RESERVE = (8192 * INPUT + MAX_TOKENS * OUTPUT) / 1_000_000
SYSTEM = _INSTRUCTIONS + """
Output only a compact JSON object, no markdown:
{"language":"en","intent":"redirect","day_offset":null,"slot":null}
language: en|hi|hinglish|ta. intent: reattempt|prepaid|rto|address_update|redirect|no_promise|close_politely|handoff.
day_offset: integer or null. slot: morning|afternoon|evening|null."""


class Bedrock:
    provider_label = "Bedrock"

    def __init__(self, client, folder):
        self.client = client
        self.path = folder / "usage.json"
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {
            "model": MODEL, "attempts": 0, "input": 0, "output": 0, "durations": [], "cache": {}
        }

        if self.state["model"] != MODEL:
            raise SystemExit("Different model in checkpoint")

    async def run(self, prompt, timeout):
        state = self.state
        key = hashlib.sha256((MODEL + SYSTEM + prompt).encode()).hexdigest()
        if key in state["cache"]:
            return SimpleNamespace(output=Decision.model_validate(state["cache"][key]))
        if len((SYSTEM + prompt).encode()) > 4096:
            raise ValueError("Input exceeds the benchmark limit")
        body = {"model": MODEL, "messages": [{"role": "system", "content": SYSTEM},
                                             {"role": "user", "content": prompt}],
                "temperature": 0, "max_tokens": MAX_TOKENS}
        for attempt in range(3):
            if state["attempts"] >= MAX_REQUESTS or (state["attempts"] + 1) * RESERVE >= 8:
                raise RuntimeError("Benchmark request budget exhausted")
            state["attempts"] += 1
            save(self.path, state)
            start = time.monotonic()
            response = await self.client.post(URL, json=body, timeout=timeout)
            if response.status_code == 429 and "per day" in response.text.lower():
                raise SystemExit("Bedrock daily token limit reached")
            if response.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                delay = response.headers.get("retry-after", "")
                await asyncio.sleep(max(2 ** attempt, int(delay) if delay.isdigit() else 0))
                continue
            if not response.is_success:
                raise SystemExit(f"Bedrock HTTP {response.status_code}")
            data = response.json()
            state["durations"].append(round(time.monotonic() - start, 3))
            state["input"] += data["usage"]["prompt_tokens"]
            state["output"] += data["usage"]["completion_tokens"]
            save(self.path, state)
            raw = data["choices"][0]["message"]["content"].strip()
            decision = Decision.model_validate_json(raw.removeprefix("```json").removesuffix("```").strip())
            state["cache"][key] = decision.model_dump(mode="json")
            save(self.path, state)
            return SimpleNamespace(output=decision)


async def benchmark(agent, folder, smoke=False):
    raw = PILOT.read_bytes()
    rows = raw.splitlines()
    indices = [2, 4, 7, 26] if smoke else range(1, len(rows) + 1)
    cases = []
    start = time.monotonic()
    for index in indices:
        case = await replay(json.loads(rows[index - 1]), agent)
        if case["failure"]:
            raise RuntimeError(case["failure"])
        cases.append(dict(row=index, **case))
        state = agent.state
        summary = dict(model=MODEL, dataset_sha256=hashlib.sha256(raw).hexdigest(),
                       completed=len(cases), passed=sum(c["passed"] for c in cases),
                       failed_rows=[c["row"] for c in cases if not c["passed"]],
                       language_mismatches=[c["row"] for c in cases if c["reply_language"]
                                            and c["reply_language"] != c["language"]],
                       decisions=sum(c["decisions"] for c in cases), attempts=state["attempts"],
                       unique_prompts=len(state["cache"]), input_tokens=state["input"],
                       output_tokens=state["output"], elapsed_s=round(time.monotonic() - start, 2),
                       median_s=statistics.median(state["durations"]) if state["durations"] else None,
                       estimated_usd=round((state["input"] * INPUT + state["output"] * OUTPUT) / 1e6, 6))
        save(folder / ("smoke.json" if smoke else "results.json"), dict(**summary, cases=cases))
    print(json.dumps(summary))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true", help="Replay all pilot cases instead of four")
    args = parser.parse_args()
    if os.getenv("AWS_REGION", REGION) != REGION:
        raise SystemExit("Only Mumbai is priced for this benchmark")
    token = os.getenv("AWS_BEARER_TOKEN_BEDROCK")
    if not token:
        raise SystemExit("AWS_BEARER_TOKEN_BEDROCK is missing")
    OUT.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (OUT / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as client:
            agent = Bedrock(client, OUT)
            await benchmark(agent, OUT, smoke=not args.full)


if __name__ == "__main__":
    asyncio.run(main())
