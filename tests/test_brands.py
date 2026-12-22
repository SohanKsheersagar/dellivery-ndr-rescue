import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from dellivery_ndr import brands, ops
from dellivery_ndr.agent.dates import next_reattempt_date
from dellivery_ndr.agent.gemini import Decision
from dellivery_ndr.agent.policy import opening, reply
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.types import Conversation, Customer, NdrEvent, Outcome, OutcomeAction, ReasonCode

POLICY = {"tone": "warm", "languages": ["en", "ta"], "allowed_actions": ["reattempt"]}


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.setenv("BRAND_POLICIES", json.dumps({"boAt": POLICY, "Manual": {"allowed_actions": []}}))
    monkeypatch.setattr(brands, "_POLICIES", brands.load_policies())
    store = Store(":memory:")
    try:
        yield Desk(store, AsyncMock(spec=Tms))
    finally:
        store.db.close()


@pytest.mark.parametrize("options", [
    {"tone": "free delivery"}, {"languages": []}, {"languages": ["zz"]},
    {"allowed_actions": ["refund"]}, {"actions": []},
])
def test_invalid_policy_rejected(monkeypatch, options):
    monkeypatch.setenv("BRAND_POLICIES", json.dumps({"boAt": options}))
    with pytest.raises(ValidationError):
        brands.load_policies()


async def test_opening_reminder_ops_and_success(desk):
    c = await desk.start(NdrEvent("1", "1", " BOAT ", ReasonCode.COD_NOT_READY,
                                 customer=Customer(preferred_language="hi")), "key")
    first = c.messages[0].text
    assert c.language == "en" and first.startswith("Hi there!")
    assert "cash" in first and "another delivery attempt" in first and "online" not in first
    assert opening(c) == first
    await desk.tick(0)
    assert c.messages[-1].text.startswith("Hello again!")
    assert "online" not in reply(c, "clarify")
    assert "return" not in await desk.receive(c, "give me a discount")
    assert "online" in opening(Conversation("2", "2", reason=ReasonCode.COD_NOT_READY))
    desk.tms.reattempt.return_value = (None, False)
    await desk.receive(c, f"{next_reattempt_date()} morning")
    await desk.receive(c, "yes")
    desk.tms.reattempt.assert_awaited_once()


@pytest.mark.parametrize("text", ["pay online", "cancel order", "address change", "123456"])
async def test_disallowed_action_never_collects_or_writes(desk, text):
    c = await desk.start(NdrEvent("1", "1", "boAt", ReasonCode.ADDRESS_ISSUE), "key")
    assert "PIN" not in c.messages[0].text
    assert await desk.receive(c, text) == reply(c, "handoff")
    assert c.takeover and c.pending is None
    assert not await desk.receive(c, "yes")
    assert not desk.tms.method_calls


@pytest.mark.parametrize("language,expected", [("ta", "ta"), ("hi", "en")])
async def test_model_cannot_override_brand(desk, language, expected):
    decision = Decision(language=language, intent="prepaid", day_offset=None, slot=None)
    desk.agent = SimpleNamespace(run=AsyncMock(return_value=SimpleNamespace(output=decision)))
    c = await desk.start(NdrEvent("1", "1", "boAt"), "key")
    assert await desk.receive(c, "please pay online") == reply(c, "handoff")
    desk.agent.run.assert_awaited_once()
    assert c.language == expected and c.takeover and not desk.tms.method_calls


async def test_restricted_retry_keeps_unconfirmed_write_and_stop_still_wins(desk):
    c = await desk.start(NdrEvent("1", "1", "Manual"), "key")
    assert c.takeover and reply(c, "handoff") in c.messages[0].text
    c.phase = "ready"
    c.pending = Outcome(OutcomeAction.PREPAID)
    assert not await desk.commit(c)
    assert c.pending and c.takeover and not desk.tms.method_calls
    desk.tms.opt_out.return_value = (None, False)
    assert not await desk.receive(c, "STOP")
    desk.tms.opt_out.assert_awaited_once_with("1", "key")
    await desk.tick(0)
    assert c.messages[-1].role == "customer" and c.contact in desk.store.blocked


async def test_old_confirmation_cannot_be_reused_after_policy_change(desk):
    c = await desk.start(NdrEvent("1", "1", "boAt"), "key")
    c.phase = "confirming"
    c.pending = Outcome(OutcomeAction.PREPAID)
    assert await desk.receive(c, "yes") == reply(c, "handoff")
    assert c.pending is None and c.takeover and not desk.tms.method_calls


async def test_manual_only_cannot_resume_even_after_restart(desk):
    c = await desk.start(NdrEvent("1", "1", "Manual"), "key")
    assert c.takeover
    c.takeover = False  # Existing chat previously allowed automation.
    desk.store.save(c)
    restored = Desk(desk.store, desk.tms, "key", agent=AsyncMock())
    app = FastAPI()
    app.include_router(ops.routes(lambda: restored, "secret", 0, 0))
    path = f"/api/conversations/{c.id}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test",
                                auth=("desk", "secret")) as client:
        detail = (await client.get(path)).json()
        assert detail["manual_only"] and detail["takeover"]
        assert (await client.post(path + "/takeover", json={"action": "resume"})).status_code == 409
        assert (await client.post(path + "/takeover", json={"action": "clarify"})).is_success
    assert not await restored.receive(c, "pay online")
    await restored.tick(0)
    assert c.takeover and not c.reminders and not desk.tms.method_calls
    restored.agent.run.assert_not_awaited()
