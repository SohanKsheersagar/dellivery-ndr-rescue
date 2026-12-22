"""Score real app routing on synthetic dialogue.

Run from the repo root with PYTHONPATH=src python -m scripts.dialogue_scenarios --live.
"""

import argparse
import asyncio
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import AsyncMock, call, patch

from dellivery_ndr.agent import bedrock
from dellivery_ndr.config import config
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.types import Address, NdrEvent, ReasonCode

LIMIT = 32
CACHE = Path(__file__).resolve().parents[1] / "eval-results/dialogue.sqlite3"
KEY = "synthetic-dialogue"


@dataclass(frozen=True)
class Turn:
    text: str
    tool: str | None
    phase: str = "collecting"
    pending: str | None = None
    language: str | None = None
    takeover: bool = False
    date: str | None = None
    slot: str | None = None
    tms_calls: tuple = ()


SCENARIOS = (
    ("identity-and-confusion", ReasonCode.CUSTOMER_NOT_REACHABLE, (
        Turn("kon hai?", "answer_question", language="hinglish"),
        Turn("kon ho app?", "answer_question", language="hinglish"),
        Turn("What are you speaking dude?", "answer_question", language="en"),
        Turn("Who won the football match?", "answer_question"),
        Turn("Can you sort it out?", "answer_question"),
    )),
    ("split-delivery-timing", ReasonCode.CUSTOMER_NOT_REACHABLE, (
        Turn("Could the driver drop by the day after this one?", "arrange_redelivery",
             pending="reattempt", date="2026-01-06"),
        Turn("After I get home from work would be fine.", "arrange_redelivery", "confirming",
             "reattempt", date="2026-01-06", slot="evening"),
        Turn("Wait, are you the courier?", "answer_question", pending="reattempt",
             date="2026-01-06", slot="evening"),
    )),
    ("indirect-payment", ReasonCode.COD_NOT_READY, (
        Turn("I have no cash on me. Is there another way?", "switch_to_prepaid",
             "confirming", "prepaid"),
        Turn("yes", None, "done", tms_calls=(call.set_prepaid("indirect-payment", KEY),)),
    )),
    ("indirect-address", ReasonCode.ADDRESS_ISSUE, (
        Turn("The driver has the old place. I moved.", "update_address", pending="address_update"),
        Turn("17 Test Lane, near Sample Library, 560001", None, "confirming", "address_update",
             tms_calls=(call.check_pincode("560001", KEY),)),
    )),
    ("negation-then-refusal", ReasonCode.CUSTOMER_NOT_REACHABLE, (
        Turn("Sending it back is the last thing I want. Can the driver try tomorrow evening?",
             "arrange_redelivery", "confirming", "reattempt", date="2026-01-06", slot="evening"),
        Turn("I changed my mind. I have no use for this parcel anymore. Send it back.",
             "return_parcel", "confirming", "rto"),
    )),
    ("human-request", ReasonCode.CUSTOMER_NOT_REACHABLE, (
        Turn("Could someone from your team take over this chat?", "handoff", takeover=True),
    )),
)


def score(turn, conversation, events, tms_calls, reply):
    labels = [item["event"] for item in events]
    tools = [label.removeprefix("Tool · ") for label in labels if label.startswith("Tool · ")]
    checks = {
        "tools": (tools, [turn.tool] if turn.tool else []),
        "phase": (conversation.phase, turn.phase),
        "pending": (conversation.pending.action if conversation.pending else None, turn.pending),
        "date": (conversation.pending.date if conversation.pending else None, turn.date),
        "slot": (conversation.pending.slot if conversation.pending else None, turn.slot),
        "takeover": (conversation.takeover, turn.takeover),
        "TMS calls": (tuple(tms_calls), turn.tms_calls),
        "provider available": (not any(label.startswith("Bedrock unavailable") for label in labels),
                               True),
        "sent reply": (bool(reply.strip()), True),
    }
    if turn.language:
        checks["language"] = (conversation.language, turn.language)
    return [f"{name} expected {expected!r}, got {actual!r}"
            for name, (actual, expected) in checks.items() if actual != expected]


async def evaluate(agent):
    passed = total = 0
    store = Store(":memory:")
    with closing(store.db):
        for name, reason, turns in SCENARIOS:
            tms = AsyncMock(spec=Tms)
            tms.check_pincode.return_value = {"serviceable": True}
            tms.set_prepaid.return_value = None, False
            desk = Desk(store, tms, agent=agent)
            ndr = NdrEvent(name, name, reason_code=reason, address=Address("", city="Bengaluru"))
            conversation = await desk.start(ndr, KEY)
            # Fixed Monday keeps prompt cache keys and relative-date expectations stable.
            conversation.slots["today"] = "2026-01-05"
            previous = None
            for number, turn in enumerate(turns, 1):
                start = len(conversation.timeline)
                tms.reset_mock()
                reply = await desk.receive(conversation, turn.text)
                failures = score(turn, conversation, conversation.timeline[start:],
                                 tms.method_calls, reply)
                if reply == previous:
                    failures.append("unexpected repeated reply")
                previous = reply
                total += 1
                passed += not failures
                print(f"{'FAIL' if failures else 'PASS'} {name} [{number}]", *failures, sep=" | ")
    print(f"{passed}/{total} turns passed")
    return passed == total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, action="store_true",
                        help="Enable Bedrock inference up to 32 cumulative attempts in the cache.")
    parser.parse_args()
    if not config.agent.bedrock_token:
        parser.error("AWS_BEARER_TOKEN_BEDROCK is required")
    if config.agent.aws_region != bedrock.REGION:
        parser.error(f"AWS_REGION must be {bedrock.REGION}")
    CACHE.parent.mkdir(exist_ok=True)

    async def run():
        with closing(sqlite3.connect(CACHE)) as db, patch.object(bedrock, "LIVE_LIMIT", LIMIT):
            agent = bedrock.live_agent(config.agent, db)
            async with agent.client:
                before = agent.usage()["attempts"]
                success = await evaluate(agent)
                after = agent.usage()["attempts"]
                print(f"Bedrock attempts this run {after - before}, cumulative {after}/{LIMIT}")
                return success

    return 0 if asyncio.run(run()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
