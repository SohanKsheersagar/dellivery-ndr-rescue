"""Resumable Gemini pilot. Run from the repository root with python -m dellivery_ndr.eval.paced."""
import argparse
import asyncio
import fcntl
import hashlib
import json
import time
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from pydantic_ai.exceptions import ModelHTTPError

from ..tms.retry import backoff_s

from .run import PILOT, build_agent, config, replay

OUTPUT = Path("eval-results")
BUDGET = 10 * 3600
INTERVAL = 60


def stamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    temp.replace(path)


def retry_at(header: str) -> float:
    """Retry-After can be either seconds or an HTTP date."""
    if header.isdecimal() and len(header) <= 10:
        return time.time() + int(header)
    try:
        return parsedate_to_datetime(header).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


class PacedAgent:
    """Wait outside the per-request timeout, including on multi-turn conversations."""
    def __init__(self, agent, state, checkpoint):
        self.agent = agent
        self.state = state
        self.checkpoint = checkpoint

    async def run(self, prompt, **kwargs):
        delay = self.state["next_request"] - time.time()
        if delay > 0:
            self.checkpoint("waiting")
            await asyncio.sleep(delay)
        if time.time() >= self.state["deadline"]:
            raise BudgetExpired
        self.state["next_request"] = time.time() + INTERVAL
        self.state["requests"] += 1
        self.checkpoint("requesting")
        try:
            return await self.agent.run(prompt, **kwargs)
        except ModelHTTPError as exc:
            hint = (exc.headers or {}).get("retry-after")
            if hint:
                self.state["next_request"] = max(self.state["next_request"], retry_at(hint))
            raise


class BudgetExpired(Exception):
    pass


async def run(agent, pilot=PILOT, output=OUTPUT):
    raw = pilot.read_bytes()
    samples = raw.splitlines()
    identity = {"dataset_sha256": hashlib.sha256(raw).hexdigest(),
                "model": config.agent.gemini_model}
    report = output / "results.json"
    started = time.time()
    state = {**identity, "started": started, "deadline": started + BUDGET,
             "requests": 0, "next_request": 0, "errors": [], "cases": []}
    if report.exists():
        state = json.loads(report.read_text(encoding="utf8"))
        if any(state[k] != v for k, v in identity.items()):
            raise SystemExit("Model or dataset changed. Archive the previous results first.")
    cases = state["cases"]

    def checkpoint(status):
        passed = sum(r["passed"] for r in cases)
        state.update(status=status, updated_at=stamp(time.time()))
        save(report, state)
        save(output / "progress.json", {
            "status": status, "model": state["model"], "started_at": stamp(state["started"]),
            "deadline": stamp(state["deadline"]), "updated_at": state["updated_at"],
            "next_request_at": stamp(state["next_request"]) if status in {"waiting", "retrying"} else None,
            "completed": len(cases), "total": len(samples), "passed": passed,
            "accuracy_pct": round(100 * passed / len(cases), 2) if cases else None,
            "failed_rows": [r["row"] for r in cases if not r["passed"]],
            "language_mismatch_rows": [
                r["row"] for r in cases if r.get("reply_language") and r["reply_language"] != r["language"]
            ],
            "by_action": dict(Counter(r["expected"] for r in cases)),
            "gemini_requests": state["requests"], "gemini_decisions": sum(r["decisions"] for r in cases),
            "provider_errors": len(state["errors"]),
            "cases_with_provider_errors": len({e["row"] for e in state["errors"]}),
            "last_error": state["errors"][-1] if state["errors"] else None,
        })

    if len(cases) == len(samples):
        checkpoint("complete")
        return
    paced = PacedAgent(agent, state, checkpoint)
    consecutive = sum(e["row"] == len(cases) + 1 for e in state["errors"])
    try:
        async with asyncio.timeout(max(0, state["deadline"] - time.time())):
            while len(cases) < len(samples):
                if time.time() >= state["deadline"]:
                    raise BudgetExpired
                index = len(cases)
                result = await replay(json.loads(samples[index]), paced)
                if result["failure"]:
                    consecutive += 1
                    error = result["failure"]
                    state["errors"].append({"at": stamp(time.time()), "row": index + 1, "reason": error})
                    if any(f"({code})" in error for code in (400, 401, 403, 404)):
                        checkpoint("blocked")
                        return
                    delay = backoff_s(consecutive, base=2 * INTERVAL, cap=1800)
                    state["next_request"] = max(state["next_request"], time.time() + delay)
                    checkpoint("retrying")
                    await asyncio.sleep(max(0, state["next_request"] - time.time()))
                    continue
                consecutive = 0
                cases.append({"row": index + 1, "at": stamp(time.time()), **result})
                checkpoint("running")
        checkpoint("complete")
    except (TimeoutError, BudgetExpired):
        checkpoint("deadline_reached")
    except Exception:
        checkpoint("interrupted")
        raise


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Checkpoint directory to start or resume")
    output = parser.parse_args().output
    agent = build_agent(config.agent)
    if not agent:
        raise SystemExit("GEMINI_API_KEY is required")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (output / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        await run(agent, output=output)


if __name__ == "__main__":
    asyncio.run(main())
