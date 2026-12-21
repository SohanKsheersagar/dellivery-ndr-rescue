"""Pilot replay with a simulated TMS. The policy receives only shipment fields and customer turns."""
import argparse
import asyncio
from itertools import islice
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ..agent.gemini import build_agent, provider_name
from ..config import config
from ..service import Desk
from ..store import Store
from ..tms.endpoints import Tms
from ..types import Customer, NdrEvent, ReasonCode

PILOT = Path("1797832543967-dellivery_pack_v1/sample_conversations.jsonl")
MONDAY = date(2026, 12, 21)
METHOD = {"reattempt": "reattempt", "address_update": "update_address", "prepaid": "set_prepaid",
          "rto": "mark_rto", "opt_out": "opt_out"}


def matches(c, tms, gold):
    action = gold["action"]
    writes = [call for call in tms.method_calls if call[0] in METHOD.values()]
    if action == "no_reply":
        return not writes and c.takeover and c.reminders == 1 and len(c.messages) == 2
    if action not in METHOD:
        return not writes and c.slots.get("intent") == action and (
            c.phase == "closed" if action == "close_politely" else c.phase == "collecting"
        )
    if len(writes) != 1 or writes[0][0] != METHOD[action] or not c.performed:
        return False
    args = writes[0].args
    if action == "reattempt":
        target = MONDAY + timedelta(days=gold["day_offset"])
        return args[1:3] == (target.isoformat(), gold["slot"])
    if action == "address_update":
        return all(args[1].get(k) == gold[k] for k in ("line1", "landmark", "pincode"))
    if action == "opt_out":
        return c.phase == "opted_out" and c.messages[-1].role == "customer"
    return True


async def replay(sample, agent):
    """Run one isolated conversation and return only non-sensitive evaluation fields."""
    tms = AsyncMock(spec=Tms)
    tms.check_pincode.return_value = {"valid": True, "serviceable": True}
    for method in METHOD.values():
        getattr(tms, method).return_value = (None, False)
    ndr = NdrEvent(sample["conversation_id"], "pilot", brand=sample["brand"],
                   reason_code=ReasonCode(sample["reason_code"]),
                   customer=Customer(preferred_language=sample["language"]))
    ndr.address.city = sample["city"]
    desk = Desk(Store(":memory:"), tms, agent=agent)
    try:
        with patch("dellivery_ndr.writeback.datetime") as clock:
            clock.now.return_value = datetime.combine(MONDAY, datetime.min.time())
            c = await desk.start(ndr, "offline")
            c.slots["today"] = MONDAY.isoformat()
            for text in sample["customer_turns"]:
                await desk.receive(c, text)
            if not sample["customer_turns"]:
                await desk.tick(0)
                await desk.tick(0)
        events = [item["event"] for item in c.timeline]
        name = provider_name(agent)
        failure = next((e for e in events if e.startswith(f"{name} unavailable")), None)
        expected = sample["gold"]["action"]
        actual = c.outcome.action if c.outcome else c.slots.get("intent")
        if not sample["customer_turns"] and c.takeover:
            actual = "no_reply"
        return {
            "language": sample["language"], "expected": expected, "actual": actual,
            "passed": matches(c, tms, sample["gold"]),
            "reply_language": c.language if sample["customer_turns"] and c.messages[-1].role == "agent" else None,
            "write": c.outcome.action if c.performed else None,
            "decisions": sum(e.startswith(f"{name} ·") for e in events),
            "failure": failure,
        }
    finally:
        desk.store.db.close()


async def evaluate(path=PILOT, *, live=False, limit=None):
    agent = build_agent(config.agent) if live else None
    if live and not agent:
        raise SystemExit("GEMINI_API_KEY is required for --live")
    calls = failures = 0
    totals, correct = Counter(), Counter()
    with path.open(encoding="utf8") as rows:
        for row in islice(rows, limit):
            result = await replay(json.loads(row), agent)
            totals[result["expected"]] += 1
            if result["passed"]:
                correct[result["expected"]] += 1
            calls += result["decisions"]
            failures += int(bool(result["failure"]))
            if failures:
                print("Stopped after provider failure to conserve quota.")
                break
    if live:
        print(f"Gemini decisions {calls}, failures {failures}")
    return correct, totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use Gemini with masked input and a fake TMS")
    parser.add_argument("--limit", type=int, help="Maximum pilot cases")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("limit must be positive")
    print("Gemini + local safeguards" if args.live else "Offline baseline")
    hits, counts = asyncio.run(evaluate(live=args.live, limit=args.limit))
    for name in sorted(counts):
        print(f"{name:20} {hits[name]}/{counts[name]}")
    print(f"Total {hits.total()}/{counts.total()} ({hits.total()/counts.total():.1%})")
