"""Release-blocking M6 regression tests: address privacy and TMS opt-out refresh."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dellivery_ndr.agent.gemini import Decision
from dellivery_ndr.pii import has_address_like_pii, scrub_text
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.types import NdrEvent, ReasonCode, Shipment


def _mock_agent(answer: str = "Item is 1x Cotton Shirt."):
    seen: list[str] = []

    async def run(prompt: str, timeout: float):
        seen.append(prompt)
        return SimpleNamespace(output=Decision(language="en", intent="chat", subject="item_details", answer=answer))

    return SimpleNamespace(dialogue=True, provider_label="Mock", run=AsyncMock(side_effect=run)), seen


@pytest.mark.parametrize(("text", "leaks"), [
    ("Can I pay online? My address is 42, MG Road, Indiranagar, Bengaluru", ("42, MG Road", "MG Road", "Indiranagar")),
    ("12 Sunrise Road, Koramangala, can I pay online?", ("12 Sunrise Road", "Sunrise Road")),
    ("Flat 4, Green Park, Civil Lines, can I pay online?", ("Flat 4", "Green Park", "Civil Lines")),
    ("108, Civil Lines, can I pay online?", ("108, Civil Lines", "Civil Lines")),
    ("247, Sector 12, can I pay online?", ("247, Sector 12", "Sector 12")),
    ("Deliver tomorrow evening, my address is 14A, Gandhi Nagar, near Metro Station",
     ("14A, Gandhi Nagar", "Gandhi Nagar", "Metro Station")),
])
async def test_address_in_payment_or_delivery_question_never_reaches_llm(text, leaks):
    assert has_address_like_pii(text) is True
    masked = scrub_text(text)
    assert "[addr]" in masked
    for leak in leaks:
        assert leak.casefold() not in masked.casefold()

    agent, seen = _mock_agent()
    tms = AsyncMock(spec=Tms)
    tms.get_shipment.return_value = Shipment(awb="DLVREG1")
    desk = Desk(Store(":memory:"), tms, "k", agent=agent)
    try:
        c = await desk.start(NdrEvent("N1", "DLVREG1", reason_code=ReasonCode.COD_NOT_READY), "k")
        await desk.receive(c, text)
        agent.run.assert_not_awaited()
        assert seen == []
    finally:
        desk.store.db.close()


@pytest.mark.parametrize("text", [
    "Can I update my address?",
    "I already paid via PhonePe 9876543210 test@okicici",
    "Deliver at 6 pm please",
    "Who are you?",
    "What item is this?",
    "Main issue is I wasn't home",
    "Can you block this slot?",
    "Please park my car delivery?",
    "cross check the payment",
    "What's the weather in Delhi?",
    "Bhai bakwaas service hai, kal shaam bhej do",
    "Don't cancel, deliver tomorrow evening",
    "Check email rohan.v@example.com for AWB DLVCTX99887766, why wasn't it delivered?",
])
def test_non_address_prose_passes_address_check(text):
    assert has_address_like_pii(text) is False
    assert "[addr]" not in scrub_text(text)
    assert "[pincode]" not in scrub_text(text)


async def test_compound_address_and_question_splits_locally_without_leaking():
    agent, seen = _mock_agent("This parcel has 1x Kurta.")
    tms = AsyncMock(spec=Tms)
    tms.check_pincode.return_value = {"serviceable": True}
    desk = Desk(Store(":memory:"), tms, "k", agent=agent)
    try:
        c = await desk.start(
            NdrEvent("N2", "DLVREG2", reason_code=ReasonCode.ADDRESS_ISSUE, items=[{"name": "Kurta", "qty": 1}]),
            "k",
        )
        ans = await desk.receive(c, "12 MG Road, near Central Library, 560001, what item is this?")
        assert "Kurta" in ans
        assert len(seen) == 1
        prompt_payload = json.loads(seen[0])
        assert prompt_payload["message"] == "what item is this?"
        for secret in ("12 MG Road", "Central Library", "560001"):
            assert secret.casefold() not in seen[0].casefold()
    finally:
        desk.store.db.close()


@pytest.mark.parametrize(("text", "stale"), [
    ("deliver tomorrow morning", True),
    ("I already paid online", False),
])
async def test_tms_opt_out_during_refresh_stops_receive_and_blocks_contact(text, stale):
    agent, seen = _mock_agent()
    tms = AsyncMock(spec=Tms)
    tms.get_shipment.return_value = Shipment(awb="DLVREG3", opted_out=True)
    desk = Desk(Store(":memory:"), tms, "k", agent=agent)
    try:
        c = await desk.start(NdrEvent("N3", "DLVREG3", cod_amount=499, payment_mode="COD"), "k")
        assert c.contact not in desk.store.blocked
        if stale:
            c.slots["parcel_synced_at"] = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
        before_msgs = len(c.messages)

        out = await desk.receive(c, text)
        assert out == ""
        agent.run.assert_not_awaited()
        assert seen == []
        assert c.phase == "opted_out"
        assert c.pending is None
        assert c.contact in desk.store.blocked
        assert len(c.messages) == before_msgs
        assert await desk.receive(c, "yes") == ""
        assert len(c.messages) == before_msgs
    finally:
        desk.store.db.close()
